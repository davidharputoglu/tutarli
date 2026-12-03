# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Lecture des PDF : facture électronique intégrée (Factur-X), texte du PDF, ou OCR si c'est un scan."""

from __future__ import annotations

from pathlib import Path

from . import einvoice, ocr

XML_NAMES = ("factur-x.xml", "zugferd-invoice.xml", "xrechnung.xml", "order-x.xml")


def embedded_xml(path: Path) -> bytes | None:
    from pypdf import PdfReader

    try:
        reader = PdfReader(str(path))
        att = reader.attachments or {}
    except Exception:  # noqa: BLE001
        return None
    names = sorted(att, key=lambda n: (n.lower() not in XML_NAMES, n))
    for name in names:
        if not name.lower().endswith(".xml"):
            continue
        for data in att[name]:
            if einvoice.detect(data):
                return data
    return None


def extract_text(path: Path, ocr_opts: dict | None = None) -> tuple[str, "ocr.OcrResult | None"]:
    """Renvoie (texte, résultat OCR ou None si le PDF contenait déjà du texte)."""
    from pypdf import PdfReader

    ocr_opts = ocr_opts or {}
    reader = PdfReader(str(path))
    parts = []
    for page in reader.pages:
        try:
            parts.append(page.extract_text(extraction_mode="layout") or "")
        except Exception:  # noqa: BLE001
            parts.append(page.extract_text() or "")
    text = "\n".join(parts)
    useful = sum(1 for c in text if c.isalnum())
    if useful < 40 * max(1, len(reader.pages)):
        res = ocr.read_pdf(path, ocr_opts.get("langs"), ocr_opts.get("psm", 6))
        return res.text, res
    return text, None
