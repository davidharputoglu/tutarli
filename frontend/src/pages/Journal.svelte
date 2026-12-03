<!-- SPDX-License-Identifier: AGPL-3.0-or-later — Copyright (C) 2026 David HARPUTOGLU -->
<!-- Journal des actions : qui a fait quoi, quand, depuis quelle adresse. -->
<script>
  import { onMount } from 'svelte';
  import { api, qs } from '../lib/api.js';
  import { app, can } from '../lib/store.svelte.js';
  import { date, docType, money } from '../lib/format.js';
  import { t, tm } from '../lib/i18n.svelte.js';

  const KINDS = ['log', 'user', 'doc', 'line', 'price', 'supplier', 'chantier', 'settings', 'auto', 'export', 'setup', 'backup', 'company'];
  const PAGE = 100;
  let items = $state([]);
  let total = $state(0);
  let users = $state([]);
  let f = $state({ user_id: '', action: '', du: '', au: '' });
  let loading = $state(false);

  async function load(more = false) {
    loading = true;
    try {
      const r = await api.get('/api/audit' + qs({ ...f, limit: PAGE, offset: more ? items.length : 0 }));
      items = more ? [...items, ...r.items] : r.items;
      total = r.total;
    } finally {
      loading = false;
    }
  }
  onMount(async () => {
    load();
    if (can('users.manage')) {
      try { users = await api.get('/api/users'); } catch {}
    }
  });

  const when = (iso) => `${date(iso)} ${iso.slice(11, 16)}`;
  const actionLabel = (a) => {
    const s = t('audit.' + a);
    return s === 'audit.' + a ? a : s;
  };
  // résumé lisible du détail enregistré
  // plusieurs entreprises : chaque action dit dans laquelle elle a eu lieu
  const companyList = $derived(app.info?.companies ?? []);
  const coName = (id) => companyList.find((c) => c.id === id)?.name || (id ? `#${id}` : '');
  function detail(it) {
    const d = it.detail || {};
    const parts = [];
    if (companyList.length > 1 && it.company_id) parts.push(coName(it.company_id));
    if (d.reason) parts.push(tm({ k: d.reason, minutes: 5, date: '' }));
    if (d.doc_type || d.number) parts.push([d.doc_type ? docType(d.doc_type) : t('audit.document'), d.number].filter(Boolean).join(' '));
    if (d.target || d.username_new) parts.push(d.username_new || d.target);
    if (d.name) parts.push(d.name);
    if (d.file) parts.push(d.file);
    if (d.via && d.via !== 'manuel') parts.push(t('audit.via_' + d.via));
    if (d.reference || d.designation) parts.push([d.reference, d.designation].filter(Boolean).join(' '));
    if (d.price !== undefined && d.price !== null && it.action.startsWith('price')) {
      parts.push(d.before !== undefined && d.before !== null ? `${money(d.before)} → ${money(d.price)}` : money(d.price));
    }
    if (it.action === 'price.import') parts.push(t('audit.import_counts', { n: d.read ?? 0, added: d.added ?? 0, updated: d.updated ?? 0 }));
    if (it.action === 'doc.access') parts.push(d.confidential ? t('access.private') : t('audit.public'));
    if (it.action === 'doc.follow_up' && d.claim_status) parts.push(t('claim.' + d.claim_status));
    if (it.action === 'doc.follow_up' && d.paid) parts.push(t('follow.paid'));
    if (it.action === 'chantier.rename') parts.push(`${d.before || t('chantier.none')} → ${d.after}`);
    if (it.action === 'settings.update') parts.push(Object.keys(d).join(', '));
    if (it.action === 'user.update') {
      if (d.password) parts.push(t('audit.pw_reset'));
      if (d.active === 0) parts.push(t('users.st_disabled'));
      if (d.active === 1) parts.push(t('users.st_active'));
      if (d.rights) parts.push(t('audit.rights_changed'));
    }
    if (d.temporary) parts.push(t('users.st_temp_pw'));
    return parts.join(', ');
  }
  const docLink = (it) => it.target_type === 'document' && it.target_id && !it.action.endsWith('delete') && !it.action.endsWith('moved_out')
    && (!it.company_id || it.company_id === app.info?.company) ? '#/documents/' + it.target_id : null;
</script>

<div class="page-head">
  <div>
    <h1>{t('nav.journal')}</h1>
    <p>{t('journal.intro')}</p>
  </div>
</div>

<form class="filters sheet pad" onsubmit={(e) => { e.preventDefault(); load(); }}>
  {#if users.length}
    <label class="field">{t('journal.account')}
      <select bind:value={f.user_id}>
        <option value="">{t('journal.everyone')}</option>
        {#each users as u (u.id)}<option value={u.id}>{u.display_name || u.username}</option>{/each}
      </select>
    </label>
  {/if}
  <label class="field">{t('journal.kind')}
    <select bind:value={f.action}>
      <option value="">{t('journal.all_kinds')}</option>
      {#each KINDS as k}<option value={k + '*'}>{t('journal.k_' + k)}</option>{/each}
    </select>
  </label>
  <label class="field">{t('journal.from')}<input type="date" bind:value={f.du} /></label>
  <label class="field">{t('journal.to')}<input type="date" bind:value={f.au} /></label>
  <button class="primary" type="submit">{t('journal.show')}</button>
</form>

<section class="sheet" style="padding:.4rem .6rem;margin-top:1rem">
  <div class="table-wrap">
    <table>
      <thead><tr><th>{t('journal.when')}</th><th>{t('journal.account')}</th><th>{t('journal.action')}</th><th>{t('journal.detail')}</th><th>{t('journal.ip')}</th></tr></thead>
      <tbody>
        {#each items as it (it.id)}
          <tr class:alert={it.action === 'login.failed' || it.action === 'setup.bad_code'}>
            <td class="when">{when(it.at)}</td>
            <td>{it.username ?? t('journal.system')}</td>
            <td>{actionLabel(it.action)}</td>
            <td class="det">{#if docLink(it)}<a href={docLink(it)}>{detail(it) || t('audit.document')}</a>{:else}{detail(it)}{/if}</td>
            <td class="ip">{it.ip ?? ''}</td>
          </tr>
        {:else}
          <tr><td colspan="5" class="empty">{loading ? t('common.loading') : t('journal.empty')}</td></tr>
        {/each}
      </tbody>
    </table>
  </div>
</section>
{#if items.length < total}
  <div class="row" style="margin-top:.8rem;justify-content:center">
    <button onclick={() => load(true)} disabled={loading}>{t('journal.more', { n: total - items.length })}</button>
  </div>
{/if}

<style>
  .filters { display: flex; gap: 0.8rem; align-items: flex-end; flex-wrap: wrap; }
  .when { white-space: nowrap; }
  .det { color: var(--encre-2); max-width: 36rem; }
  .ip { color: var(--encre-3); font-size: 0.86rem; white-space: nowrap; }
  tr.alert td:nth-child(3) { color: var(--ecart); font-weight: 600; }
</style>
