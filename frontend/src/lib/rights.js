// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 David HARPUTOGLU
// Droits des comptes (mêmes noms que backend/vdf/auth.py), regroupés pour l'affichage.
import { t } from './i18n.svelte.js';

export const RIGHT_GROUPS = [
  { id: 'docs', rights: ['docs.view', 'docs.import', 'docs.edit', 'docs.delete'] },
  { id: 'prices', rights: ['amounts.view', 'prices.view', 'prices.edit', 'suppliers.edit'] },
  { id: 'follow', rights: ['chantiers.edit', 'claims.edit', 'exports'] },
  { id: 'admin', rights: ['settings.edit', 'users.manage', 'audit.view'] },
];
export const ROLE_ORDER = ['gestionnaire', 'acheteur', 'comptable', 'chantier', 'lecture'];

/** Ajoute les droits indispensables (ex. « modifier les prix » suppose « voir les prix »). */
export function withRequired(rights, requires) {
  const out = new Set(rights);
  let changed = true;
  while (changed) {
    changed = false;
    for (const r of [...out]) for (const need of requires[r] ?? []) if (!out.has(need)) { out.add(need); changed = true; }
  }
  return [...out];
}
/** Droits qui dépendent de celui-ci (décocher « voir les prix » décoche « modifier les prix »). */
export function dependents(right, requires) {
  const out = new Set();
  let changed = true;
  while (changed) {
    changed = false;
    for (const [r, needs] of Object.entries(requires)) {
      if (!out.has(r) && (needs.includes(right) || needs.some((n) => out.has(n)))) { out.add(r); changed = true; }
    }
  }
  return out;
}

/** « Tous les chantiers » ou la liste. */
export function scopeText(list, kind, suppliers = []) {
  if (list === null || list === undefined) return t(kind === 'chantiers' ? 'users.all_chantiers' : 'users.all_suppliers');
  if (!list.length) return t('users.none_selected');
  if (kind === 'suppliers') return list.map((id) => suppliers.find((s) => s.id === id)?.name ?? '#' + id).join(', ');
  return list.map((c) => c || t('chantier.none')).join(', ');
}
