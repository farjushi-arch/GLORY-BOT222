# MATRIX GLORY BOT

Telegram Mini App bot + web panel (users, credits, coupons, **premium keys with admin approval**, live squads).
Owner: **SAKIN**

```
main.py               entry point (python main.py | python main.py --check)
bot/telegram_bot.py   Telegram bot (/start, /panel, /help), Mini App login check, notifications
webapp/app.py         web server + API       webapp/templates, webapp/assets  pages and logo
core/                 battle-royale engine, guest generator, message ids
proto/                protobuf modules
tests/run_tests.py    self tests (no network / token needed)
Dockerfile, docker-compose.yml, railway.json, deploy/, .github/workflows/ci.yml   deployment
```

## Environment variables
| Name | Needed | Meaning |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | yes | token from @BotFather |
| `WEBAPP_URL` | yes (Railway: automatic) | public **https** URL of this server |
| `TELEGRAM_CONTACT_URL` | no | link for the "Buy credits / Chat" buttons |
| `TELEGRAM_ADMIN_IDS` | no | Telegram numeric ids (comma separated) that get a message for every premium request |
| `OWNER_PASSWORD`, `ADMIN_PASSWORD` | no | panel passwords. If empty, random ones are generated once, saved in `.secrets.json` and printed in the log |
| `MATRIX_HOME` | no | folder for data files (Docker/Railway: `/data`) |
| `SEED_DEFAULT_COUPONS` | no | `1` creates the demo coupons `MATRIX-PRO-GLORY` / `MATRIX-WELCOME` (off by default) |
| `PORT` | no | web port (Railway sets it) |

## Deploy on Railway (GitHub)
1. Push this folder to a GitHub repository.
2. Railway -> **New Project -> Deploy from GitHub repo**. `railway.json` + `Dockerfile` are picked up automatically.
3. **Variables**: `TELEGRAM_BOT_TOKEN`, `MATRIX_HOME=/data`, optional `TELEGRAM_CONTACT_URL`, `TELEGRAM_ADMIN_IDS`, `OWNER_PASSWORD`, `ADMIN_PASSWORD`.
4. **Volumes -> add a volume mounted at `/data`** (without it users, credits and premium data are lost on every redeploy).
5. **Settings -> Networking -> Generate Domain**. `WEBAPP_URL` is then taken from `RAILWAY_PUBLIC_DOMAIN` automatically (or set it yourself).
6. Open the deploy log: it prints `Telegram bot online: @yourbot` and, if you did not set the passwords, the generated ones.
7. In Telegram send `/start` to your bot and tap **Open Panel**.

During a redeploy Railway briefly runs the old and the new container; the log may show a Telegram "Conflict" for a few seconds, that is harmless.

## Deploy on a VPS
**Docker (recommended)**
```
git clone <your repo> matrix-bot && cd matrix-bot
cp .env.example .env && nano .env        # token, WEBAPP_URL=https://your-domain.example ...
docker compose up -d --build
docker compose logs -f
```
Data lives in `./data`. For https install Caddy and use `deploy/Caddyfile` (domain A record -> server IP).

**Without Docker (systemd)**
```
sudo apt install -y python3-venv git
git clone <your repo> /opt/matrix-bot && cd /opt/matrix-bot
python3 -m venv venv && ./venv/bin/pip install -r requirements.txt
cp .env.example .env && nano .env
sudo cp deploy/matrix-bot.service /etc/systemd/system/    # fix User= and paths first
sudo systemctl daemon-reload && sudo systemctl enable --now matrix-bot
```

## Termux (phone)
```
bash start.sh
```
Installs everything, asks for the bot token, opens a temporary https tunnel and starts the bot.

## Premium keys
1. Admin panel -> **Premium Keys & Approvals** -> choose days / bonus credits -> **Generate**.
2. The user opens **Premium** in the dashboard, enters the key and taps **Send for Approval**.
3. The request appears under *Pending approvals*; **Approve** activates premium (and adds bonus credits), **Reject** releases the key.
4. While premium is active the user launches guilds without spending credits. Approval/rejection notices go to the user's Telegram (when they signed in through the bot).

## Tests / CI
`python tests/run_tests.py` runs the handler tests (login, credits, coupons, premium flow, Telegram login, bot messages, protobuf/engine helpers).
GitHub Actions (`.github/workflows/ci.yml`) runs the import check, the tests and a Docker build on every push.

## Notes
- Panel: `/` user portal, `/dashboard`, `/admin-panel` (admin or owner password), `/index` live console, `/api/ping` health check.
- Game login, matchmaking and glory farming talk to Garena servers; they cannot be tested offline.
