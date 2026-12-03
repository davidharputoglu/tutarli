<!-- SPDX-License-Identifier: AGPL-3.0-or-later — Copyright (C) 2026 David HARPUTOGLU -->
<script>
  import { onMount } from 'svelte';
  import { api, qs, xlsx } from '../lib/api.js';
  import { app, toast, go, can } from '../lib/store.svelte.js';
  import { money, money4, date, parseNum, inputNum, CURRENCIES } from '../lib/format.js';
  import { t } from '../lib/i18n.svelte.js';
  import Modal from '../components/Modal.svelte';
  import ClaimModal from '../components/ClaimModal.svelte';

  let { id, onchange } = $props();
  let sup = $state(null);
  let items = $state([]);
  let total = $state(0);
  let q = $state('');
  let onlyConfirm = $state(false);
  let limit = $state(200);
  let editInfo = $state(null);
  let editItem = $state(null);
  let importing = $state(false);
  let importMode = $state('maj');
  let validFrom = $state('');
  let lastImport = $state(null);
  let fileInput;
  let timer;

  let toClaim = $state([]);        // factures avec des écarts, pas encore réclamées
  let claiming = $state(false);

  async function loadSup() {
    app.suppliers = await api.get('/api/suppliers');
    sup = app.suppliers.find((s) => String(s.id) === String(id)) ?? null;
    loadClaims();
  }
  async function loadClaims() {
    if (!can('claims.edit')) return;
    const docs = await api.get('/api/documents' + qs({ supplier_id: id, doc_type: 'facture' }));
    toClaim = docs.filter((d) => d.summary.a_reclamer > 0 && !['reclame', 'obtenu', 'abandonne'].includes(d.claim_status ?? ''));
  }
  const claimTotal = $derived.by(() => {
    const m = new Map();
    for (const d of toClaim) m.set(d.currency, (m.get(d.currency) ?? 0) + d.summary.a_reclamer);
    return [...m.entries()].map(([c, v]) => money(v, c)).join(' + ');
  });
  async function loadItems() {
    if (!can('prices.view')) return;
    const r = await api.get(`/api/suppliers/${id}/prices${qs({ q, limit, a_confirmer: onlyConfirm ? 'true' : '' })}`);
    items = r.items;
    total = r.total;
  }
  onMount(loadSup);
  $effect(() => {
    q; onlyConfirm; limit;
    clearTimeout(timer);
    timer = setTimeout(loadItems, 180);
  });
  const cur = $derived(sup?.currency || 'EUR');

  async function doImport(file) {
    if (!file) return;
    if (importMode === 'remplacer' && !confirm(t('sup.confirm_replace'))) return;
    importing = true;
    try {
      lastImport = await api.upload(`/api/suppliers/${id}/prices/import`, file, { mode: importMode, valid_from: validFrom });
      toast(t('sup.import_toast', { added: lastImport.ajoutes, updated: lastImport.mis_a_jour }), 'ok');
      await Promise.all([loadSup(), loadItems()]);
      onchange?.();
    } catch (e) {
      toast(e.message, 'error');
    }
    importing = false;
  }

  async function saveInfo() {
    await api.put(`/api/suppliers/${id}`, editInfo);
    editInfo = null;
    await loadSup();
    toast(t('sup.saved'), 'ok');
  }
  async function removeSupplier() {
    if (!confirm(t('sup.confirm_delete', { name: sup.name }))) return;
    await api.del(`/api/suppliers/${id}`);
    await loadSup();
    go('/fournisseurs');
  }
  async function saveItem() {
    const body = { reference: editItem.reference || null, designation: editItem.designation || null, unit: editItem.unit || null,
      price: parseNum(editItem.price), valid_from: editItem.valid_from || null, to_confirm: !!editItem.to_confirm };
    if (body.price === null) return toast(t('common.invalid_price'), 'error');
    if (editItem.id) await api.put(`/api/prices/${editItem.id}`, body);
    else await api.post(`/api/suppliers/${id}/prices`, body);
    editItem = null;
    await Promise.all([loadSup(), loadItems()]);
    onchange?.();
  }
  async function confirmItem(it) {
    await api.put(`/api/prices/${it.id}`, { ...it, to_confirm: false });
    await Promise.all([loadSup(), loadItems()]);
  }
  async function removeItem(it) {
    if (!confirm(t('sup.confirm_remove_item'))) return;
    await api.del(`/api/prices/${it.id}`);
    await Promise.all([loadSup(), loadItems()]);
    onchange?.();
  }
</script>

{#if sup}
  <div class="page-head">
    <div>
      <p style="margin:0 0 .2rem;font-size:.9rem"><a href="#/fournisseurs">{t('nav.suppliers')}</a></p>
      <h1>{sup.name}</h1>
      <p>
        {sup.siret ? t('sup.siret', { siret: sup.siret }) : t('sup.no_siret')}{t('sup.prices_in', { cur })}{sup.aliases ? t('sup.aliases', { aliases: sup.aliases }) : ''}.
        {t('sup.docs_checked', { n: sup.nb_documents })}
      </p>
    </div>
    {#if can('suppliers.edit')}
      <div class="row">
        <button onclick={() => (editInfo = { name: sup.name, siret: sup.siret ?? '', aliases: sup.aliases ?? '', notes: sup.notes ?? '', currency: sup.currency ?? 'EUR', email: sup.email ?? '', address: sup.address ?? '' })}>{t('common.edit')}</button>
      </div>
    {/if}
  </div>

  {#if toClaim.length}
    <section class="sheet pad claims">
      <div>
        <h2>{t('claimmail.sup_title')}</h2>
        <p class="muted-2">{t('claimmail.sup_help', { n: toClaim.length, total: claimTotal })}</p>
      </div>
      <button class="primary" onclick={() => (claiming = true)}>{t('claimmail.sup_button', { n: toClaim.length })}</button>
    </section>
  {/if}
  {#if claiming}
    <ClaimModal documents={toClaim.slice(0, 50).map((d) => d.id)} onclose={() => (claiming = false)} ondone={() => { loadClaims(); onchange?.(); }} />
  {/if}

  {#if !can('prices.view')}
    <section class="sheet"><div class="empty"><h3>{t('sup.no_price_access')}</h3><p>{t('sup.no_price_access_help')}</p></div></section>
  {/if}

  {#if can('prices.edit')}
  <section class="sheet pad import">
    <div>
      <h2>{t('sup.import_title')}</h2>
      <p class="muted-2">{t('sup.import_help')}</p>
    </div>
    <div class="import-opts">
      <label class="field">{t('sup.mode')}
        <select bind:value={importMode}>
          <option value="maj">{t('sup.mode_update')}</option>
          <option value="remplacer">{t('sup.mode_replace')}</option>
        </select>
      </label>
      <label class="field">{t('sup.valid_from')}
        <input type="date" bind:value={validFrom} />
      </label>
      <button class="primary" disabled={importing} onclick={() => fileInput.click()}>{importing ? t('sup.importing') : t('sup.choose_file')}</button>
      <input bind:this={fileInput} type="file" hidden accept=".xlsx,.xlsm,.xls,.csv,.pdf,.png,.jpg,.jpeg,.tif,.tiff" onchange={(e) => { doImport(e.target.files[0]); e.target.value = ''; }} />
    </div>
    {#if lastImport}
      <div class="notice info">
        {t('sup.import_result', { read: lastImport.lus, added: lastImport.ajoutes, updated: lastImport.mis_a_jour, same: lastImport.inchanges, n: lastImport.reverifies })}
        {#if lastImport.colonnes}<br /><small>{t('sup.columns', { cols: Object.values(lastImport.colonnes).join(', ') })}</small>{/if}
      </div>
    {/if}
  </section>
  {/if}

  {#if can('prices.view')}
  <div class="spread" style="margin:1.4rem 0 .6rem">
    <h2>{t('sup.price_list')} <span class="muted">({total})</span></h2>
    <div class="row">
      <input type="search" bind:value={q} placeholder={t('common.search_code_des')} />
      <label class="check"><input type="checkbox" bind:checked={onlyConfirm} /> {t('sup.to_confirm_filter', { n: sup.nb_a_confirmer })}</label>
      {#if can('prices.edit')}<button onclick={() => (editItem = { reference: '', designation: '', unit: '', price: '', valid_from: '' })}>{t('sup.add_item')}</button>{/if}
      {#if can('exports')}<a class="btn" href={xlsx(`/api/suppliers/${id}/prices.xlsx`)}>{t('common.export_excel')}</a>{/if}
    </div>
  </div>

  <section class="sheet" style="padding:.3rem .5rem">
    <div class="table-wrap">
      <table>
        <thead><tr><th>{t('col.code')}</th><th>{t('col.designation')}</th><th>{t('col.unit')}</th><th class="n">{t('col.net_price')}</th><th>{t('col.valid_from')}</th><th>{t('col.source')}</th><th></th></tr></thead>
        <tbody>
          {#each items as it (it.id)}
            <tr>
              <td style="white-space:nowrap">{it.reference ?? ''}</td>
              <td>{it.designation ?? ''}{#if it.to_confirm} <span class="chip st-a_verifier">{t('sup.to_confirm')}</span>{/if}</td>
              <td>{it.unit ?? ''}</td>
              <td class="n">{money4(it.price, cur)}</td>
              <td>{it.valid_from ? date(it.valid_from) : '—'}</td>
              <td><small>{it.source ?? ''}</small></td>
              <td class="n">
                {#if can('prices.edit')}
                  {#if it.to_confirm}<button class="link" onclick={() => confirmItem(it)}>{t('common.confirm')}</button>{/if}
                  <button class="link" onclick={() => (editItem = { ...it, price: inputNum(it.price) })}>{t('common.edit')}</button>
                  <button class="link" style="color:var(--ecart)" onclick={() => removeItem(it)}>{t('common.remove')}</button>
                {/if}
              </td>
            </tr>
          {:else}
            <tr><td colspan="7"><div class="empty"><h3>{q || onlyConfirm ? t('picker.none') : t('sup.empty_list')}</h3>{#if !q && !onlyConfirm}<p>{t('sup.empty_help')}</p>{/if}</div></td></tr>
          {/each}
        </tbody>
      </table>
    </div>
    {#if total > items.length}
      <div class="row" style="justify-content:center;padding:.6rem"><button onclick={() => (limit += 500)}>{t('sup.more', { shown: items.length, total })}</button></div>
    {/if}
  </section>
  {/if}

  {#if can('suppliers.edit')}
    <div class="row" style="margin-top:1.4rem"><button class="danger" onclick={removeSupplier}>{t('sup.delete')}</button></div>
  {/if}

  {#if editInfo}
    <Modal title={t('sup.edit_title')} onclose={() => (editInfo = null)}>
      <div style="display:grid;gap:.7rem">
        <label class="field">{t('sup.name')}<input bind:value={editInfo.name} /></label>
        <label class="field">{t('sup.siret_label')}<input bind:value={editInfo.siret} inputmode="numeric" /></label>
        <label class="field">{t('sup.aliases_label')}<input bind:value={editInfo.aliases} placeholder={t('sup.aliases_ph')} /></label>
        <label class="field">{t('sup.currency_label')}
          <select bind:value={editInfo.currency}>{#each CURRENCIES as c}<option value={c}>{c}</option>{/each}</select>
        </label>
        <label class="field">{t('sup.email')}<input type="email" bind:value={editInfo.email} placeholder={t('sup.email_ph')} autocapitalize="none" spellcheck="false" /></label>
        <label class="field">{t('sup.address')}<textarea rows="3" bind:value={editInfo.address} placeholder={t('sup.address_ph')}></textarea><small>{t('sup.address_help')}</small></label>
        <label class="field">{t('sup.notes')}<textarea rows="3" bind:value={editInfo.notes}></textarea></label>
      </div>
      <div class="row end" style="margin-top:1rem"><button onclick={() => (editInfo = null)}>{t('common.cancel')}</button><button class="primary" onclick={saveInfo}>{t('common.save')}</button></div>
    </Modal>
  {/if}

  {#if editItem}
    <Modal title={editItem.id ? t('sup.edit_item') : t('sup.add_item')} onclose={() => (editItem = null)}>
      <div class="fg">
        <label class="field">{t('col.code')}<input bind:value={editItem.reference} /></label>
        <label class="field">{t('col.unit')}<input bind:value={editItem.unit} placeholder={t('sup.unit_ph')} /></label>
        <label class="field wide">{t('col.designation')}<input bind:value={editItem.designation} /></label>
        <label class="field">{t('col.net_price')} ({cur})<input bind:value={editItem.price} inputmode="decimal" /></label>
        <label class="field">{t('sup.valid_from')}<input type="date" bind:value={editItem.valid_from} /></label>
      </div>
      <div class="row end" style="margin-top:1rem"><button onclick={() => (editItem = null)}>{t('common.cancel')}</button><button class="primary" onclick={saveItem}>{t('common.save')}</button></div>
    </Modal>
  {/if}
{:else}
  <div class="empty"><h3>{t('err.supplier_not_found')}</h3><a href="#/fournisseurs">{t('common.back_list')}</a></div>
{/if}

<style>
  .import { display: grid; gap: 0.8rem; }
  .import-opts { display: flex; gap: 0.8rem; align-items: flex-end; flex-wrap: wrap; }
  .fg { display: grid; grid-template-columns: 1fr 1fr; gap: 0.7rem; }
  .fg .wide { grid-column: 1 / -1; }
  .claims { display: flex; justify-content: space-between; align-items: center; gap: 1rem; flex-wrap: wrap; margin-bottom: 1rem; border-inline-start: 4px solid var(--ecart); }
  .claims h2 { margin: 0; }
  .claims p { margin: 0.2rem 0 0; }
</style>
