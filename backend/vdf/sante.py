# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Contrôle de santé (Docker) : l'application répond-elle sur ce port, en https:// ou en http:// ?

    python -m vdf.sante      → code 0 si elle répond, 1 sinon
"""

from __future__ import annotations

import json
import os
import ssl
import sys
import urllib.request


def ok(port: int) -> bool:
    ctx = ssl._create_unverified_context()  # noqa: S323  (question posée à l'application elle-même)
    for scheme in ("https", "http"):
        try:
            with urllib.request.urlopen(f"{scheme}://127.0.0.1:{port}/api/info", timeout=4, context=ctx) as r:
                if "edition" in json.loads(r.read().decode("utf-8")):
                    return True
        except Exception:  # noqa: BLE001
            continue
    return False


if __name__ == "__main__":
    sys.exit(0 if ok(int(os.environ.get("VDF_PORT", "8470"))) else 1)
