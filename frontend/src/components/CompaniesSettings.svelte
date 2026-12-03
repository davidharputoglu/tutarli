<!-- SPDX-License-Identifier: AGPL-3.0-or-later — Copyright (C) 2026 David HARPUTOGLU -->
<!-- Entreprises (administrateurs) : nom, SIRET et autres noms de chacune, ajout et retrait. Chaque entreprise a
     ses propres fournisseurs, prix, factures et réglages. -->
<script>
  import { onMount } from 'svelte';
  import { api } from '../lib/api.js';
  import { app, toast } from '../lib/store.svelte.js';
  import { switchCompany } from '../lib/company.js';
  import { t } from '../lib/i18n.svelte.js';
  import Modal from './Modal.svelte';

  const ACTS = ['batiment', 'commerce', 'particulier', 'autre'];
  let list = $state([]);
  let adding = $state(false);
  let draft = $state({ name: '', siret: '', aliases: '', activity: 'autre' });
  let removing = $state(null);
  let busy = $state(false);

  async function load() {
    list = (await api.get('/api/entreprises')).map((c) => ({ ...c, siret: c.siret ?? '', saved: true }));
  }
  onMount(load);

  const label = (c) => c.name || t('co.unnamed');

  async function refreshInfo() {
    try { app.info = { ...app.info, ...(await api.get('/api/info')) }; } catch {}
  }

  async function save(c) {
    try {
      const r = await api.put(`/api/entreprises/${c.id}`, { name: c.name, siret: c.siret, aliases: c.aliases });
      Object.assign(c, { ...r, siret: r.siret ?? '', saved: true });
      toast(t('co.saved', { name: label(r) }), 'ok');
      refreshInfo();
    } catch (e) {
      toast(e.message, 'error');
    }
  }

  async function create(ev) {
    ev.preventDefault();
    busy = true;
    try {
      const r = await api.post('/api/entreprises', draft);
      toast(t('co.created', { name: label(r) }), 'ok');
      draft = { name: '', siret: '', aliases: '', activity: 'autre' };
      adding = false;
      await load();
      refreshInfo();
    } catch (e) {
      toast(e.message, 'error');
    }
    busy = false;
  }

  async function remove() {
    const c = removing;
    busy = true;
    try {
      await api.del(`/api/entreprises/${c.id}`);
      toast(t('co.removed', { name: label(c) }), 'ok');
      removing = null;
      if (c.id === app.info?.company) return switchCompany(null);
      await load();
      refreshInfo();
    } catch (e) {
      toast(e.message, 'error');
    }
    busy = false;
  }
</script>

<ul class="companies">
  {#each list as c (c.id)}
    <li class:current={c.id === app.info?.company}>
      <div class="fields">
        <label class="field">{t('co.name')}
          <input bind:value={c.name} maxlength="120" oninput={() => (c.saved = false)} />
        </label>
        <label class="field">{t('co.siret')}
          <input bind:value={c.siret} inputmode="numeric" maxlength="20" oninput={() => (c.saved = false)} />
        </label>
        <label class="field wide">{t('co.aliases')}
          <input bind:value={c.aliases} maxlength="500" oninput={() => (c.saved = false)} />
        </label>
      </div>
      <div class="side">
        <span class="act">{t('act.' + c.activity)}</span>
        {#if c.id === app.info?.company}
          <span class="chip st-ok">{t('co.current')}</span>
        {:else}
          <button class="small" onclick={() => switchCompany(c.id, '#/parametres')}>{t('co.open')}</button>
        {/if}
        <button class="small primary" disabled={c.saved} onclick={() => save(c)}>{t('common.save')}</button>
        {#if c.id !== 1}
          <button class="small danger" onclick={() => (removing = c)}>{t('co.remove')}</button>
        {:else}
          <small class="muted">{t('co.main_note')}</small>
        {/if}
      </div>
    </li>
  {/each}
</ul>
<p class="muted">{t('co.aliases_help')}</p>

{#if adding}
  <form class="add" onsubmit={create}>
    <h3>{t('co.add')}</h3>
    <p class="muted">{t('co.add_help')}</p>
    <div class="fields">
      <label class="field">{t('co.name')}<input bind:value={draft.name} required maxlength="120" /></label>
      <label class="field">{t('co.siret')}<input bind:value={draft.siret} inputmode="numeric" maxlength="20" /></label>
      <label class="field">{t('co.activity')}
        <select bind:value={draft.activity}>
          {#each ACTS as a}<option value={a}>{t('act.' + a)}</option>{/each}
        </select>
      </label>
      <label class="field wide">{t('co.aliases')}<input bind:value={draft.aliases} maxlength="500" /></label>
    </div>
    <div class="row end">
      <button type="button" onclick={() => (adding = false)}>{t('common.cancel')}</button>
      <button class="primary" disabled={busy || !draft.name.trim()}>{t('co.create')}</button>
    </div>
  </form>
{:else}
  <div class="row"><button onclick={() => (adding = true)}>{t('co.add')}</button></div>
{/if}

{#if removing}
  <Modal title={t('co.remove')} onclose={() => (removing = null)}>
    <p>{t('co.confirm_remove', { name: label(removing) })}</p>
    <div class="row end">
      <button onclick={() => (removing = null)}>{t('common.cancel')}</button>
      <button class="danger" disabled={busy} onclick={remove}>{t('co.remove')}</button>
    </div>
  </Modal>
{/if}

<style>
  .companies { list-style: none; margin: 0.4rem 0 0.6rem; padding: 0; display: grid; gap: 0.6rem; }
  .companies li {
    display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 0.6rem 1rem; align-items: end;
    padding: 0.75rem 0.85rem; border: 1px solid var(--trait); border-radius: var(--r-m);
  }
  .companies li.current { border-color: var(--turquoise); box-shadow: inset 3px 0 0 var(--turquoise); }
  :global([dir='rtl']) .companies li.current { box-shadow: inset -3px 0 0 var(--turquoise); }
  .fields { display: grid; grid-template-columns: minmax(0, 1.2fr) minmax(0, 0.8fr); gap: 0.5rem 0.8rem; }
  .fields .wide { grid-column: 1 / -1; }
  .side { display: flex; flex-wrap: wrap; gap: 0.4rem; align-items: center; justify-content: flex-end; max-width: 16rem; }
  .act { color: var(--encre-3); font-size: 0.85rem; flex-basis: 100%; text-align: end; }
  .add { margin-top: 0.9rem; padding-top: 0.9rem; border-top: 1px solid var(--trait); }
  .add h3 { margin: 0 0 0.2rem; font-size: 1rem; }
  .add .fields { grid-template-columns: repeat(3, minmax(0, 1fr)); margin: 0.6rem 0; }
  @media (max-width: 760px) {
    .companies li { grid-template-columns: 1fr; }
    .fields, .add .fields { grid-template-columns: 1fr; }
    .side { justify-content: flex-start; max-width: none; }
    .act { text-align: start; }
  }
</style>
