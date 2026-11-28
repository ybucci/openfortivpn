#!/usr/bin/env python3
"""System tray indicator for the openfortivpn-solfacil fork (Linux).

Linux counterpart of contrib/macos/openfortivpn-solfacil.5s.sh: shows the VPN
state and offers Connect / Disconnect. Uses PyQt6 (StatusNotifierItem).
"""
import os
import re
import signal
import subprocess
import sys
from pathlib import Path

from PyQt6.QtCore import QLockFile, QTimer
from PyQt6.QtGui import QAction, QColor, QIcon, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

NAME = "openfortivpn-solfacil"
PROC = NAME[:15]  # the kernel truncates process names to 15 chars (pgrep -x)
BIN = "/usr/local/bin/" + NAME
PKILL = "/usr/bin/pkill"
CONF = Path.home() / ".config" / NAME / "gateway"
LOG = Path.home() / ".local" / "state" / (NAME + ".log")
URL_RE = re.compile(r"Authenticate at '(https://[^']+)'")

COLORS = {"up": "#2ecc71", "connecting": "#f1c40f", "down": "#e74c3c"}


def make_icon(color):
    """Filled dot with a white rim: readable on light, dark and transparent bars."""
    pm = QPixmap(64, 64)
    pm.fill(QColor(0, 0, 0, 0))
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(QColor("#ffffff"), 5))
    p.setBrush(QColor(color))
    p.drawEllipse(6, 6, 52, 52)
    p.end()
    return QIcon(pm)


ICONS = {}  # built in main(): QPixmap needs a QApplication first


def running():
    return subprocess.run(["pgrep", "-x", PROC], capture_output=True).returncode == 0


def tunnel_ip():
    out = subprocess.run(["ip", "-4", "-o", "addr", "show", "ppp0"],
                         capture_output=True, text=True).stdout
    m = re.search(r"inet (\S+?)(?:/|\s)", out)
    return m.group(1) if m else None


class Tray:
    def __init__(self, app):
        self.app = app
        self.gateway = ""
        try:
            self.gateway = CONF.read_text().splitlines()[0].strip()
        except (OSError, IndexError):
            pass
        # Start at the end of the log: URLs of earlier sessions are stale.
        try:
            self.log_pos = LOG.stat().st_size
        except OSError:
            self.log_pos = 0

        self.tray = QSystemTrayIcon(ICONS["down"])
        self.menu = QMenu()
        self.status = QAction("")
        self.status.setEnabled(False)
        self.ip = QAction("")
        self.ip.setEnabled(False)
        self.toggle = QAction("")
        self.toggle.triggered.connect(self.on_toggle)
        self.show_log = QAction("Ver log")
        self.show_log.triggered.connect(
            lambda: subprocess.Popen(["xdg-open", str(LOG)]))
        self.quit = QAction("Sair")
        self.quit.triggered.connect(app.quit)
        for a in (self.status, self.ip):
            self.menu.addAction(a)
        self.menu.addSeparator()
        self.menu.addAction(self.toggle)
        self.menu.addSeparator()
        self.menu.addAction(self.show_log)
        self.menu.addAction(self.quit)
        self.tray.setContextMenu(self.menu)
        # Left click only sends "activate" over SNI, and a Wayland client
        # cannot place a menu (no cursor position): the panel shows the menu
        # on right click, so left click reports the status instead.
        self.tray.activated.connect(self.on_activated)
        self.tray.show()

        self.state = None
        self.timer = QTimer()
        self.timer.timeout.connect(self.refresh)
        self.timer.start(2000)
        self.refresh()

    def on_activated(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger,
                      QSystemTrayIcon.ActivationReason.DoubleClick):
            self.refresh()
            text = self.status.text()
            if self.ip.text():
                text += "\n" + self.ip.text()
            self.tray.showMessage("VPN Solfácil", text + "\n(botão direito: menu)")

    def on_toggle(self):
        if running():
            subprocess.run(["sudo", "-n", PKILL, "-TERM", "-x", PROC])
        else:
            self.connect()
        QTimer.singleShot(500, self.refresh)

    def connect(self):
        if not self.gateway:
            self.tray.showMessage("VPN Solfácil", "Gateway não configurado.")
            return
        LOG.parent.mkdir(parents=True, exist_ok=True)
        self.log_pos = LOG.stat().st_size if LOG.exists() else 0
        with open(LOG, "ab") as log:
            subprocess.Popen(
                ["sudo", "-n", BIN, self.gateway, "--saml-login", "--persistent=5"],
                stdout=log, stderr=log, stdin=subprocess.DEVNULL,
                start_new_session=True)

    def open_sso_urls(self):
        """The Linux build only prints the SAML URL: open it as the user.

        Runs on every refresh, so each reconnection attempt of --persistent
        (which prints a new URL) opens a new login page. Only complete lines
        after the last read position are scanned, so an URL opens once.
        """
        try:
            with open(LOG, "rb") as f:
                f.seek(self.log_pos)
                data = f.read()
        except OSError:
            return
        end = data.rfind(b"\n") + 1
        if end == 0:
            return
        self.log_pos += end
        for m in URL_RE.finditer(data[:end].decode(errors="replace")):
            subprocess.Popen(["xdg-open", m.group(1)])

    def refresh(self):
        if running():
            ip = tunnel_ip()
            state = "up" if ip else "connecting"
            self.open_sso_urls()
        else:
            state, ip = "down", None
        if state != self.state:
            if self.state is not None:
                self.tray.showMessage(
                    "VPN Solfácil",
                    {"up": "Conectado", "down": "Desconectado",
                     "connecting": "Conectando..."}[state])
            self.state = state
        self.tray.setIcon(ICONS[state])
        self.status.setText({"up": "Conectado",
                             "connecting": "Conectando... (conclua o login SSO no navegador)",
                             "down": "Desconectado"}[state])
        self.ip.setText(f"IP do túnel: {ip}" if ip else "")
        self.ip.setVisible(bool(ip))
        self.toggle.setText({"up": "Desconectar", "connecting": "Cancelar",
                             "down": "Conectar"}[state])
        self.tray.setToolTip("VPN Solfácil: " + self.status.text())


def main():
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setDesktopFileName(NAME + "-tray")
    ICONS.update({
        "up": make_icon(COLORS["up"]),
        "connecting": make_icon(COLORS["connecting"]),
        "down": make_icon(COLORS["down"]),
    })
    # Single instance: opening it again from the launcher does nothing.
    lock = QLockFile(str(Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp"))
                         / (NAME + "-tray.lock")))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        sys.exit(0)
    t = Tray(app)  # noqa: F841 (keep reference)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
