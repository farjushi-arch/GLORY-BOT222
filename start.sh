#!/data/data/com.termux/files/usr/bin/bash
# MATRIX GLORY BOT | one-command Termux starter:  bash start.sh
# Options:  bash start.sh --token    (change the saved bot token)
cd "$(dirname "$0")" || exit 1

echo "[1/6] Stopping old instances..."
pkill -f "python main.py" 2>/dev/null
pkill -f "cloudflared tunnel" 2>/dev/null
sleep 1

echo "[2/6] Installing packages (first run takes a few minutes)..."
pkg install -y python clang make libffi openssl cloudflared || { echo "pkg install failed"; exit 1; }
export AIOHTTP_NO_EXTENSIONS=1 MULTIDICT_NO_EXTENSIONS=1 YARL_NO_EXTENSIONS=1 FROZENLIST_NO_EXTENSIONS=1
pip install -r requirements.txt || { echo "pip install failed"; exit 1; }

[ -f .env ] || cp .env.example .env
set_env() { sed -i "/^$1=/d" .env; echo "$1=$2" >> .env; }

SAVED=$(grep '^TELEGRAM_BOT_TOKEN=.\+' .env | head -n1 | cut -d= -f2-)
if [ -n "$SAVED" ] && [ "$1" != "--token" ]; then
  printf "[3/6] Saved token found (%s...). Use it? [Y/n]: " "${SAVED:0:10}"
  read -r ANS
  case "$ANS" in n|N) SAVED="";; esac
else
  SAVED=""
fi
if [ -z "$SAVED" ]; then
  while true; do
    printf "[3/6] Paste your bot token from @BotFather: "
    read -r TOKEN
    if echo "$TOKEN" | grep -Eq '^[0-9]{5,}:[A-Za-z0-9_-]{20,}$'; then set_env TELEGRAM_BOT_TOKEN "$TOKEN"; break; fi
    echo "That does not look like a bot token (123456789:AAxxxx...). Try again."
  done
fi

echo "[4/6] Checking the code..."
python main.py --check > /dev/null || { echo "check failed, run: python main.py --check"; exit 1; }

# first free port starting at 20000 (or your PORT value), so 'address already in use' can not happen
PORT=$(python - <<'PY'
import os, socket
start = int(os.environ.get("PORT", "20000"))
for p in range(start, start + 50):
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.bind(("0.0.0.0", p)); s.close(); print(p); break
    except OSError:
        s.close()
PY
)
[ -n "$PORT" ] || { echo "No free port found"; exit 1; }
export PORT PORT_ROTATE=0
echo "Using port $PORT"

echo "[5/6] Starting https tunnel..."
termux-wake-lock 2>/dev/null
cloudflared tunnel --url "http://localhost:$PORT" > tunnel.log 2>&1 &
URL=""
for i in $(seq 1 45); do
  URL=$(grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' tunnel.log | head -n1)
  [ -n "$URL" ] && break
  sleep 1
done
[ -n "$URL" ] || { echo "No tunnel link. See tunnel.log"; exit 1; }
set_env WEBAPP_URL "$URL"
echo "Tunnel: $URL"

echo "[6/6] Starting MATRIX GLORY BOT. Panel passwords (if generated) are printed below. Open your bot in Telegram and send /start"
python main.py
