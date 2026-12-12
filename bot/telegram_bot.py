# -*- coding: utf-8 -*-
"""
MATRIX GLORY BOT - Telegram bot + Mini App (Web App) integration.

* Long-polling bot (no extra dependency, uses aiohttp which app.py already needs).
* /start sends a button that opens the web panel as a Telegram Mini App.
* verify_init_data() validates Telegram's signed initData so the Mini App can
  log users in automatically without a password.

Environment variables:
  TELEGRAM_BOT_TOKEN   token from @BotFather            (required to enable the bot)
  WEBAPP_URL           public HTTPS URL of this server   (required, Telegram only accepts https)
                       falls back to RENDER_EXTERNAL_URL / RAILWAY_PUBLIC_DOMAIN
  TELEGRAM_CONTACT_URL link opened by the "Buy credits / Chat" buttons (optional)
  TELEGRAM_REQUIRED_CHANNELS  comma separated channels users must join first, e.g. "@one,@two" (optional;
                       overrides REQUIRED_CHANNELS below). The bot must be an ADMIN of each channel.
"""

import asyncio
import hashlib
import hmac
import html
import json
import os
import time
from typing import Any, Dict, Optional
from urllib.parse import parse_qsl

API_BASE = "https://api.telegram.org"
BRAND = "MATRIX GLORY BOT"

# Channels every user must join before "Open Panel" appears and before the Mini App signs them in.
# One tuple per channel: (chat, button title[, join link]).
#   public channel : ("@channel_username", "Channel One")
#   private channel: (-1001234567890, "Channel Two", "https://t.me/+InviteCode")
# The bot must be an ADMIN of every channel, otherwise Telegram will not tell it who joined.
# Empty list = no join check.
REQUIRED_CHANNELS: list = [
     ("@devmatrixcore", "Channel One"),
     ("@akatsukixzxi", "Channel Two"),
]


def get_token() -> str:
    return (os.environ.get("TELEGRAM_BOT_TOKEN") or os.environ.get("BOT_TOKEN") or "").strip()


def get_webapp_url() -> str:
    url = (os.environ.get("WEBAPP_URL") or os.environ.get("PUBLIC_URL")
           or os.environ.get("RENDER_EXTERNAL_URL") or "").strip()
    if not url:
        dom = (os.environ.get("RAILWAY_PUBLIC_DOMAIN") or "").strip()
        if dom:
            url = "https://" + dom
    return url.rstrip("/")


def get_admin_ids() -> list:
    out = []
    for part in (os.environ.get("TELEGRAM_ADMIN_IDS") or "").replace(";", ",").split(","):
        part = part.strip()
        if part.lstrip("-").isdigit():
            out.append(int(part))
    return out


def esc(text: Any) -> str:
    return html.escape(str(text), quote=False)


def get_contact_url() -> str:
    return (os.environ.get("TELEGRAM_CONTACT_URL") or "").strip()


def verify_init_data(init_data: str, bot_token: str, max_age: int = 86400,
                     now: Optional[float] = None) -> Optional[Dict[str, Any]]:
    """Validate Telegram Mini App initData. Returns {"user": {...}, "auth_date": int} or None."""
    if not init_data or not bot_token:
        return None
    try:
        pairs = dict(parse_qsl(init_data, keep_blank_values=True, strict_parsing=False))
    except Exception:
        return None
    received_hash = pairs.pop("hash", None)
    if not received_hash:
        return None

    secret = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()

    def _matches(fields: Dict[str, str]) -> bool:
        check = "\n".join(f"{k}={fields[k]}" for k in sorted(fields))
        calc = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
        return hmac.compare_digest(calc, received_hash)

    # Newer clients add a "signature" field; the bot-token HMAC covers it, but accept
    # the variant without it too so older/other signers still validate.
    without_sig = {k: v for k, v in pairs.items() if k != "signature"}
    if not (_matches(pairs) or _matches(without_sig)):
        return None

    try:
        auth_date = int(pairs.get("auth_date", "0"))
    except ValueError:
        return None
    t = time.time() if now is None else now
    if auth_date <= 0 or t - auth_date > max_age or auth_date - t > 300:
        return None

    try:
        user = json.loads(pairs.get("user", ""))
    except Exception:
        return None
    if not isinstance(user, dict) or not isinstance(user.get("id"), int) or user["id"] <= 0:
        return None
    return {"user": user, "auth_date": auth_date}


def get_required_channels() -> list:
    """Normalised channel list: [{"chat": ..., "title": str, "url": str}, ...]."""
    raw = []
    env = (os.environ.get("TELEGRAM_REQUIRED_CHANNELS") or "").replace(";", ",")
    if env.strip():
        raw = [(c.strip(),) for c in env.split(",") if c.strip()]
    else:
        raw = list(REQUIRED_CHANNELS)
    out = []
    for e in raw:
        e = (e,) if not isinstance(e, (tuple, list)) else tuple(e)
        if not e:
            continue
        chat = e[0]
        if isinstance(chat, str):
            chat = chat.strip()
            if chat.startswith("https://t.me/") and not chat.startswith("https://t.me/+"):
                chat = "@" + chat.rsplit("/", 1)[-1]
            elif chat and not chat.startswith("@") and not chat.lstrip("-").isdigit():
                chat = "@" + chat
            if chat.lstrip("-").isdigit():
                chat = int(chat)
        title = str(e[1]) if len(e) > 1 and e[1] else str(chat)
        url = str(e[2]) if len(e) > 2 and e[2] else ""
        if not url and isinstance(chat, str) and chat.startswith("@"):
            url = "https://t.me/" + chat[1:]
        if chat:
            out.append({"chat": chat, "title": title, "url": url})
    return out


_JOINED = {"creator", "administrator", "member"}
_MEMBER_CACHE: Dict[int, float] = {}
_MEMBER_TTL = 60.0


_LAST_OK: Dict[int, float] = {}
_GRACE = 900.0   # a user verified in the last 15 minutes is not locked out by a short Telegram outage


async def missing_channels(user_id: int, grace: bool = False) -> Optional[list]:
    """Required channels the user has NOT joined.
    [] = nothing missing (or no channels required); None = could not verify (bot offline, bot not admin...)."""
    chans = get_required_channels()
    if not chans:
        return []
    bot = _ACTIVE
    now = time.time()
    if now - _MEMBER_CACHE.get(user_id, 0.0) < _MEMBER_TTL:
        return []
    if bot is None:
        return [] if grace and now - _LAST_OK.get(user_id, 0.0) < _GRACE else None
    missing = []
    for ch in chans:
        try:
            m = await bot._call("getChatMember", {"chat_id": ch["chat"], "user_id": int(user_id)})
        except Exception as e:
            bot.log(f"Join check failed for {ch['chat']}: {e} (is the bot an admin of that channel?)")
            return [] if grace and now - _LAST_OK.get(user_id, 0.0) < _GRACE else None
        st = (m or {}).get("status")
        if st in _JOINED or (st == "restricted" and (m or {}).get("is_member")):
            continue
        missing.append(ch)
    if not missing:
        if len(_MEMBER_CACHE) > 5000:
            _MEMBER_CACHE.clear()
            _LAST_OK.clear()
        _MEMBER_CACHE[user_id] = now
        _LAST_OK[user_id] = now
    else:
        _MEMBER_CACHE.pop(user_id, None)
        _LAST_OK.pop(user_id, None)
    return missing


_ACTIVE: Optional["TelegramBot"] = None


async def send_notice(chat_id: int, text: str) -> bool:
    """Send an HTML message through the running bot. Returns False if the bot is not running or send failed."""
    bot = _ACTIVE
    if bot is None or not chat_id:
        return False
    try:
        await bot._call("sendMessage", {"chat_id": int(chat_id), "text": text, "parse_mode": "HTML",
                                        "disable_web_page_preview": True})
        return True
    except Exception as e:
        bot.log(f"Telegram notice failed: {e}")
        return False


class TelegramBot:
    def __init__(self, token: str, webapp_url: str, log=print):
        self.token = token
        self.webapp_url = webapp_url
        self.log = log
        self.username = ""
        self._session = None
        self._offset = 0

    async def _call(self, method: str, payload: Optional[dict] = None, timeout: float = 15.0) -> Any:
        import aiohttp
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
        url = f"{API_BASE}/bot{self.token}/{method}"
        async with self._session.post(url, json=payload or {}, timeout=aiohttp.ClientTimeout(total=timeout)) as r:
            data = await r.json(content_type=None)
        if not data.get("ok"):
            raise RuntimeError(f"{method}: {data.get('description')}")
        return data.get("result")

    def _open_keyboard(self) -> dict:
        return {"inline_keyboard": [[
            {"text": "🚀 Open Panel", "web_app": {"url": self.webapp_url + "/"}},
        ]]}

    def _join_keyboard(self, channels: list) -> dict:
        rows = [[{"text": f"📢 Join {c['title']}", "url": c["url"]}] for c in channels if c.get("url")]
        rows.append([{"text": "✅ I have joined", "callback_data": "check_join"}])
        return {"inline_keyboard": rows}

    async def _send_gated(self, chat_id: int, user_id: int, text: str) -> None:
        """Send the panel button only when the user joined every required channel."""
        missing = await missing_channels(int(user_id)) if user_id else None
        if missing:
            self.log(f"Join gate: user {user_id} blocked, not joined: {', '.join(str(c['chat']) for c in missing)}")
        elif missing is None:
            self.log(f"Join gate: user {user_id} could not be verified")
        if missing == []:
            await self._call("sendMessage", {"chat_id": chat_id, "parse_mode": "HTML", "text": text,
                                             "reply_markup": self._open_keyboard()})
            return
        if missing is None:
            await self._call("sendMessage", {
                "chat_id": chat_id, "parse_mode": "HTML",
                "text": "⚠️ Could not check your channel membership right now. Please try again in a minute.",
                "reply_markup": {"inline_keyboard": [[{"text": "🔄 Try again", "callback_data": "check_join"}]]}})
            return
        names = "\n".join(f"• <b>{esc(c['title'])}</b>" for c in missing)
        await self._call("sendMessage", {
            "chat_id": chat_id, "parse_mode": "HTML",
            "text": f"🔒 To use <b>{BRAND}</b> you must join:\n{names}\n\nJoin, then tap <b>I have joined</b>.",
            "reply_markup": self._join_keyboard(missing)})

    async def _handle_callback(self, cq: dict) -> None:
        if cq.get("data") != "check_join":
            return
        msg = cq.get("message") or {}
        chat_id = (msg.get("chat") or {}).get("id")
        user_id = (cq.get("from") or {}).get("id")
        if chat_id is None or not user_id:
            return
        missing = await missing_channels(int(user_id))
        if missing == []:
            self.log(f"Join gate: user {user_id} verified")
            await self._call("answerCallbackQuery", {"callback_query_id": cq["id"], "text": "✅ Verified"})
            await self._send_gated(chat_id, user_id, "✅ Verified! Tap the button below to open the control panel.")
        elif missing is None:
            await self._call("answerCallbackQuery", {"callback_query_id": cq["id"], "show_alert": True,
                                                     "text": "Could not verify right now. Try again in a minute."})
        else:
            self.log(f"Join gate: user {user_id} pressed verify but is missing {', '.join(str(c['chat']) for c in missing)}")
            await self._call("answerCallbackQuery", {
                "callback_query_id": cq["id"], "show_alert": True,
                "text": "You have not joined: " + ", ".join(c["title"] for c in missing)})

    async def _setup(self) -> None:
        me = await self._call("getMe")
        self.username = me.get("username", "")
        await self._call("deleteWebhook", {"drop_pending_updates": False})
        await self._call("setMyCommands", {"commands": [
            {"command": "start", "description": "Open the panel"},
            {"command": "panel", "description": "Open the panel"},
            {"command": "help", "description": "How it works"},
        ]})
        await self._call("setChatMenuButton", {"menu_button": {
            "type": "web_app", "text": "Open Panel", "web_app": {"url": self.webapp_url + "/"}}})
        global _ACTIVE
        _ACTIVE = self
        self.log(f"Telegram bot online: @{self.username} -> {self.webapp_url}")
        if not get_required_channels():
            self.log("Join gate: NO required channels configured - everyone can open the panel "
                     "(set REQUIRED_CHANNELS in bot/telegram_bot.py or TELEGRAM_REQUIRED_CHANNELS)")
        for ch in get_required_channels():
            try:
                mine = await self._call("getChatMember", {"chat_id": ch["chat"], "user_id": int(me["id"])})
                ok = mine.get("status") in ("administrator", "creator")
                self.log(f"Join check channel {ch['chat']}: " + ("bot is admin, OK" if ok else
                         "WARNING bot is NOT admin, add it as admin or the check will fail"))
            except Exception as e:
                self.log(f"Join check channel {ch['chat']}: WARNING {e}")

    async def _handle_message(self, msg: dict) -> None:
        chat = msg.get("chat") or {}
        chat_id = chat.get("id")
        text = str(msg.get("text") or "").strip()
        if chat_id is None:
            return
        if chat.get("type") == "private" and get_required_channels() and not text.startswith("/"):
            uid0 = (msg.get("from") or {}).get("id")
            if uid0 and await missing_channels(int(uid0)) != []:
                await self._send_gated(chat_id, uid0, "")
            return
        if not text.startswith("/"):
            return
        cmd = text.split()[0].split("@")[0].lower()
        name = html.escape((msg.get("from") or {}).get("first_name") or "there")

        if chat.get("type") != "private":
            if cmd in ("/start", "/panel", "/help") and self.username:
                await self._call("sendMessage", {"chat_id": chat_id,
                                                  "text": f"Open me in private chat: https://t.me/{self.username}"})
            return

        uid = (msg.get("from") or {}).get("id")
        if cmd in ("/start", "/panel"):
            await self._send_gated(
                chat_id, uid,
                f"👋 Welcome <b>{name}</b> to <b>{BRAND}</b>!\nOwner: <b>SAKIN</b>\n\nTap the button below to open the control panel.")
        elif cmd == "/help":
            await self._send_gated(
                chat_id, uid,
                "1. Tap <b>Open Panel</b> - you are signed in automatically with your Telegram account.\n"
                "2. Redeem a coupon for credits.\n3. Enter your Guild ID and start.")

    async def run(self) -> None:
        backoff = 2.0
        while True:
            try:
                await self._setup()
                break
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self.log(f"Telegram setup failed: {e} (retry in {backoff:.0f}s)")
                await asyncio.sleep(backoff)
                backoff = min(60.0, backoff * 2)

        backoff = 1.0
        try:
            while True:
                try:
                    updates = await self._call(
                        "getUpdates", {"offset": self._offset, "timeout": 30, "allowed_updates": ["message", "callback_query"]},
                        timeout=45.0)
                    backoff = 1.0
                    for u in updates or []:
                        self._offset = max(self._offset, int(u["update_id"]) + 1)
                        msg = u.get("message")
                        cq = u.get("callback_query")
                        try:
                            if msg:
                                await self._handle_message(msg)
                            elif cq:
                                await self._handle_callback(cq)
                        except Exception as e:
                            self.log(f"Telegram handler error: {e}")
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    self.log(f"Telegram poll error: {e}")
                    await asyncio.sleep(backoff)
                    backoff = min(30.0, backoff * 2)
        finally:
            if self._session is not None and not self._session.closed:
                await self._session.close()
