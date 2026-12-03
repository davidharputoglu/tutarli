<!-- SPDX-License-Identifier: AGPL-3.0-or-later — Copyright (C) 2026 David HARPUTOGLU -->
<script>
  import StatusChip from './StatusChip.svelte';
  import { money, date, docType } from '../lib/format.js';
  import { go } from '../lib/store.svelte.js';
  import { t } from '../lib/i18n.svelte.js';
  let { docs, showChantier = true, showSupplier = true } = $props();
</script>

<div class="table-wrap">
  <table>
    <thead>
      <tr>
        <th>{t('col.document')}</th>
        <th>{t('col.date')}</th>
        {#if showSupplier}<th>{t('col.supplier')}</th>{/if}
        {#if showChantier}<th>{t('col.chantier')}</th>{/if}
        <th class="n">{t('col.amount')}</th>
        <th class="n">{t('col.overbilled')}</th>
        <th>{t('col.state')}</th>
      </tr>
    </thead>
    <tbody>
      {#each docs as d (d.id)}
        <tr class="clickable" onclick={() => go('/documents/' + d.id)}>
          <td>
            <a href={'#/documents/' + d.id} onclick={(e) => e.stopPropagation()}>{docType(d.doc_type)} {d.number ?? t('doc.no_number')}</a>
            {#if d.confidential}<span class="chip tag-private" title={t('access.private_help')}>{t('access.private')}</span>{/if}
            {#if d.claim_status}<span class="chip tag-claim">{t('claim.' + d.claim_status)}</span>{/if}
          </td>
          <td>{date(d.doc_date)}</td>
          {#if showSupplier}<td>{d.supplier_name ?? '—'}</td>{/if}
          {#if showChantier}<td>{d.chantier ?? '—'}</td>{/if}
          <td class="n">{money(d.summary.total_lines, d.currency)}</td>
          <td class="n">
            {#if d.summary.a_reclamer > 0}<span class="money-bad">{money(d.summary.a_reclamer, d.currency)}</span>{:else}<span class="muted">—</span>{/if}
          </td>
          <td><StatusChip status={d.summary.etat} etat /></td>
        </tr>
      {/each}
    </tbody>
  </table>
</div>
