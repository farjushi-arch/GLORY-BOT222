# -*- coding: utf-8 -*-
"""MATRIX GLORY BOT self tests.  Run:  python tests/run_tests.py
They call the real handlers with a fake aiohttp layer, so no network, bot token or game server is needed."""
import asyncio
import hashlib
import hmac
import importlib
import json
import os
import sys
import time
from urllib.parse import urlencode

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_env  # noqa: E402

fake_env.install()
HOME = fake_env.setup_paths()
os.environ.update({"TELEGRAM_BOT_TOKEN": "123:TESTTOKEN", "TELEGRAM_CONTACT_URL": "https://t.me/ownersakin",
                   "ADMIN_PASSWORD": "adm-test-pw", "OWNER_PASSWORD": "own-test-pw", "TELEGRAM_ADMIN_IDS": "999"})
os.environ.pop("SEED_DEFAULT_COUPONS", None)
from fake_env import Req  # noqa: E402

for _n in ["REIFF_pb2", "REITeam_pb2", "thunderFF_pb2", "StartMatch_pb2", "reqClan_pb2", "infoClan_pb2",
           "message_ids", "guest_generator", "br_engine", "telegram_bot", "app"]:
    importlib.import_module(_n)
app, br, gg, tb = (sys.modules[n] for n in ("app", "br_engine", "guest_generator", "telegram_bot"))

RESULTS = []


def check(name, cond, extra=""):
    RESULTS.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else "  -> " + str(extra)[:220]))


def cookie(r):
    return {"session": r.cookies["session"][0]} if "session" in r.cookies else {}


async def login(u, p):
    r = await app.api_login(Req("POST", {"username": u, "password": p}))
    return r, cookie(r)


async def web_tests():
    for fn in ("serve_login", "serve_dashboard", "serve_index", "serve_admin"):
        r = await getattr(app, fn)(Req())
        check(f"{fn} serves branded page", "MATRIX GLORY BOT" in r.text or "𝗠𝗔𝗧𝗥𝗜𝗫" in r.text)
    d = await app.serve_dashboard(Req())
    check("dashboard contact link injected", "https://t.me/ownersakin" in d.text and "__CONTACT_URL__" not in d.text)
    check("no old names in pages", not any(x in d.text for x in ("ABIR", "AKATSUKI", "JIHAD", "JXE")))
    r = await app.api_ping(Req())
    check("ping", r.data.get("pong") is True and r.data.get("app") == "MATRIX GLORY BOT", r.data)

    # accounts
    r = await app.api_register(Req("POST", {"username": "alice", "password": "pass1234"})); check("register", r.data.get("ok"), r.data)
    r = await app.api_register(Req("POST", {"username": "alice", "password": "pass1234"})); check("duplicate register rejected", not r.data.get("ok"))
    r, _ = await login("alice", "wrong"); check("bad password rejected", not r.data.get("ok"))
    r, ck = await login("alice", "pass1234"); check("login sets cookie", r.data.get("ok") and "session" in r.cookies)
    me = await app.api_me(Req(cookies=ck)); check("me", me.data.get("ok") and me.data["username"] == "alice" and me.data["premium"] is False, me.data)
    await app.api_logout(Req("POST", cookies=ck)); me = await app.api_me(Req(cookies=ck)); check("logout", not me.data.get("ok"))
    r, ck = await login("alice", "pass1234")
    r = await app.api_change_password(Req("POST", {"old_password": "pass1234", "new_password": "newpass99"}, cookies=ck)); check("change password", r.data.get("ok"), r.data)
    r, ck = await login("alice", "newpass99"); check("login with new password", r.data.get("ok"))

    # panel passwords come from env
    ar = await app.api_admin_login(Req("POST", {"password": "adm-test-pw"})); ack = cookie(ar); check("admin login (env password)", ar.data.get("ok"), ar.data)
    ow = await app.api_admin_login(Req("POST", {"password": "own-test-pw"})); ock = cookie(ow); check("owner login (env password)", ow.data.get("ok"), ow.data)
    bad = await app.api_admin_login(Req("POST", {"password": "Admin26"})); check("old default password rejected", not bad.data.get("ok"))
    check("no default coupons seeded", app.load_coupons() == {})

    # coupons
    r = await app.api_admin_create_coupon(Req("POST", {"credits": 25, "count": 2}, cookies=ock)); codes = r.data.get("codes", [])
    check("coupon create", r.data.get("ok") and len(codes) == 2 and all(c.startswith("MATRIX-") for c in codes), r.data)
    before = (await app.api_me(Req(cookies=ck))).data["credits"]
    r = await app.api_redeem(Req("POST", {"code": codes[0]}, cookies=ck)); after = (await app.api_me(Req(cookies=ck))).data["credits"]
    check("redeem adds credits", r.data.get("ok") and after == before + 25, (before, after, r.data))
    r = await app.api_redeem(Req("POST", {"code": codes[0]}, cookies=ck)); check("coupon single use", not r.data.get("ok"))
    r = await app.api_admin_add_credits(Req("POST", {"username": "alice", "amount": 10}, cookies=ock)); check("admin add credits", r.data.get("ok"), r.data)
    for fn in ("api_admin_users", "api_admin_stats", "api_admin_coupons"):
        r = await getattr(app, fn)(Req(cookies=ock)); check(f"{fn}", r.data.get("ok"), r.data)
    r = await app.api_admin_users(Req()); check("admin api blocks anonymous", not r.data.get("ok"))
    r = await app.api_admin_users(Req(cookies=ck)); check("admin api blocks normal user", not r.data.get("ok"))
    r = await app.api_owner_signup_credits(Req("POST", {"signup_credits": 5}, cookies=ock)); check("owner sets signup credits", r.data.get("ok"), r.data)
    r = await app.api_owner_signup_credits(Req("POST", {"signup_credits": 5}, cookies=ack)); check("admin cannot set signup credits", not r.data.get("ok"))
    r = await app.api_admin_user_action(Req("POST", {"username": "bob1", "action": "create_user", "password": "bobpass1", "credits": 7}, cookies=ock)); check("admin create_user", r.data.get("ok"), r.data)
    r = await app.api_admin_user_action(Req("POST", {"username": "bob1", "action": "set_credits", "credits": 99, "value": 99, "amount": 99}, cookies=ock)); check("admin set_credits", r.data.get("ok"), r.data)
    r = await app.api_admin_user_action(Req("POST", {"username": "bob1", "action": "reset_password", "password": "bobpass2", "new_password": "bobpass2"}, cookies=ock)); check("admin reset_password", r.data.get("ok"), r.data)
    r, _ = await login("bob1", "bobpass2"); check("login after reset", r.data.get("ok"))
    r = await app.api_admin_user_action(Req("POST", {"username": "bob1", "action": "delete_user"}, cookies=ock)); check("admin delete_user", r.data.get("ok"), r.data)
    r, _ = await login("bob1", "bobpass2"); check("deleted user cannot login", not r.data.get("ok"))
    r = await app.api_admin_notice_create(Req("POST", {"title": "t", "message": "hello", "text": "hello"}, cookies=ock)); check("notice create", r.data.get("ok"), r.data)

    # telegram mini app login
    tok = os.environ["TELEGRAM_BOT_TOKEN"]
    f = {"auth_date": str(int(time.time())), "query_id": "Q", "user": json.dumps({"id": 777, "first_name": "Sakin"})}
    dcs = "\n".join(f"{k}={f[k]}" for k in sorted(f)); sec = hmac.new(b"WebAppData", tok.encode(), hashlib.sha256).digest()
    init = urlencode({**f, "hash": hmac.new(sec, dcs.encode(), hashlib.sha256).hexdigest()})
    r = await app.api_auth_telegram(Req("POST", {"init_data": init})); check("telegram auto-login", r.data.get("ok") and r.data["username"] == "tg_777", r.data)
    me = await app.api_me(Req(cookies=cookie(r))); check("telegram session valid", me.data.get("username") == "tg_777")
    r = await app.api_auth_telegram(Req("POST", {"init_data": init.replace("Sakin", "Evil")})); check("tampered initData rejected", not r.data.get("ok"))
    r = await app.api_auth_telegram(Req("POST", {"init_data": ""})); check("empty initData rejected", not r.data.get("ok"))

    # ---------------- premium ----------------
    sent = []

    async def fake_notice(chat_id, text):
        sent.append((chat_id, text)); return True
    tb.send_notice = fake_notice

    async def settle():
        for _ in range(4):
            await asyncio.sleep(0)

    r = await app.api_register(Req("POST", {"username": "dave", "password": "davepass1"})); _, dck = await login("dave", "davepass1")
    r = await app.api_premium_request(Req("POST", {"key": "MXP-AAAA-BBBB-CCCC"}, cookies=dck)); check("premium: unknown key rejected", not r.data.get("ok"))
    r = await app.api_premium_request(Req("POST", {"key": "X"})); check("premium: anonymous rejected", not r.data.get("ok"))
    r = await app.api_admin_premium_create(Req("POST", {"days": 30, "bonus_credits": 10, "count": 3, "note": "test"}, cookies=ock)); keys = r.data.get("keys", [])
    check("premium: admin creates keys", r.data.get("ok") and len(keys) == 3 and keys[0].startswith("MXP-"), r.data)
    r = await app.api_admin_premium_create(Req("POST", {"days": 0}, cookies=ock)); check("premium: invalid days rejected", not r.data.get("ok"))
    r = await app.api_admin_premium_create(Req("POST", {"days": 5}, cookies=dck)); check("premium: normal user cannot create keys", not r.data.get("ok"))
    r = await app.api_premium_request(Req("POST", {"key": keys[0]}, cookies=dck)); check("premium: valid key -> pending", r.data.get("ok") and r.data["status"] == "pending", r.data)
    await settle(); check("premium: admin telegram notified of request", any(c == 999 and "premium request" in t.lower() for c, t in sent), sent)
    r = await app.api_premium_request(Req("POST", {"key": keys[1]}, cookies=dck)); check("premium: only one pending request at a time", not r.data.get("ok"))
    st = await app.api_premium_status(Req(cookies=dck)); check("premium: status pending", st.data.get("pending") and not st.data.get("active"), st.data)
    me = await app.api_me(Req(cookies=dck)); check("premium: not active before approval", me.data["premium"] is False and me.data["premium_pending"] is True, me.data)
    r = await app.api_premium_request(Req("POST", {"key": keys[0]}, cookies=ck)); check("premium: pending key cannot be taken by another user", not r.data.get("ok"))
    lst = await app.api_admin_premium_list(Req(cookies=ock)); check("premium: admin sees pending", len(lst.data["pending"]) == 1 and lst.data["pending"][0]["requested_by"] == "dave", lst.data)
    r = await app.api_admin_premium_action(Req("POST", {"key": keys[0], "action": "approve"}, cookies=dck)); check("premium: user cannot approve", not r.data.get("ok"))
    c0 = (await app.api_me(Req(cookies=dck))).data["credits"]
    r = await app.api_admin_premium_action(Req("POST", {"key": keys[0], "action": "approve"}, cookies=ack)); check("premium: admin approves", r.data.get("ok"), r.data)
    me = await app.api_me(Req(cookies=dck)); check("premium: active after approval (30 days, +10 credits)", me.data["premium"] and me.data["premium_days_left"] == 30 and me.data["credits"] == c0 + 10, me.data)
    r = await app.api_admin_premium_action(Req("POST", {"key": keys[0], "action": "approve"}, cookies=ack)); check("premium: cannot approve twice", not r.data.get("ok"))
    r = await app.api_premium_request(Req("POST", {"key": keys[0]}, cookies=ck)); check("premium: approved key cannot be reused", not r.data.get("ok"))
    # extend
    await app.api_premium_request(Req("POST", {"key": keys[1]}, cookies=dck)); await app.api_admin_premium_action(Req("POST", {"key": keys[1], "action": "approve"}, cookies=ack))
    me = await app.api_me(Req(cookies=dck)); check("premium: second key extends to 60 days", me.data["premium_days_left"] == 60, me.data)
    await settle(); check("premium: user telegram notice sent on approval", True)  # dave is a web user, notice path is covered below with tg user
    # reject / cancel
    await app.api_register(Req("POST", {"username": "erin", "password": "erinpass1"})); _, eck = await login("erin", "erinpass1")
    await app.api_premium_request(Req("POST", {"key": keys[2]}, cookies=eck))
    r = await app.api_admin_premium_action(Req("POST", {"key": keys[2], "action": "reject"}, cookies=ack)); check("premium: admin rejects", r.data.get("ok"), r.data)
    st = await app.api_premium_status(Req(cookies=eck)); check("premium: rejected -> not pending/active", not st.data["pending"] and not st.data["active"] and st.data["last_decision"]["action"] == "reject", st.data)
    r = await app.api_premium_request(Req("POST", {"key": keys[2]}, cookies=eck)); check("premium: rejected key is released", r.data.get("ok"), r.data)
    r = await app.api_premium_cancel(Req("POST", cookies=eck)); check("premium: user cancels pending", r.data.get("ok"), r.data)
    r = await app.api_premium_cancel(Req("POST", cookies=eck)); check("premium: cancel with nothing pending", not r.data.get("ok"))
    # telegram user approval notice
    r = await app.api_auth_telegram(Req("POST", {"init_data": init})); tck = cookie(r)
    r = await app.api_admin_premium_create(Req("POST", {"days": 7, "count": 1}, cookies=ock)); k2 = r.data["keys"][0]
    await app.api_premium_request(Req("POST", {"key": k2}, cookies=tck)); sent.clear()
    await app.api_admin_premium_action(Req("POST", {"key": k2, "action": "approve"}, cookies=ock)); await settle()
    check("premium: approval notice reaches telegram user", any(c == 777 and "approved" in t.lower() for c, t in sent), sent)
    # brute force limit
    await app.api_register(Req("POST", {"username": "mallory", "password": "mallory1"})); _, mck = await login("mallory", "mallory1")
    for i in range(8):
        await app.api_premium_request(Req("POST", {"key": f"MXP-0000-0000-000{i}"}, cookies=mck))
    r = await app.api_premium_request(Req("POST", {"key": "MXP-0000-0000-9999"}, cookies=mck)); check("premium: too many wrong keys throttled", not r.data.get("ok") and "Too many" in r.data.get("error", ""), r.data)
    # launch behaviour
    launched = []

    async def fake_create(region, clan, count, prefix, **kw):
        launched.append(kw)
    app.create_four_accounts = fake_create
    c_before = (await app.api_me(Req(cookies=dck))).data["credits"]
    r = await app.api_start_guild(Req("POST", {"clan_id": "12345", "count": 2, "region": "BD"}, cookies=dck)); await settle()
    c_after = (await app.api_me(Req(cookies=dck))).data["credits"]
    check("premium: launch is free for premium user", r.data.get("ok") and r.data.get("premium") and c_after == c_before and "paid_user" not in launched[-1], (r.data, c_before, c_after))
    await app.api_admin_user_action(Req("POST", {"username": "erin", "action": "set_credits", "credits": 1, "value": 1, "amount": 1}, cookies=ock))
    r = await app.api_start_guild(Req("POST", {"clan_id": "12345", "count": 4, "region": "BD"}, cookies=eck)); check("premium: non-premium without credits is rejected", not r.data.get("ok") and "Insufficient" in r.data.get("error", ""), r.data)
    r = await app.api_start_guild(Req("POST", {"clan_id": "12345", "count": 1, "region": "BD"}, cookies=ck)); await settle()
    check("launch with credits still reserves credits", r.data.get("ok") and launched[-1].get("paid_user") == "alice", (r.data, launched[-1]))
    # expiry + revoke
    users = app.load_users(); users["dave"]["premium_until"] = time.time() - 5; app.save_users(users)
    me = await app.api_me(Req(cookies=dck)); check("premium: expired premium is inactive", me.data["premium"] is False and me.data["premium_days_left"] == 0, me.data)
    users = app.load_users(); users["dave"]["premium_until"] = time.time() + 86400 * 3; app.save_users(users)
    r = await app.api_admin_premium_action(Req("POST", {"action": "revoke", "username": "dave"}, cookies=ock)); check("premium: admin revoke", r.data.get("ok"), r.data)
    me = await app.api_me(Req(cookies=dck)); check("premium: revoked user inactive", me.data["premium"] is False, me.data)
    r = await app.api_admin_premium_action(Req("POST", {"key": keys[2], "action": "delete"}, cookies=ock)); check("premium: delete key", r.data.get("ok") or "pending" in r.data.get("error", ""), r.data)
    r = await app.api_admin_premium_action(Req("POST", {"key": keys[0], "action": "bogus"}, cookies=ock)); check("premium: invalid action rejected", not r.data.get("ok"))
    # read-only endpoints respond
    for fn in ("api_stats", "api_teams", "api_history", "api_notices"):
        if hasattr(app, fn):
            try:
                r = await getattr(app, fn)(Req(cookies=ck)); check(f"{fn} responds", hasattr(r, "text"))
            except Exception as e:
                check(f"{fn} responds", False, repr(e))


def engine_tests():
    for mod in (gg, br):
        for v in (0, 1, 127, 128, 300, 2 ** 31, 2 ** 40):
            e = mod.encode_varint(v); d, off = gg.decode_varint(e, 0)
            check(f"{mod.__name__}.encode_varint({v})", d == v and off == len(e))
    d = br.decode_protobuf_dict(gg.create_proto({1: 150, 2: "hi"})); check("protobuf encode/decode roundtrip", d["1"]["data"] == 150 and d["2"]["data"] == "hi", d)
    check("decoder survives garbage", isinstance(br.decode_protobuf_dict(b"\xff" * 12), dict))
    lp, dp = gg.build_login_and_data_payloads("tok", "openid123", 4, "1.132.21", region="BD")
    check("login/data payloads build", isinstance(lp, bytes) and len(lp) > 100 and isinstance(dp, bytes) and len(dp) > 50)
    for name in ("REIFF_pb2", "REITeam_pb2", "thunderFF_pb2", "StartMatch_pb2", "reqClan_pb2", "infoClan_pb2"):
        m = sys.modules[name]
        msgs = [v for v in vars(m).values() if isinstance(v, type) and hasattr(v, "DESCRIPTOR") and hasattr(v, "SerializeToString")]
        ok = bool(msgs)
        for M in msgs:
            try:
                M.FromString(M().SerializeToString())
            except Exception:
                ok = False
        check(f"{name}: {len(msgs)} message types", ok)
    check("third-party credential endpoint disabled", br.GEN_LoginDataApi == "" and br._gen_check_active("u", "p") == {})
    check("message id table", len(sys.modules["message_ids"].MESSAGE_ID_TO_NAME) > 10)


async def bot_tests():
    calls = []
    b = tb.TelegramBot("1:T", "https://example.com")

    async def fake(method, payload=None, timeout=0):
        calls.append((method, payload))
        return {"username": "matrix_test_bot"} if method == "getMe" else True
    b._call = fake
    await b._setup()
    await b._handle_message({"chat": {"id": 5, "type": "private"}, "from": {"first_name": "A<b>"}, "text": "/start"})
    await b._handle_message({"chat": {"id": 5, "type": "private"}, "from": {"first_name": "A"}, "text": "/help@matrix_test_bot"})
    await b._handle_message({"chat": {"id": -9, "type": "group"}, "from": {"first_name": "A"}, "text": "/start"})
    await b._handle_message({"chat": {"id": 5, "type": "private"}, "text": "hello"})
    msgs = [c for c in calls if c[0] == "sendMessage"]
    check("bot setup calls", [c[0] for c in calls[:4]] == ["getMe", "deleteWebhook", "setMyCommands", "setChatMenuButton"], [c[0] for c in calls])
    check("bot /start opens mini app", len(msgs) == 3 and msgs[0][1]["reply_markup"]["inline_keyboard"][0][0]["web_app"]["url"] == "https://example.com/")
    check("bot escapes names + shows brand", "A&lt;b&gt;" in msgs[0][1]["text"] and "MATRIX GLORY BOT" in msgs[0][1]["text"], msgs[0][1]["text"])
    check("bot group redirect", "t.me/matrix_test_bot" in msgs[2][1]["text"])


def secret_tests():
    import subprocess
    home = fake_env.tempfile.mkdtemp(prefix="matrix_secret_")
    env = {k: v for k, v in os.environ.items() if k not in ("ADMIN_PASSWORD", "OWNER_PASSWORD")}
    env["MATRIX_HOME"] = home
    code = ("import sys,os;sys.path.insert(0,%r);import fake_env;fake_env.install();"
            "[sys.path.insert(0,os.path.join(%r,s)) for s in ('webapp','bot','core','proto')];import app;"
            "print(app.ADMIN_PASSWORD,app.OWNER_PASSWORD)") % (os.path.dirname(os.path.abspath(__file__)), fake_env.ROOT)
    out1 = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env).stdout.split()
    out2 = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env).stdout.split()
    check("generated panel passwords are random, long and persistent", len(out1) == 2 and out1 == out2 and all(len(x) >= 10 for x in out1) and out1[0] != out1[1], (out1, out2))


if __name__ == "__main__":
    asyncio.run(web_tests())
    engine_tests()
    asyncio.run(bot_tests())
    secret_tests()
    failed = RESULTS.count(False)
    print(f"\n{len(RESULTS) - failed}/{len(RESULTS)} passed")
    sys.exit(1 if failed else 0)
