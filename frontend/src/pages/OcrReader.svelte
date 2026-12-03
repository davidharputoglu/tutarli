<!-- SPDX-License-Identifier: AGPL-3.0-or-later — Copyright (C) 2026 David HARPUTOGLU -->
<script>
  import { onMount } from 'svelte';
  import { api } from '../lib/api.js';
  import { toast, go } from '../lib/store.svelte.js';
  import { money, money4, num, date, docType, scriptName } from '../lib/format.js';
  import { t, ocrLangName } from '../lib/i18n.svelte.js';

  let file = $state(null);
  let preview = $state('');
  let res = $state(null);
  let busy = $state(false);
  let over = $state(false);
  let langs = $state([]);       // langues installées proposées
  let chosen = $state([]);      // vide = langues des paramètres
  let input;

  onMount(async () => {
    const info = await api.get('/api/ocr');
    langs = info.langues.filter((l) => l.installee);
  });

  async function read(f) {
    if (!f) return;
    file = f;
    if (preview) URL.revokeObjectURL(preview);
    preview = f.type.startsWith('image/') ? URL.createObjectURL(f) : '';
    res = null;
    busy = true;
    try {
      res = await api.upload('/api/ocr/lire', f, { langs: chosen.join(',') });
    } catch (e) {
      toast(e.message, 'error');
    }
    busy = false;
  }
  async function importAsInvoice() {
    try {
      const r = await api.upload('/api/documents/import', file, {});
      go('/documents/' + r.documents[0].id);
    } catch (e) {
      toast(e.message, 'error');
    }
  }
  function copy() {
    navigator.clipboard?.writeText(res.texte);
    toast(t('ocrr.copied'));
  }
  const langLabel = (s) => (s || '').split('+').filter(Boolean).map((c) => ocrLangName(c)).join(', ');
  const cur = $derived(res?.entete.currency || 'EUR');
</script>

<div class="page-head">
  <div>
    <h1>{t('nav.ocr')}</h1>
    <p>{t('ocrr.intro')}</p>
  </div>
</div>

<div
  class="drop"
  class:over
  role="button"
  tabindex="0"
  ondragover={(e) => { e.preventDefault(); over = true; }}
  ondragleave={() => (over = false)}
  ondrop={(e) => { e.preventDefault(); over = false; read(e.dataTransfer.files[0]); }}
  onclick={() => input.click()}
  onkeydown={(e) => (e.key === 'Enter' || e.key === ' ') && input.click()}
>
  <strong>{busy ? t('ocrr.reading') : t('ocrr.drop')}</strong>
  <span>{t('ocrr.drop_hint')}</span>
  <input bind:this={input} type="file" hidden accept=".png,.jpg,.jpeg,.tif,.tiff,.bmp,.webp,.pdf" onchange={(e) => { read(e.target.files[0]); e.target.value = ''; }} />
</div>

<details class="langs">
  <summary>{t('ocrr.langs', { langs: chosen.length ? chosen.map((c) => ocrLangName(c)).join(', ') : t('ocrr.langs_default') })}</summary>
  <div class="chips">
    {#each langs as l (l.code)}
      <label class="check"><input type="checkbox" checked={chosen.includes(l.code)} onchange={(e) => (chosen = e.target.checked ? [...chosen, l.code] : chosen.filter((c) => c !== l.code))} /> {ocrLangName(l.code, l.nom)}</label>
    {/each}
  </div>
  <p class="muted"><a href="#/parametres">{t('ocrr.add_lang')}</a></p>
</details>

{#if res}
  <div class="facts">
    <span>{t('ocrr.used')} <strong>{langLabel(res.langues)}</strong></span>
    {#if res.langue_detectee}<span>{t('ocrr.doc_lang')} <strong>{ocrLangName(res.langue_detectee)}</strong></span>{/if}
    {#if res.ecriture}<span>{t('ocrr.script')} <strong>{scriptName(res.ecriture)}</strong></span>{/if}
    {#if res.rotation}<span>{t('ocrr.rotated', { deg: res.rotation })}</span>{/if}
    {#if res.confiance !== null}<span>{t('ocrr.confidence')} <strong class:money-bad={res.confiance < res.seuil}>{Math.round(res.confiance)} %</strong></span>{/if}
  </div>

  <div class="split">
    {#if preview}
      <figure class="sheet"><img src={preview} alt={t('ocrr.read_doc')} /></figure>
    {/if}
    <section class="sheet text">
      <div class="spread"><h2>{t('ocrr.text')}</h2><div class="row"><button onclick={copy}>{t('ocrr.copy')}</button><button class="primary" onclick={importAsInvoice}>{t('ocrr.import')}</button></div></div>
      <div class="ocr-text" dir="auto">
        {#each res.mots as line}
          <div dir="auto">{#each line as w, i}{i ? ' ' : ''}<span class:doubt={w.c >= 0 && w.c < res.seuil} title={t('ocrr.word_conf', { conf: Math.round(w.c) })}>{w.t}</span>{/each}</div>
        {/each}
      </div>
    </section>
  </div>

  <section class="sheet pad" style="margin-top:1rem">
    <h2>{t('ocrr.understood')}</h2>
    <p>
      {t('ocrr.summary', {
        type: docType(res.entete.doc_type),
        number: res.entete.number ?? t('ocrr.not_found'),
        date: date(res.entete.date),
        chantier: res.entete.chantier ?? t('ocrr.not_found'),
        total: res.entete.total_ht !== null ? money(res.entete.total_ht, cur) : t('ocrr.not_found'),
      })}
      {#if !res.entete.currency}{t('ocrr.no_currency')}{/if}
    </p>
    <div class="table-wrap">
      <table>
        <thead><tr><th>{t('col.code')}</th><th>{t('col.designation')}</th><th class="n">{t('col.qty')}</th><th>{t('col.unit')}</th><th class="n">{t('col.unit_price')}</th><th class="n">{t('col.amount')}</th><th class="n">{t('ocrr.digits_conf')}</th></tr></thead>
        <tbody>
          {#each res.lignes as l}
            <tr>
              <td>{l.reference ?? ''}</td><td dir="auto">{l.designation ?? ''}</td><td class="n">{num(l.quantity)}</td><td>{l.unit ?? ''}</td>
              <td class="n">{money4(l.unit_price, cur)}</td><td class="n">{money(l.amount, cur)}</td>
              <td class="n" class:money-bad={l.ocr_conf < res.seuil}>{l.ocr_conf !== undefined ? Math.round(l.ocr_conf) + ' %' : '—'}</td>
            </tr>
          {:else}
            <tr><td colspan="7" class="muted">{t('ocrr.no_lines')}</td></tr>
          {/each}
        </tbody>
      </table>
    </div>
  </section>
{/if}

<style>
  .drop { display: flex; flex-direction: column; gap: 0.2rem; padding: 1.4rem; border: 2px dashed var(--turquoise); border-radius: var(--r-m); background: var(--turquoise-voile); cursor: pointer; text-align: center; }
  .drop.over { background: var(--feuille); }
  .drop strong { font-family: var(--f-titre); font-size: 1.25rem; }
  .drop span { color: var(--encre-2); }
  .langs { margin: 0.8rem 0; }
  .langs summary { cursor: pointer; color: var(--encre-2); }
  .chips { display: flex; flex-wrap: wrap; gap: 0.3rem 1rem; margin: 0.6rem 0; }
  .facts { display: flex; flex-wrap: wrap; gap: 0.3rem 1.4rem; margin: 0.6rem 0 1rem; color: var(--encre-2); }
  .split { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.2fr); gap: 1rem; align-items: start; }
  .split:has(> :only-child) { grid-template-columns: 1fr; }
  figure { margin: 0; padding: 0.5rem; max-height: 70vh; overflow: auto; }
  figure img { width: 100%; display: block; }
  .text { padding: 0.9rem 1rem; }
  .ocr-text { margin-top: 0.6rem; font-size: 0.95rem; line-height: 1.6; max-height: 62vh; overflow: auto; white-space: pre-wrap; }
  .doubt { background: var(--manquant-voile); color: var(--manquant); border-bottom: 2px solid var(--manquant); }
  @media (max-width: 900px) { .split { grid-template-columns: 1fr; } }
</style>
