<!-- SPDX-License-Identifier: AGPL-3.0-or-later — Copyright (C) 2026 David HARPUTOGLU -->
<script>
  import { onMount } from 'svelte';
  import { api, qs, xlsx } from '../lib/api.js';
  import { toast, go, can } from '../lib/store.svelte.js';
  import { money, moneyList, num } from '../lib/format.js';
  import { t } from '../lib/i18n.svelte.js';
  import DocTable from '../components/DocTable.svelte';
  import Modal from '../components/Modal.svelte';

  let { norm } = $props();
  let r = $state(null);
  let others = $state([]);
  let renaming = $state(null);
  let tab = $state('materiaux');
  let q = $state('');

  async function load() {
    r = await api.get('/api/chantiers/recap' + qs({ norm }));
  }
  onMount(async () => {
    await load();
    others = (await api.get('/api/chantiers')).filter((c) => c.chantier_norm && c.chantier_norm !== norm);
  });

  async function rename() {
    const res = await api.post('/api/chantiers/rename', { from_norm: norm, to: renaming });
    toast(t('chantier.renamed', { n: res.modifies, name: renaming }), 'ok');
    renaming = null;
    go('/chantiers/' + encodeURIComponent(res.chantier_norm));
  }
  function barWidth(f) {
    const tot = r.par_devise.find((x) => x.devise === f.devise)?.total_achats_ht || 0;
    return tot > 0 ? Math.max(2, (f.montant_ht / tot) * 100) : 0;
  }
  const articles = $derived(r ? (q ? r.articles.filter((a) => `${a.reference ?? ''} ${a.designation ?? ''}`.toLocaleLowerCase().includes(q.toLocaleLowerCase())) : r.articles) : []);
  const title = $derived(r ? (norm ? r.chantier : t('chantier.none')) : '');
</script>

{#if r}
  <div class="page-head">
    <div>
      <p style="margin:0 0 .2rem;font-size:.9rem"><a href="#/chantiers">{t('nav.chantiers')}</a></p>
      <h1>{title}</h1>
      <p>{t('chantier.counts', { n: r.documents.length, quotes: r.devis.length, suppliers: r.fournisseurs.length })}</p>
    </div>
    <div class="row">
      {#if norm && can('chantiers.edit')}<button onclick={() => (renaming = r.chantier)}>{t('chantier.rename')}</button>{/if}
      {#if can('exports')}<a class="btn primary" href={xlsx('/api/chantiers/recap.xlsx', { norm })}>{t('chantier.export')}</a>{/if}
    </div>
  </div>

  <section class="totals sheet pad">
    <div><span class="lbl">{t('chantier.purchases')}</span><span class="val">{moneyList(r.par_devise, 'total_achats_ht')}</span></div>
    <div><span class="lbl">{t('chantier.to_claim')}</span><span class="val" class:money-bad={r.a_reclamer > 0}>{moneyList(r.par_devise, 'a_reclamer')}</span></div>
    <div><span class="lbl">{t('chantier.in_favor')}</span><span class="val">{moneyList(r.par_devise, 'en_votre_faveur')}</span></div>
    <div class="suppliers">
      {#each r.fournisseurs as f}
        <div class="bar-row">
          <span>{f.fournisseur}</span>
          <span class="bar"><span style="width:{barWidth(f)}%"></span></span>
          <span class="n">{money(f.montant_ht, f.devise)}</span>
        </div>
      {/each}
    </div>
  </section>

  <div class="spread" style="margin:1.4rem 0 .6rem">
    <div class="tabs" role="tablist">
      <button role="tab" aria-selected={tab === 'materiaux'} class:on={tab === 'materiaux'} onclick={() => (tab = 'materiaux')}>{t('chantier.tab_materials')} <span>{r.articles.length}</span></button>
      <button role="tab" aria-selected={tab === 'documents'} class:on={tab === 'documents'} onclick={() => (tab = 'documents')}>{t('chantier.tab_docs')} <span>{r.documents.length}</span></button>
      {#if r.devis.length}<button role="tab" aria-selected={tab === 'devis'} class:on={tab === 'devis'} onclick={() => (tab = 'devis')}>{t('doctype.devis_pl')} <span>{r.devis.length}</span></button>{/if}
    </div>
    {#if tab === 'materiaux'}<input type="search" bind:value={q} placeholder={t('chantier.search_material')} />{/if}
  </div>

  <section class="sheet" style="padding:.3rem .5rem">
    {#if tab === 'materiaux'}
      <div class="table-wrap">
        <table>
          <thead><tr><th>{t('col.supplier')}</th><th>{t('col.code')}</th><th>{t('col.designation')}</th><th>{t('col.unit')}</th><th class="n">{t('col.qty_long')}</th><th class="n">{t('col.amount')}</th></tr></thead>
          <tbody>
            {#each articles as a}
              <tr><td>{a.fournisseur}</td><td>{a.reference ?? ''}</td><td>{a.designation ?? ''}</td><td>{a.unite ?? ''}</td><td class="n">{num(a.quantite)}</td><td class="n">{money(a.montant_ht, a.devise)}</td></tr>
            {:else}
              <tr><td colspan="6" class="empty">{t('chantier.no_material')}</td></tr>
            {/each}
          </tbody>
        </table>
      </div>
    {:else if tab === 'documents'}
      <DocTable docs={r.documents} showChantier={false} />
    {:else}
      {#if r.devis.length >= 2 && can('amounts.view')}
        <div class="row end" style="padding:.5rem .4rem .2rem">
          <a class="btn" href={'#/comparer?devis=' + r.devis.slice(0, 8).map((d) => d.id).join(',')}>{t('cmp.compare_site_quotes')}</a>
        </div>
      {/if}
      <DocTable docs={r.devis} showChantier={false} />
    {/if}
  </section>

  {#if renaming !== null}
    <Modal title={t('chantier.rename')} onclose={() => (renaming = null)}>
      <p class="muted-2">{t('chantier.rename_help', { name: r.chantier })}</p>
      <input list="chantiers-list" bind:value={renaming} style="width:100%" />
      <datalist id="chantiers-list">{#each others as o}<option value={o.chantier}></option>{/each}</datalist>
      <div class="row end" style="margin-top:1rem"><button onclick={() => (renaming = null)}>{t('common.cancel')}</button><button class="primary" disabled={!renaming?.trim()} onclick={rename}>{t('common.save')}</button></div>
    </Modal>
  {/if}
{/if}

<style>
  .totals { display: grid; grid-template-columns: repeat(3, auto) 1fr; gap: 1.2rem 2.4rem; align-items: start; }
  .totals > div:not(.suppliers) { display: flex; flex-direction: column; }
  .lbl { font-size: 0.85rem; color: var(--encre-3); }
  .val { font-family: var(--f-titre); font-weight: 700; font-size: 1.7rem; }
  .suppliers { display: grid; gap: 0.35rem; min-width: 260px; }
  .bar-row { display: grid; grid-template-columns: minmax(110px, 1fr) 2fr auto; gap: 0.6rem; align-items: center; font-size: 0.92rem; }
  .bar { height: 10px; background: var(--calque); border-radius: 2px; overflow: hidden; }
  .bar span { display: block; height: 100%; background: var(--turquoise); }
  .n { text-align: end; white-space: nowrap; }
  .tabs { display: flex; flex-wrap: wrap; gap: 0.3rem; }
  .tabs button { font-weight: 500; }
  .tabs button span { color: var(--encre-3); font-weight: 600; }
  .tabs button.on { background: var(--encre); color: var(--feuille); border-color: var(--encre); }
  .tabs button.on span { color: inherit; opacity: 0.75; }
  @media (max-width: 900px) { .totals { grid-template-columns: 1fr 1fr; } .suppliers { grid-column: 1 / -1; } }
</style>
