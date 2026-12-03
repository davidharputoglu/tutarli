<!-- SPDX-License-Identifier: AGPL-3.0-or-later — Copyright (C) 2026 David HARPUTOGLU -->
<script>
  import { onMount } from 'svelte';
  import { api } from '../lib/api.js';
  import { can } from '../lib/store.svelte.js';
  import { moneyList } from '../lib/format.js';
  import { t, tparts } from '../lib/i18n.svelte.js';
  import DropImport from '../components/DropImport.svelte';
  import DocTable from '../components/DocTable.svelte';

  let { onchange } = $props();
  let d = $state(null);

  async function load() {
    d = await api.get('/api/dashboard');
    onchange?.();
  }
  onMount(load);
  const over = $derived(d ? tparts('dash.overbilled', { n: d.factures }, 'amount') : ['', '']);
  const start = $derived(tparts('dash.start', {}, 'link'));
</script>

<div class="stack">
  {#if d}
    {#if d.documents === 0}
      <section class="verdict">
        <h1>{t('dash.empty_title')}</h1>
        <p class="steps">
          {#if d.fournisseurs === 0 || d.articles_en_liste === 0}
            {start[0]}<a href="#/fournisseurs">{t('dash.start_link')}</a>{start[1]}
          {:else}
            {t('dash.ready')}
          {/if}
        </p>
      </section>
    {:else}
      <section class="verdict">
        <h1>
          {#if !can('amounts.view')}
            {t('dash.docs_seen', { n: d.documents })}
          {:else if d.a_reclamer > 0}
            {over[0]}<span class="amount bad">{moneyList(d.par_devise, 'a_reclamer')}</span>{over[1]}
          {:else}
            {t('dash.no_overbilling', { n: d.factures })}
          {/if}
        </h1>
        <ul class="facts">
          {#if d.documents_avec_ecarts > 0}<li><a href="#/documents?etat=ecarts">{t('dash.docs_with_diffs', { n: d.documents_avec_ecarts })}</a></li>{/if}
          {#if d.lignes_sans_prix > 0}<li><a href="#/manquants">{t('dash.lines_missing', { n: d.lignes_sans_prix })}</a></li>{/if}
          {#if d.lignes_a_verifier > 0}<li>{t('dash.lines_check', { n: d.lignes_a_verifier })}</li>{/if}
          {#if d.en_votre_faveur > 0}<li>{t('dash.in_favor', { amount: moneyList(d.par_devise, 'en_votre_faveur') })}</li>{/if}
          <li class="muted">{t('dash.counts', { items: d.articles_en_liste, n: d.fournisseurs })}</li>
        </ul>
      </section>
    {/if}
  {/if}

  {#if can('docs.import')}<DropImport ondone={load} />{/if}

  {#if d && d.documents > 0}
    <div class="two">
      <section class="sheet">
        <div class="sec-head"><h2>{t('dash.latest')}</h2><a href="#/documents">{t('common.see_all')}</a></div>
        <DocTable docs={d.derniers} showChantier={false} />
      </section>
      <section class="sheet">
        <div class="sec-head"><h2>{t('dash.by_chantier')}</h2><a href="#/chantiers">{t('common.see_all')}</a></div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>{t('col.chantier')}</th><th class="n">{t('col.purchases')}</th><th class="n">{t('col.overbilled')}</th></tr></thead>
            <tbody>
              {#each d.chantiers as c}
                <tr class="clickable" onclick={() => (location.hash = '#/chantiers/' + encodeURIComponent(c.chantier_norm || '_'))}>
                  <td>{c.chantier_norm ? c.chantier : t('chantier.none')}</td>
                  <td class="n">{moneyList(c.par_devise, 'total_achats_ht')}</td>
                  <td class="n">{#if c.a_reclamer > 0}<span class="money-bad">{moneyList(c.par_devise, 'a_reclamer')}</span>{:else}<span class="muted">—</span>{/if}</td>
                </tr>
              {/each}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  {/if}
</div>

<style>
  .verdict { padding: 0.4rem 0 0.2rem; max-width: 900px; }
  .verdict h1 { font-size: clamp(1.7rem, 3.2vw, 2.55rem); font-weight: 600; line-height: 1.2; }
  .amount { font-weight: 700; white-space: nowrap; }
  .amount.bad { color: var(--ecart); box-shadow: inset 0 -0.18em 0 var(--ecart-voile); }
  .steps { margin-top: 0.7rem; font-size: 1.08rem; color: var(--encre-2); }
  .facts { list-style: none; padding: 0; margin: 0.8rem 0 0; display: flex; flex-wrap: wrap; gap: 0.35rem 1.4rem; color: var(--encre-2); }
  .two { display: grid; grid-template-columns: 1.4fr 1fr; gap: 1.1rem; align-items: start; }
  .two .sheet { padding: 0.9rem 1rem 0.6rem; }
  .sec-head { display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 0.4rem; }
  @media (max-width: 1100px) { .two { grid-template-columns: 1fr; } }
</style>
