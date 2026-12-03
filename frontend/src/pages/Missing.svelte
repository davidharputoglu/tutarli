<!-- SPDX-License-Identifier: AGPL-3.0-or-later — Copyright (C) 2026 David HARPUTOGLU -->
<script>
  import { onMount } from 'svelte';
  import { api, qs, xlsx } from '../lib/api.js';
  import { app, toast, can } from '../lib/store.svelte.js';
  import { money, money4, num, date, parseNum, inputNum } from '../lib/format.js';
  import { t } from '../lib/i18n.svelte.js';

  let { onchange } = $props();
  let groups = $state([]);
  let loaded = $state(false);
  let supplier = $state('');
  let prices = $state({});
  let confirmed = $state(true);
  let busy = $state(false);

  const key = (g) => `${g.supplier_id}|${g.reference ?? ''}|${g.designation ?? ''}`;

  async function load() {
    groups = await api.get('/api/missing' + qs({ supplier_id: supplier }));
    loaded = true;
  }
  onMount(load);
  $effect(() => { supplier; load(); });

  const bySupplier = $derived.by(() => {
    const m = new Map();
    for (const g of groups) {
      if (!m.has(g.supplier_name)) m.set(g.supplier_name, []);
      m.get(g.supplier_name).push(g);
    }
    return [...m.entries()];
  });
  const filled = $derived(groups.filter((g) => g.supplier_id && parseNum(prices[key(g)]) !== null));

  async function save(list) {
    if (!list.length) return;
    busy = true;
    try {
      const r = await api.post('/api/missing/add', list.map((g) => ({
        supplier_id: g.supplier_id, reference: g.reference, designation: g.designation, unit: g.unit,
        price: parseNum(prices[key(g)]), confirmed,
      })));
      toast(t('miss.added', { n: r.ajoutes, docs: r.reverifies }), 'ok');
      for (const g of list) delete prices[key(g)];
      await load();
      onchange?.();
    } catch (e) {
      toast(e.message, 'error');
    }
    busy = false;
  }
  function useLast(g) {
    prices[key(g)] = inputNum(g.dernier_prix_facture);
  }
</script>

<div class="page-head">
  <div>
    <h1>{t('nav.missing')}</h1>
    <p>{t('miss.intro')}</p>
  </div>
  <div class="row">
    {#if can('exports')}<a class="btn" href={xlsx('/api/missing.xlsx', { supplier_id: supplier })}>{t('miss.export')}</a>{/if}
  </div>
</div>

<div class="spread" style="margin-bottom:.8rem">
  <select bind:value={supplier} aria-label={t('col.supplier')}>
    <option value="">{t('common.all_suppliers')}</option>
    {#each app.suppliers as s (s.id)}<option value={String(s.id)}>{s.name}</option>{/each}
  </select>
  {#if can('prices.edit')}
    <div class="row">
      <label class="check"><input type="checkbox" bind:checked={confirmed} /> {t('miss.confirmed')}</label>
      <button class="primary" disabled={!filled.length || busy} onclick={() => save(filled)}>{t('miss.add_all', { n: filled.length })}</button>
    </div>
  {/if}
</div>

{#if loaded && !groups.length}
  <section class="sheet"><div class="empty"><h3>{t('miss.none')}</h3><p>{t('miss.none_help')}</p></div></section>
{/if}

{#each bySupplier as [name, list]}
  <section class="sheet group">
    <h2>{name === 'Fournisseur inconnu' ? t('common.unknown_supplier') : name} <span class="muted">({list.length})</span></h2>
    <div class="table-wrap">
      <table>
        <thead>
          <tr><th>{t('col.code')}</th><th>{t('col.designation')}</th><th>{t('col.unit')}</th><th class="n">{t('col.paid')}</th><th class="n">{t('miss.billed')}</th><th class="n">{t('col.amount')}</th><th>{t('col.documents')}</th>{#if can('prices.edit')}<th class="n">{t('col.agreed')}</th><th></th>{/if}</tr>
        </thead>
        <tbody>
          {#each list as g (key(g))}
            <tr>
              <td style="white-space:nowrap">{g.reference ?? '—'}</td>
              <td>{g.designation ?? ''}</td>
              <td>{g.unit ?? ''}</td>
              <td class="n">
                {money4(g.dernier_prix_facture, g.devise)}
                {#if g.prix_min !== g.prix_max}<small class="muted" style="display:block">{t('miss.range', { min: money4(g.prix_min, g.devise), max: money4(g.prix_max, g.devise) })}</small>{/if}
              </td>
              <td class="n">{t('miss.times', { n: g.occurrences, qty: num(g.quantite_totale) })}</td>
              <td class="n">{money(g.montant_total, g.devise)}</td>
              <td>
                {#each g.documents.slice(0, 3) as d}<a href={'#/documents/' + d.id} class="doc">{d.number ?? t('col.document')} <small>{date(d.date)}</small></a>{/each}
                {#if g.documents.length > 3}<small class="muted">+{g.documents.length - 3}</small>{/if}
              </td>
              {#if can('prices.edit')}
              <td class="n">
                {#if g.supplier_id}
                  <input class="num" inputmode="decimal" placeholder={inputNum(g.dernier_prix_facture)} bind:value={prices[key(g)]} aria-label={t('col.agreed')} />
                {:else}<small class="muted">{t('miss.choose_supplier')}</small>{/if}
              </td>
              <td class="n">
                {#if g.supplier_id}
                  <button class="link" onclick={() => useLast(g)} title={t('miss.reuse_title')}>{t('miss.reuse')}</button>
                  <button class="small" disabled={parseNum(prices[key(g)]) === null || busy} onclick={() => save([g])}>{t('common.add')}</button>
                {/if}
              </td>
              {/if}
            </tr>
          {/each}
        </tbody>
      </table>
    </div>
  </section>
{/each}

<style>
  .group { padding: 0.9rem 0.8rem 0.5rem; margin-bottom: 1rem; }
  .group h2 { margin: 0 0.3rem 0.5rem; }
  .doc { display: block; white-space: nowrap; }
</style>
