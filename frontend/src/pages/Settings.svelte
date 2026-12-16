<!-- SPDX-License-Identifier: AGPL-3.0-or-later — Copyright (C) 2026 David HARPUTOGLU -->
<script>
  import { onMount } from 'svelte';
  import { api } from '../lib/api.js';
  import { app, toast, can } from '../lib/store.svelte.js';
  import { getTheme, setTheme } from '../lib/theme.js';
  import { parseNum, inputNum, licenseName } from '../lib/format.js';
  import { t, i18n, setLang, LANGS } from '../lib/i18n.svelte.js';
  import OcrLanguages from '../components/OcrLanguages.svelte';
  import AutoImport from '../components/AutoImport.svelte';
  import MailSettings from '../components/MailSettings.svelte';
  import ActivityChoice from '../components/ActivityChoice.svelte';
  import CompaniesSettings from '../components/CompaniesSettings.svelte';
  import BackupSettings from '../components/BackupSettings.svelte';
  import HttpsSettings from '../components/HttpsSettings.svelte';

  let s = $state(null);
  let theme = $state(getTheme());
  onMount(async () => {
    if (!can('settings.edit')) return;
    s = await api.get('/api/settings');
    s.fuzzy_pct = Math.round(parseFloat(s.fuzzy_threshold) * 100);
    s.tolerance_abs = inputNum(parseFloat(s.tolerance_abs));
    s.tolerance_pct = inputNum(parseFloat(s.tolerance_pct));
    s.activity = app.info?.activity || s.activity || 'autre';
  });

  async function saveActivity() {
    const r = await api.put('/api/settings', {
      activity: s.activity, group_one: s.group_one ?? '', group_other: s.group_other ?? '', equivalences: s.equivalences ?? '',
    });
    s.group_one = r.group_one;
    s.group_other = r.group_other;
    app.info = { ...app.info, activity: r.activity, activity_set: true, group_one: r.group_one, group_other: r.group_other };
    toast(t('act.saved', { n: r.reverifies }), 'ok');
  }

  async function savePrices() {
    const r = await api.put('/api/settings', {
      tolerance_abs: parseNum(s.tolerance_abs) ?? 0, tolerance_pct: parseNum(s.tolerance_pct) ?? 0,
      fuzzy_threshold: Math.min(1, Math.max(0.5, (s.fuzzy_pct || 86) / 100)),
    });
    toast(t('settings.saved', { n: r.reverifies }), 'ok');
  }
  const ed = $derived(app.info?.edition);
  const langs = $derived(app.info?.ui_languages ?? ['fr']);
  const planned = $derived((ed?.languages ?? []).filter((l) => !langs.includes(l)));
</script>

<div class="page-head"><div><h1>{t('nav.settings')}</h1></div></div>

<div class="stack">
  <section class="sheet pad">
    <h2>{t('settings.ui_language')}</h2>
    <div class="row">
      {#each langs as l}
        <label class="check"><input type="radio" name="lang" checked={i18n.lang === l} onchange={() => setLang(l, langs)} /> {LANGS[l]?.name ?? l}</label>
      {/each}
    </div>
    <p class="muted" style="margin-top:.6rem">{t('settings.ui_language_help')}</p>
    {#if planned.length}<p class="muted">{t('settings.planned', { langs: planned.map((l) => LANGS[l]?.name ?? l).join(', ') })}</p>{/if}
  </section>

  {#if app.me?.is_admin}
    <section class="sheet pad" id="entreprises">
      <h2>{t('co.title')}</h2>
      <p class="muted-2">{t('co.help')}</p>
      <CompaniesSettings />
    </section>
  {/if}

  {#if s}
    <section class="sheet pad" id="activite">
      <h2>{t('act.title')}</h2>
      <p class="muted-2">{t('act.help')}</p>
      <ActivityChoice bind:value={s.activity} />
      <h3>{t('act.group')}</h3>
      <div class="grid two">
        <label class="field">{t('act.group_one')}
          <input bind:value={s.group_one} maxlength="40" placeholder={t(`grp.${s.activity}.one`)} />
        </label>
        <label class="field">{t('act.group_other')}
          <input bind:value={s.group_other} maxlength="40" placeholder={t(`grp.${s.activity}.other`)} />
        </label>
      </div>
      <p class="muted">{t('act.group_help')}</p>
      <label class="field equiv">{t('act.equiv')}
        <textarea bind:value={s.equivalences} rows="4" spellcheck="false"></textarea>
        <small>{t('act.equiv_help')}</small>
        {#if s.activity === 'batiment'}<small>{t('act.equiv_batiment')}</small>{/if}
      </label>
      <div class="row end"><button class="primary" onclick={saveActivity}>{t('common.save')}</button></div>
    </section>

    <section class="sheet pad">
      <h2>{t('settings.prices')}</h2>
      <div class="grid">
        <label class="field">{t('settings.tol_abs')}
          <input class="num" bind:value={s.tolerance_abs} inputmode="decimal" />
          <small>{t('settings.tol_abs_help')}</small>
        </label>
        <label class="field">{t('settings.tol_pct')}
          <input class="num" bind:value={s.tolerance_pct} inputmode="decimal" />
          <small>{t('settings.tol_pct_help')}</small>
        </label>
        <label class="field">{t('settings.fuzzy', { pct: s.fuzzy_pct })}
          <input type="range" min="70" max="99" bind:value={s.fuzzy_pct} />
          <small>{t('settings.fuzzy_help')}</small>
        </label>
      </div>
      <div class="row end"><button class="primary" onclick={savePrices}>{t('common.save')}</button></div>
    </section>
  {/if}

  {#if can('settings.edit')}
    <section class="sheet pad">
      <h2>{t('settings.ocr')}</h2>
      <OcrLanguages />
    </section>
  {/if}
  {#if app.me?.is_admin}
    <section class="sheet pad">
      <h2>{t('auto.title')}</h2>
      <AutoImport />
    </section>
    <section class="sheet pad" id="courriers">
      <h2>{t('mailset.title')}</h2>
      <MailSettings />
    </section>
    <section class="sheet pad" id="https">
      <h2>{t('https.title')}</h2>
      <HttpsSettings />
    </section>
  {/if}

  <section class="sheet pad">
    <h2>{t('settings.display')}</h2>
    <div class="row">
      {#each [['auto', 'settings.theme_auto'], ['light', 'settings.theme_light'], ['dark', 'settings.theme_dark']] as [v, k]}
        <label class="check"><input type="radio" name="theme" value={v} checked={theme === v} onchange={() => { theme = v; setTheme(v); }} /> {t(k)}</label>
      {/each}
    </div>
  </section>

  {#if app.me?.is_admin}
    <section class="sheet pad">
      <h2>{t('settings.backup')}</h2>
      <BackupSettings />
      <p class="muted" style="margin-top:.6rem">{t('settings.reset_admin_help')}</p>
    </section>
  {/if}

  {#if ed}
    <section class="sheet pad about">
      <h2>{t('settings.about')}</h2>
      <p><strong>{ed.name}</strong>, {t('settings.version', { v: app.info.version, edition: ed.id === 'public' ? t('settings.ed_public') : t('settings.ed_private') })}</p>
      <p>{t('settings.credits', { credits: ed.author ? t('app.credits', { name: ed.author }) : ed.credits })} <a href={'mailto:' + ed.contact}>{ed.contact}</a>.</p>
      <div class="lic">
        {#if ed.license_logo}
          <a href={ed.license_url} target="_blank" rel="noopener"><img src={ed.license_logo} alt={t('license.agpl')} width="132" height="55" /></a>
        {/if}
        <div>
          <p>{t('settings.license', { license: licenseName(ed.license) })}</p>
          {#if ed.license === 'AGPL-3.0-or-later'}
            <p>{t('license.free')}</p>
            <p class="links">
              {#if ed.license_url}<a href={ed.license_url} target="_blank" rel="noopener">{t('license.read')}</a>{/if}
              {#if ed.source_url}<a href={ed.source_url} target="_blank" rel="noopener">{t('license.source')}</a>{/if}
            </p>
          {/if}
        </div>
      </div>
      <p class="muted">{t('settings.formats', { formats: app.info.formats.join(' ') })}</p>
      <p class="muted">{t('settings.disclaimer')}</p>
      {#if ed.license_logo}<p class="muted small">{t('license.logo_credit')}</p>{/if}
    </section>
  {/if}
</div>

<style>
  section h2 { margin-bottom: 0.7rem; }
  .grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 1rem; margin-bottom: 0.8rem; }
  .grid small { color: var(--encre-3); font-weight: 400; }
  .grid.two { grid-template-columns: repeat(2, minmax(0, 14rem)); margin: 0.3rem 0 0.4rem; }
  section h3 { font-size: 1rem; margin: 1.1rem 0 0.4rem; }
  .equiv { margin-top: 0.9rem; }
  .equiv textarea { width: 100%; font-family: inherit; }
  .equiv small { color: var(--encre-3); font-weight: 400; display: block; }
  .about p { margin: 0.25rem 0; }
  .lic { display: flex; gap: 1.1rem; align-items: center; margin: 0.8rem 0; }
  .lic img { display: block; width: 132px; height: auto; }
  .lic .links { display: flex; gap: 1.2rem; flex-wrap: wrap; }
  .lic p { max-width: 75ch; }
  .small { font-size: 0.82rem; }
  @media (max-width: 560px) { .lic { flex-direction: column; align-items: flex-start; } }
  @media (max-width: 800px) { .grid, .grid.two { grid-template-columns: 1fr; } }
</style>
