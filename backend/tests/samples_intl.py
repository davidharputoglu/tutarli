# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Factures d'essai FICTIVES dans plusieurs langues et écritures, rendues en image comme des scans :
turc (latin), russe (cyrillique), arabe (de droite à gauche, chiffres ٠١٢٣), et une facture française photographiée
de travers (pivotée de 90°). Nécessite Pillow (avec raqm pour l'arabe) et la police DejaVu Sans.

    python -m tests.samples_intl <dossier>
"""

from __future__ import annotations

import sys
from pathlib import Path

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

TR = {
    "header": ["DEMO YAPI MARKET LTD. ŞTİ.", "", "FATURA No: TRK2026000045", "Tarih: 12.11.2026",
               "Şantiye: KONUT PROJESİ ÇAYYOLU", ""],
    "cols": ["Kod", "Açıklama", "Miktar", "Birim", "Birim Fiyat", "Tutar"],
    "rows": [("TR1001", "Gazbeton blok 60x25x20", "300", "ADET", "38,50", "11.550,00"),
             ("TR2002", "Çimento CEM I 42,5 R", "40", "TORBA", "185,00", "7.400,00"),
             ("TR3003", "Alçı levha 12,5 mm", "80", "ADET", "142,75", "11.420,00")],
    "totals": [("Ara Toplam", "30.370,00 TL"), ("KDV %20", "6.074,00 TL"), ("Genel Toplam", "36.444,00 TL")],
}
RU = {
    "header": ["ООО ДЕМО СТРОЙМАТЕРИАЛЫ", "", "СЧЕТ-ФАКТУРА № 2026-145", "Дата: 15.11.2026",
               "Объект: Жилой дом Северный", ""],
    "cols": ["Код", "Наименование", "Кол-во", "Ед.", "Цена", "Сумма"],
    "rows": [("RU501", "Кирпич облицовочный красный", "1000", "шт", "32,40", "32 400,00"),
             ("RU502", "Цемент М500 мешок 50 кг", "25", "мешок", "540,00", "13 500,00")],
    "totals": [("Итого без НДС", "45 900,00"), ("НДС 20%", "9 180,00"), ("Всего к оплате", "55 080,00")],
}
AR = {  # chiffres arabes orientaux
    "header": ["شركة تجربة لمواد البناء", "", "فاتورة رقم: ٢٠٢٦٠٧٧", "التاريخ: ١٨/١١/٢٠٢٦", "المشروع: فيلا الربيع", ""],
    "cols": ["الرمز", "الوصف", "الكمية", "الوحدة", "السعر", "المبلغ"],
    "rows": [("AR11", "طوب اسمنتي", "٥٠٠", "قطعة", "٢٫٥٠", "١٢٥٠٫٠٠"),
             ("AR12", "اسمنت بورتلاندي", "٣٠", "كيس", "٢٢٫٠٠", "٦٦٠٫٠٠")],
    "totals": [("المجموع الفرعي", "١٩١٠٫٠٠"), ("ضريبة القيمة المضافة", "٢٨٦٫٥٠")],
}

AR_LATIN = {  # même facture avec chiffres occidentaux (usage courant au Maghreb et sur les factures imprimées)
    "header": ["شركة تجربة لمواد البناء", "", "فاتورة رقم: 2026077", "التاريخ: 18/11/2026", "المشروع: فيلا الربيع", ""],
    "cols": AR["cols"],
    "rows": [("AR11", "طوب اسمنتي", "500", "قطعة", "2.50", "1250.00"),
             ("AR12", "اسمنت بورتلاندي", "30", "كيس", "22.00", "660.00")],
    "totals": [("المجموع الفرعي", "1910.00"), ("ضريبة القيمة المضافة", "286.50")],
}


def _render(doc: dict, path: Path, rtl: bool = False, rotate: int = 0) -> None:
    from PIL import Image, ImageDraw, ImageFont

    W, H = 2000, 1300
    im = Image.new("L", (W, H), 255)
    d = ImageDraw.Draw(im)
    f, fb = ImageFont.truetype(FONT, 30), ImageFont.truetype(FONT_B, 34)
    kw = {"direction": "rtl", "language": "ar"} if rtl else {}
    x0, y = 90, 70

    def put(x, yy, text, font=f, right=False):
        if right:
            w = d.textlength(text, font=font, **kw)
            d.text((x - w, yy), text, fill=0, font=font, **kw)
        else:
            d.text((x, yy), text, fill=0, font=font, **kw)

    for i, h in enumerate(doc["header"]):
        if h:
            put(W - x0 if rtl else x0, y, h, fb if i == 0 else f, right=rtl)
        y += 46
    # colonnes : code, désignation, qté, unité, prix, montant (miroir en arabe)
    xs = [90, 260, 1000, 1170, 1380, 1660] if not rtl else [1910, 1740, 1000, 830, 620, 340]
    y += 10
    for x, c in zip(xs, doc["cols"]):
        put(x, y, c, fb, right=rtl)
    y += 60
    for row in doc["rows"]:
        for x, c in zip(xs, row):
            put(x, y, c, f, right=rtl)
        y += 52
    y += 40
    for label, val in doc["totals"]:
        if rtl:
            put(1000, y, label, fb, right=True)
            put(620, y, val, fb, right=True)
        else:
            put(1170, y, label, fb)
            put(1660, y, val, fb)
        y += 50
    if rotate:
        im = im.rotate(rotate, expand=True, fillcolor=255)
    im.save(path)


def french_rotated(path: Path, src_png: Path) -> None:
    from PIL import Image

    Image.open(src_png).rotate(90, expand=True, fillcolor=255).save(path)


def make_all(out: Path) -> dict[str, Path]:
    out.mkdir(parents=True, exist_ok=True)
    files = {"tr": out / "fatura-ornek-tr.png", "ru": out / "schet-primer-ru.png", "ar": out / "fatura-mithal-ar.png",
             "ar_latin": out / "fatura-mithal-ar-chiffres-latins.png"}
    _render(TR, files["tr"])
    _render(RU, files["ru"])
    _render(AR, files["ar"], rtl=True)
    _render(AR_LATIN, files["ar_latin"], rtl=True)
    return files


if __name__ == "__main__":
    for k, p in make_all(Path(sys.argv[1] if len(sys.argv) > 1 else "exemples")).items():
        print(k, p)
