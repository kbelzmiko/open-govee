#!/usr/bin/env bash
set -e

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="$APP_DIR/.venv"
BIN_DIR="$HOME/.local/bin"
DESKTOP_DIR="$HOME/.local/share/applications"

python3 -m venv "$VENV_DIR"
"$VENV_DIR/bin/pip" install --upgrade pip
"$VENV_DIR/bin/pip" install -r "$APP_DIR/requirements.txt"

mkdir -p "$BIN_DIR" "$DESKTOP_DIR"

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

echo "Installed successfully. You can now run 'open-govee' or launch it from your application menu."

