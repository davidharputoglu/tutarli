<!-- SPDX-License-Identifier: AGPL-3.0-or-later — Copyright (C) 2026 David HARPUTOGLU -->
<!-- Première ouverture : création du compte administrateur (ou d'un nouveau, après « reinitialiser-admin »). -->
<script>
  import { api } from '../lib/api.js';
  import { app } from '../lib/store.svelte.js';
  import { t, i18n } from '../lib/i18n.svelte.js';
  import AuthCard from '../components/AuthCard.svelte';
  import ActivityChoice from '../components/ActivityChoice.svelte';
  let { ondone } = $props();
  let f = $state({ username: '', display_name: '', password: '', confirm: '', temporary_password: false, expires_at: '', setup_code: '' });
  let error = $state('');
  let busy = $state(false);
  let created = $state(null);  // mot de passe provisoire : message pour l'installateur
  const reset = $derived(app.info?.setup_reset);
  const needsCode = $derived(app.info?.setup_needs_code);
  let activity = $state(app.info?.activity || 'autre');
  let companyName = $state('');

  async function submit(e) {
    e.preventDefault();
    error = '';
    if (f.password !== f.confirm) return (error = t('account.pw_mismatch'));
    busy = true;
    try {
      const r = await api.post('/api/setup', {
        ...f, expires_at: f.expires_at || null, lang: i18n.lang, ...(reset ? {} : { activity, company_name: companyName }),
      });
      if (r.logged_in) ondone?.(r);
      else created = r;
    } catch (err) {
      error = err.message;
    }
    busy = false;
  }
</script>

{#if created}
  <AuthCard title={t('setup.created_title')} onsubmit={(e) => { e.preventDefault(); ondone?.(created); }}>
    <p>{t('setup.created_temp', { name: created.user.username })}</p>
    <button class="primary" type="submit">{t('setup.to_login')}</button>
  </AuthCard>
{:else}
  <AuthCard title={reset ? t('setup.reset_title') : t('setup.title')} onsubmit={submit} wide>
    <p class="help">{reset ? t('setup.reset_intro') : t('setup.intro')}</p>
    {#if needsCode}
      <label class="field">{t('setup.code')}
        <input bind:value={f.setup_code} inputmode="numeric" autocomplete="one-time-code" placeholder="0000-0000" required />
        <small>{t('setup.code_help')}</small>
      </label>
    {/if}
    <label class="field">{t('login.username')}<input bind:value={f.username} autocomplete="username" autocapitalize="none" spellcheck="false" required /></label>
    <label class="field">{t('users.display_name')}<input bind:value={f.display_name} autocomplete="name" placeholder={t('users.display_name_ph')} /></label>
    <label class="field">{t('login.password')}<input type="password" bind:value={f.password} autocomplete="new-password" minlength="8" required /><small>{t('account.pw_rule')}</small></label>
    <label class="field">{t('account.pw_confirm')}<input type="password" bind:value={f.confirm} autocomplete="new-password" required /></label>
    {#if !reset}
      <label class="field">{t('co.setup_name')}
        <input bind:value={companyName} autocomplete="organization" maxlength="120" />
        <small>{t('co.setup_name_help')}</small>
      </label>
      <fieldset class="activity">
        <legend>{t('act.ask_title')}</legend>
        <p class="help">{t('act.ask_help')}</p>
        <ActivityChoice bind:value={activity} />
      </fieldset>
    {/if}
    <label class="check"><input type="checkbox" bind:checked={f.temporary_password} /> {t('users.temporary_pw')}</label>
    <p class="help">{t('setup.temp_help')}</p>
    <details>
      <summary>{t('users.more')}</summary>
      <label class="field">{t('users.expires')}<input type="date" bind:value={f.expires_at} /><small>{t('users.expires_help')}</small></label>
    </details>
    {#if error}<p class="err" role="alert">{error}</p>{/if}
    <button class="primary" type="submit" disabled={busy}>{t('setup.submit')}</button>
  </AuthCard>
{/if}

<style>
  details { font-size: 0.92rem; }
  summary { cursor: pointer; color: var(--turquoise); font-weight: 600; margin-bottom: 0.5rem; }
  small { font-weight: 400; }
  fieldset.activity { border: 0; padding: 0; margin: 0.4rem 0 0.2rem; min-width: 0; }
  fieldset.activity legend { font-weight: 600; padding: 0; margin-bottom: 0.2rem; }
</style>
