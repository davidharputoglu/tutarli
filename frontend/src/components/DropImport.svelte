<!-- SPDX-License-Identifier: AGPL-3.0-or-later — Copyright (C) 2026 David HARPUTOGLU -->
<script>
  import { api } from '../lib/api.js';
  import { app } from '../lib/store.svelte.js';
  import { money } from '../lib/format.js';
  import { t } from '../lib/i18n.svelte.js';
  import StatusChip from './StatusChip.svelte';
  import OtherCompanyAlert from './OtherCompanyAlert.svelte';
  import { shrinkPhoto, isImageName, touchDevice } from '../lib/photo.js';

  let { ondone, compact = false } = $props();
  let over = $state(false);
  let supplierId = $state('');
  let docType = $state('');
  let chantier = $state('');
  let results = $state([]);
  let busy = $state(false);
  let input;
  let cam;
  let pageOf = null;          // photo de la page suivante d'un document déjà importé
  // documents adressés à une autre entreprise de l'application : fenêtre rouge, l'un après l'autre
  let wrong = $state([]);
  const phone = touchDevice();

  const ACCEPT = '.pdf,.xml,.xlsx,.xlsm,.xls,.csv,.png,.jpg,.jpeg,.tif,.tiff,.bmp,.webp';

  async function handle(files, page_of = null) {
    if (!files?.length) return;
    busy = true;
    for (const f0 of files) {
      results.unshift({ name: f0.name, state: 'lecture', docs: [], photo: isImageName(f0.name) });
      const e = results[0];
      try {
        const f = await shrinkPhoto(f0);
        const fields = page_of ? { page_of } : { supplier_id: supplierId, doc_type: docType, chantier };
        const r = await api.upload('/api/documents/import', f, fields);
        e.docs = r.documents;
        e.state = 'ok';
        wrong.push(...r.documents.filter((d) => d.id && !d.doublon && d.autre_entreprise));
      } catch (err) {
        e.state = 'erreur';
        e.error = err.message;
      }
    }
    busy = false;
    app.suppliers = await api.get('/api/suppliers');
    ondone?.();
  }

  function afterWrong(d, what) {
    // déplacé ou supprimé : il n'est plus dans cette entreprise
    for (const r of results) r.docs = r.docs.map((x) => (x.id === d.id ? { ...x, gone: what } : x));
    ondone?.();
  }

  function takePhoto(did = null) {
    pageOf = did;
    cam.click();
  }
  function onPhoto(ev) {
    const files = [...ev.target.files];
    ev.target.value = '';
    handle(files, pageOf);
    pageOf = null;
  }

  function drop(ev) {
    ev.preventDefault();
    over = false;
    handle([...ev.dataTransfer.files]);
  }
</script>

<section class="drop-wrap" class:compact>
  <div
    class="drop"
    class:over
    role="button"
    tabindex="0"
    aria-label={t('import.aria')}
    ondragover={(e) => { e.preventDefault(); over = true; }}
    ondragleave={() => (over = false)}
    ondrop={drop}
    onclick={() => input.click()}
    onkeydown={(e) => (e.key === 'Enter' || e.key === ' ') && input.click()}
  >
    <svg viewBox="0 0 48 48" aria-hidden="true">
      <path d="M12 6h17l9 9v27H12z" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linejoin="round" />
      <path d="M29 6v9h9" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linejoin="round" />
      <path d="M18 27l4.5 4.5L31 23" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" />
    </svg>
    <div>
      <strong>{busy ? t('import.busy') : t('import.title')}</strong>
      <span>{t('import.hint')}</span>
    </div>
    <input bind:this={input} type="file" multiple accept={ACCEPT} hidden onchange={(e) => { handle([...e.target.files]); e.target.value = ''; }} />
  </div>
  <input bind:this={cam} type="file" accept="image/*" capture="environment" hidden onchange={onPhoto} />
  {#if phone}
    <button class="primary camera" onclick={() => takePhoto()} disabled={busy}>
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 8h3l2-3h6l2 3h3v11H4z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" /><circle cx="12" cy="13" r="3.6" fill="none" stroke="currentColor" stroke-width="1.8" /></svg>
      {t('import.photo')}
    </button>
  {/if}

  <div class="opts">
    <label class="field">{t('col.supplier')}
      <select bind:value={supplierId}>
        <option value="">{t('import.auto')}</option>
        {#each app.suppliers as s (s.id)}<option value={String(s.id)}>{s.name}</option>{/each}
      </select>
    </label>
    <label class="field">{t('col.type')}
      <select bind:value={docType}>
        <option value="">{t('import.auto')}</option>
        <option value="facture">{t('doctype.facture')}</option>
        <option value="avoir">{t('doctype.avoir')}</option>
        <option value="devis">{t('doctype.devis')}</option>
      </select>
    </label>
    <label class="field">{t('col.chantier')}
      <input bind:value={chantier} placeholder={t('import.chantier_placeholder')} />
    </label>
  </div>

  {#if wrong.length}
    {#key wrong[0].id}
      <OtherCompanyAlert doc={wrong[0]} onclose={() => wrong.shift()} ondone={(what) => afterWrong(wrong[0], what)} />
    {/key}
  {/if}

  {#if results.length}
    <ul class="results">
      {#each results as r}
        <li>
          <span class="fname">{r.name}</span>
          {#if r.state === 'lecture'}
            <span class="muted">{t('import.reading')}</span>
          {:else if r.state === 'erreur'}
            <span class="money-bad">{r.error}</span>
          {:else}
            {#each r.docs as d}
              {#if d.gone}
                <span class="res muted">{d.number ?? t('col.document')} — {d.gone === 'moved' ? t('co.moved', { name: d.autre_entreprise?.name ?? '' }) : t('co.deleted')}</span>
              {:else}
              <span class="res">
                <a href={'#/documents/' + d.id}>{d.doublon ? t('import.duplicate', { number: d.number ?? '' }) : d.page_ajoutee ? t('import.page_added', { number: d.number ?? '' }) : (d.number ?? t('col.document'))}</a>
                {#if !d.doublon}
                  <StatusChip status={d.summary.etat} etat />
                  {#if d.summary.a_reclamer > 0}<span class="money-bad">{t('import.overbilled', { amount: money(d.summary.a_reclamer, d.currency) })}</span>{/if}
                  {#if d.summary.manquant > 0}<span class="muted-2">{t('import.no_price', { n: d.summary.manquant })}</span>{/if}
                  {#if r.photo && d.id}<button class="small" onclick={() => takePhoto(d.id)} disabled={busy}>{t('import.photo_next')}</button>{/if}
                  {#if d.autre_entreprise}<span class="chip st-ecart">{t('co.for_other', { other: d.autre_entreprise.name })}</span>{/if}
                {/if}
              </span>
              {/if}
            {/each}
          {/if}
        </li>
      {/each}
    </ul>
  {/if}
</section>

<style>
  .drop-wrap { display: grid; gap: 0.9rem; }
  .drop {
    display: flex;
    gap: 1.1rem;
    align-items: center;
    padding: 1.6rem 1.5rem;
    border: 2px dashed var(--turquoise);
    border-radius: var(--r-m);
    background: var(--turquoise-voile);
    cursor: pointer;
    color: var(--turquoise-fonce);
    transition: background-color 0.15s, transform 0.15s;
  }
  .compact .drop { padding: 1rem 1.2rem; }
  .drop.over { background: var(--feuille); transform: scale(1.01); }
  .drop svg { width: 52px; height: 52px; flex: none; }
  .drop strong { display: block; font-family: var(--f-titre); font-size: 1.3rem; color: var(--encre); }
  .drop span { color: var(--encre-2); }
  .opts { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 0.8rem; }
  .results { list-style: none; margin: 0; padding: 0; display: grid; gap: 0.35rem; }
  .results li { display: flex; flex-wrap: wrap; gap: 0.4rem 0.9rem; align-items: center; padding: 0.45rem 0.7rem; background: var(--feuille); border: 1px solid var(--trait); border-radius: var(--r-s); }
  .fname { font-weight: 600; }
  .camera { justify-content: center; padding: 0.8rem 1rem; font-size: 1.05rem; }
  .camera svg { width: 24px; height: 24px; }
  .res { display: inline-flex; gap: 0.6rem; align-items: center; flex-wrap: wrap; }
  @media (max-width: 700px) { .opts { grid-template-columns: 1fr; } .drop { flex-direction: column; text-align: center; } }
</style>
