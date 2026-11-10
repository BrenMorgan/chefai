#!/usr/bin/env bash
# Installs the Recipes server as a user systemd service on this machine.
# Run ON THE HOME SERVER as a normal user (no sudo):
#     bash setup.sh
# If the code is on this machine, copy it first, e.g. from your PC:
#     rsync -av --exclude venv --exclude recipes.db ~/recipes-server/ host:/home/you/
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="$HOME/.local/share/recipes-server"
UNIT_NAME="recipes-server"
UNIT_PATH="$HOME/.config/systemd/user/$UNIT_NAME.service"
PORT="${RECIPES_PORT:-5000}"

echo "==> Installing to $APP_DIR"
mkdir -p "$APP_DIR" "$HOME/.config/systemd/user"
if [ -d "$APP_DIR/venv" ]; then
  echo "   venv exists, keeping"
else
  echo "   creating venv"
  python3 -m venv "$APP_DIR/venv"
fi
"$APP_DIR/venv/bin/pip" install -q -r "$SRC/requirements.txt"

echo "==> Copying application files"
rsync -a --delete \
  --exclude venv --exclude recipes.db --exclude uploads --exclude __pycache__ \
  --exclude .env --exclude .secret --exclude reports --exclude .git \
  --exclude 'recipes.db.bak.*' --exclude .pytest_cache \
  "$SRC/" "$APP_DIR/"

ENV_FILE="$APP_DIR/.env"
if [ -f "$ENV_FILE" ]; then
  echo "==> Keeping existing password ($ENV_FILE)"
else
  echo "==> Generating a shared password"
  {
    echo "RECIPES_PASSWORD=$(python3 - <<'PY'
import secrets
words = ("amber basil cedar coral daisy ember fable ginger hazel ivory jade "
         "lemon maple nectar olive pebble quartz raven saffron thyme umber "
         "violet willow zesty apricot berry clove dill fennel grape kiwi "
         "mango nutmeg oregano peach quince rosemary sage").split()
print("-".join(secrets.choice(words) for _ in range(4))
      + str(secrets.randbelow(90) + 10))
PY
)"
    echo "RECIPES_SECRET=$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
  } > "$ENV_FILE"
  chmod 600 "$ENV_FILE"
fi

cat > "$UNIT_PATH" <<EOF
[Unit]
Description=Chefai web app (Flask + waitress)
After=network.target

[Service]
Type=simple
WorkingDirectory=$APP_DIR
EnvironmentFile=-$ENV_FILE
ExecStart=$APP_DIR/venv/bin/python -m waitress --host=0.0.0.0 --port=$PORT app:app
Environment=RECIPES_PORT=$PORT
Restart=on-failure
RestartSec=3

[Install]
WantedBy=default.target
EOF

systemctl --user daemon-reload
systemctl --user enable --now "$UNIT_NAME.service"
loginctl enable-linger "$USER" 2>/dev/null || true

IP="$(ip -4 route get 1 2>/dev/null | awk '{print $7; exit}')"
echo
echo "==> Done!"
echo "   Password: $(grep -oP '(?<=^RECIPES_PASSWORD=).*' "$ENV_FILE" 2>/dev/null || echo '(unchanged)')"
echo "             (change it by editing $ENV_FILE then: systemctl --user restart $UNIT_NAME)"
echo "   LAN:      http://$IP:$PORT"
echo "   Tailscale (if installed and up): $(tailscale ip -4 2>/dev/null | head -1 || true):$PORT"
echo
echo "   Status:   systemctl --user status $UNIT_NAME"
echo "   Logs:     journalctl --user -u $UNIT_NAME -f"
echo "   Android:  open the address in Chrome > menu > Add to Home screen"