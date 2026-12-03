// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 David HARPUTOGLU
// Entreprise ouverte (plusieurs entreprises dans l'application). Chaque onglet garde la sienne ; un nouvel onglet
// reprend la dernière ouverte. Un lien de mail « ?e=2 » ouvre directement l'entreprise n° 2.
const TAB = 'vdf-entreprise';
const LAST = 'vdf-entreprise-derniere';

function read(store, key) {
  try { return store.getItem(key); } catch { return null; }
}
function write(store, key, v) {
  try { v == null ? store.removeItem(key) : store.setItem(key, String(v)); } catch {}
}

let current = null;
(() => {
  const fromUrl = new URLSearchParams(location.search).get('e');
  const v = fromUrl || read(sessionStorage, TAB) || read(localStorage, LAST);
  current = v && /^\d+$/.test(v) ? Number(v) : null;
  if (fromUrl) {
    write(sessionStorage, TAB, current);
    // l'adresse reste propre (le lien du mail n'est utile qu'une fois)
    try { history.replaceState(null, '', location.pathname + location.hash); } catch {}
  }
})();

export function companyId() {
  return current;
}

/** Retient l'entreprise ouverte (réponse du serveur, ou choix dans la liste). */
export function rememberCompany(id) {
  current = id ?? null;
  write(sessionStorage, TAB, current);
  write(localStorage, LAST, current);
}

/** Ouvre une autre entreprise : la page repart de zéro, sur son tableau de bord. */
export function switchCompany(id, hash = '#/') {
  rememberCompany(id);
  location.hash = hash;
  location.reload();
}

/** Lien de téléchargement ou de page (Excel, fichier, lettre) dans l'entreprise ouverte. */
export function withCompany(url) {
  if (!current) return url;
  return url + (url.includes('?') ? '&' : '?') + 'e=' + current;
}
