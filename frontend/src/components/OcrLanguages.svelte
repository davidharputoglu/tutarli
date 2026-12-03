<!-- SPDX-License-Identifier: AGPL-3.0-or-later — Copyright (C) 2026 David HARPUTOGLU -->
<script>
  import { onMount } from 'svelte';
  import { api } from '../lib/api.js';
  import { toast } from '../lib/store.svelte.js';
  import { scriptName } from '../lib/format.js';
  import { t, ocrLangName } from '../lib/i18n.svelte.js';

  let info = $state(null);
  let active = $state([]);
  let q = $state('');
  let filtre = $state('app');
  let busy = $state('');
  let engineLog = $state('');

  async function load() {
    info = await api.get('/api/ocr');
    active = [...info.actives];
  }
  onMount(load);

  const name = (l) => ocrLangName(l.code, l.nom);
  const byCode = $derived(Object.fromEntries((info?.langues ?? []).map((l) => [l.code, l])));
  const FILTRES = [['app', 'ocr.filter_app'], ['turc', 'ocr.filter_turkic'], ['installees', 'ocr.filter_installed'], ['toutes', 'ocr.filter_all']];
  const shown = $derived.by(() => {
    if (!info) return [];
    let l = info.langues;
    if (q) {
      const s = q.toLocaleLowerCase();
      l = l.filter((x) => name(x).toLocaleLowerCase().includes(s) || x.nom.toLowerCase().includes(s) || x.code.includes(s));
    } else if (filtre === 'app') l = l.filter((x) => x.app || active.includes(x.code));
    else if (filtre === 'turc') l = l.filter((x) => x.turcique);
    else if (filtre === 'installees') l = l.filter((x) => x.installee);
    return [...l].sort((a, b) => (a.par_ecriture - b.par_ecriture) || name(a).localeCompare(name(b)));
  });

  async function saveActive(next) {
    try {
      await api.put('/api/settings', { ocr_langs: next.join(',') });
      active = next;
    } catch (e) {
      toast(e.message, 'error');
    }
  }
  async function toggle(l) {
    if (active.includes(l.code)) {
      if (active.length === 1) return toast(t('ocr.keep_one'), 'error');
      return saveActive(active.filter((c) => c !== l.code));
    }
    if (!l.installee) {
      busy = l.code;
      try {
        const r = await api.post('/api/ocr/langues', { codes: [l.code] });
        if (r.echecs.length) {
          busy = '';
          return toast(t('ocr.download_failed', { models: r.echecs.join(', ') }), 'error');
        }
      } catch (e) {
        busy = '';
        return toast(e.message, 'error');
      }
      busy = '';
    }
    await saveActive([...active, l.code]);
    await load();
    toast(t('ocr.lang_ready', { lang: name(l) }), 'ok');
  }
  function move(code, dir) {
    const i = active.indexOf(code);
    const j = i + dir;
    if (j < 0 || j >= active.length) return;
    const next = [...active];
    [next[i], next[j]] = [next[j], next[i]];
    saveActive(next);
  }
  async function downloadAll() {
    busy = 'all';
    try {
      const r = await api.post('/api/ocr/langues', { codes: active });
      toast(r.echecs.length ? t('ocr.download_failed', { models: r.echecs.join(', ') }) : t('ocr.up_to_date'), r.echecs.length ? 'error' : 'ok');
      await load();
    } catch (e) {
      toast(e.message, 'error');
    }
    busy = '';
  }
  async function setQuality(v) {
    await api.put('/api/settings', { ocr_quality: v });
    info.qualite = v;
    toast(v === 'precis' ? t('ocr.quality_precise_toast') : t('ocr.quality_fast_toast'), 'ok');
  }
  async function setConf(v) {
    await api.put('/api/settings', { ocr_min_conf: v });
    toast(t('ocr.threshold_saved'), 'ok');
  }
  async function installEngine() {
    busy = 'engine';
    try {
      const r = await api.post('/api/ocr/installer-moteur');
      engineLog = r.journal;
      await load();
      toast(info.statut.tesseract ? t('ocr.engine_installed') : t('ocr.engine_restart'), 'ok');
    } catch (e) {
      toast(e.message, 'error');
    }
    busy = '';
  }
  function copy(text) {
    navigator.clipboard?.writeText(text);
    toast(t('common.copied'));
  }
  const yesno = (b) => (b ? t('common.yes') : t('common.no'));
</script>

{#if info}
  <div class="engine" class:off={!info.statut.tesseract}>
    {#if info.statut.tesseract}
      <p><strong>{t('ocr.engine_ready')}</strong> <small class="muted">{info.statut.version}</small></p>
      <p class="muted-2">
        {t('ocr.feat_orientation', { v: yesno(info.statut.orientation) })}
        {t('ocr.feat_pdf', { v: info.statut.pdf_scannes ? t('common.yes') : t('ocr.pdf_embedded_only') })}
        {t('ocr.feat_photos', { v: info.statut.preparation_photos ? t('common.yes') : t('ocr.no_pillow') })}
      </p>
    {:else}
      <p><strong>{t('ocr.engine_missing')}</strong> {t('ocr.engine_missing_help')}</p>
      {#if info.statut.installation.type === 'windows' && info.statut.installation.auto}
        <button class="primary" disabled={busy === 'engine'} onclick={installEngine}>{busy === 'engine' ? t('ocr.installing') : t('ocr.install_engine')}</button>
      {/if}
      <p class="cmd"><code>{info.statut.installation.commande}</code> <button class="link" onclick={() => copy(info.statut.installation.commande)}>{t('common.copy')}</button></p>
      {#if engineLog}<pre>{engineLog}</pre>{/if}
    {/if}
  </div>

  <h3 style="margin-top:1.2rem">{t('ocr.langs_title')}</h3>
  <p class="muted-2">{t('ocr.langs_help')}</p>

  <ol class="active">
    {#each active as code, i (code)}
      <li>
        <span>{byCode[code] ? name(byCode[code]) : code}</span>
        {#if byCode[code] && !byCode[code].installee}<span class="chip st-manquant">{t('ocr.to_download')}</span>{/if}
        <span class="ctl">
          <button class="link" disabled={i === 0} onclick={() => move(code, -1)}>{t('ocr.move_up')}</button>
          <button class="link" onclick={() => toggle(byCode[code] ?? { code })}>{t('common.remove')}</button>
        </span>
      </li>
    {/each}
  </ol>
  <div class="row" style="margin:.5rem 0 1rem">
    <button disabled={busy === 'all'} onclick={downloadAll}>{busy === 'all' ? t('ocr.downloading') : t('ocr.update_langs')}</button>
    <label class="field inline">{t('ocr.models')}
      <select value={info.qualite} onchange={(e) => setQuality(e.target.value)}>
        <option value="rapide">{t('ocr.quality_fast')}</option>
        <option value="precis">{t('ocr.quality_precise')}</option>
      </select>
    </label>
    <label class="field inline">{t('ocr.threshold')}
      <select value={info.confiance_min} onchange={(e) => setConf(e.target.value)}>
        {#each ['60', '70', '75', '80', '85', '90'] as v}<option value={v}>{v} %</option>{/each}
      </select>
    </label>
  </div>

  <div class="spread">
    <div class="tabs">
      {#each FILTRES as [k, key]}<button class:on={filtre === k && !q} onclick={() => { filtre = k; q = ''; }}>{t(key)}</button>{/each}
    </div>
    <input type="search" bind:value={q} placeholder={t('ocr.search_lang')} />
  </div>
  <div class="table-wrap catalog">
    <table>
      <thead><tr><th>{t('ocr.col_lang')}</th><th>{t('ocr.col_script')}</th><th>{t('ocr.col_model')}</th><th></th></tr></thead>
      <tbody>
        {#each shown as l (l.code)}
          <tr>
            <td>{name(l)} {#if l.app}<small class="muted">{t('ocr.ui_lang_mark')}</small>{/if}</td>
            <td>{scriptName(l.ecriture)}</td>
            <td><small class="muted-2">{l.sans_modele_propre ? t('ocr.via', { models: l.modeles.map((m) => ocrLangName(m)).join(' + ') }) : l.installee ? t('ocr.installed') : t('ocr.to_download')}</small></td>
            <td class="n">
              <label class="check">
                <input type="checkbox" checked={active.includes(l.code)} disabled={busy === l.code} onchange={() => toggle(l)} />
                {busy === l.code ? t('ocr.downloading') : t('ocr.read_this')}
              </label>
            </td>
          </tr>
        {/each}
      </tbody>
    </table>
  </div>
{/if}

<style>
  .engine { border-inline-start: 3px solid var(--ok); padding: 0.4rem 0.8rem; background: var(--ok-voile); border-radius: var(--r-s); }
  .engine.off { border-color: var(--manquant); background: var(--manquant-voile); }
  .engine p { margin: 0.2rem 0; }
  .cmd code { background: var(--feuille); padding: 0.15rem 0.4rem; border-radius: 3px; font-size: 0.88rem; }
  pre { max-height: 160px; overflow: auto; font-size: 0.8rem; }
  .active { margin: 0.4rem 0 0; padding-inline-start: 1.4rem; display: grid; gap: 0.25rem; }
  .active li { padding: 0.25rem 0; }
  .active li > span:first-child { font-weight: 600; margin-inline-end: 0.5rem; }
  .ctl { margin-inline-start: 0.6rem; }
  .ctl .link { font-size: 0.85rem; font-weight: 500; }
  .inline { flex-direction: row; align-items: center; gap: 0.5rem; }
  .tabs { display: flex; flex-wrap: wrap; gap: 0.3rem; }
  .tabs button { font-weight: 500; }
  .tabs button.on { background: var(--encre); color: var(--feuille); border-color: var(--encre); }
  .catalog { max-height: 420px; overflow: auto; margin-top: 0.6rem; border: 1px solid var(--trait); border-radius: var(--r-s); }
  .catalog thead th { position: sticky; top: 0; background: var(--feuille); }
</style>
