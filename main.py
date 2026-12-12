#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MATRIX GLORY BOT - OWNER SAKIN | Telegram Mini App bot + web panel.  Entry point: python main.py"""
import asyncio
import atexit
import importlib
import os
import platform
import re
import shutil
import stat
import subprocess
import sys
import time
import urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))


def load_env(path):
    """Minimal .env loader (KEY=VALUE per line). Real environment variables win."""
    if not os.path.isfile(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip(), v.strip().strip('"').strip("'")
            if k and v and k not in os.environ:
                os.environ[k] = v


TOKEN_RE = re.compile(r"^\d{5,}:[A-Za-z0-9_-]{20,}$")


def valid_token(token):
    return bool(TOKEN_RE.match((token or "").strip()))


def set_env_value(path, key, value):
    """Create or replace KEY=VALUE in a .env file, keeping every other line."""
    lines = []
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    out, done = [], False
    for line in lines:
        if line.split("=", 1)[0].strip() == key and not line.lstrip().startswith("#"):
            if not done:
                out.append(f"{key}={value}")
                done = True
            continue
        out.append(line)
    if not done:
        out.append(f"{key}={value}")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(out) + "\n")


def ask_token(env_path):
    """Ask for the bot token and save it in .env. Returns the token or ''."""
    for _ in range(3):
        try:
            tok = input("Paste Telegram bot token from @BotFather (Enter = skip bot): ").strip()
        except EOFError:
            return ""
        if not tok:
            return ""
        if valid_token(tok):
            set_env_value(env_path, "TELEGRAM_BOT_TOKEN", tok)
            print("Token saved in .env")
            return tok
        print("That does not look like a bot token (format 123456789:AAxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx). Try again.")
    return ""


def _opt(argv, name):
    """Value of '--name VALUE' or '--name=VALUE'; '' if the flag has no value; None if absent."""
    for i, a in enumerate(argv):
        if a == name:
            return argv[i + 1] if i + 1 < len(argv) and not argv[i + 1].startswith("--") else ""
        if a.startswith(name + "="):
            return a.split("=", 1)[1]
    return None


TUNNEL_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")
URL_VARS = ("WEBAPP_URL", "PUBLIC_URL", "RENDER_EXTERNAL_URL", "RAILWAY_PUBLIC_DOMAIN")


def find_cloudflared():
    """Path of cloudflared: system install, a copy next to main.py, or download it (Linux/Windows)."""
    found = shutil.which("cloudflared")
    if found:
        return found
    machine = platform.machine().lower()
    arch = "arm64" if machine in ("aarch64", "arm64") else "amd64"
    if sys.platform.startswith("linux"):
        asset, local = f"cloudflared-linux-{arch}", "cloudflared"
    elif sys.platform == "win32":
        asset, local = f"cloudflared-windows-{arch}.exe", "cloudflared.exe"
    else:
        return None
    local = os.path.join(ROOT, local)
    if not os.path.isfile(local):
        print(f"Downloading cloudflared ({asset})...")
        url = f"https://github.com/cloudflare/cloudflared/releases/latest/download/{asset}"
        try:
            urllib.request.urlretrieve(url, local + ".part")
            os.replace(local + ".part", local)
        except Exception as e:
            print(f"Could not download cloudflared: {e}")
            return None
    os.chmod(local, os.stat(local).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return local


def start_tunnel(port, timeout=60):
    """Open a free https tunnel to the local web server and return its public URL ('' on failure)."""
    exe = find_cloudflared()
    if not exe:
        return ""
    log_path = os.path.join(ROOT, "tunnel.log")
    log = open(log_path, "w", encoding="utf-8")
    proc = subprocess.Popen([exe, "tunnel", "--no-autoupdate", "--protocol", "http2",
                             "--url", f"http://127.0.0.1:{port}"], stdout=log, stderr=subprocess.STDOUT)
    atexit.register(lambda: proc.poll() is None and proc.terminate())
    deadline = time.time() + timeout
    while time.time() < deadline:
        if proc.poll() is not None:
            break
        try:
            with open(log_path, encoding="utf-8", errors="replace") as f:
                m = TUNNEL_RE.search(f.read())
        except OSError:
            m = None
        if m:
            return m.group(0)
        time.sleep(1)
    print(f"Tunnel did not start, see {log_path}")
    return ""



# ---- Settings written directly in this file (optional) ----------------------------------------
# Fill these in if you do not want to use .env or hosting variables. Anything set in the real
# environment or in .env takes priority over the values here. Leave "" to skip a value.
TELEGRAM_BOT_TOKEN = "8996708748:AAHP5ae7wKij25MXZ2-agsFD6YwsjBSK9gA"   # from @BotFather, format 123456789:AAxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
WEBAPP_URL = ""           # leave "" to get an automatic https URL (printed at start); or your own https domain
TELEGRAM_CONTACT_URL = "https://t.me/Sakin6ix9ine"   # "Buy credits / Chat" buttons
# -------------------------------------------------------------------------------------------------

ENV_PATH = os.path.join(ROOT, ".env")
load_env(ENV_PATH)
for _name, _value in (("TELEGRAM_BOT_TOKEN", TELEGRAM_BOT_TOKEN), ("WEBAPP_URL", WEBAPP_URL),
                      ("TELEGRAM_CONTACT_URL", TELEGRAM_CONTACT_URL)):
    if _value.strip():
        os.environ.setdefault(_name, _value.strip())
if TELEGRAM_BOT_TOKEN.strip() and not valid_token(TELEGRAM_BOT_TOKEN):
    print("WARNING: TELEGRAM_BOT_TOKEN in main.py does not look like a bot token (123456789:AAxxxx...).")
os.environ.setdefault("MATRIX_HOME", ROOT)
for sub in ("webapp", "bot", "core", "proto"):
    sys.path.insert(0, os.path.join(ROOT, sub))

PARTS = ["REIFF_pb2", "REITeam_pb2", "thunderFF_pb2", "StartMatch_pb2", "reqClan_pb2", "infoClan_pb2",
         "message_ids", "guest_generator", "br_engine", "telegram_bot", "app"]


def main(argv):
    port = _opt(argv, "--port")
    if port:
        os.environ["PORT"] = port
    token_arg = _opt(argv, "--token")
    if token_arg is not None:  # --token [VALUE]: set or replace the saved token
        tok = token_arg.strip() or ask_token(ENV_PATH)
        if tok:
            if not valid_token(tok):
                print("Invalid token format.")
                return 2
            set_env_value(ENV_PATH, "TELEGRAM_BOT_TOKEN", tok)
            os.environ["TELEGRAM_BOT_TOKEN"] = tok
            print("Token saved in .env")
    elif not os.environ.get("TELEGRAM_BOT_TOKEN") and "--check" not in argv and sys.stdin.isatty():
        tok = ask_token(ENV_PATH)
        if tok:
            os.environ["TELEGRAM_BOT_TOKEN"] = tok
    if ("--check" not in argv and "--no-tunnel" not in argv and os.environ.get("TELEGRAM_BOT_TOKEN")
            and not any(os.environ.get(v) for v in URL_VARS)):
        port_no = int(os.environ.get("PORT") or 20000)
        print("WEBAPP_URL not set: opening a free https tunnel...")
        url = start_tunnel(port_no)
        if url:
            os.environ["WEBAPP_URL"] = url
            print("=" * 60)
            print(f"  WEB URL: {url}")
            print("=" * 60)
    if "--check" in argv:
        for name in PARTS:
            importlib.import_module(name)
            print("ok  " + name)
        return 0
    import app
    try:
        asyncio.run(app.main())
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
