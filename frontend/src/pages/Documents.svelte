<!-- SPDX-License-Identifier: AGPL-3.0-or-later — Copyright (C) 2026 David HARPUTOGLU -->
<script>
  import { onMount } from 'svelte';
  import { api, qs, xlsx } from '../lib/api.js';
  import { app, can } from '../lib/store.svelte.js';
  import { ETATS, etatLabel } from '../lib/format.js';
  import { t } from '../lib/i18n.svelte.js';
  import DocTable from '../components/DocTable.svelte';
  import DropImport from '../components/DropImport.svelte';

  let { onchange } = $props();
  const initial = new URLSearchParams(location.hash.split('?')[1] || '');
  let docs = $state([]);
  let loaded = $state(false);
  let supplier = $state('');
  let etat = $state(initial.get('etat') || '');
  let type = $state(initial.get('type') || '');
  let q = $state('');
  let suivi = $state(initial.get('suivi') || '');
  let showImport = $state(false);
  let timer;

  async function load() {
    docs = await api.get('/api/documents' + qs({ supplier_id: supplier, etat, doc_type: type, q, suivi }));
    loaded = true;
  }
  $effect(() => {
    supplier; etat; type; q; suivi;
    clearTimeout(timer);
    timer = setTimeout(load, 150);
  });
  onMount(load);
</script>

<div class="page-head">
  <div>
    <h1>{t('docs.title')}</h1>
    <p>{t('docs.intro')}</p>
  </div>
  <div class="row">
    {#if can('exports')}<a class="btn" href={xlsx('/api/ecarts.xlsx', { supplier_id: supplier })}>{t('docs.export_diffs')}</a>{/if}
    {#if can('docs.import')}<button class="primary" onclick={() => (showImport = !showImport)}>{showImport ? t('docs.close_import') : t('docs.import')}</button>{/if}
  </div>
</div>

{#if showImport}
  <div style="margin-bottom:1.2rem"><DropImport compact ondone={() => { load(); onchange?.(); }} /></div>
{/if}

<div class="filters">
  <input type="search" bind:value={q} placeholder={t('docs.search')} />
  <select bind:value={supplier} aria-label={t('col.supplier')}>
    <option value="">{t('common.all_suppliers')}</option>
    {#each app.suppliers as s (s.id)}<option value={String(s.id)}>{s.name}</option>{/each}
  </select>
  <select bind:value={type} aria-label={t('col.type')}>
    <option value="">{t('docs.all_types')}</option>
    <option value="facture">{t('doctype.factures')}</option>
    <option value="avoir">{t('doctype.avoirs')}</option>
    <option value="devis">{t('doctype.devis_pl')}</option>
  </select>
  <select bind:value={etat} aria-label={t('col.state')}>
    <option value="">{t('docs.all_states')}</option>
    {#each ETATS as k}<option value={k}>{etatLabel(k)}</option>{/each}
  </select>
  {#if can('amounts.view')}
    <select bind:value={suivi} aria-label={t('follow.title')}>
      <option value="">{t('follow.all')}</option>
      <option value="en_cours">{t('follow.f_open')}</option>
      <option value="a_reclamer">{t('claim.a_reclamer')}</option>
      <option value="reclame">{t('claim.reclame')}</option>
      <option value="obtenu">{t('claim.obtenu')}</option>
      <option value="non_paye">{t('follow.f_unpaid')}</option>
    </select>
  {/if}
</div>

<section class="sheet" style="padding:.4rem .6rem">
  {#if docs.length}
    <DocTable {docs} />
  {:else if loaded}
    <div class="empty">
      <h3>{q || supplier || etat || type || suivi ? t('docs.none_filtered') : t('docs.none')}</h3>
      <p>{t('docs.none_help')}</p>
    </div>
  {/if}
</section>

<style>
  .filters { display: grid; grid-template-columns: 2fr repeat(auto-fit, minmax(150px, 1fr)); gap: 0.6rem; margin-bottom: 0.9rem; }
  @media (max-width: 800px) { .filters { grid-template-columns: 1fr 1fr; } }
</style>
