<!-- SPDX-License-Identifier: AGPL-3.0-or-later — Copyright (C) 2026 David HARPUTOGLU -->
<!-- Connexion sécurisée (HTTPS) : état, activation (au prochain lancement), adresses du certificat et certificat à
     installer sur les appareils. Administrateurs seulement. -->
<script>
  import { onMount } from 'svelte';
  import { api } from '../lib/api.js';
  import { toast } from '../lib/store.svelte.js';
  import { date } from '../lib/format.js';
  import { t } from '../lib/i18n.svelte.js';

  let info = $state(null);
  let busy = $state(false);
  let caChanged = $state(false);

  onMount(async () => {
    try {
      info = await api.get('/api/https');
    } catch (e) {
      toast(e.message, 'error');
    }
  });

  async function save(body) {
    busy = true;
    try {
      const r = await api.put('/api/https', body);
      caChanged = caChanged || r.ca_changed;
      info = r;
    } catch (e) {
      toast(e.message, 'error');
    }
    busy = false;
  }

  const nextUrl = $derived(info ? `${info.mode === 'off' ? 'http' : 'https'}://${location.host}/` : '');
  const state = $derived(info ? t(`https.state_${info.mode}`) : '');
</script>

{#if info}
  <p class="muted">{t('https.help')}</p>

  <div class="state" class:on={info.mode !== 'off'}>
    <strong>{state}</strong>
    {#if info.source === 'app'}
      <button class={info.mode === 'off' ? 'primary' : ''} disabled={busy} onclick={() => save({ active: info.mode === 'off' })}>
        {info.mode === 'off' ? t('https.enable') : t('https.disable')}
      </button>
    {/if}
  </div>
  {#if info.source === 'env'}<p class="muted">{t('https.env')}</p>{/if}

  {#if info.restart}
    <p class="notice" role="status">{t('https.restart', { url: nextUrl })}</p>
  {/if}

  {#if info.mode !== 'off' && info.names.length}
    <dl>
      <dt>{t('https.names')}</dt>
      <dd>{info.names.join(', ')}</dd>
      {#if info.expires}<dd class="muted">{t(info.mode === 'auto' ? 'https.expires_auto' : 'https.expires', { date: date(info.expires) })}</dd>{/if}
    </dl>
  {/if}

  {#if info.mode === 'auto' && info.host_covered === false}
    <p class="notice warn">
      {t('https.host_missing', { host: info.host })}
      <button disabled={busy} onclick={() => save({ add_host: true })}>{t('https.add_host')}</button>
    </p>
  {/if}

  {#if info.mode === 'auto' && info.ca}
    <div class="ca">
      <h3>{t('https.ca_title')}</h3>
      {#if caChanged}<p class="notice warn" role="status">{t('https.ca_changed')}</p>{/if}
      <p class="muted">{t('https.ca_help')}</p>
      <p><a class="btn" href="/api/https/certificat" download>{t('https.ca_download')}</a></p>
      <ul>
        <li>{t('https.ca_windows')}</li>
        <li>{t('https.ca_mac')}</li>
        <li>{t('https.ca_android')}</li>
        <li>{t('https.ca_apple')}</li>
      </ul>
      <p class="fp"><small>{t('https.ca_fingerprint')}</small><br /><code>{info.ca.fingerprint}</code></p>
    </div>
  {/if}
{/if}

<style>
  .state { display: flex; align-items: center; gap: 0.9rem; flex-wrap: wrap; margin: 0.7rem 0 0.3rem; }
  .state strong { font-weight: 600; }
  .state.on strong { color: var(--ok); }
  .notice { margin: 0.5rem 0; padding: 0.55rem 0.75rem; border-left: 3px solid var(--trait-fort); background: var(--calque); }
  .notice.warn { border-left-color: var(--manquant); background: var(--manquant-voile); color: var(--encre); display: flex; gap: 0.8rem; align-items: center; flex-wrap: wrap; }
  dl { margin: 0.6rem 0; }
  dt { font-size: 0.9rem; color: var(--encre-3); }
  dd { margin: 0.1rem 0 0; overflow-wrap: anywhere; }
  .ca { margin-top: 0.9rem; padding-top: 0.8rem; border-top: 1px solid var(--trait); }
  h3 { margin: 0 0 0.25rem; font-size: 1.02rem; }
  ul { margin: 0.5rem 0; padding-left: 1.2rem; display: grid; gap: 0.3rem; }
  .fp code { font-size: 0.78rem; overflow-wrap: anywhere; }
</style>
