<!-- SPDX-License-Identifier: AGPL-3.0-or-later — Copyright (C) 2026 David HARPUTOGLU -->
<script>
  import { onMount } from 'svelte';
  import { api } from '../lib/api.js';
  import { go } from '../lib/store.svelte.js';
  import { moneyList, date } from '../lib/format.js';
  import { t } from '../lib/i18n.svelte.js';

  let list = $state([]);
  let loaded = $state(false);
  let q = $state('');
  onMount(async () => {
    list = await api.get('/api/chantiers');
    loaded = true;
  });
  const label = (c) => (c.chantier_norm ? c.chantier : t('chantier.none'));
  const shown = $derived(q ? list.filter((c) => label(c).toLocaleLowerCase().includes(q.toLocaleLowerCase())) : list);
  const totals = $derived.by(() => {
    const acc = {};
    for (const c of list) for (const x of c.par_devise) acc[x.devise] = (acc[x.devise] || 0) + x.total_achats_ht;
    return Object.entries(acc).map(([devise, total_achats_ht]) => ({ devise, total_achats_ht }));
  });
</script>

<div class="page-head">
  <div>
    <h1>{t('nav.chantiers')}</h1>
    <p>{t('chantiers.intro')}</p>
  </div>
  <input type="search" bind:value={q} placeholder={t('chantiers.search')} />
</div>

<section class="sheet" style="padding:.4rem .6rem">
  {#if shown.length}
    <div class="table-wrap">
      <table>
        <thead><tr><th>{t('col.chantier')}</th><th class="n">{t('chantiers.invoices')}</th><th class="n">{t('doctype.devis_pl')}</th><th class="n">{t('col.purchases')}</th><th class="n">{t('col.overbilled')}</th><th>{t('chantiers.last')}</th></tr></thead>
        <tbody>
          {#each shown as c (c.chantier_norm)}
            <tr class="clickable" onclick={() => go('/chantiers/' + encodeURIComponent(c.chantier_norm || '_'))}>
              <td><a href={'#/chantiers/' + encodeURIComponent(c.chantier_norm || '_')} onclick={(e) => e.stopPropagation()} class:muted={!c.chantier_norm}>{label(c)}</a></td>
              <td class="n">{c.factures}</td>
              <td class="n">{c.devis || '—'}</td>
              <td class="n">{moneyList(c.par_devise, 'total_achats_ht')}</td>
              <td class="n">{#if c.a_reclamer > 0}<span class="money-bad">{moneyList(c.par_devise, 'a_reclamer')}</span>{:else}<span class="muted">—</span>{/if}</td>
              <td>{date(c.derniere_date)}</td>
            </tr>
          {/each}
        </tbody>
        <tfoot><tr><td><strong>{t('common.total')}</strong></td><td></td><td></td><td class="n"><strong>{moneyList(totals, 'total_achats_ht')}</strong></td><td></td><td></td></tr></tfoot>
      </table>
    </div>
  {:else if loaded}
    <div class="empty"><h3>{t('chantiers.none')}</h3><p>{t('chantiers.none_help')}</p></div>
  {/if}
</section>

<style>
  tfoot td { border-top: 1.5px solid var(--trait-fort); }
</style>
