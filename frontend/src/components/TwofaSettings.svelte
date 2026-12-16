<!-- SPDX-License-Identifier: AGPL-3.0-or-later — Copyright (C) 2026 David HARPUTOGLU -->
<!-- Double authentification de son propre compte : activer (mot de passe → QR code → premier code → codes de
     secours), désactiver (mot de passe + code), nouveaux codes de secours. -->
<script>
  import { onMount } from 'svelte';
  import { api } from '../lib/api.js';
  import { app, toast } from '../lib/store.svelte.js';
  import { date } from '../lib/format.js';
  import { t } from '../lib/i18n.svelte.js';

  let info = $state(null);
  let mode = $state('idle'); // idle | start | scan | codes | off | renew
  let password = $state('');
  let code = $state('');
  let setup = $state(null);
  let codes = $state(null);
  let error = $state('');
  let busy = $state(false);

  onMount(async () => {
    try {
      info = await api.get('/api/me/2fa');
    } catch (e) {
      toast(e.message, 'error');
    }
  });

  function go(m) {
    mode = m;
    password = '';
    code = '';
    error = '';
  }

  async function run(ev, fn) {
    ev.preventDefault();
    error = '';
    busy = true;
    try {
      await fn();
    } catch (e) {
      error = e.message;
      code = '';
    }
    busy = false;
  }

  const start = (ev) => run(ev, async () => {
    setup = await api.post('/api/me/2fa/debut', { password });
    password = '';
    mode = 'scan';
  });

  const activate = (ev) => run(ev, async () => {
    const r = await api.post('/api/me/2fa/activer', { code });
    codes = r.recovery_codes;
    info = r;
    setup = null;
    mode = 'codes';
    if (app.me) app.me.twofa = true;
    toast(t('twofa.enabled_toast'));
  });

  const disable = (ev) => run(ev, async () => {
    info = await api.post('/api/me/2fa/desactiver', { password, code });
    if (app.me) app.me.twofa = false;
    go('idle');
    toast(t('twofa.disabled_toast'));
  });

  const renew = (ev) => run(ev, async () => {
    const r = await api.post('/api/me/2fa/secours', { password });
    codes = r.recovery_codes;
    info = r;
    mode = 'codes';
  });

  function download() {
    const name = app.info?.edition?.name ?? '';
    const text = [t('twofa.file_title', { app: name, user: app.me?.username ?? '' }), date(new Date().toISOString()), '',
      ...codes, '', t('twofa.codes_help'), ''].join('\r\n');
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([text], { type: 'text/plain;charset=utf-8' }));
    a.download = `${app.info?.edition?.slug ?? 'codes'}-codes-de-secours.txt`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }

  function done() {
    codes = null;
    go('idle');
  }
</script>

<section class="sheet pad" id="double-authentification">
  <h2>{t('twofa.title')}</h2>
  <p class="muted-2">{t('twofa.help')}</p>

  {#if info}
    {#if mode === 'codes' && codes}
      <h3>{t('twofa.codes_title')}</h3>
      <p class="warn">{t('twofa.codes_help')}</p>
      <ol class="codes">
        {#each codes as c}<li><code>{c}</code></li>{/each}
      </ol>
      <div class="row">
        <button onclick={download}>{t('twofa.codes_download')}</button>
        <button class="primary" onclick={done}>{t('twofa.codes_done')}</button>
      </div>
    {:else if mode === 'scan' && setup}
      <form class="steps" onsubmit={activate}>
        <p>{t('twofa.scan')}</p>
        <img class="qr" src={`data:image/svg+xml;charset=utf-8,${encodeURIComponent(setup.qr)}`} alt={t('twofa.qr_alt')} width="185" height="185" />
        <p class="muted">{t('twofa.manual')} <code class="secret">{setup.secret}</code></p>
        <p class="phone"><a href={setup.uri}>{t('twofa.open_app')}</a></p>
        <label class="field">{t('twofa.enter')}
          <input bind:value={code} autocomplete="one-time-code" inputmode="numeric" pattern="[0-9 ]*" maxlength="7" required />
        </label>
        {#if error}<p class="money-bad" role="alert">{error}</p>{/if}
        <div class="row">
          <button type="button" onclick={() => { setup = null; go('idle'); }}>{t('common.cancel')}</button>
          <button class="primary" disabled={busy}>{t('twofa.confirm')}</button>
        </div>
      </form>
    {:else if mode === 'start' || mode === 'renew' || mode === 'off'}
      <form class="steps" onsubmit={mode === 'start' ? start : mode === 'renew' ? renew : disable}>
        {#if mode === 'renew'}<p class="muted">{t('twofa.codes_new_help')}</p>{/if}
        {#if mode === 'off'}<p class="muted">{t('twofa.disable_help')}</p>{/if}
        <label class="field">{t('account.pw_current')}
          <input type="password" bind:value={password} autocomplete="current-password" required />
          {#if mode === 'start'}<small>{t('twofa.password_help')}</small>{/if}
        </label>
        {#if mode === 'off'}
          <label class="field">{t('twofa.code')}
            <input bind:value={code} autocomplete="one-time-code" autocapitalize="none" spellcheck="false" maxlength="14" required />
          </label>
        {/if}
        {#if error}<p class="money-bad" role="alert">{error}</p>{/if}
        <div class="row">
          <button type="button" onclick={() => go('idle')}>{t('common.cancel')}</button>
          <button class={mode === 'off' ? 'danger' : 'primary'} disabled={busy}>
            {mode === 'start' ? t('twofa.continue') : mode === 'renew' ? t('twofa.codes_new') : t('twofa.disable')}
          </button>
        </div>
      </form>
    {:else if info.enabled}
      <p class="state on"><strong>{t('twofa.on', { date: date(info.since) })}</strong></p>
      <p class:warn={info.recovery_left < 3}>{t('twofa.codes_left', { n: info.recovery_left })}</p>
      <div class="row">
        <button onclick={() => go('renew')}>{t('twofa.codes_new')}</button>
        <button class="danger" onclick={() => go('off')}>{t('twofa.disable')}</button>
      </div>
    {:else}
      <p class="state"><strong>{t('twofa.off')}</strong></p>
      <div class="row"><button class="primary" onclick={() => go('start')}>{t('twofa.enable')}</button></div>
    {/if}
  {/if}
</section>

<style>
  h3 { margin: 0.8rem 0 0.3rem; font-size: 1.02rem; }
  .state { margin: 0.6rem 0 0.4rem; }
  .state.on strong { color: var(--ok); }
  .warn { padding: 0.5rem 0.7rem; border-left: 3px solid var(--manquant); background: var(--manquant-voile); color: var(--encre); }
  .steps { display: grid; gap: 0.6rem; max-width: 30rem; margin-top: 0.6rem; }
  .steps p { margin: 0; }
  .qr { background: #fff; padding: 0.3rem; border: 1px solid var(--trait); border-radius: var(--r-s); }
  .secret { font-size: 0.95rem; letter-spacing: 0.04em; overflow-wrap: anywhere; }
  .codes { columns: 2; column-gap: 2rem; margin: 0.6rem 0 0.8rem; padding-left: 1.6rem; max-width: 26rem; }
  .codes li { margin: 0.15rem 0; }
  .codes code { font-size: 1rem; letter-spacing: 0.05em; }
  @media (pointer: fine) { .phone { display: none; } }
</style>
