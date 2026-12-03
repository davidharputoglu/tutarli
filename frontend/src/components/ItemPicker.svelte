<!-- SPDX-License-Identifier: AGPL-3.0-or-later — Copyright (C) 2026 David HARPUTOGLU -->
<script>
  import Modal from './Modal.svelte';
  import { api, qs } from '../lib/api.js';
  import { money4 } from '../lib/format.js';
  import { t } from '../lib/i18n.svelte.js';

  let { supplierId, initial = '', currency = 'EUR', onpick, onclose } = $props();
  let q = $state(initial);
  let items = $state([]);
  let total = $state(0);
  let timer;

  async function search() {
    const r = await api.get(`/api/suppliers/${supplierId}/prices${qs({ q, limit: 60 })}`);
    items = r.items;
    total = r.total;
  }
  $effect(() => {
    q;
    clearTimeout(timer);
    timer = setTimeout(search, 200);
  });
</script>

<Modal title={t('picker.title')} {onclose} wide>
  <input type="search" bind:value={q} placeholder={t('common.search_code_des')} style="width:100%" />
  <p class="muted" style="margin:.5rem 0">{t('picker.found', { n: total })}</p>
  <div class="table-wrap" style="max-height:55vh;overflow:auto">
    <table>
      <thead><tr><th>{t('col.code')}</th><th>{t('col.designation')}</th><th>{t('col.unit')}</th><th class="n">{t('col.agreed')}</th><th></th></tr></thead>
      <tbody>
        {#each items as it (it.id)}
          <tr>
            <td>{it.reference ?? ''}</td>
            <td>{it.designation ?? ''}</td>
            <td>{it.unit ?? ''}</td>
            <td class="n">{money4(it.price, currency)}</td>
            <td class="n"><button class="small" onclick={() => onpick(it)}>{t('common.choose')}</button></td>
          </tr>
        {:else}
          <tr><td colspan="5" class="muted">{t('picker.none')}</td></tr>
        {/each}
      </tbody>
    </table>
  </div>
</Modal>
