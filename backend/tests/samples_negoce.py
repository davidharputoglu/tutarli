# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Documents d'essai FICTIFS imitant les mises en page courantes des négoces de matériaux (sans vraie facture
sous la main) : tarif client Excel avec familles et colonne EAN, facture PDF sur deux pages avec reports,
remises, lignes sur deux lignes, éco-contribution, consigne palette et transport ; la même facture scannée
de travers ; un devis sans codes articles (« agglos ») ; une facture d'avoir ; un export CSV Windows ; un
tarif PDF sur plusieurs pages. Fournisseur, client, chantiers et prix sont inventés.

    python -m tests.samples_negoce <dossier_de_sortie>
"""

from __future__ import annotations

import sys
from pathlib import Path

SUPPLIER = "NÉGOCE EXEMPLE BTP"
SIRET = "98765432100027"
CLIENT = "SARL EXEMPLE BÂTIMENT"

# (réf., EAN, libellé, UV, prix public, remise %, prix net ou None = à calculer)
FAMILIES = [
    ("GROS ŒUVRE", [
        ("210045", 3256380210045, "Bloc béton creux B40 20x20x50 NF", "U", 2.18, 35, 1.42),
        ("210047", 3256380210047, "Bloc béton creux B40 15x20x50 NF", "U", 1.86, 35, 1.21),
        ("210112", 3256380210112, "Bloc d'angle 20x20x50", "U", 3.10, 35, 2.02),
        ("220310", 3256380220310, "Ciment gris CEM II/B-LL 32,5 R CE CP2 NF sac 35 kg", "SAC", 11.90, 34, 7.85),
        ("220455", 3256380220455, "Mortier bâtard prêt à l'emploi sac 30 kg", "SAC", 9.80, 30, 6.86),
        ("230018", 3256380230018, "Sable 0/4 lavé big bag 1 T", "U", 89.00, 30, 62.30),
        ("230025", 3256380230025, "Gravier 4/20 roulé big bag 1 T", "U", 92.00, 30, 64.40),
        ("240501", 3256380240501, "Fer à béton HA 10 barre 6 m", "BARRE", 7.00, 30, 4.90),
        ("240610", 3256380240610, "Treillis soudé ST25C 2,40 x 6,00 m", "U", 56.40, 30, 39.48),
        ("240722", 3256380240722, "Chaînage 3 HA 8 15x15 longueur 6 m", "U", 15.30, 30, 10.71),
        ("250110", 3256380250110, "Linteau béton précontraint 9x14 L 1,40 m", "U", 12.20, 30, 8.54),
    ]),
    ("PLÂTRERIE — ISOLATION", [
        ("310230", 3256380310230, "Plaque de plâtre BA13 standard 2500 x 1200 mm", "U", 9.95, 30, 6.97),
        ("310235", 3256380310235, "Plaque de plâtre BA13 hydrofuge H1 2500 x 1200 mm", "U", 13.40, 30, 9.38),
        ("320014", 3256380320014, "Rail R48 3 m", "U", 3.40, 30, 2.38),
        ("320016", 3256380320016, "Montant M48-35 3 m", "U", 4.08, 30, 2.86),
        ("330507", 3256380330507, "Laine de verre GR32 100 mm R=3,15 rouleau 6,5 m²", "M2", 6.00, 30, 4.20),
        ("340120", 3256380340120, "Enduit joint prise lente sac 25 kg", "SAC", 24.50, 30, 17.15),
        ("340905", 3256380340905, "Bande à joint papier 150 m", "RL", 7.90, 30, None),  # 5,53 calculé
    ]),
    ("QUINCAILLERIE", [
        ("520300", 3256380520300, "Vis plaque de plâtre TTPC 3,5x25 boîte de 1000", "BTE", 21.00, 30, 14.70),
    ]),
]
PRICE_COUNT = sum(len(items) for _, items in FAMILIES)

# Facture 26F0012345 : (réf., désignation [, 2e ligne], qté, UV, brut, remise, net, montant)
INVOICE_P1 = [
    ("210045", "Bloc béton creux B40 20x20x50 NF", None, 240, "U", 2.18, 35, 1.42, 340.80),
    ("210112", "Bloc d'angle 20x20x50", None, 40, "U", 3.10, 35, 2.02, 80.80),
    ("220310", "Ciment gris CEM II/B-LL 32,5 R CE CP2 NF", "sac 35 kg — palette de 40", 40, "SAC", 11.90, 32, 8.09, 323.60),
    ("230018", "Sable 0/4 lavé big bag 1 T", None, 3, "U", 89.00, 30, 62.30, 186.90),
    ("ECOPMCB", "Éco-contribution PMCB", None, 3, "U", 1.20, None, 1.20, 3.60),
    ("230025", "Gravier 4/20 roulé big bag 1 T", None, 2, "U", 92.00, 30, 64.40, 128.80),
    ("240501", "Fer à béton HA 10 barre 6 m", None, 50, "BARRE", 7.00, 30, 4.90, 245.00),
    ("240610", "Treillis soudé ST25C 2,40 x 6,00 m", None, 10, "U", 56.40, 30, 39.48, 394.80),
    ("310230", "Plaque de plâtre BA13 standard 2500 x 1200 mm", None, 60, "U", 9.95, 30, 6.97, 418.20),
    ("320016", "Montant M48-35 3 m", None, 80, "U", 4.08, 25, 3.06, 244.80),
    ("330507", "Laine de verre GR32 100 mm R=3,15", "rouleau 6,5 m² — 18 rouleaux", 117, "M2", 6.00, 30, 4.20, 491.40),
    ("340120", "Enduit joint prise lente sac 25 kg", None, 6, "SAC", 24.50, 30, 17.15, 102.90),
    ("520310", "Cheville à frapper 6x40 boîte de 100", None, 4, "BTE", 18.60, 30, 13.02, 52.08),
    ("210047", "AGGLO CREUX 15X20X50", None, 120, "U", 1.86, 35, 1.21, 145.20),
]
INVOICE_P2 = [
    ("250110", "Linteau béton précontraint 9x14 L 1,40 m", None, 6, "U", 12.20, 30, 8.54, 51.24),
    ("240722", "Chaînage 3 HA 8 15x15 longueur 6 m", None, 12, "U", 15.30, 30, 10.71, 128.52),
    ("310235", "Plaque de plâtre BA13 hydrofuge H1", None, 20, "U", 13.40, 25, 10.05, 201.00),
    ("340905", "Bande à joint papier 150 m", None, 4, "RL", 7.90, 30, 5.53, 22.12),
    ("520300", "Vis TTPC 3,5x25 boîte de 1000", None, 2, "BTE", 21.00, 30, 14.70, 29.40),
    ("PALCONS", "Consigne palette bois", None, 3, "U", 15.00, None, 15.00, 45.00),
    ("TRANSP", "Participation transport camion grue", None, 1, "FORFAIT", 75.00, None, 75.00, 75.00),
]
INVOICE_NUMBER = "26F0012345"
CHANTIER = "LES TILLEULS"
# écarts attendus : ciment +0,24 × 40, montants +0,20 × 80, BA13 H1 +0,67 × 20
EXPECTED = {"ecart": 3, "a_reclamer": 9.60 + 16.00 + 13.40,
            "manquant": {"ECOPMCB", "520310", "PALCONS", "TRANSP"}}

# Devis sans codes articles, rédigé par le vendeur
QUOTE = [
    ("Agglos creux 20x20x50 B40", 300, "U", 1.42, 426.00),
    ("Agglos d'angle 20x20x50", 40, "U", 2.02, 80.80),
    ("Plaque de plâtre BA13 standard 2500x1200", 80, "U", 7.20, 576.00),
    ("Sable 0/4 lavé big bag 1T", 4, "U", 62.30, 249.20),
    ("Location bétonnière 1 journée", 1, "FORFAIT", 35.00, 35.00),
]
QUOTE_CHANTIER = "MAISON MARTIN - MARLY"

# Avoir : retour de marchandise sur la facture 26F0012345
CREDIT = [
    ("210045", "Bloc béton creux B40 20x20x50 NF", -20, "U", 2.18, 35, 1.42, -28.40),
    ("PALCONS", "Déconsigne palette bois", -3, "U", 15.00, None, 15.00, -45.00),
]

# Facture d'un autre logiciel : colonne « Par » (prix au cent / au mille), remise écrite « -35 % » sans prix net,
# point des milliers (« 1.200 », « 1.700,40 »), taux de TVA en fin de ligne
INVOICE_FMT2 = [
    ("210045", "Bloc béton creux B40 20x20x50 NF", "1.200", "U", 2.18, "", 35, 1700.40),
    ("520300", "Vis plaque de plâtre TTPC 3,5x25", "2 000", "U", 21.00, "1000", 30, 29.40),
    ("520310", "Cheville à frapper 6x40", "300", "U", 18.60, "/100", 30, 39.06),
    ("220310", "Ciment gris CEM II/B-LL 32,5 R CE CP2 NF sac 35 kg", "25", "SAC", 11.90, "", 34, 196.35),
    ("SA1201", "Mitigeur lavabo chromé", "2", "U", 89.90, "", 40, 107.88),
]
FMT2_QTY = [1200, 2000, 300, 25, 2]


def thousands_dot(x: float) -> str:
    return f"{x:,.2f}".replace(",", " ").replace(".", ",").replace(" ", ".")


# Export CSV de l'espace client (Excel français, encodage Windows)
CSV_ROWS = [
    ("26F0012401", "06/11/2026", "Les Tilleuls", "220310", "Ciment gris CEM II/B-LL 32,5 R sac 35 kg", 20, "SAC", 7.85, 157.00),
    ("26F0012401", "06/11/2026", "Les Tilleuls", "320014", "Rail R48 3 m", 40, "U", 2.52, 100.80),
    ("26F0012402", "07/11/2026", "Maison Martin - Marly", "310230", "Plaque de plâtre BA13 standard", 30, "U", 6.97, 209.10),
    ("26F0012402", "07/11/2026", "Maison Martin - Marly", "520399", "Cornière d'angle alu 2,50 m", 10, "U", 3.95, 39.50),
]

# Tarif PDF d'un second fournisseur (plusieurs pages, familles, en-têtes et pieds de page)
SUPPLIER_2 = "QUINCAILLERIE EXEMPLE PRO"
TARIF_PDF = [(f"QX{1000 + i}", f"Vis bois tête fraisée {d} boîte de 200", "BTE", round(6.5 + i * 0.37, 2))
             for i, d in enumerate(["3x16", "3x20", "3x25", "3,5x30", "3,5x35", "4x30", "4x40", "4x50", "5x50", "5x60",
                                    "5x70", "6x60", "6x80", "6x100", "6x120"])] + \
            [(f"QC{2000 + i}", f"Cheville nylon {d} sachet de 100", "PAQ", round(4.2 + i * 0.29, 2))
             for i, d in enumerate(["5x25", "6x30", "8x40", "10x50", "12x60", "14x70"])] * 1 + \
            [(f"QS{3000 + i}", f"Silicone sanitaire {c} 310 ml", "U", 7.90)
             for i, c in enumerate(["blanc", "transparent", "gris", "ivoire", "noir", "beige"])] * 1
TARIF_PDF = TARIF_PDF * 2  # deux pages au moins (doublons volontaires : même prix)


def fr(x: float, dec: int = 2) -> str:
    s = f"{abs(x):,.{dec}f}".replace(",", " ").replace(".", ",")
    return ("-" if x < 0 else "") + s


# ---------------------------------------------------------------------------------------------- Excel
def price_list_xlsx(path: Path) -> None:
    import openpyxl
    from openpyxl.styles import Font

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Conditions client"
    ws.append([f"{SUPPLIER} — Agence de Metz (EXEMPLE FICTIF)"])
    ws.append([f"Conditions tarifaires client : {CLIENT} — compte 004512"])
    ws.append(["Tarif applicable du 01/09/2026 au 31/12/2026 — prix en euros hors taxes"])
    ws.append([])
    ws.append(["Réf. article", "Code EAN", "Libellé", "Marque", "UV", "Cond.", "Prix public HT", "Remise client",
               "Prix net HT", "Date d'effet"])
    for c in ws[5]:
        c.font = Font(bold=True)
    alt = 0
    for fam, items in FAMILIES:
        ws.append([fam])
        ws.cell(ws.max_row, 1).font = Font(bold=True)
        for ref, ean, lib, uv, pub, rem, net in items:
            alt += 1
            remise = f"{rem} %" if alt % 2 else rem / 100        # « 35 % » en texte ou 0,35 au format pourcentage
            net_cell = None if net is None else (f"{fr(net)} €" if alt % 3 == 0 else net)
            ws.append([ref, ean, lib, "EXEMPLE", uv, 1, pub, remise, net_cell, "01/09/2026"])
            if not isinstance(remise, str):
                ws.cell(ws.max_row, 8).number_format = "0%"
    ws.append([])
    ws.append(["Prix nets hors taxes, hors éco-contribution et hors transport. Document d'exemple fictif."])
    # second onglet sans intérêt (doit être ignoré)
    ws2 = wb.create_sheet("Conditions générales")
    ws2.append(["Les présentes conditions s'appliquent à toute commande."])
    wb.save(path)


# ---------------------------------------------------------------------------------------------- PDF
def _header(c, w, h, title: str, number: str, date: str, page: int, pages: int, extra: list[str]) -> float:
    y = h - 45
    c.setFont("Helvetica-Bold", 13)
    c.drawString(40, y, SUPPLIER)
    c.setFont("Helvetica", 8)
    c.drawString(40, y - 12, "Zone artisanale Exemple — 57000 METZ — Tél. 03 00 00 00 00")
    c.drawString(40, y - 22, "DOCUMENT D'EXEMPLE FICTIF")
    c.setFont("Helvetica-Bold", 12)
    c.drawString(340, y, f"{title} N° {number}" + ("  (suite)" if page > 1 else ""))
    c.setFont("Helvetica", 9)
    c.drawString(340, y - 14, f"Date facture : {date}" if title != "DEVIS" else f"Date : {date}")
    c.drawRightString(560, y - 28, f"Page {page}/{pages}")
    yy = y - 50
    if page == 1:
        for ln in extra:
            c.drawString(40, yy, ln)
            yy -= 13
    return yy - 12


def _footer(c):
    c.setFont("Helvetica", 6.5)
    c.drawString(40, 40, f"{SUPPLIER} — SAS au capital de 1 000 000 € — RCS Metz 987 654 321 — SIRET {SIRET} — "
                         "TVA FR12 987654321")
    c.drawString(40, 31, "Pénalités de retard : 3 fois le taux d'intérêt légal. Indemnité forfaitaire pour frais de "
                         "recouvrement : 40,00 €. Pas d'escompte pour paiement anticipé.")


COLS = [40, 92, 290, 322, 352, 395, 430, 470, 545]
HEADS = ["Référence", "Désignation", "Qté", "UV", "Prix brut", "Rem.%", "Prix net", "Montant HT", "TVA"]


def _table_head(c, y):
    c.setFont("Helvetica-Bold", 7.5)
    for x, t in zip(COLS, HEADS):
        c.drawString(x, y, t)
    c.line(40, y - 4, 560, y - 4)
    return y - 16


def _row(c, y, r):
    ref, des, des2, q, u, brut, rem, net, amt = r
    c.setFont("Helvetica", 7.5)
    vals = [ref, des, fr(q, 0) if float(q).is_integer() else fr(q), u, fr(brut), fr(rem) if rem else "",
            fr(net), fr(amt), "1"]
    for i, (x, t) in enumerate(zip(COLS, vals)):
        if i in (2, 4, 5, 6, 7):
            c.drawRightString(COLS[i + 1] - 6, y, t)
        else:
            c.drawString(x, y, t)
    if des2:
        y -= 10
        c.setFont("Helvetica-Oblique", 7)
        c.drawString(COLS[1], y, des2)
    return y - 14


def invoice_pdf(path: Path) -> None:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(str(path), pagesize=A4)
    w, h = A4
    extra = [f"Client : {CLIENT}  —  N° client : 004512",
             f"Votre référence : CHANTIER {CHANTIER}",
             "Adresse de livraison : 12 rue des Tilleuls 57050 METZ",
             "Bon de livraison n° 26BL004521 du 28/10/2026  —  Échéance : 31/12/2026"]
    y = _table_head(c, _header(c, w, h, "FACTURE", INVOICE_NUMBER, "03/11/2026", 1, 2, extra))
    sub = 0.0
    for r in INVOICE_P1:
        y = _row(c, y, r)
        sub += r[-1]
    c.setFont("Helvetica-Bold", 8)
    c.drawString(352, y - 4, "À reporter")
    c.drawRightString(539, y - 4, fr(sub))
    _footer(c)
    c.showPage()

    y = _table_head(c, _header(c, w, h, "FACTURE", INVOICE_NUMBER, "03/11/2026", 2, 2, []))
    c.setFont("Helvetica-Bold", 8)
    c.drawString(352, y, "Report")
    c.drawRightString(539, y, fr(sub))
    y -= 16
    for r in INVOICE_P2:
        y = _row(c, y, r)
        sub += r[-1]
    y -= 14
    c.setFont("Helvetica", 9)
    c.drawString(352, y, "Total marchandises HT")
    c.drawRightString(560, y, fr(sub))
    c.setFont("Helvetica-Bold", 9)
    c.drawString(352, y - 14, "Total HT")
    c.drawRightString(560, y - 14, fr(sub))
    c.setFont("Helvetica", 8)
    c.drawString(40, y - 14, f"Code 1 : TVA 20,00 %  base {fr(sub)}  montant {fr(sub * 0.2)}")
    c.drawString(352, y - 28, "TVA 20,00 %")
    c.drawRightString(560, y - 28, fr(sub * 0.2))
    c.setFont("Helvetica-Bold", 10)
    c.drawString(352, y - 44, "Total TTC")
    c.drawRightString(560, y - 44, fr(sub * 1.2))
    c.drawString(352, y - 58, "Net à payer")
    c.drawRightString(560, y - 58, fr(sub * 1.2) + " €")
    _footer(c)
    c.showPage()
    c.save()


def credit_pdf(path: Path) -> None:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(str(path), pagesize=A4)
    w, h = A4
    extra = [f"Client : {CLIENT}  —  N° client : 004512", f"Votre référence : CHANTIER {CHANTIER}",
             f"Avoir sur facture n° {INVOICE_NUMBER} du 03/11/2026 — retour de marchandise"]
    y = _table_head(c, _header(c, w, h, "FACTURE D'AVOIR", "26AV000123", "10/11/2026", 1, 1, extra))
    tot = 0.0
    for ref, des, q, u, brut, rem, net, amt in CREDIT:
        y = _row(c, y, (ref, des, None, q, u, brut, rem, net, amt))
        tot += amt
    c.setFont("Helvetica-Bold", 9)
    c.drawString(352, y - 14, "Total HT")
    c.drawRightString(560, y - 14, fr(tot))
    c.drawString(352, y - 28, "TVA 20,00 %")
    c.drawRightString(560, y - 28, fr(tot * 0.2))
    c.drawString(352, y - 42, "Total TTC")
    c.drawRightString(560, y - 42, fr(tot * 1.2))
    _footer(c)
    c.showPage()
    c.save()


def quote_pdf(path: Path) -> None:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(str(path), pagesize=A4)
    w, h = A4
    extra = [f"Client : {CLIENT}", f"Objet : chantier {QUOTE_CHANTIER}", "Validité de l'offre : 30 jours",
             "Délai de livraison : 48 h après acceptation"]
    y = _header(c, w, h, "DEVIS", "D2026-0456", "05/11/2026", 1, 1, extra)
    cols = [40, 300, 345, 395, 470]
    c.setFont("Helvetica-Bold", 8)
    for x, t in zip(cols, ["Désignation", "Quantité", "Unité", "P.U. HT", "Montant HT"]):
        c.drawString(x, y, t)
    y -= 16
    tot = 0.0
    c.setFont("Helvetica", 8)
    for des, q, u, pu, amt in QUOTE:
        c.drawString(cols[0], y, des)
        c.drawRightString(cols[2] - 10, y, fr(q, 0))
        c.drawString(cols[2], y, u)
        c.drawRightString(cols[4] - 10, y, fr(pu))
        c.drawRightString(540, y, fr(amt))
        tot += amt
        y -= 15
    c.setFont("Helvetica-Bold", 9)
    c.drawString(395, y - 14, "Total HT")
    c.drawRightString(540, y - 14, fr(tot))
    c.drawString(395, y - 28, "TVA 20 %")
    c.drawRightString(540, y - 28, fr(tot * 0.2))
    c.drawString(395, y - 42, "Total TTC")
    c.drawRightString(540, y - 42, fr(tot * 1.2))
    _footer(c)
    c.showPage()
    c.save()


def invoice_format2_pdf(path: Path) -> None:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(str(path), pagesize=A4)
    w, h = A4
    extra = [f"Client : {CLIENT}", "Chantier : RÉSIDENCE DES ACACIAS — lot 3"]
    y = _header(c, w, h, "FACTURE", "F-2026-11-0098", "12/11/2026", 1, 1, extra)
    cols = [40, 92, 300, 335, 360, 405, 440, 485, 545]
    c.setFont("Helvetica-Bold", 7.5)
    for x, t in zip(cols, ["Code", "Libellé", "Qté", "UV", "PU HT", "Par", "Remise", "Montant HT", "TVA %"]):
        c.drawString(x, y, t)
    y -= 16
    c.setFont("Helvetica", 7.5)
    tot = 0.0
    for ref, des, q, u, pu, base, rem, amt in INVOICE_FMT2:
        c.drawString(cols[0], y, ref)
        c.drawString(cols[1], y, des)
        c.drawRightString(cols[3] - 6, y, q)
        c.drawString(cols[3], y, u)
        c.drawRightString(cols[5] - 6, y, fr(pu))
        c.drawString(cols[5], y, base)
        c.drawRightString(cols[7] - 8, y, f"-{rem} %")
        c.drawRightString(cols[8] - 8, y, thousands_dot(amt))
        c.drawString(cols[8], y, "20,00")
        tot += amt
        y -= 14
    c.setFont("Helvetica-Bold", 9)
    c.drawString(400, y - 14, "Total HT")
    c.drawRightString(560, y - 14, thousands_dot(tot))
    c.drawString(400, y - 28, "TVA 20 %")
    c.drawRightString(560, y - 28, thousands_dot(tot * 0.2))
    c.drawString(400, y - 42, "Total TTC")
    c.drawRightString(560, y - 42, thousands_dot(tot * 1.2))
    _footer(c)
    c.showPage()
    c.save()


def tarif_pdf(path: Path) -> None:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(str(path), pagesize=A4)
    w, h = A4
    per_page = 30
    pages = (len(TARIF_PDF) + per_page - 1) // per_page
    for p in range(pages):
        y = h - 50
        c.setFont("Helvetica-Bold", 12)
        c.drawString(40, y, f"{SUPPLIER_2} — Tarif professionnel 2026 (EXEMPLE FICTIF)")
        c.setFont("Helvetica", 8)
        c.drawString(40, y - 13, "Prix nets HT en euros, valables du 01/09/2026 au 31/12/2026")
        c.drawRightString(560, y - 13, f"Page {p + 1}/{pages}")
        y -= 40
        c.setFont("Helvetica-Bold", 8)
        for x, t in zip([40, 110, 420, 480], ["Code", "Désignation", "Unité", "Prix net HT"]):
            c.drawString(x, y, t)
        y -= 14
        fam_prev = None
        c.setFont("Helvetica", 8)
        for code, des, u, price in TARIF_PDF[p * per_page:(p + 1) * per_page]:
            fam = des.split()[0].upper()
            if fam != fam_prev:
                c.setFont("Helvetica-Bold", 8)
                c.drawString(40, y, {"VIS": "VISSERIE", "CHEVILLE": "FIXATION", "SILICONE": "MASTICS"}[fam])
                c.setFont("Helvetica", 8)
                y -= 13
                fam_prev = fam
            c.drawString(40, y, code)
            c.drawString(110, y, des)
            c.drawString(420, y, u)
            c.drawRightString(540, y, fr(price))
            y -= 13
        c.setFont("Helvetica", 6.5)
        c.drawString(40, 35, f"{SUPPLIER_2} — SIRET 11122233300044 — document d'exemple fictif")
        c.showPage()
    c.save()


# ---------------------------------------------------------------------------------------------- scan, CSV
def scanned_jpg(pdf_path: Path, out: Path, page: int = 1, angle: float = 1.2) -> None:
    """Une page de la facture, imprimée puis photographiée : 200 dpi, légèrement de travers, grain."""
    import random
    import subprocess

    from PIL import Image, ImageFilter

    tmp = out.with_suffix("")
    subprocess.run(["pdftoppm", "-r", "200", "-f", str(page), "-l", str(page), "-png", str(pdf_path), str(tmp)],
                   check=True)
    png = next(out.parent.glob(tmp.name + "*.png"))
    im = Image.open(png).convert("L")
    png.unlink()
    rnd = random.Random(7 + page)
    px = im.load()
    for _ in range(im.width * im.height // 60):
        x, y = rnd.randrange(im.width), rnd.randrange(im.height)
        px[x, y] = min(255, max(0, px[x, y] + rnd.choice((-90, 90))))
    im = im.filter(ImageFilter.GaussianBlur(0.6)).rotate(angle, expand=True, fillcolor=255)
    im.save(out, quality=72)


def export_csv(path: Path) -> None:
    lines = ["N° facture;Date;Chantier;Réf. article;Désignation;Qté;Unité;PU net HT;Montant HT"]
    for num, d, ch, ref, des, q, u, pu, amt in CSV_ROWS:
        lines.append(";".join([num, d, ch, ref, des, fr(q, 0), u, fr(pu), fr(amt)]))
    lines.append(";;;;Total HT;;;;" + fr(sum(r[-1] for r in CSV_ROWS)))
    path.write_bytes(("\r\n".join(lines) + "\r\n").encode("cp1252"))


def make_all(out: Path) -> dict[str, Path]:
    out.mkdir(parents=True, exist_ok=True)
    files = {
        "tarif_xlsx": out / "negoce-tarif-client.xlsx",
        "facture_pdf": out / "negoce-facture-2-pages.pdf",
        "facture_scan": out / "negoce-facture-photo-page1.jpg",
        "facture_scan_p2": out / "negoce-facture-photo-page2.jpg",
        "facture_fmt2_pdf": out / "negoce-facture-prix-au-mille.pdf",
        "devis_pdf": out / "negoce-devis-sans-codes.pdf",
        "avoir_pdf": out / "negoce-facture-avoir.pdf",
        "export_csv": out / "negoce-export-espace-client.csv",
        "tarif_pdf": out / "quincaillerie-tarif.pdf",
    }
    price_list_xlsx(files["tarif_xlsx"])
    invoice_pdf(files["facture_pdf"])
    scanned_jpg(files["facture_pdf"], files["facture_scan"])
    scanned_jpg(files["facture_pdf"], files["facture_scan_p2"], page=2, angle=-0.8)
    invoice_format2_pdf(files["facture_fmt2_pdf"])
    quote_pdf(files["devis_pdf"])
    credit_pdf(files["avoir_pdf"])
    export_csv(files["export_csv"])
    tarif_pdf(files["tarif_pdf"])
    return files


if __name__ == "__main__":
    for k, v in make_all(Path(sys.argv[1] if len(sys.argv) > 1 else "exemples")).items():
        print(f"{k:14} {v}")
