# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Aiguillage selon le type de fichier.

Factures / devis / avoirs :  .xml (Factur-X CII, UBL) · .pdf (Factur-X intégré, texte, scan → OCR)
                             · images (OCR multilingue) · .xlsx/.xls/.csv
Listes de prix :             .xlsx/.xls/.csv · .pdf (texte ou scan) · images (OCR)

`ocr_opts` : {"langs": ["fra", "tur", "eng"], "psm": 6} — langues de lecture choisies dans les paramètres.
"""

from __future__ import annotations

from pathlib import Path

from ..i18n import MsgError, msg
from . import einvoice, ocr, pdf, tabular, textinvoice

TABLE_EXTS = {".xlsx", ".xlsm", ".xls", ".csv", ".txt", ".tsv"}
SUPPORTED = sorted(TABLE_EXTS | {".pdf", ".xml"} | ocr.IMAGE_EXTS)


def _ocr_doc(res: "ocr.OcrResult", fmt: str) -> dict:
    d = textinvoice.parse_text_invoice(res.text, res.confs)
    d["source_format"] = fmt
    d["warnings"].insert(0, msg("w.ocr", langs=res.langs or ""))
    if res.rotated:
        d["warnings"].append(msg("w.rotated", deg=res.rotated))
    d["raw_text"] = res.text
    d["ocr_conf"] = res.mean_conf
    return d


def parse_document(path: Path, ocr_opts: dict | None = None) -> list[dict]:
    ocr_opts = ocr_opts or {}
    ext = path.suffix.lower()
    if ext == ".xml":
        return [einvoice.parse(path.read_bytes())]
    if ext in TABLE_EXTS:
        docs = tabular.parse_invoice_table(path)
        for d in docs:
            d["source_format"] = "Tableur (" + ext.lstrip(".") + ")"
        return docs
    if ext == ".pdf":
        xml = pdf.embedded_xml(path)
        if xml:
            return [einvoice.parse(xml)]
        text, res = pdf.extract_text(path, ocr_opts)
        if res is not None:
            return [_ocr_doc(res, "PDF scanné (OCR)")]
        d = textinvoice.parse_text_invoice(text)
        d["source_format"] = "PDF"
        d["raw_text"] = text
        return [d]
    if ext in ocr.IMAGE_EXTS:
        return [_ocr_doc(ocr.read_image(path, ocr_opts.get("langs"), ocr_opts.get("psm", 6)), "Image (OCR)")]
    if ext in (".heic", ".heif"):
        raise MsgError("err.heic")
    raise MsgError("err.format", ext=ext or "—")


def parse_price_list(path: Path, ocr_opts: dict | None = None) -> tuple[list[dict], dict]:
    ocr_opts = ocr_opts or {}
    ext = path.suffix.lower()
    if ext in TABLE_EXTS:
        return tabular.parse_price_table(path)
    if ext == ".pdf":
        text, res = pdf.extract_text(path, ocr_opts)
        items = textinvoice.parse_text_price_list(text)
        return items, {"mode": "PDF scanné (OCR)" if res is not None else "PDF", "columns": None}
    if ext in ocr.IMAGE_EXTS:
        res = ocr.read_image(path, ocr_opts.get("langs"), ocr_opts.get("psm", 6))
        return textinvoice.parse_text_price_list(res.text), {"mode": "Image (OCR)", "columns": None}
    raise MsgError("err.format_prices", ext=ext or "—")
