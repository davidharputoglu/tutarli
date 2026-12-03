// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 David HARPUTOGLU
// Traductions de l'interface. Les fichiers de langue sont partagés avec le serveur :
// backend/vdf/locales/<langue>.json (clés plates, pluriels {"one": …, "other": …}, paramètres {nom}).

import { app } from './store.svelte.js';

const loaders = import.meta.glob('../../../backend/vdf/locales/*.json', { import: 'default' });
const files = Object.fromEntries(Object.entries(loaders).map(([p, l]) => [p.split('/').pop().replace('.json', ''), l]));

// nom de chaque langue dans sa propre langue, sens d'écriture et réglages régionaux des nombres et dates
export const LANGS = {
  fr: { name: 'Français', dir: 'ltr', locale: 'fr-FR' },
  en: { name: 'English', dir: 'ltr', locale: 'en-GB' },
  tr: { name: 'Türkçe', dir: 'ltr', locale: 'tr-TR' },
  ar: { name: 'العربية', dir: 'rtl', locale: 'ar-u-nu-latn' },
  es: { name: 'Español', dir: 'ltr', locale: 'es-ES' },
  pt: { name: 'Português', dir: 'ltr', locale: 'pt-PT' },
  it: { name: 'Italiano', dir: 'ltr', locale: 'it-IT' },
  de: { name: 'Deutsch', dir: 'ltr', locale: 'de-DE' },
  az: { name: 'Azərbaycanca', dir: 'ltr', locale: 'az-Latn-AZ' },
  kk: { name: 'Қазақша', dir: 'ltr', locale: 'kk-KZ' },
  ky: { name: 'Кыргызча', dir: 'ltr', locale: 'ky-KG' },
  uz: { name: 'Oʻzbekcha', dir: 'ltr', locale: 'uz-Latn-UZ' },
  tt: { name: 'Татарча', dir: 'ltr', locale: 'tt-RU' },
  ug: { name: 'ئۇيغۇرچە', dir: 'rtl', locale: 'ug-CN' },
  tk: { name: 'Türkmençe', dir: 'ltr', locale: 'tk-TM' },
};

const KEY = 'vdf-lang';
export const i18n = $state({ lang: 'fr', dict: {}, fallback: {}, ready: false });

export function hasLocale(code) {
  return code in files;
}

export function locale() {
  return LANGS[i18n.lang]?.locale ?? 'fr-FR';
}

function pick(val, params) {
  if (val && typeof val === 'object') {
    const n = Number(params?.n ?? 0);
    let cat = 'other';
    try {
      cat = new Intl.PluralRules(locale()).select(n);
    } catch {}
    val = val[cat] ?? (n === 1 ? val.one : undefined) ?? val.other ?? '';
  }
  return val;
}

/** Majuscule initiale selon la langue (turc et azéri : i -> İ). */
export function cap(s) {
  if (!s) return s;
  const first = s[0] === 'i' && (i18n.lang === 'tr' || i18n.lang === 'az') ? 'İ' : s[0].toLocaleUpperCase(locale());
  return first + s.slice(1);
}

/** Vocabulaire de l'activité réglée dans Paramètres : {grp} « chantier », « magasin », « projet », « dossier »,
 *  ou le mot choisi à la main ; {Grp} avec une majuscule ; {grps} et {Grps} au pluriel ; {ex} exemples de recherche. */
export function terms() {
  const act = app.info?.activity || 'autre';
  const preset = (form) => i18n.dict[`grp.${act}.${form}`] ?? i18n.fallback[`grp.${act}.${form}`] ?? '';
  const mine = (app.info?.group_one || '').trim();
  const one = mine || preset('one');
  const other = (app.info?.group_other || '').trim() || mine || preset('other');
  return { grp: one, Grp: cap(one), grps: other, Grps: cap(other), ex: preset('ex') };
}

const TERM_RX = /\{(grp|Grp|grps|Grps|ex)\}/;

/** Texte traduit ; {nom} est remplacé par params.nom ; un paramètre « @clé » est lui-même traduit. */
export function t(key, params) {
  let s = i18n.dict[key] ?? i18n.fallback[key];
  if (s === undefined) return key;
  s = pick(s, params);
  if (TERM_RX.test(s)) params = { ...terms(), ...params };
  if (!params) return s;
  return String(s).replace(/\{(\w+)\}/g, (m, k) => {
    let v = params[k];
    if (v === undefined || v === null) return m;
    if (typeof v === 'string' && v.startsWith('@')) v = t(v.slice(1));
    return v;
  });
}

/** Message envoyé par le serveur : {k: clé, …paramètres} ou ancien texte libre. */
export function tm(m) {
  if (m === null || m === undefined) return '';
  if (typeof m === 'string') return m;
  return t(m.k, m);
}

export async function setLang(code, available) {
  if (available && !available.includes(code)) code = available[0];
  if (!hasLocale(code)) code = 'fr';
  const [dict, fallback] = await Promise.all([files[code](), i18n.ready ? Promise.resolve(i18n.fallback) : files.fr()]);
  i18n.fallback = fallback;
  i18n.dict = dict;
  i18n.lang = code;
  i18n.ready = true;
  document.documentElement.lang = code;
  document.documentElement.dir = LANGS[code]?.dir ?? 'ltr';
  try {
    localStorage.setItem(KEY, code);
  } catch {}
}

/** Langue de départ : choix mémorisé, sinon langue du navigateur, sinon première langue de l'édition. */
export function initialLang(available, serverDefault) {
  let saved = null;
  try {
    saved = localStorage.getItem(KEY);
  } catch {}
  if (saved && available.includes(saved)) return saved;
  if (serverDefault && available.includes(serverDefault)) return serverDefault;
  for (const l of navigator.languages || [navigator.language]) {
    const c = (l || '').split('-')[0];
    if (available.includes(c)) return c;
  }
  return available.includes('fr') ? 'fr' : available[0];
}

// noms des langues OCR (codes Tesseract) dans la langue de l'interface
const TESS_TO_BCP = {
  chi_sim: 'zh-Hans', chi_tra: 'zh-Hant', chi_sim_vert: 'zh-Hans', chi_tra_vert: 'zh-Hant', aze_cyrl: 'az-Cyrl',
  uzb_cyrl: 'uz-Cyrl', srp_latn: 'sr-Latn', jpn_vert: 'ja', kor_vert: 'ko', kat_old: 'ka', ita_old: 'it', spa_old: 'es',
  frk: 'de', frm: 'frm', enm: 'enm', grc: 'grc', kmr: 'kmr', fil: 'fil', crh: 'crh', kaa: 'kaa', gag: 'gag',
};
let dnCache = {};
export function ocrLangName(code, fallbackName) {
  if (!code) return '';
  if (code.startsWith('script/')) return t('script.model', { script: t('script.' + code.slice(7)) });
  if (code === 'equ') return t('ocr.equations');
  const bcp = TESS_TO_BCP[code] ?? code.split('_')[0];
  try {
    const loc = locale();
    dnCache[loc] ??= new Intl.DisplayNames([loc], { type: 'language' });
    const n = dnCache[loc].of(bcp);
    if (n && n.toLowerCase() !== bcp.toLowerCase()) return n.charAt(0).toLocaleUpperCase(loc) + n.slice(1);
  } catch {}
  return fallbackName ?? code;
}

/** Découpe une phrase traduite autour de {slot} pour y insérer un élément mis en forme (montant, lien) :
 *  tparts('dash.overbilled', { n: 6 }, 'amount') -> ['', ' surfacturés sur 6 factures vérifiées.'] */
export function tparts(key, params, slot) {
  const full = t(key, { ...params, [slot]: '\u0000' });
  const i = full.indexOf('\u0000');
  return i < 0 ? [full, ''] : [full.slice(0, i), full.slice(i + 1)];
}
