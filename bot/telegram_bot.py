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

    async def _handle_message(self, msg: dict) -> None:
        chat = msg.get("chat") or {}
        chat_id = chat.get("id")
        text = str(msg.get("text") or "").strip()
        if chat_id is None or not text.startswith("/"):
            return
        cmd = text.split()[0].split("@")[0].lower()
        name = html.escape((msg.get("from") or {}).get("first_name") or "there")

        if chat.get("type") != "private":
            if cmd in ("/start", "/panel", "/help") and self.username:
                await self._call("sendMessage", {"chat_id": chat_id,
                                                  "text": f"Open me in private chat: https://t.me/{self.username}"})
            return

        if cmd in ("/start", "/panel"):
            await self._call("sendMessage", {
                "chat_id": chat_id, "parse_mode": "HTML",
                "text": f"👋 Welcome <b>{name}</b> to <b>{BRAND}</b>!\nOwner: <b>SAKIN</b>\n\nTap the button below to open the control panel.",
                "reply_markup": self._open_keyboard()})
        elif cmd == "/help":
            await self._call("sendMessage", {
                "chat_id": chat_id, "parse_mode": "HTML",
                "text": "1. Tap <b>Open Panel</b> - you are signed in automatically with your Telegram account.\n"
                        "2. Redeem a coupon for credits.\n3. Enter your Guild ID and start.",
                "reply_markup": self._open_keyboard()})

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
                        "getUpdates", {"offset": self._offset, "timeout": 30, "allowed_updates": ["message"]},
                        timeout=45.0)
                    backoff = 1.0
                    for u in updates or []:
                        self._offset = max(self._offset, int(u["update_id"]) + 1)
                        msg = u.get("message")
                        if msg:
                            try:
                                await self._handle_message(msg)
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
