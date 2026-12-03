<!-- SPDX-License-Identifier: AGPL-3.0-or-later — Copyright (C) 2026 David HARPUTOGLU -->
<script>
  import { onMount } from 'svelte';
  import { api } from '../lib/api.js';
  import { app, toast, go, can } from '../lib/store.svelte.js';
  import { CURRENCIES } from '../lib/format.js';
  import { t } from '../lib/i18n.svelte.js';
  import Modal from '../components/Modal.svelte';

  let creating = $state(null);

  async function load() {
    app.suppliers = await api.get('/api/suppliers');
  }
  onMount(load);

  async function create() {
    if (!creating.name.trim()) return toast(t('err.name_required'), 'error');
    const s = await api.post('/api/suppliers', creating);
    creating = null;
    await load();
    toast(t('sups.created', { name: s.name }), 'ok');
    go('/fournisseurs/' + s.id);
  }
  const blank = () => ({ name: '', siret: '', aliases: '', currency: 'EUR' });
</script>

<div class="page-head">
  <div>
    <h1>{t('nav.suppliers')}</h1>
    <p>{t('sups.intro')}</p>
  </div>
  {#if can('suppliers.edit')}<button class="primary" onclick={() => (creating = blank())}>{t('sups.new')}</button>{/if}
</div>

<section class="sheet" style="padding:.4rem .6rem">
  {#if app.suppliers.length}
    <div class="table-wrap">
      <table>
        <thead><tr><th>{t('col.supplier')}</th><th>{t('col.currency')}</th><th>SIRET</th><th class="n">{t('sups.items')}</th><th class="n">{t('sup.to_confirm')}</th><th class="n">{t('col.documents')}</th></tr></thead>
        <tbody>
          {#each app.suppliers as s (s.id)}
            <tr class="clickable" onclick={() => go('/fournisseurs/' + s.id)}>
              <td><a href={'#/fournisseurs/' + s.id} onclick={(e) => e.stopPropagation()}>{s.name}</a></td>
              <td>{s.currency || 'EUR'}</td>
              <td>{s.siret ?? '—'}</td>
              <td class="n">{s.nb_prix}{#if !s.nb_prix} <span class="chip st-manquant">{t('sups.empty_list')}</span>{/if}</td>
              <td class="n">{s.nb_a_confirmer || '—'}</td>
              <td class="n">{s.nb_documents}</td>
            </tr>
          {/each}
        </tbody>
      </table>
    </div>
  {:else}
    <div class="empty">
      <h3>{t('sups.none')}</h3>
      {#if can('suppliers.edit')}
        <p>{t('sups.none_help')}</p>
        <button class="primary" onclick={() => (creating = blank())}>{t('sups.new')}</button>
      {/if}
    </div>
  {/if}
</section>

{#if creating}
  <Modal title={t('sups.new')} onclose={() => (creating = null)}>
    <div style="display:grid;gap:.7rem">
      <label class="field">{t('sup.name')}<input bind:value={creating.name} placeholder={t('sups.name_ph')} /></label>
      <label class="field">{t('sups.siret_opt')}<input bind:value={creating.siret} inputmode="numeric" /></label>
      <label class="field">{t('sups.aliases_opt')}<input bind:value={creating.aliases} placeholder={t('sup.aliases_ph')} /></label>
      <label class="field">{t('sup.currency_label')}
        <select bind:value={creating.currency}>{#each CURRENCIES as c}<option value={c}>{c}</option>{/each}</select>
      </label>
    </div>
    <div class="row end" style="margin-top:1rem"><button onclick={() => (creating = null)}>{t('common.cancel')}</button><button class="primary" onclick={create}>{t('sups.create')}</button></div>
  </Modal>
{/if}
