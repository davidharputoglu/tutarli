# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Icône dans la zone de notification (à côté de l'horloge) : « Ouvrir » et « Quitter ».

Utilise pystray + Pillow s'ils sont installés (cas de l'installeur Windows). Sans eux, ou sans bureau
graphique, run() renvoie False et l'application continue en mode normal.
"""

from __future__ import annotations

import threading
import time
import webbrowser

from . import config


def _icon_image():
    from PIL import Image, ImageDraw

    ed = config.edition()
    logo = config.STATIC_DIR / "brand" / f"logo-{ed['id']}-64.png"
    if logo.exists():
        return Image.open(logo).convert("RGBA")
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((4, 4, 60, 60), radius=12, fill=(15, 127, 138, 255))
    d.text((26, 20), ed["name"][:1], fill=(255, 255, 255, 255))
    return img


def run(server, url: str, open_browser: bool) -> bool:
    try:
        import pystray
    except Exception:  # noqa: BLE001
        return False

    from .i18n import t

    lang = (config.DEFAULT_LANG or "fr")[:2]
    open_lbl, quit_lbl = t(lang, "tray.open"), t(lang, "tray.quit")

    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    def on_open(icon=None, item=None):
        webbrowser.open(url)

    def on_quit(icon, item=None):
        server.should_exit = True
        icon.stop()

    try:
        icon = pystray.Icon(config.slug(), _icon_image(), config.edition()["name"],
                            menu=pystray.Menu(pystray.MenuItem(open_lbl, on_open, default=True),
                                              pystray.MenuItem(quit_lbl, on_quit)))
    except Exception:  # noqa: BLE001
        server.should_exit = True
        thread.join(timeout=10)
        return False

    def opener():
        for _ in range(50):  # attend que le serveur réponde (5 s max)
            if getattr(server, "started", False):
                break
            time.sleep(0.1)
        if open_browser:
            on_open()

    threading.Thread(target=opener, daemon=True).start()
    try:
        icon.run()
    except Exception:  # noqa: BLE001  (pas de bureau graphique)
        thread.join()
        return True
    server.should_exit = True
    thread.join(timeout=10)
    return True
