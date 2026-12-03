<!-- SPDX-License-Identifier: AGPL-3.0-or-later — Copyright (C) 2026 David HARPUTOGLU -->
<script>
  import { api } from '../lib/api.js';
  import { t } from '../lib/i18n.svelte.js';
  import AuthCard from '../components/AuthCard.svelte';
  let { onlogged } = $props();
  let username = $state('');
  let password = $state('');
  let error = $state('');
  let busy = $state(false);
  async function submit(e) {
    e.preventDefault();
    error = '';
    busy = true;
    try {
      const r = await api.post('/api/login', { username, password });
      onlogged?.(r.user);
    } catch (err) {
      error = err.message;
      password = '';
    }
    busy = false;
  }
</script>

<AuthCard title={t('login.title')} onsubmit={submit}>
  <label class="field">{t('login.username')}<input bind:value={username} autocomplete="username" autocapitalize="none" spellcheck="false" required /></label>
  <label class="field">{t('login.password')}<input type="password" bind:value={password} autocomplete="current-password" required /></label>
  {#if error}<p class="err" role="alert">{error}</p>{/if}
  <button class="primary" type="submit" disabled={busy}>{t('login.submit')}</button>
  <p class="help">{t('login.forgot')}</p>
</AuthCard>
