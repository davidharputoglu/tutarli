<!-- SPDX-License-Identifier: AGPL-3.0-or-later — Copyright (C) 2026 David HARPUTOGLU -->
<!-- « Toutes les entreprises » : les chiffres de chaque entreprise du compte et leur total. Un clic ouvre l'entreprise. -->
<script>
  import { onMount } from 'svelte';
  import { api } from '../lib/api.js';
  import { switchCompany } from '../lib/company.js';
  import { moneyList } from '../lib/format.js';
  import { t } from '../lib/i18n.svelte.js';

  let data = $state(null);
  let error = $state('');
  onMount(async () => {
    try {
      data = await api.get('/api/entreprises/ensemble');
    } catch (e) {
      error = e.message;
    }
  });
  const name = (c) => c.name || t('co.unnamed');
  const hasClaims = (r) => r.par_devise.some((x) => x.a_reclamer > 0);
</script>

<div class="page-head">
  <div>
    <h1>{t('co.all')}</h1>
    <p>{t('co.all_intro')}</p>
  </div>
</div>

{#if error}
  <p class="money-bad">{error}</p>
{:else if data}
  <section class="sheet" style="padding:.4rem .6rem">
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th>{t('co.company')}</th>
            <th class="n">{t('co.col_documents')}</th>
            <th class="n">{t('col.overbilled')}</th>
            <th class="n">{t('co.col_missing')}</th>
            <th class="n">{t('co.col_check')}</th>
            <th class="n">{t('co.col_suppliers')}</th>
          </tr>
        </thead>
        <tbody>
          {#each data.entreprises as r (r.id)}
            <tr class="clickable" onclick={() => switchCompany(r.id)}>
              <td><button class="link" onclick={(e) => { e.stopPropagation(); switchCompany(r.id); }}>{name(r)}</button></td>
              <td class="n">{r.documents}</td>
              <td class="n">{#if hasClaims(r)}<span class="money-bad">{moneyList(r.par_devise, 'a_reclamer')}</span>{:else}<span class="muted">—</span>{/if}</td>
              <td class="n">{r.lignes_sans_prix || '—'}</td>
              <td class="n">{r.lignes_a_verifier || '—'}</td>
              <td class="n">{r.fournisseurs}</td>
            </tr>
          {/each}
        </tbody>
        <tfoot>
          <tr>
            <td><strong>{t('common.total')}</strong></td>
            <td class="n"><strong>{data.total.documents}</strong></td>
            <td class="n"><strong>{#if hasClaims(data.total)}<span class="money-bad">{moneyList(data.total.par_devise, 'a_reclamer')}</span>{:else}—{/if}</strong></td>
            <td class="n"><strong>{data.total.lignes_sans_prix || '—'}</strong></td>
            <td class="n"><strong>{data.total.lignes_a_verifier || '—'}</strong></td>
            <td class="n"><strong>{data.total.fournisseurs}</strong></td>
          </tr>
        </tfoot>
      </table>
    </div>
  </section>
  <p class="muted-2 note">{t('co.all_note')}</p>
{/if}

<style>
  tfoot td { border-top: 1.5px solid var(--trait-fort); }
  td .link { font-weight: 600; text-align: start; }
  .note { margin-top: 0.8rem; }
</style>
