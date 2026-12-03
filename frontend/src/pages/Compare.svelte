<!-- SPDX-License-Identifier: AGPL-3.0-or-later — Copyright (C) 2026 David HARPUTOGLU -->
<script>
  import { onMount } from 'svelte';
  import { api, qs, xlsx } from '../lib/api.js';
  import { can, toast } from '../lib/store.svelte.js';
  import { money, money4, num, date } from '../lib/format.js';
  import { t } from '../lib/i18n.svelte.js';

  // #/comparer?devis=12,14 : devis déjà cochés (depuis un devis ou un chantier)
  const hashParams = new URLSearchParams(location.hash.split('?')[1] || '');
  const canPrices = can('prices.view');
  const canQuotes = can('docs.view') && can('amounts.view');
  let tab = $state(hashParams.get('devis') || !canPrices ? 'devis' : 'prix');

  // ---------------------------------------------------------------- prix des fournisseurs
  let q = $state('');
  let res = $state(null);
  let searching = $state(false);
  let timer;
  async function search() {
    clearTimeout(timer);
    const query = q.trim();
    if (!query) { res = null; return; }
    searching = true;
    try {
      res = await api.get('/api/comparer/prix' + qs({ q: query }));
    } catch (e) { toast(e.message, 'error'); }
    searching = false;
  }
  function onInput() {
    clearTimeout(timer);
    timer = setTimeout(search, 300);
  }
  const unitLabel = (g) => g.unit || t('cmp.no_unit');

  // ---------------------------------------------------------------- devis côte à côte
  let quotes = $state([]);
  let picked = $state(new Set((hashParams.get('devis') || '').split(',').filter(Boolean).map(Number)));
  let chantier = $state(hashParams.get('chantier') ?? '');
  let filter = $state('');
  let cmp = $state(null);
  let comparing = $state(false);

  onMount(async () => {
    if (!canQuotes) return;
    quotes = await api.get('/api/documents' + qs({ doc_type: 'devis' }));
    if (chantier === '' && picked.size) {
      const first = quotes.find((d) => picked.has(d.id));
      if (first) chantier = first.chantier_norm ?? '';
    }
    if (picked.size >= 2) compareNow();
  });
  const chantiers = $derived.by(() => {
    const m = new Map();
    for (const d of quotes) if (!m.has(d.chantier_norm ?? '')) m.set(d.chantier_norm ?? '', d.chantier || t('chantier.none'));
    return [...m.entries()].sort((a, b) => a[1].localeCompare(b[1]));
  });
  const shown = $derived(quotes.filter((d) =>
    (chantier === '' || (d.chantier_norm ?? '') === chantier || picked.has(d.id)) &&
    (!filter || `${d.supplier_name ?? ''} ${d.number ?? ''} ${d.chantier ?? ''}`.toLocaleLowerCase().includes(filter.toLocaleLowerCase()))));
  function toggle(id) {
    const s = new Set(picked);
    s.has(id) ? s.delete(id) : s.size < 8 && s.add(id);
    picked = s;
  }
  const ids = $derived([...picked].join(','));
  async function compareNow() {
    comparing = true;
    try {
      cmp = await api.get('/api/comparer/devis' + qs({ ids }));
      history.replaceState(null, '', '#/comparer' + qs({ devis: ids }));
    } catch (e) { toast(e.message, 'error'); }
    comparing = false;
  }
  const cur = $derived(cmp?.currency || cmp?.documents[0]?.currency || 'EUR');
  const docName = (d) => d.supplier_name || t('common.unknown_supplier');
  const bestDoc = $derived(cmp?.documents.find((d) => d.id === cmp.best_single));
</script>

<div class="page-head">
  <div>
    <h1>{t('cmp.title')}</h1>
    <p>{t('cmp.intro')}</p>
  </div>
</div>

{#if canPrices && canQuotes}
  <div class="tabs" role="tablist">
    <button role="tab" aria-selected={tab === 'prix'} class:on={tab === 'prix'} onclick={() => (tab = 'prix')}>{t('cmp.tab_prices')}</button>
    <button role="tab" aria-selected={tab === 'devis'} class:on={tab === 'devis'} onclick={() => (tab = 'devis')}>{t('cmp.tab_quotes')}</button>
  </div>
{/if}

{#if tab === 'prix' && canPrices}
  <section class="sheet pad search">
    <form class="row" onsubmit={(e) => { e.preventDefault(); search(); }}>
      <label class="grow">
        <span class="sr">{t('cmp.search_label')}</span>
        <!-- svelte-ignore a11y_autofocus -->
        <input type="search" autofocus bind:value={q} oninput={onInput} placeholder={t('cmp.search_ph')} />
      </label>
      <button class="primary" disabled={!q.trim() || searching}>{t('cmp.search')}</button>
    </form>
    <p class="muted-2 hint">{t('cmp.search_help')}</p>
  </section>

  {#if res && !res.offers.length}
    <section class="sheet"><div class="empty"><h3>{t('cmp.no_offer', { q: res.query })}</h3><p>{t('cmp.no_offer_help')}</p></div></section>
  {/if}

  {#if res}
    {#each res.groups as g (g.unit_norm + g.currency)}
      <section class="sheet group">
        <div class="group-head">
          <h2>{t('cmp.price_per', { unit: unitLabel(g) })}</h2>
          {#if g.spec}<p class="muted-2">{t('cmp.same_numbers', { spec: g.spec })}</p>{/if}
          {#if g.suppliers > 1}
            <p class="muted-2">{t('cmp.best_at', { price: money4(g.best_price, g.currency), n: g.suppliers })}</p>
          {:else}
            <p class="muted-2">{t('cmp.single_supplier')}</p>
          {/if}
        </div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>{t('col.supplier')}</th><th>{t('col.code')}</th><th>{t('col.designation')}</th><th class="n">{t('col.agreed')}</th><th class="n">{t('cmp.vs_best')}</th></tr></thead>
            <tbody>
              {#each g.offers as o (o.item_id)}
                <tr class:best={o.best && g.suppliers > 1}>
                  <td><a href={'#/fournisseurs/' + o.supplier_id}>{o.supplier_name}</a></td>
                  <td class="code">{o.reference ?? '—'}</td>
                  <td>
                    {o.designation ?? ''}
                    {#if o.to_confirm}<span class="chip st-manquant" title={t('cmp.to_confirm_help')}>{t('cmp.to_confirm')}</span>{/if}
                    {#if o.valid_from}<small class="muted">{t('cmp.since', { date: date(o.valid_from) })}</small>{/if}
                  </td>
                  <td class="n price">{money4(o.price, o.currency)}</td>
                  <td class="n">
                    {#if g.suppliers < 2}<span class="muted">—</span>
                    {:else if o.best}<span class="chip st-ok"><span class="mk" aria-hidden="true">✓</span>{t('cmp.cheapest')}</span>
                    {:else}<span class="money-bad">+{money4(o.diff, o.currency)}</span> <small class="muted">+{num(o.diff_pct)} %</small>{/if}
                  </td>
                </tr>
              {/each}
            </tbody>
          </table>
        </div>
      </section>
    {/each}
  {/if}
{/if}

{#if tab === 'devis' && canQuotes}
  <section class="sheet pad">
    <div class="spread">
      <div class="row">
        <select bind:value={chantier} aria-label={t('col.chantier')}>
          <option value="">{t('cmp.all_chantiers')}</option>
          {#each chantiers as [norm, name] (norm)}<option value={norm}>{name}</option>{/each}
        </select>
        <input type="search" bind:value={filter} placeholder={t('cmp.filter_ph')} aria-label={t('cmp.filter_ph')} />
      </div>
      <div class="row">
        <span class="muted-2">{t('cmp.picked', { n: picked.size })}</span>
        <button class="primary" disabled={picked.size < 2 || comparing} onclick={compareNow}>{t('cmp.compare_n', { n: picked.size })}</button>
      </div>
    </div>
    {#if !quotes.length}
      <div class="empty"><h3>{t('cmp.no_quotes')}</h3><p>{t('cmp.no_quotes_help')}</p></div>
    {:else}
      <div class="table-wrap pick">
        <table>
          <thead><tr><th></th><th>{t('col.supplier')}</th><th>{t('col.document')}</th><th>{t('col.date')}</th><th>{t('col.chantier')}</th><th class="n">{t('col.amount')}</th></tr></thead>
          <tbody>
            {#each shown as d (d.id)}
              <tr class="clickable" class:on={picked.has(d.id)} onclick={() => toggle(d.id)}>
                <td><input type="checkbox" checked={picked.has(d.id)} onclick={(e) => e.stopPropagation()} onchange={() => toggle(d.id)} aria-label={t('cmp.pick', { name: `${docName(d)} ${d.number ?? ''}` })} /></td>
                <td>{docName(d)}</td>
                <td>{d.number ?? '—'}</td>
                <td>{date(d.doc_date)}</td>
                <td>{d.chantier || t('chantier.none')}</td>
                <td class="n">{money(d.summary.total_lines, d.currency)}</td>
              </tr>
            {/each}
          </tbody>
        </table>
      </div>
    {/if}
  </section>

  {#if cmp}
    <section class="sheet pad verdict">
      {#if cmp.currencies_differ}
        <p class="notice">{t('cmp.currencies_differ')}</p>
      {:else}
        <div class="figures">
          {#if cmp.basket_total !== null}
            <div><span class="lbl">{t('cmp.basket')}</span><span class="val">{money(cmp.basket_total, cur)}</span><small class="muted-2">{t('cmp.basket_help')}</small></div>
          {/if}
          {#if bestDoc}
            <div><span class="lbl">{t('cmp.best_quote')}</span><span class="val">{money(bestDoc.total_ref, cur)}</span><small class="muted-2">{docName(bestDoc)} {bestDoc.number ?? ''}</small></div>
          {:else}
            <div><span class="lbl">{t('cmp.best_quote')}</span><span class="val muted">—</span><small class="muted-2">{t('cmp.no_complete')}</small></div>
          {/if}
          {#if cmp.saving > 0}
            <div><span class="lbl">{t('cmp.saving')}</span><span class="val money-good">{money(cmp.saving, cur)}</span><small class="muted-2">{t('cmp.saving_help')}</small></div>
          {/if}
        </div>
      {/if}
      {#if cmp.quantities_differ}<p class="notice info">{t('cmp.quantities_differ')}</p>{/if}
      {#if can('exports')}
        <div class="row end"><a class="btn" href={xlsx('/api/comparer/devis.xlsx', { ids })}>{t('cmp.export')}</a></div>
      {/if}
    </section>

    <section class="sheet">
      <div class="table-wrap">
        <table class="grid">
          <thead>
            <tr>
              <th>{t('cmp.article')}</th>
              <th class="n">{t('col.qty')}</th>
              {#each cmp.documents as d (d.id)}
                <th class="n doc"><a href={'#/documents/' + d.id}>{docName(d)}</a><small>{d.number ?? ''} · {date(d.date)}</small></th>
              {/each}
            </tr>
          </thead>
          <tbody>
            {#each cmp.groups as g, i (i)}
              <tr>
                <td>
                  {g.designation ?? ''}
                  {#if g.reference}<small class="muted code">{g.reference}</small>{/if}
                  {#if g.units_differ}<small class="muted-2 warn">{t('cmp.units_differ')}</small>{/if}
                </td>
                <td class="n">{num(g.quantity)}</td>
                {#each cmp.documents as d (d.id)}
                  {@const c = g.cells[String(d.id)]}
                  <td class="n cell" class:best={c?.best}>
                    {#if !c}<span class="muted">{t('cmp.absent')}</span>
                    {:else}
                      <span class="price">{money4(c.price, d.currency)}</span>
                      {#if c.unit}<small class="muted"> / {c.unit}</small>{/if}
                      {#if c.best}<small class="mark">{t('cmp.cheapest')}</small>
                      {:else if c.diff > 0}<small class="money-bad">+{money4(c.diff, d.currency)} (+{num(c.diff_pct)} %)</small>{/if}
                      {#if c.status === 'ecart'}<small class="money-bad" title={t('cmp.above_agreed_help')}>{t('cmp.above_agreed')}</small>{/if}
                    {/if}
                  </td>
                {/each}
              </tr>
            {/each}
          </tbody>
          <tfoot>
            <tr><th colspan="2">{t('cmp.total_quote')}</th>{#each cmp.documents as d (d.id)}<td class="n"><strong>{money(d.total, d.currency)}</strong></td>{/each}</tr>
            {#if cmp.quantities_differ}
              <tr><th colspan="2">{t('cmp.total_same_qty')}</th>{#each cmp.documents as d (d.id)}<td class="n">{money(d.total_ref, d.currency)}</td>{/each}</tr>
            {/if}
            <tr><th colspan="2">{t('cmp.best_lines')}</th>{#each cmp.documents as d (d.id)}<td class="n">{t('cmp.n_of', { n: d.best_lines, total: d.lines })}</td>{/each}</tr>
            <tr><th colspan="2">{t('cmp.missing_items')}</th>{#each cmp.documents as d (d.id)}<td class="n" class:money-bad={d.missing > 0}>{d.missing || '—'}</td>{/each}</tr>
          </tfoot>
        </table>
      </div>
    </section>
  {/if}
{/if}

<style>
  .tabs { display: flex; flex-wrap: wrap; gap: 0.3rem; margin-bottom: 1rem; }
  .tabs button { font-weight: 500; }
  .tabs button.on { background: var(--encre); color: var(--feuille); border-color: var(--encre); }
  .search input { width: 100%; font-size: 1.05rem; padding: 0.55rem 0.75rem; }
  .hint { margin: 0.5rem 0 0; font-size: 0.88rem; }
  .group { margin-top: 1rem; }
  .group-head { padding: 0.9rem 1.1rem 0.2rem; }
  .group-head p { margin: 0.15rem 0 0; }
  .code { white-space: nowrap; font-variant-numeric: tabular-nums; }
  td small { display: block; }
  tr.best td { background: var(--ok-voile); }
  .price { font-weight: 600; }
  .pick { margin-top: 0.8rem; max-height: 22rem; overflow-y: auto; }
  .pick tr.on td { background: var(--turquoise-voile); }
  .verdict { margin-top: 1rem; }
  .figures { display: flex; flex-wrap: wrap; gap: 1.2rem 2.6rem; }
  .figures > div { display: flex; flex-direction: column; }
  .lbl { font-size: 0.85rem; color: var(--encre-3); }
  .val { font-family: var(--f-titre); font-weight: 700; font-size: 1.6rem; }
  .verdict .notice { margin-top: 0.8rem; }
  .verdict .row.end { margin-top: 0.6rem; }
  section.sheet:last-child { margin-top: 1rem; }
  .grid th.doc { min-width: 9.5rem; }
  .grid th.doc small { display: block; font-weight: 400; color: var(--encre-3); }
  .grid td.cell.best { background: var(--ok-voile); box-shadow: inset 3px 0 0 var(--ok); }
  .grid .mark { color: var(--ok); font-weight: 600; }
  .grid tfoot th, .grid tfoot td { border-top: 1.5px solid var(--trait-fort); border-bottom: 0; }
  .warn { color: var(--manquant); }
</style>
