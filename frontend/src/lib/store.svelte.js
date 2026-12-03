// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 David HARPUTOGLU
export const app = $state({
  info: null,
  loggedIn: true,
  me: null,        // compte connecté : droits, chantiers et fournisseurs autorisés
  suppliers: [],
  toasts: [],
});

/** Le compte connecté a-t-il ce droit ? (un administrateur les a tous) */
export function can(right) {
  return !!app.me && (app.me.is_admin || app.me.rights.includes(right));
}

let nextId = 1;
export function toast(text, kind = 'info') {
  const id = nextId++;
  app.toasts.push({ id, text, kind });
  setTimeout(() => {
    const i = app.toasts.findIndex((t) => t.id === id);
    if (i >= 0) app.toasts.splice(i, 1);
  }, kind === 'error' ? 7000 : 3800);
}

export function go(path) {
  location.hash = '#' + path;
}
