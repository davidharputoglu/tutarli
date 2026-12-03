// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 David HARPUTOGLU
// Formats de nombres, montants et dates selon la langue de l'interface.
import { locale, t } from './i18n.svelte.js';

const cache = {};
function fmt(kind, cur, max) {
  const loc = locale();
  const k = `${loc}|${kind}|${cur}|${max}`;
  if (!cache[k]) {
    try {
      cache[k] = kind === 'num'
        ? new Intl.NumberFormat(loc, { maximumFractionDigits: 3 })
        : new Intl.NumberFormat(loc, { style: 'currency', currency: cur || 'EUR', minimumFractionDigits: 2, maximumFractionDigits: max });
    } catch {
      cache[k] = new Intl.NumberFormat('fr-FR', { style: 'currency', currency: 'EUR', minimumFractionDigits: 2, maximumFractionDigits: max });
    }
  }
  return cache[k];
}
const empty = (n) => n === null || n === undefined;

/** Montant dans la devise du document (EUR, TRY, USD…). */
export const money = (n, cur = 'EUR') => (empty(n) ? '—' : fmt('cur', cur, 2).format(n));
export const money4 = (n, cur = 'EUR') => (empty(n) ? '—' : fmt('cur', cur, 4).format(n));
export const signedMoney = (n, cur = 'EUR') => (empty(n) ? '—' : (n > 0 ? '+' : '') + fmt('cur', cur, 2).format(n));
export const signedMoney4 = (n, cur = 'EUR') => (empty(n) ? '—' : (n > 0 ? '+' : '') + fmt('cur', cur, 4).format(n));
export const num = (n) => (empty(n) ? '—' : fmt('num').format(n));

/** Montants de plusieurs devises : « 65,00 € et 240,00 TRY » (jamais additionnés entre eux). */
export function moneyList(list, field) {
  if (list?.length && list.every((x) => x[field] === null)) return '—';  // montants masqués (droits du compte)
  const parts = (list || []).filter((x) => x[field]).map((x) => money(x[field], x.devise));
  if (!parts.length) return money(0, list?.[0]?.devise || 'EUR');
  try {
    return new Intl.ListFormat(locale(), { type: 'conjunction' }).format(parts);
  } catch {
    return parts.join(' + ');
  }
}

export const CURRENCIES = ['EUR', 'TRY', 'USD', 'GBP', 'CHF', 'MAD', 'DZD', 'TND', 'SAR', 'AED', 'RUB', 'KZT', 'AZN', 'UZS', 'KGS', 'TMT', 'PLN', 'RON', 'CAD'];

export function date(iso) {
  if (!iso) return '—';
  const [y, m, d] = iso.slice(0, 10).split('-').map(Number);
  try {
    return new Intl.DateTimeFormat(locale(), { day: '2-digit', month: '2-digit', year: 'numeric' }).format(new Date(y, m - 1, d));
  } catch {
    return `${String(d).padStart(2, '0')}/${String(m).padStart(2, '0')}/${y}`;
  }
}

export const docType = (k) => t('doctype.' + k);
/** Origine du document (texte enregistré par le serveur) dans la langue de l'interface. */
export function sourceFormat(s) {
  if (!s) return '';
  if (s.startsWith('Tableur')) return t('fmt.table', { ext: (s.match(/\((\w+)\)/) || [])[1] || '' });
  return { 'PDF scanné (OCR)': t('fmt.pdf_ocr'), 'Image (OCR)': t('fmt.image_ocr'), PDF: t('fmt.pdf') }[s] ?? s;
}
export const statusLabel = (k) => t('status.' + k);
export const etatLabel = (k) => t('etat.' + k);
export const scriptName = (k) => (k ? t('script.' + k) : '');
const LICENSES = { 'AGPL-3.0-or-later': 'license.agpl', proprietary: 'license.proprietary' };
export const licenseName = (id) => (LICENSES[id] ? t(LICENSES[id]) : id ?? '');
export const STATUS_MARK = { ok: '✓', ecart: '▲', manquant: '?', a_verifier: '◆', ignore: '–' };
export const ETAT_MARK = { conforme: '✓', ecarts: '▲', prix_manquants: '?', a_verifier: '◆', vide: '–' };
export const ETATS = ['conforme', 'ecarts', 'a_verifier', 'prix_manquants', 'vide'];

export function paidPrice(ln) {
  if (ln.quantity && !empty(ln.amount)) return Math.abs(ln.amount / ln.quantity);
  return empty(ln.unit_price) ? null : Math.abs(ln.unit_price);
}

/** Lit un nombre tapé à la française ou à l'anglaise : « 1 234,56 », « 1234.56 ». */
export function parseNum(s) {
  if (empty(s)) return null;
  if (typeof s === 'number') return s;
  let v = String(s).replace(/[\s  €$£₺]/g, '');
  if (v.includes(',') && v.includes('.')) v = v.lastIndexOf(',') > v.lastIndexOf('.') ? v.replace(/\./g, '').replace(',', '.') : v.replace(/,/g, '');
  else v = v.replace(',', '.');
  if (v === '') return null;
  const n = Number(v);
  return Number.isFinite(n) ? n : null;
}

/** Nombre pour un champ de saisie, avec le séparateur décimal de la langue. */
export function inputNum(n) {
  if (empty(n)) return '';
  const sep = (1.5).toLocaleString(locale()).charAt(1);
  return String(n).replace('.', sep);
}
