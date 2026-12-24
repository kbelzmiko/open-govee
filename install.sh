#!/usr/bin/env bash
set -e

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="$HOME/.local/share/open-govee"
VENV_DIR="$APP_DIR/.venv"
BIN_DIR="$HOME/.local/bin"
DESKTOP_DIR="$HOME/.local/share/applications"

mkdir -p "$APP_DIR" "$BIN_DIR" "$DESKTOP_DIR"

cp "$SRC_DIR/main.py" "$SRC_DIR/ble_manager.py" "$SRC_DIR/requirements.txt" "$APP_DIR/"

python3 -m venv "$VENV_DIR"
"$VENV_DIR/bin/pip" install --upgrade pip
"$VENV_DIR/bin/pip" install -r "$APP_DIR/requirements.txt"

cat << EOF > "$BIN_DIR/open-govee"
#!/usr/bin/env bash
exec "$VENV_DIR/bin/python" "$APP_DIR/main.py"
EOF
chmod +x "$BIN_DIR/open-govee"

cat << EOF > "$DESKTOP_DIR/open-govee.desktop"
[Desktop Entry]
Name=Open Govee BLE Controller
Comment=Control Govee H617A LED strips over Bluetooth LE
Exec=$BIN_DIR/open-govee
Icon=preferences-desktop-display-color
Terminal=false
Type=Application
Categories=Utility;
EOF

echo "Installed successfully to $APP_DIR"

