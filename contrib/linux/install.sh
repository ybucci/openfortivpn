#!/bin/bash
# Linux setup: installs the binary, a restricted sudoers rule and the tray app
# (with autostart). Run contrib/linux/install.sh [host:port] after building
# (./autogen.sh && ./configure && make). It uses sudo: read it before running.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
DEST=/usr/local/bin/openfortivpn-solfacil
CONF_DIR="$HOME/.config/openfortivpn-solfacil"
ME="$(id -un)"

GATEWAY="${1:-${VPN_GATEWAY:-}}"
[ -z "$GATEWAY" ] && [ -f "$CONF_DIR/gateway" ] && GATEWAY="$(head -n1 "$CONF_DIR/gateway")"
[ -z "$GATEWAY" ] && read -rp "VPN gateway (host:port): " GATEWAY
# The value goes into a sudoers rule: accept nothing but host:port.
[[ "$GATEWAY" =~ ^[A-Za-z0-9.-]+:[0-9]+$ ]] || { echo "Invalid gateway '$GATEWAY'"; exit 1; }

[ -x "$ROOT/openfortivpn" ] || { echo "Build first: ./autogen.sh && ./configure && make"; exit 1; }
python3 -c 'import PyQt6.QtWidgets' 2>/dev/null || { echo "Missing dependency: python-pyqt6"; exit 1; }

mkdir -p "$CONF_DIR" "$HOME/.local/bin" "$HOME/.config/autostart" "$HOME/.local/share/applications"
printf '%s\n' "$GATEWAY" >"$CONF_DIR/gateway"
SUDOERS_GATEWAY="${GATEWAY//:/\\:}" # colon is escaped for sudoers

# Root-owned copy: a NOPASSWD rule must never point to a file the user can edit.
sudo install -m 755 "$ROOT/openfortivpn" "$DEST"
TMP="$(mktemp)"
cat >"$TMP" <<EOT
$ME ALL=(root) NOPASSWD: $DEST $SUDOERS_GATEWAY --saml-login --persistent=5
$ME ALL=(root) NOPASSWD: /usr/bin/pkill -TERM -x openfortivpn-so
EOT
sudo visudo -cf "$TMP"
sudo install -m 440 -o root -g root "$TMP" /etc/sudoers.d/openfortivpn-solfacil
rm -f "$TMP"

install -m 755 "$HERE/openfortivpn-solfacil-tray.py" "$HOME/.local/bin/openfortivpn-solfacil-tray"
cat >"$HOME/.local/share/applications/openfortivpn-solfacil-tray.desktop" <<EOT
[Desktop Entry]
Type=Application
Name=VPN Solfácil
Comment=Bandeja da VPN (openfortivpn)
Exec=$HOME/.local/bin/openfortivpn-solfacil-tray
Icon=network-vpn
Categories=Network;
EOT
cp "$HOME/.local/share/applications/openfortivpn-solfacil-tray.desktop" "$HOME/.config/autostart/"

echo "Done. Start it now with: openfortivpn-solfacil-tray &  (starts automatically on login)"
