# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""Lecture « intelligente » d'une facture à partir de son texte (PDF ou OCR).

Pour chaque ligne, on cherche un trio quantité × prix unitaire ≈ montant (avec ou sans remise) :
c'est ce contrôle arithmétique qui distingue une vraie ligne d'article du reste du document.
"""

from __future__ import annotations

import re
from itertools import combinations

from ..i18n import msg
from ..normalize import find_numbers, is_unit_token, latin_digits, norm_text, parse_date, parse_number, strip_accents

# ====================================================================== vocabulaire multilingue
# Les libellés sont écrits en majuscules sans accents (forme « repliée ») ; ils sont comparés au texte replié
# caractère par caractère, ce qui permet de récupérer la valeur dans le texte d'origine (accents conservés).

INVOICE_WORDS = ["FACTURE", "INVOICE", "FATURA", "FATURASI", "E FATURA", "E ARSIV FATURA", "RECHNUNG", "FACTURA",
                 "FATTURA", "FACTUUR", "FAKTURA", "СЧЕТ", "СЧЕТ ФАКТУРА", "ФАКТУРА", "HESAB FAKTURA", "SCHOT FAKTURA",
                 "فاتورة", "الفاتورة", "فاتورة ضريبية"]
CREDIT_WORDS = ["AVOIR", "FACTURE D AVOIR", "CREDIT NOTE", "CREDITNOTE", "IADE FATURASI", "IADE FATURA", "ALACAK DEKONTU",
                "GUTSCHRIFT", "RECHNUNGSKORREKTUR", "ABONO", "FACTURA RECTIFICATIVA", "NOTA DE CREDITO",
                "NOTA DI CREDITO", "CREDITNOTA", "FAKTURA KORYGUJACA", "КОРРЕКТИРОВОЧНЫЙ СЧЕТ", "اشعار دائن", "فاتورة مرتجع"]
QUOTE_WORDS = ["DEVIS", "PROPOSITION DE PRIX", "OFFRE DE PRIX", "PROPOSITION COMMERCIALE", "QUOTE", "QUOTATION",
               "ESTIMATE", "TEKLIF", "FIYAT TEKLIFI", "TEKLIF FORMU", "ANGEBOT", "KOSTENVORANSCHLAG", "PRESUPUESTO",
               "COTIZACION", "ORCAMENTO", "PREVENTIVO", "OFFERTE", "OFERTA", "КОММЕРЧЕСКОЕ ПРЕДЛОЖЕНИЕ", "عرض سعر"]
NUMBER_LABELS = ["N°", "Nº", "NO", "NR", "NUM", "NUMERO", "NUMBER", "NUMARA", "NUMARASI", "NUMMER", "№", "НОМЕР", "رقم"]
DATE_LABELS = ["DATE", "DATUM", "FECHA", "DATA", "TARIH", "TARIHI", "DUZENLEME TARIHI", "ДАТА", "التاريخ", "تاريخ"]
DATE_EXCLUDE = ["ECHEANCE", "LIVRAISON", "COMMANDE", "DUE", "DELIVERY", "ORDER", "VADE", "TESLIM", "SIPARIS", "FALLIG",
                "LIEFER", "LIEFERDATUM", "BESTELL", "VENCIMIENTO", "ENTREGA", "PEDIDO", "SCADENZA", "CONSEGNA", "ORDINE",
                "СРОК", "ДОСТАВКИ", "الاستحقاق", "التسليم"]
CHANTIER_LABELS = [  # (libellés, priorité, deux-points obligatoire)
    (["REF CHANTIER", "REFERENCE CHANTIER", "REF DU CHANTIER", "NOM DU CHANTIER", "CHANTIER", "SANTIYE", "SANTIYE ADI",
      "BAUSTELLE", "BAUVORHABEN", "OBRA", "CANTIERE", "WERF", "BOUWPLAATS", "BUDOWA", "ОБЪЕКТ", "СТРОЙКА",
      "موقع المشروع", "ورشة", "JOB SITE", "CONSTRUCTION SITE", "SITE"], 3, False),
    (["AFFAIRE", "PROJET", "PROJECT", "PROJE", "PROJEKT", "OBJEKT", "PROYECTO", "PROJETO", "PROGETTO", "COMMESSA",
      "INWESTYCJA", "ПРОЕКТ", "المشروع", "JOB"], 2, True),
    (["VOTRE REF", "VOTRE REFERENCE", "V REF", "VOS REFERENCES", "REF CLIENT", "YOUR REF", "YOUR REFERENCE",
      "CUSTOMER REF", "REFERANSINIZ", "IHR ZEICHEN", "IHRE REFERENZ", "SU REFERENCIA", "VOSTRO RIFERIMENTO",
      "UW REFERENTIE"], 1, False),
    (["ADRESSE DE LIVRAISON", "LIVRE A", "LIEU DE LIVRAISON", "DELIVERY ADDRESS", "SHIP TO", "TESLIMAT ADRESI",
      "SEVK ADRESI", "LIEFERADRESSE", "LIEFERANSCHRIFT", "DIRECCION DE ENTREGA", "ENDERECO DE ENTREGA",
      "INDIRIZZO DI CONSEGNA", "LEVERADRES", "АДРЕС ДОСТАВКИ", "عنوان التسليم"], 0, False),
]
TOTAL_HT_LABELS = [
    (["TOTAL HT", "TOTAL NET HT", "MONTANT HT", "MONTANT NET HT", "TOTAL HORS TAXES", "TOTAL HORS TAXE", "NET HT",
      "SUBTOTAL", "SUB TOTAL", "TOTAL EXCL VAT", "TOTAL EXCLUDING VAT", "TOTAL EX VAT", "NET TOTAL", "TOTAL NET",
      "TOTAL BEFORE TAX", "ARA TOPLAM", "KDV HARIC TOPLAM", "KDV HARIC", "TOPLAM TUTAR KDV HARIC",
      "MAL HIZMET TOPLAM TUTARI", "NETTOBETRAG", "ZWISCHENSUMME", "SUMME NETTO", "GESAMT NETTO", "NETTOSUMME",
      "BASE IMPONIBLE", "TOTAL SIN IVA", "TOTAL SEM IVA", "BASE TRIBUTAVEL", "IMPONIBILE", "TOTALE IMPONIBILE",
      "TOTALE NETTO", "SUBTOTAAL", "TOTAAL EXCL BTW", "RAZEM NETTO", "WARTOSC NETTO", "ИТОГО БЕЗ НДС",
      "СУММА БЕЗ НДС", "ВСЕГО БЕЗ НДС", "المجموع قبل الضريبة", "الاجمالي قبل الضريبة", "المجموع الفرعي"], 3),
    (["BASE HT", "TOTAL MARCHANDISES", "KDV MATRAHI", "MATRAH", "NETTO"], 1),
]
TTC_WORDS = ["TTC", "TVAC", "INCL VAT", "INCLUDING VAT", "KDV DAHIL", "GENEL TOPLAM", "ODENECEK TUTAR", "INKL MWST",
             "BRUTTO", "CON IVA", "IVA INCLUIDO", "COM IVA", "IVA INCLUSA", "INCL BTW", "С НДС", "ВСЕГО К ОПЛАТЕ",
             "شامل الضريبة", "المبلغ المستحق"]
SKIP_WORDS = ["TOTAL", "SOUS TOTAL", "TVA", "T V A", "NET A PAYER", "ACOMPTE", "REPORT", "BASE HT", "TTC", "ESCOMPTE",
              "PENALITE", "PENALITES", "CAPITAL", "SIRET", "SIREN", "RCS", "IBAN", "BIC", "PAGE", "TAUX", "ECHEANCE",
              "REGLEMENT", "MONTANT DU", "A REPORTER", "RESTE A PAYER", "DEJA REGLE", "SUBTOTAL", "VAT", "AMOUNT DUE",
              "BALANCE DUE", "KDV", "TOPLAM", "ARA TOPLAM", "GENEL TOPLAM", "MATRAH", "ODENECEK", "MWST", "UST",
              "SUMME", "ZWISCHENSUMME", "GESAMTBETRAG", "IVA", "BASE IMPONIBLE", "IMPONIBILE", "TOTALE", "BTW",
              "TOTAAL", "RAZEM", "ИТОГО", "НДС", "ВСЕГО", "المجموع", "الاجمالي", "ضريبة", "الضريبة"]

# indices de langue (vocabulaire des factures) -> code OCR, pour relancer l'OCR dans la bonne langue
LANG_HINTS = {
    "fra": ["FACTURE", "TVA", "QUANTITE", "PRIX", "DESIGNATION", "CHANTIER", "MONTANT", "TOTAL HT", "REMISE"],
    "tur": ["FATURA", "KDV", "TOPLAM", "MIKTAR", "MIKTARI", "FIYAT", "BIRIM FIYAT", "TUTAR", "TUTARI", "ADET",
            "SANTIYE", "ISKONTO", "VERGI", "MAL HIZMET"],
    "eng": ["INVOICE", "VAT", "QUANTITY", "QTY", "PRICE", "AMOUNT", "SUBTOTAL", "DESCRIPTION", "UNIT PRICE"],
    "deu": ["RECHNUNG", "MWST", "MENGE", "PREIS", "BETRAG", "NETTO", "ARTIKEL", "EINZELPREIS", "BAUSTELLE"],
    "spa": ["FACTURA", "CANTIDAD", "PRECIO", "IMPORTE", "OBRA", "BASE IMPONIBLE", "DESCRIPCION"],
    "por": ["QUANTIDADE", "PRECO", "VALOR", "OBRA", "DESCRICAO", "TOTAL SEM IVA"],
    "ita": ["FATTURA", "QUANTITA", "PREZZO", "IMPORTO", "CANTIERE", "IMPONIBILE", "DESCRIZIONE"],
    "nld": ["FACTUUR", "BTW", "AANTAL", "PRIJS", "BEDRAG", "OMSCHRIJVING"],
    "pol": ["FAKTURA", "ILOSC", "CENA", "WARTOSC", "NETTO", "BRUTTO", "NAZWA"],
    "rus": ["СЧЕТ", "НДС", "КОЛИЧЕСТВО", "ЦЕНА", "СУММА", "ИТОГО", "НАИМЕНОВАНИЕ"],
    "ara": ["فاتورة", "الكمية", "السعر", "المجموع", "ضريبة", "الاجمالي", "الوصف"],
    "aze": ["QAIME", "QIYMET", "MIQDAR", "MEBLEG", "EDV", "CEMI"],
}

_CODE_RE = re.compile(r"^[^\W_][\w\-./]{2,}$")


def fold(s: str) -> str:
    """Majuscules sans accents, caractère par caractère (même longueur que le texte d'origine)."""
    out = []
    for c in latin_digits(s):
        f = strip_accents(c).upper()
        out.append(f if len(f) == 1 else c)
    return "".join(out)


def _label_rx(labels: list[str], need_colon: bool = False) -> re.Pattern:
    alts = []
    for lab in sorted(labels, key=len, reverse=True):
        parts = []
        for w in lab.split(" "):
            if len(w) <= 3 and w.isalpha() and w.isascii():
                parts.append(r"\.?".join(re.escape(ch) for ch in w) + r"\.?")
            else:
                parts.append(re.escape(w))
        alts.append(r"[\s.\-/'’]*".join(parts))
    sep = r"\s*[:\-–=]\s*" if need_colon else r"\s*(?:N[°ºO]\.?\s*)?[:\-–=]?\s*"
    return re.compile(r"(?<!\w)(?:" + "|".join(alts) + r")(?!\w)" + sep + r"(.+)")


def _norm_words(words: list[str]) -> list[str]:
    return [norm_text(w) for w in words if norm_text(w)]


_SKIP = _norm_words(SKIP_WORDS)
_CREDIT = _norm_words(CREDIT_WORDS + ["NOTE D AVOIR", "AVOIR N", "AVOIR NO"])
_QUOTE = _norm_words(QUOTE_WORDS + ["DEVIS N", "DEVIS NO"])
_INVOICE = _norm_words(INVOICE_WORDS)
_TTC = _norm_words(TTC_WORDS)
_HINTS = {k: _norm_words(v) for k, v in LANG_HINTS.items()}
_CHANTIER_RX = [(_label_rx(labels, colon), prio) for labels, prio, colon in CHANTIER_LABELS]
_TOTAL_RX = [(_label_rx(labels), prio) for labels, prio in TOTAL_HT_LABELS]
_TYPE_ALL = INVOICE_WORDS + CREDIT_WORDS + QUOTE_WORDS
_NUM_LABEL = "|".join(re.escape(x) for x in NUMBER_LABELS)
_NUMBER_RXS = [
    re.compile(r"(?<!\w)(?:" + "|".join(re.escape(w) for w in sorted(_TYPE_ALL, key=len, reverse=True)) + r")"
               r"\s*(?:" + _NUM_LABEL + r")\.?\s*[:\-#]?\s*([A-Z0-9][A-Z0-9\-/.]{2,})"),
    re.compile(r"(?<!\w)(?:" + _NUM_LABEL + r")\.?\s*(?:DE\s+(?:LA\s+)?)?(?:" + "|".join(re.escape(w) for w in _TYPE_ALL)
               + r")\s*[:\-#]?\s*([A-Z0-9][A-Z0-9\-/.]{2,})"),
    re.compile(r"(?<!\w)(?:RECHNUNGSNUMMER|RECHNUNGS NR|INVOICE NUMBER|INVOICE NO|FATURA NO|FATURA NUMARASI|ETTN|"
               r"NUMERO DE FACTURA|NUMERO DELLA FATTURA|رقم الفاتورة)\.?\s*[:\-#]?\s*([A-Z0-9][A-Z0-9\-/.]{2,})"),
    re.compile(r"(?<!\w)(?:" + "|".join(re.escape(w) for w in _TYPE_ALL) + r")\s*[:\-]\s*([A-Z0-9][A-Z0-9\-/.]{2,})"),
    re.compile(r"(?<!\w)(?:" + "|".join(re.escape(w) for w in _TYPE_ALL) + r")\s+([A-Z]{0,4}\d[A-Z0-9\-/.]{2,})"),
]


def _has_word(nl: str, words: list[str]) -> bool:
    padded = f" {nl} "
    return any(f" {w} " in padded for w in words)


def _looks_like_code(tok: str) -> bool:
    return bool(_CODE_RE.match(tok)) and any(c.isdigit() for c in tok) and not re.fullmatch(r"\d{1,3}([.,]\d+)?", tok)


def _column_code(line: str, tok: str) -> bool:
    """Code sans chiffre (« PORT », « ECOPMCB », « PALCONS ») : accepté seulement en majuscules et suivi d'un
    espace de colonne, comme dans le texte d'un PDF mis en page."""
    if not (3 <= len(tok) <= 15 and re.fullmatch(r"[A-Z][A-Z0-9\-_./]+", tok)):
        return False
    i = line.find(tok)
    return line[i + len(tok):i + len(tok) + 2] == "  "


def _clean_value(v: str) -> str:
    v = re.split(r"\s{3,}|\t", v.strip())[0]
    return v.strip(" :-–|").strip() or ""


CURRENCIES = {  # devise -> symboles / mentions (comptés dans le texte)
    "EUR": ["€", "EUR", "EUROS"], "TRY": ["₺", "TL", "TRY"], "USD": ["$", "USD"], "GBP": ["£", "GBP"],
    "CHF": ["CHF"], "RUB": ["₽", "RUB", "РУБ"], "KZT": ["₸", "KZT", "ТГ"], "AZN": ["₼", "AZN", "MANAT"],
    "UZS": ["UZS", "SOM", "СУМ"], "KGS": ["KGS", "СОМ"], "MAD": ["MAD", "DH", "MAD"], "DZD": ["DZD", "DA"],
    "TND": ["TND", "DT"], "SAR": ["SAR", "ر.س", "ريال"], "AED": ["AED", "د.إ", "درهم"], "PLN": ["PLN", "ZŁ", "ZL"],
    "RON": ["RON", "LEI"], "CAD": ["CAD"], "TMT": ["TMT"],
}


def detect_currency(text: str) -> str | None:
    t = latin_digits(text).upper()
    scores = {}
    for cur, marks in CURRENCIES.items():
        n = 0
        for m in marks:
            if len(m) == 1 and not m.isalnum():
                n += t.count(m)
            else:
                n += len(re.findall(r"(?<![\w])" + re.escape(m) + r"(?![\w])", t))
        if n:
            scores[cur] = n
    if not scores:
        return None
    return max(scores.items(), key=lambda kv: kv[1])[0]


def guess_language(text: str) -> str | None:
    """Langue probable d'une facture d'après son vocabulaire (code OCR), ou None."""
    nt = f" {norm_text(text[:6000])} "
    scores = {lang: sum(nt.count(f" {w} ") for w in words) for lang, words in _HINTS.items()}
    ranked = sorted(scores.items(), key=lambda kv: -kv[1])
    if not ranked or ranked[0][1] < 2:
        return None
    if len(ranked) > 1 and ranked[0][1] < 1.5 * ranked[1][1]:
        return None
    return ranked[0][0]


# ====================================================================== en-tête

def parse_header(text: str) -> dict:
    lines = text.splitlines()
    folded = [fold(ln) for ln in lines]

    # Type : le premier titre rencontré en haut du document (« FACTURE D'AVOIR » est un avoir ; une facture qui
    # mentionne plus bas « suivant devis » ou « avoir déduit » reste une facture).
    doc_type = "facture"
    for ln in lines[:60]:
        nl = norm_text(ln)
        if not nl:
            continue
        if _has_word(nl, _CREDIT):
            doc_type = "avoir"
            break
        if _has_word(nl, _QUOTE):
            doc_type = "devis"
            break
        if _has_word(nl, _INVOICE):
            break

    number = None
    for rx in _NUMBER_RXS:
        for ln, fl in zip(lines[:80], folded[:80]):
            m = rx.search(fl)
            if m and any(c.isdigit() for c in m.group(1)):
                number = latin_digits(ln[m.start(1):m.end(1)]).rstrip(".")
                break
        if number:
            break

    doc_date = None
    nd_labels, nd_excl = _norm_words(DATE_LABELS), _norm_words(DATE_EXCLUDE)
    for ln in lines[:80]:
        nl = norm_text(ln)
        if _has_word(nl, nd_labels) and not _has_word(nl, nd_excl):
            doc_date = parse_date(ln)
            if doc_date:
                break
    if not doc_date:
        for ln in lines[:80]:
            doc_date = parse_date(ln)
            if doc_date:
                break

    chantier, best = None, -1
    for ln, fl in zip(lines, folded):
        for rx, prio in _CHANTIER_RX:
            if prio <= best:
                continue
            m = rx.search(fl)
            if m:
                val = _clean_value(ln[m.start(1):])
                if val and len(val) >= 2 and re.search(r"\w", val):
                    chantier, best = val[:120], prio

    siret = None
    m = re.search(r"(?i)siret\s*[:\-]?\s*((?:\d\s?){14})", text) or re.search(r"\b(\d{3}\s?\d{3}\s?\d{3}\s?\d{5})\b", text)
    if m:
        siret = re.sub(r"\s", "", m.group(1))

    total, total_prio = None, -1
    for ln, fl in zip(lines, folded):
        nl = norm_text(ln)
        if _has_word(nl, _TTC):
            continue
        for rx, prio in _TOTAL_RX:
            mm = rx.search(fl)
            if mm and prio >= total_prio:
                nums = find_numbers(ln[mm.start(1):])
                if nums:
                    total, total_prio = nums[0][2] if len(nums) > 1 and prio == 3 and _is_inline_totals(ln) else nums[-1][2], prio
    return {"doc_type": doc_type, "number": number, "date": doc_date, "chantier": chantier,
            "supplier_siret": siret, "total_ht": total, "currency": detect_currency(text)}


def _is_inline_totals(line: str) -> bool:
    """« Total HT 1 809,60  TVA 361,92  TTC 2 171,52 » sur une seule ligne : on prend le premier montant."""
    return _has_word(norm_text(line), _norm_words(["TVA", "VAT", "KDV", "MWST", "IVA", "НДС"]))


# ====================================================================== lignes d'articles

def _tol(q: float, a: float) -> float:
    return max(0.02, abs(q) * 0.0051 + 0.011, abs(a) * 0.003)


def _price_bases(line: str, nums: list) -> tuple[int, ...]:
    """Prix au cent ou au mille (vis, chevilles, clous) : seulement si le document l'indique sur la ligne."""
    nl = f" {norm_text(line)} "
    bases = [1]
    for b, words in ((100, (" CENT ", " LE CENT ", " C ")), (1000, (" MILLE ", " MIL ", " LE MILLE ", " M1000 "))):
        if f"/{b}" in line.replace(" ", "") or any(w in nl for w in words) or any(abs(x[2] - b) < 1e-9 for x in nums):
            bases.append(b)
    return tuple(bases)


def _best_trio(nums: list, bases: tuple[int, ...]):
    """Trouve quantité × prix unitaire (÷ base, − remise %) = montant parmi les nombres de la ligne.
    Renvoie (score, q, p, a, début du premier nombre) ou None."""
    best = None
    n = len(nums)
    # le montant est l'un des 3 derniers nombres
    for k in range(n - 1, max(-1, n - 4), -1):
        a = nums[k][2]
        if abs(a) < 0.001:
            continue
        # un montant plus grand reste inexpliqué plus loin sur la ligne (et ce n'est pas un TTC) : le vrai montant
        # est plus loin et un chiffre a été mal lu — on ne devine pas une ligne fausse
        if any(abs(nums[j][2]) > abs(a) * 1.3 + 0.01 and re.search(r"[.,]\d{2}$", nums[j][3]) for j in range(k + 1, n)):
            continue
        for i, j in combinations(range(k), 2):
            for qi, pi in ((i, j), (j, i)):
                q, p = nums[qi][2], nums[pi][2]
                if abs(q) < 1e-9 or p <= 0:
                    continue
                for b in bases:
                    if b != 1 and (abs(q - b) < 1e-9 or abs(p - b) < 1e-9):
                        continue
                    tol = _tol(q / b, a)  # l'arrondi du prix unitaire pèse sur q ÷ base unités
                    ok = abs(q * p / b - a) <= tol
                    # avec une remise en % (écrite « 35 », « 35 % » ou « -35 % ») entre le prix et le montant
                    disc_ok = False
                    if not ok:
                        for r in range(max(qi, pi) + 1, k):
                            rv = abs(nums[r][2])
                            if 0 < rv < 100 and abs(rv - b) > 1e-9 and abs(q * p / b * (1 - rv / 100) - a) <= tol:
                                disc_ok = True
                                break
                    if ok or disc_ok:
                        score = (k, 1 if b == 1 else 0, min(qi, pi), max(qi, pi), 1 if ok else 0)
                        if not best or score > best[0]:
                            best = (score, q, p, a, nums[min(qi, pi)][0])
                        break
    return best


_QTY_UNIT = re.compile(r"(?<![\w.,])(\d+(?:[.,]\d+)?)([^\W\d_]{1,5}\d?)(?=\s|$)")


def _split_qty_unit(line: str) -> str:
    """« 3U », « 117M2 », « 6SAC » (quantité collée à l'unité, fréquent à l'OCR) -> « 3 U », « 117 M2 »."""
    # séparateur invisible (U+2063) : les nombres sont reconnus, et la désignation garde son texte d'origine
    return _QTY_UNIT.sub(lambda m: f"{m.group(1)}\u2063{m.group(2)}" if is_unit_token(m.group(2)) else m.group(0), line)


def parse_item_line(line: str) -> dict | None:
    line = _split_qty_unit(line)
    nl = norm_text(line)
    if not nl or _has_word(nl, _SKIP):
        return None
    line = latin_digits(line)
    toks = line.split()
    if len(toks) < 3:
        return None

    # référence : premier mot qui ressemble à un code (en sautant un éventuel n° de ligne)
    ref, ref_end = None, 0
    pos = 0
    first = toks[0]
    start_idx = 0
    if re.fullmatch(r"\d{1,3}", first) and len(toks) > 1 and _looks_like_code(toks[1]) and len(toks[1]) >= 4:
        start_idx = 1
    cand = toks[start_idx]
    if (_looks_like_code(cand) and len(cand) >= 4) or _column_code(line, cand):
        ref = cand
        idx = line.find(cand)
        ref_end = idx + len(cand)
    pos = ref_end

    nums = [n for n in find_numbers(line) if n[0] >= pos]
    if len(nums) < 2:
        return None

    best = _best_trio(nums, _price_bases(line, nums))
    if not best:
        # « 1.200 » : point des milliers (1 200) plutôt que 1,2 — on réessaie avec cette lecture
        alt = [(a, b, float(raw.replace(".", "")), raw) if re.fullmatch(r"-?\d{1,3}(?:\.\d{3})+", raw) else (a, b, v, raw)
               for a, b, v, raw in nums]
        if alt != nums:
            best = _best_trio(alt, _price_bases(line, alt))
    if not best:
        return None
    _, q, p, a, first_num = best
    designation = line[pos:first_num].strip(" |:-\t")
    # unité : d'abord dans la colonne entre les nombres (« 40 SAC 8,10 »), sinon dernier mot
    # de la désignation seulement s'il est séparé par un espace de colonne (« Ciment ...   SAC   40 »)
    unit = None
    tail = line[first_num:]
    for t in re.findall(r"(?:[^\W\d_]|[²³])+(?:\d(?![\d,.]))?", tail):
        if is_unit_token(t):
            unit = t
            break
    if not unit:
        m = re.search(r"\s{2,}(\S+)\s*$", line[pos:first_num])
        if m and is_unit_token(m.group(1)):
            unit = m.group(1)
            designation = line[pos:pos + m.start()].strip(" |:-\t")
    designation = re.sub(r"\s{2,}", " ", designation.replace("\u2063", "")).strip()
    if unit:
        unit = unit.replace("\u2063", "")
    if not designation and not ref:
        return None
    if designation and not re.search(r"[^\W\d_]", designation) and not ref:
        return None
    return {"reference": ref, "designation": designation or None, "quantity": q, "unit": unit,
            "unit_price": round(a / q, 6) if q else p, "amount": a}


def parse_text_invoice(text: str, confs: list | None = None) -> dict:
    """`confs` : confiance OCR (0-100) de chaque ligne du texte, si le texte vient de l'OCR."""
    header = parse_header(text)
    lines = []
    for i, ln in enumerate(text.splitlines()):
        it = parse_item_line(ln)
        if it:
            if confs is not None and i < len(confs) and confs[i] is not None:
                it["ocr_conf"] = round(confs[i], 1)
            lines.append(it)
    warnings = []
    if not lines:
        warnings.append(msg("w.no_lines"))
    if header["total_ht"] is not None and lines:
        s = sum(abs(x["amount"]) for x in lines)
        if abs(s - abs(header["total_ht"])) > max(0.05, abs(header["total_ht"]) * 0.002):
            warnings.append(msg("w.total_mismatch", sum=f"{s:.2f}", total=f"{header['total_ht']:.2f}"))
    return {**header, "supplier_name": None, "lines": lines, "warnings": warnings, "text": text}


# ====================================================================== listes de prix en texte (PDF / OCR)

def parse_text_price_list(text: str) -> list[dict]:
    """Ligne = [code] désignation [unité] ... prix. Le dernier nombre est pris comme prix net."""
    items = []
    for ln in text.splitlines():
        nl = norm_text(ln)
        if not nl or _has_word(nl, _SKIP):
            continue
        ln = latin_digits(ln)
        toks = ln.split()
        if len(toks) < 2:
            continue
        ref = toks[0] if (_looks_like_code(toks[0]) and len(toks[0]) >= 4) or _column_code(ln, toks[0]) else None
        start = ln.find(ref) + len(ref) if ref else 0
        nums = [x for x in find_numbers(ln) if x[0] >= start]
        if not nums:
            continue
        price = nums[-1][2]
        if price <= 0 or not re.search(r"[.,]\d{1,4}\b", nums[-1][3]):
            continue  # un prix a des décimales
        unit = None
        cells = [c for c in re.split(r"\s{2,}|\t|\s\|\s", ln[start:nums[-1][0]]) if c.strip()]
        if len(cells) >= 2:
            # texte mis en page : colonnes séparées par de grands espaces. La désignation est la première
            # colonne de texte, l'unité une colonne à part ; prix public, remise… sont ignorés.
            des = cells[0].strip(" |:-\t")
            for c in cells[1:]:
                if is_unit_token(c.strip()):
                    unit = c.strip()
                    break
        else:
            first_num = nums[0][0] if len(nums) > 1 else nums[-1][0]
            des = ln[start:first_num].strip(" |:-\t")
        dtoks = des.split()
        if not unit and len(dtoks) > 1 and is_unit_token(dtoks[-1]):
            unit = dtoks[-1]
            des = " ".join(dtoks[:-1])
        if not re.search(r"[^\W\d_]{2,}", des):
            continue
        items.append({"reference": ref, "designation": re.sub(r"\s{2,}", " ", des).strip(), "unit": unit,
                      "price": price, "valid_from": None})
    return items


def guess_amount(s: str) -> float | None:
    return parse_number(s)
