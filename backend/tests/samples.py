# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Génère des fichiers d'exemple FICTIFS (fournisseur, chantiers et prix inventés) pour les tests
et la démonstration : liste de prix Excel, facture PDF, facture Factur-X, avoir UBL, facture scannée,
export CSV.

    python -m tests.samples <dossier_de_sortie>
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

SUPPLIER = "NEGOCE DEMO MATERIAUX"
SIRET = "12345678900011"

PRICE_LIST = [
    ("100234", "Parpaing (agglo) creux 20x20x50 B40", "U", 1.42),
    ("100567", "Ciment CEM II 32,5 R sac 35 kg", "SAC", 7.85),
    ("101122", "Sable 0/4 lavé big bag 1 T", "U", 62.00),
    ("102340", "Plaque de plâtre BA13 2500x1200", "U", 6.95),
    ("103455", "Rail R48 longueur 3 m", "U", 2.38),
    ("103456", "Montant M48 longueur 3 m", "U", 2.86),
    ("104890", "Laine de verre 100 mm R2,5 rouleau", "M2", 4.20),
    ("105001", "Fer à béton HA10 longueur 6 m", "U", 4.90),
    ("105210", "Treillis soudé ST25C 2,40 x 6,00", "U", 39.50),
]

# (code, désignation, qté, unité, PU brut, remise %, montant HT)
INVOICE_1 = [
    ("100234", "Parpaing creux 20x20x50 B40", 240, "U", 1.42, None, 340.80),
    ("100567", "Ciment CEM II 32,5 R sac 35 kg", 40, "SAC", 8.10, None, 324.00),
    ("102340", "Plaque de plâtre BA13 2500x1200", 60, "U", 6.95, None, 417.00),
    ("103456", "Montant M48 longueur 3 m", 80, "U", 3.05, None, 244.00),
    ("106789", "Mortier colle C2 sac 25 kg", 12, "SAC", 14.90, None, 178.80),
    ("105001", "Fer à béton HA10 longueur 6 m", 50, "U", 6.00, 20, 240.00),
    ("LIVR01", "Livraison camion grue", 1, "FORFAIT", 65.00, None, 65.00),
]
CHANTIER_1 = "MAISON DUPONT - WOIPPY"

INVOICE_2 = [  # Factur-X, chantier 2
    ("101122", "Sable 0/4 lavé big bag 1 T", 3, "U", 62.00, 186.00),
    ("104890", "Laine de verre 100 mm R2,5 rouleau", 120, "M2", 4.45, 534.00),
    ("103455", "Rail R48 longueur 3 m", 40, "U", 2.38, 95.20),
]
CHANTIER_2 = "RENOVATION RUE DES JARDINS METZ"


def price_list_xlsx(path: Path) -> None:
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Tarif"
    ws.append([f"{SUPPLIER} — Tarif client négocié (EXEMPLE FICTIF)"])
    ws.append([])
    ws.append(["Code article", "Désignation", "Unité", "Prix public HT", "Remise %", "Prix net HT"])
    for code, des, unit, net in PRICE_LIST:
        ws.append([code, des, unit, round(net / 0.7, 2), 30, net])
    wb.save(path)


def _pdf_invoice(path: Path, number: str, date: str, chantier: str, rows: list, title="FACTURE",
                 with_discount=True) -> None:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(str(path), pagesize=A4)
    w, h = A4
    y = h - 50
    c.setFont("Helvetica-Bold", 14)
    c.drawString(40, y, SUPPLIER)
    c.setFont("Helvetica", 9)
    c.drawString(40, y - 14, f"SIRET : {SIRET} — DOCUMENT D'EXEMPLE FICTIF")
    c.setFont("Helvetica-Bold", 13)
    c.drawString(360, y, f"{title} N° {number}")
    c.setFont("Helvetica", 10)
    c.drawString(360, y - 16, f"Date : {date}")
    c.drawString(40, y - 50, "Client : NOBLE DEMO CONSTRUCTION")
    c.drawString(40, y - 64, f"Réf. chantier : {chantier}")
    y -= 105
    cols = [40, 95, 300, 340, 375, 425, 465, 515]
    heads = ["Code", "Désignation", "Qté", "U", "PU brut", "Rem.%", "PU net", "Montant HT"]
    c.setFont("Helvetica-Bold", 8)
    for x, t in zip(cols, heads):
        c.drawString(x, y, t)
    c.setFont("Helvetica", 8)
    total = 0.0
    for r in rows:
        y -= 16
        code, des, q, u, pu, rem, amt = r
        net = pu * (1 - (rem or 0) / 100)
        vals = [code, des, f"{q:g}".replace(".", ","), u, f"{pu:.2f}".replace(".", ","),
                f"{rem:g}" if rem else "", f"{net:.2f}".replace(".", ","), f"{amt:,.2f}".replace(",", " ").replace(".", ",")]
        for x, t in zip(cols, vals):
            c.drawString(x, y, t)
        total += amt
    y -= 34
    c.setFont("Helvetica-Bold", 10)
    c.drawString(380, y, "Total HT")
    c.drawRightString(560, y, f"{total:,.2f}".replace(",", " ").replace(".", ","))
    c.drawString(380, y - 16, "TVA 20 %")
    c.drawRightString(560, y - 16, f"{total * 0.2:,.2f}".replace(",", " ").replace(".", ","))
    c.drawString(380, y - 32, "Total TTC")
    c.drawRightString(560, y - 32, f"{total * 1.2:,.2f}".replace(",", " ").replace(".", ","))
    c.showPage()
    c.save()


def invoice_pdf(path: Path) -> None:
    _pdf_invoice(path, "FA2026-10452", "14/10/2026", CHANTIER_1, INVOICE_1)


def cii_xml(number: str, date: str, chantier: str, rows: list) -> bytes:
    lines = []
    for i, (code, des, q, u, pu, amt) in enumerate(rows, 1):
        unit = {"U": "H87", "M2": "MTK", "SAC": "XSA"}.get(u, "H87")
        lines.append(f"""
    <ram:IncludedSupplyChainTradeLineItem>
      <ram:AssociatedDocumentLineDocument><ram:LineID>{i}</ram:LineID></ram:AssociatedDocumentLineDocument>
      <ram:SpecifiedTradeProduct><ram:SellerAssignedID>{code}</ram:SellerAssignedID><ram:Name>{des}</ram:Name></ram:SpecifiedTradeProduct>
      <ram:SpecifiedLineTradeAgreement>
        <ram:NetPriceProductTradePrice><ram:ChargeAmount>{pu:.4f}</ram:ChargeAmount></ram:NetPriceProductTradePrice>
      </ram:SpecifiedLineTradeAgreement>
      <ram:SpecifiedLineTradeDelivery><ram:BilledQuantity unitCode="{unit}">{q}</ram:BilledQuantity></ram:SpecifiedLineTradeDelivery>
      <ram:SpecifiedLineTradeSettlement>
        <ram:SpecifiedTradeSettlementLineMonetarySummation><ram:LineTotalAmount>{amt:.2f}</ram:LineTotalAmount></ram:SpecifiedTradeSettlementLineMonetarySummation>
      </ram:SpecifiedLineTradeSettlement>
    </ram:IncludedSupplyChainTradeLineItem>""")
    total = sum(r[5] for r in rows)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rsm:CrossIndustryInvoice xmlns:rsm="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100"
  xmlns:ram="urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100"
  xmlns:udt="urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100">
  <rsm:ExchangedDocument>
    <ram:ID>{number}</ram:ID><ram:TypeCode>380</ram:TypeCode>
    <ram:IssueDateTime><udt:DateTimeString format="102">{date}</udt:DateTimeString></ram:IssueDateTime>
  </rsm:ExchangedDocument>
  <rsm:SupplyChainTradeTransaction>{''.join(lines)}
    <ram:ApplicableHeaderTradeAgreement>
      <ram:SellerTradeParty><ram:Name>{SUPPLIER}</ram:Name>
        <ram:SpecifiedLegalOrganization><ram:ID schemeID="0009">{SIRET}</ram:ID></ram:SpecifiedLegalOrganization>
      </ram:SellerTradeParty>
      <ram:BuyerTradeParty><ram:Name>NOBLE DEMO CONSTRUCTION</ram:Name></ram:BuyerTradeParty>
      <ram:SpecifiedProcuringProject><ram:ID>CH-002</ram:ID><ram:Name>{chantier}</ram:Name></ram:SpecifiedProcuringProject>
    </ram:ApplicableHeaderTradeAgreement>
    <ram:ApplicableHeaderTradeDelivery/>
    <ram:ApplicableHeaderTradeSettlement>
      <ram:InvoiceCurrencyCode>EUR</ram:InvoiceCurrencyCode>
      <ram:SpecifiedTradeSettlementHeaderMonetarySummation>
        <ram:LineTotalAmount>{total:.2f}</ram:LineTotalAmount>
        <ram:TaxBasisTotalAmount>{total:.2f}</ram:TaxBasisTotalAmount>
      </ram:SpecifiedTradeSettlementHeaderMonetarySummation>
    </ram:ApplicableHeaderTradeSettlement>
  </rsm:SupplyChainTradeTransaction>
</rsm:CrossIndustryInvoice>""".encode("utf-8")


def facturx_pdf(path: Path) -> None:
    from pypdf import PdfReader, PdfWriter

    tmp = path.with_suffix(".tmp.pdf")
    rows = [(c, d, q, u, pu, None, amt) for c, d, q, u, pu, amt in INVOICE_2]
    _pdf_invoice(tmp, "FA2026-10777", "28/10/2026", CHANTIER_2, rows)
    w = PdfWriter(clone_from=PdfReader(str(tmp)))
    w.add_attachment("factur-x.xml", cii_xml("FA2026-10777", "20261028", CHANTIER_2, INVOICE_2))
    with open(path, "wb") as f:
        w.write(f)
    tmp.unlink()


def ubl_credit_note(path: Path) -> None:
    path.write_text(f"""<?xml version="1.0" encoding="UTF-8"?>
<CreditNote xmlns="urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2"
  xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
  xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
  <cbc:ID>AV2026-00311</cbc:ID>
  <cbc:IssueDate>2026-10-20</cbc:IssueDate>
  <cbc:CreditNoteTypeCode>381</cbc:CreditNoteTypeCode>
  <cbc:BuyerReference>{CHANTIER_1}</cbc:BuyerReference>
  <cac:AccountingSupplierParty><cac:Party>
    <cac:PartyName><cbc:Name>{SUPPLIER}</cbc:Name></cac:PartyName>
    <cac:PartyLegalEntity><cbc:RegistrationName>{SUPPLIER}</cbc:RegistrationName><cbc:CompanyID>{SIRET}</cbc:CompanyID></cac:PartyLegalEntity>
  </cac:Party></cac:AccountingSupplierParty>
  <cac:LegalMonetaryTotal><cbc:LineExtensionAmount currencyID="EUR">69.50</cbc:LineExtensionAmount></cac:LegalMonetaryTotal>
  <cac:CreditNoteLine>
    <cbc:ID>1</cbc:ID><cbc:CreditedQuantity unitCode="H87">10</cbc:CreditedQuantity>
    <cbc:LineExtensionAmount currencyID="EUR">69.50</cbc:LineExtensionAmount>
    <cac:Item><cbc:Name>Plaque de plâtre BA13 2500x1200 (retour)</cbc:Name>
      <cac:SellersItemIdentification><cbc:ID>102340</cbc:ID></cac:SellersItemIdentification></cac:Item>
    <cac:Price><cbc:PriceAmount currencyID="EUR">6.95</cbc:PriceAmount></cac:Price>
  </cac:CreditNoteLine>
</CreditNote>""", encoding="utf-8")


def scanned_png(path: Path) -> None:
    """Une facture imprimée puis « scannée » : PDF rendu en image, à lire par OCR."""
    tmp = path.with_suffix(".tmp.pdf")
    rows = [
        ("100234", "Parpaing creux 20x20x50 B40", 120, "U", 1.49, None, 178.80),
        ("105210", "Treillis soudé ST25C 2,40 x 6,00", 6, "U", 39.50, None, 237.00),
        ("100567", "Ciment CEM II 32,5 R sac 35 kg", 20, "SAC", 7.85, None, 157.00),
    ]
    _pdf_invoice(tmp, "FA2026-10901", "05/11/2026", "EXTENSION GARAGE MARTIN - ARS", rows)
    subprocess.run(["pdftoppm", "-r", "200", "-gray", "-png", "-singlefile", str(tmp), str(path.with_suffix(""))],
                   check=True)
    tmp.unlink()


def invoice_csv(path: Path) -> None:
    path.write_text(
        "N° facture;Date;Chantier;Code article;Désignation;Qté;Unité;PU net HT;Montant HT\n"
        f"FA2026-11002;07/11/2026;{CHANTIER_2};102340;Plaque de plâtre BA13 2500x1200;30;U;6,95;208,50\n"
        f"FA2026-11002;07/11/2026;{CHANTIER_2};103456;Montant M48 longueur 3 m;45;U;2,86;128,70\n"
        f"FA2026-11003;08/11/2026;{CHANTIER_1};100567;Ciment CEM II 32,5 R sac 35 kg;10;SAC;7,99;79,90\n",
        encoding="utf-8")


def make_all(out: Path) -> dict[str, Path]:
    out.mkdir(parents=True, exist_ok=True)
    files = {
        "price_list": out / "liste-de-prix-exemple.xlsx",
        "invoice_pdf": out / "facture-exemple.pdf",
        "facturx": out / "facture-exemple-facturx.pdf",
        "ubl": out / "avoir-exemple-ubl.xml",
        "scan": out / "facture-exemple-scan.png",
        "csv": out / "export-factures-exemple.csv",
    }
    price_list_xlsx(files["price_list"])
    invoice_pdf(files["invoice_pdf"])
    facturx_pdf(files["facturx"])
    ubl_credit_note(files["ubl"])
    scanned_png(files["scan"])
    invoice_csv(files["csv"])
    return files


if __name__ == "__main__":
    for k, p in make_all(Path(sys.argv[1] if len(sys.argv) > 1 else "exemples")).items():
        print(k, p)
