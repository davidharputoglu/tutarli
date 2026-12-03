# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Factures électroniques : Factur-X / ZUGFeRD (CII) et UBL (Invoice / CreditNote).

Ces formats contiennent les données structurées de la facture : aucune erreur de lecture possible.
Obligatoires en réception pour toutes les entreprises françaises depuis le 1er septembre 2026.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET

from ..i18n import MsgError, msg
from ..normalize import parse_date, parse_number


UNECE_UNITS = {  # codes d'unités UN/ECE rec. 20 → libellés lisibles
    "H87": "U", "C62": "U", "EA": "U", "XPP": "U", "NAR": "U", "MTK": "M2", "MTR": "M", "MTQ": "M3",
    "KGM": "KG", "TNE": "T", "LTR": "L", "XSA": "SAC", "XBG": "SAC", "XPX": "PALETTE", "XPF": "PALETTE",
    "XRO": "ROULEAU", "XBX": "BOITE", "XCT": "CARTON", "XPA": "PAQUET", "XPK": "PAQUET", "SET": "LOT",
    "XST": "LOT", "HUR": "H", "LS": "FORFAIT", "XBA": "BARRE", "XBE": "BOTTE", "CEN": "CENT", "MIL": "MILLE",
}


def _unit(code: str | None) -> str | None:
    if not code:
        return None
    return UNECE_UNITS.get(code.strip().upper(), code.strip())


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child(el, *names):
    """Descend par noms locaux (sans tenir compte des espaces de noms)."""
    cur = el
    for n in names:
        if cur is None:
            return None
        cur = next((c for c in cur if _local(c.tag) == n), None)
    return cur


def _children(el, name):
    return [c for c in el if _local(c.tag) == name] if el is not None else []


def _text(el, *names) -> str | None:
    e = _child(el, *names) if names else el
    if e is None or e.text is None:
        return None
    t = e.text.strip()
    return t or None


def _num(el, *names) -> float | None:
    return parse_number(_text(el, *names))


def detect(xml_bytes: bytes) -> str | None:
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        return None
    name = _local(root.tag)
    if name == "CrossIndustryInvoice":
        return "cii"
    if name in ("Invoice", "CreditNote"):
        return "ubl"
    return None


def parse(xml_bytes: bytes) -> dict:
    kind = detect(xml_bytes)
    if kind == "cii":
        return parse_cii(xml_bytes)
    if kind == "ubl":
        return parse_ubl(xml_bytes)
    raise MsgError("err.xml")


# ====================================================================== CII (Factur-X)

def parse_cii(xml_bytes: bytes) -> dict:
    root = ET.fromstring(xml_bytes)
    doc = _child(root, "ExchangedDocument")
    tx = _child(root, "SupplyChainTradeTransaction")
    agr = _child(tx, "ApplicableHeaderTradeAgreement")
    dlv = _child(tx, "ApplicableHeaderTradeDelivery")
    stl = _child(tx, "ApplicableHeaderTradeSettlement")

    type_code = _text(doc, "TypeCode") or "380"
    doc_type = "avoir" if type_code in ("381", "261", "262", "396", "532") else "facture"

    seller = _child(agr, "SellerTradeParty")
    siret = _text(seller, "SpecifiedLegalOrganization", "ID")
    if not siret:
        for tr in _children(seller, "SpecifiedTaxRegistration"):
            siret = siret or _text(tr, "ID")

    notes = [(_text(n, "Content") or "") for n in _children(doc, "IncludedNote")]
    chantier, via = _pick_chantier([
        (_text(agr, "SpecifiedProcuringProject", "Name"), "@via.project"),
        (_text(agr, "SpecifiedProcuringProject", "ID"), "@via.project"),
        (_text(agr, "BuyerReference"), "@via.buyer_ref"),
        (_text(agr, "BuyerOrderReferencedDocument", "IssuerAssignedID"), "@via.order_ref"),
        (_text(dlv, "ShipToTradeParty", "Name"), "@via.ship_to"),
        (_address_cii(_child(dlv, "ShipToTradeParty", "PostalTradeAddress")), "@via.ship_address"),
    ])

    total = _num(stl, "SpecifiedTradeSettlementHeaderMonetarySummation", "LineTotalAmount")
    if total is None:
        total = _num(stl, "SpecifiedTradeSettlementHeaderMonetarySummation", "TaxBasisTotalAmount")

    lines = []
    for it in _children(tx, "IncludedSupplyChainTradeLineItem"):
        prod = _child(it, "SpecifiedTradeProduct")
        la = _child(it, "SpecifiedLineTradeAgreement")
        ld = _child(it, "SpecifiedLineTradeDelivery")
        ls = _child(it, "SpecifiedLineTradeSettlement")
        qty_el = _child(ld, "BilledQuantity")
        qty = parse_number(qty_el.text) if qty_el is not None else None
        unit = _unit(qty_el.get("unitCode")) if qty_el is not None else None
        net = _num(la, "NetPriceProductTradePrice", "ChargeAmount")
        basis = _num(la, "NetPriceProductTradePrice", "BasisQuantity")
        if net is None:
            net = _num(la, "GrossPriceProductTradePrice", "ChargeAmount")
            basis = _num(la, "GrossPriceProductTradePrice", "BasisQuantity")
        if net is not None and basis and basis not in (0, 1):
            net = net / basis
        amount = _num(ls, "SpecifiedTradeSettlementLineMonetarySummation", "LineTotalAmount")
        lines.append({
            "reference": _text(prod, "SellerAssignedID") or _text(prod, "BuyerAssignedID") or _text(prod, "GlobalID"),
            "designation": _text(prod, "Name"),
            "quantity": qty, "unit": unit, "unit_price": net, "amount": amount,
        })

    warnings = []
    if via:
        warnings.append(msg("w.chantier_via", via=via))
    return {
        "doc_type": doc_type,
        "number": _text(doc, "ID"),
        "date": parse_date(_text(doc, "IssueDateTime", "DateTimeString")),
        "chantier": chantier,
        "supplier_name": _text(seller, "Name"),
        "supplier_siret": siret,
        # acheteur : l'entreprise facturée (pour vérifier qu'elle est bien l'entreprise ouverte)
        "buyer_name": _text(agr, "BuyerTradeParty", "Name"),
        "buyer_siret": _text(agr, "BuyerTradeParty", "SpecifiedLegalOrganization", "ID"),
        "total_ht": total,
        "lines": lines,
        "warnings": warnings,
        "text": " ".join(filter(None, [_text(seller, "Name"), *notes])),
        "source_format": "Factur-X / CII",
        "currency": (_text(stl, "InvoiceCurrencyCode") or "").upper() or None,
    }


def _address_cii(addr) -> str | None:
    if addr is None:
        return None
    parts = [_text(addr, "LineOne"), _text(addr, "PostcodeCode"), _text(addr, "CityName")]
    s = " ".join(p for p in parts if p)
    return s or None


# ====================================================================== UBL

def parse_ubl(xml_bytes: bytes) -> dict:
    root = ET.fromstring(xml_bytes)
    is_credit = _local(root.tag) == "CreditNote"
    type_code = _text(root, "InvoiceTypeCode") or _text(root, "CreditNoteTypeCode") or ""
    doc_type = "avoir" if is_credit or type_code in ("381", "261", "262", "396", "532") else "facture"

    party = _child(root, "AccountingSupplierParty", "Party")
    name = (_text(party, "PartyName", "Name") or _text(party, "PartyLegalEntity", "RegistrationName"))
    siret = _text(party, "PartyLegalEntity", "CompanyID") or _text(party, "PartyIdentification", "ID")

    delivery = _child(root, "Delivery")
    chantier, via = _pick_chantier([
        (_text(root, "ProjectReference", "ID"), "@via.project"),
        (_text(root, "BuyerReference"), "@via.buyer_ref"),
        (_text(root, "OrderReference", "ID"), "@via.order_ref"),
        (_text(delivery, "DeliveryParty", "PartyName", "Name"), "@via.ship_to"),
        (_address_ubl(_child(delivery, "DeliveryLocation", "Address")), "@via.ship_address"),
    ])

    total = _num(root, "LegalMonetaryTotal", "LineExtensionAmount")
    if total is None:
        total = _num(root, "LegalMonetaryTotal", "TaxExclusiveAmount")

    lines = []
    for ln in _children(root, "CreditNoteLine" if is_credit else "InvoiceLine"):
        qty_el = _child(ln, "CreditedQuantity" if is_credit else "InvoicedQuantity")
        qty = parse_number(qty_el.text) if qty_el is not None else None
        unit = _unit(qty_el.get("unitCode")) if qty_el is not None else None
        item = _child(ln, "Item")
        price = _num(ln, "Price", "PriceAmount")
        base = _num(ln, "Price", "BaseQuantity")
        if price is not None and base and base not in (0, 1):
            price = price / base
        lines.append({
            "reference": _text(item, "SellersItemIdentification", "ID") or _text(item, "BuyersItemIdentification", "ID")
            or _text(item, "StandardItemIdentification", "ID"),
            "designation": _text(item, "Name") or _text(item, "Description"),
            "quantity": qty, "unit": unit, "unit_price": price,
            "amount": _num(ln, "LineExtensionAmount"),
        })

    notes = [n.text or "" for n in _children(root, "Note")]
    return {
        "doc_type": doc_type,
        "number": _text(root, "ID"),
        "date": parse_date(_text(root, "IssueDate")),
        "chantier": chantier,
        "supplier_name": name,
        "supplier_siret": siret,
        "buyer_name": (_text(root, "AccountingCustomerParty", "Party", "PartyName", "Name")
                       or _text(root, "AccountingCustomerParty", "Party", "PartyLegalEntity", "RegistrationName")),
        "buyer_siret": (_text(root, "AccountingCustomerParty", "Party", "PartyLegalEntity", "CompanyID")
                        or _text(root, "AccountingCustomerParty", "Party", "PartyIdentification", "ID")),
        "total_ht": total,
        "lines": lines,
        "warnings": [msg("w.chantier_via", via=via)] if via else [],
        "text": " ".join(filter(None, [name, *notes])),
        "source_format": "UBL",
        "currency": (_text(root, "DocumentCurrencyCode") or "").upper() or None,
    }


def _address_ubl(addr) -> str | None:
    if addr is None:
        return None
    parts = [_text(addr, "StreetName"), _text(addr, "PostalZone"), _text(addr, "CityName")]
    s = " ".join(p for p in parts if p)
    return s or None


def _pick_chantier(candidates: list[tuple[str | None, str]]) -> tuple[str | None, str | None]:
    for value, via in candidates:
        if value and value.strip():
            return value.strip(), via
    return None, None
