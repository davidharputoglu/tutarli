// SPDX-License-Identifier: AGPL-3.0-or-later
// Copyright (C) 2026 David HARPUTOGLU
import { app } from './store.svelte.js';
import { i18n, tm, t } from './i18n.svelte.js';
import { companyId, rememberCompany, withCompany } from './company.js';

async function req(method, url, body, isForm = false) {
  const opts = { method, credentials: 'same-origin', headers: { 'Accept-Language': i18n.lang } };
  if (companyId()) opts.headers['X-Entreprise'] = String(companyId());
  if (body !== undefined) {
    if (isForm) opts.body = body;
    else {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(body);
    }
  }
  const r = await fetch(url, opts);
  if (r.status === 401 && !url.endsWith('/login') && !url.endsWith('/login/code') && !url.endsWith('/setup')) {
    app.loggedIn = false;
    app.me = null;
    throw new Error(t('err.login_required'));
  }
  if (!r.ok) {
    let text = t('err.http', { status: r.status });
    let key = null;
    try {
      const j = await r.json();
      if (j.detail?.k === 'err.company_denied') {
        // entreprise retirée ou plus accessible : on rouvre sur une entreprise permise
        rememberCompany(null);
        location.hash = '#/';
        location.reload();
      }
      if (j.detail && (typeof j.detail === 'string' || j.detail.k)) text = tm(j.detail);
      key = j.detail?.k ?? null;
    } catch {}
    const err = new Error(text);
    err.key = key;
    throw err;
  }
  const ct = r.headers.get('content-type') || '';
  return ct.includes('application/json') ? r.json() : r.blob();
}

export const api = {
  get: (u) => req('GET', u),
  post: (u, b) => req('POST', u, b ?? {}),
  put: (u, b) => req('PUT', u, b),
  del: (u) => req('DELETE', u),
  upload(url, file, fields = {}) {
    const fd = new FormData();
    fd.append('file', file);
    for (const [k, v] of Object.entries(fields)) fd.append(k, v ?? '');
    return req('POST', url, fd, true);
  },
};

export function qs(params) {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== '') p.set(k, v);
  const s = p.toString();
  return s ? `?${s}` : '';
}

/** Lien d'export Excel dans la langue de l'interface (et l'entreprise ouverte). */
export function xlsx(url, params = {}) {
  return url + qs({ ...params, lang: i18n.lang, e: companyId() ?? '' });
}

export { withCompany };
