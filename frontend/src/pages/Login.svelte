<!-- SPDX-License-Identifier: AGPL-3.0-or-later — Copyright (C) 2026 David HARPUTOGLU -->
<!-- Connexion : mot de passe, puis code du téléphone si la double authentification est activée. -->
<script>
  import { api } from '../lib/api.js';
  import { toast } from '../lib/store.svelte.js';
  import { t } from '../lib/i18n.svelte.js';
  import AuthCard from '../components/AuthCard.svelte';
  let { onlogged } = $props();
  let username = $state('');
  let password = $state('');
  let code = $state('');
  let step = $state('password'); // password | code | recovery
  let error = $state('');
  let busy = $state(false);

  async function submit(e) {
    e.preventDefault();
    error = '';
    busy = true;
    try {
      const r = await api.post('/api/login', { username, password });
      password = '';
      if (r.need_code) step = 'code';
      else onlogged?.(r.user);
    } catch (err) {
      error = err.message;
      password = '';
    }
    busy = false;
  }

  async function submitCode(e) {
    e.preventDefault();
    error = '';
    busy = true;
    try {
      const r = await api.post('/api/login/code', { code });
      if (r.recovery_left != null) toast(t('login.recovery_used', { n: r.recovery_left }));
      onlogged?.(r.user);
    } catch (err) {
      error = err.message;
      code = '';
      if (err.key === 'err.twofa_expired') step = 'password';
    }
    busy = false;
  }

  function switchTo(s) {
    step = s;
    code = '';
    error = '';
  }
</script>

{#if step === 'password'}
  <AuthCard title={t('login.title')} onsubmit={submit}>
    <label class="field">{t('login.username')}<input bind:value={username} autocomplete="username" autocapitalize="none" spellcheck="false" required /></label>
    <label class="field">{t('login.password')}<input type="password" bind:value={password} autocomplete="current-password" required /></label>
    {#if error}<p class="err" role="alert">{error}</p>{/if}
    <button class="primary" type="submit" disabled={busy}>{t('login.submit')}</button>
    <p class="help">{t('login.forgot')}</p>
  </AuthCard>
{:else}
  <AuthCard title={t('login.code_title')} onsubmit={submitCode}>
    {#if step === 'code'}
      <p class="help">{t('login.code_help')}</p>
      <!-- svelte-ignore a11y_autofocus -->
      <label class="field">{t('login.code')}
        <input bind:value={code} autocomplete="one-time-code" inputmode="numeric" pattern="[0-9 ]*" maxlength="7" autofocus required />
      </label>
    {:else}
      <p class="help">{t('login.recovery_help')}</p>
      <!-- svelte-ignore a11y_autofocus -->
      <label class="field">{t('login.recovery')}
        <input bind:value={code} autocomplete="off" autocapitalize="none" spellcheck="false" maxlength="14" autofocus required />
      </label>
    {/if}
    {#if error}<p class="err" role="alert">{error}</p>{/if}
    <button class="primary" type="submit" disabled={busy}>{t('login.verify')}</button>
    <p class="help">
      {#if step === 'code'}
        <button type="button" class="link" onclick={() => switchTo('recovery')}>{t('login.use_recovery')}</button>
      {:else}
        <button type="button" class="link" onclick={() => switchTo('code')}>{t('login.use_code')}</button>
      {/if}
    </p>
  </AuthCard>
{/if}
