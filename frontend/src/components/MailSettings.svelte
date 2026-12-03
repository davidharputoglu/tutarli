<!-- SPDX-License-Identifier: AGPL-3.0-or-later — Copyright (C) 2026 David HARPUTOGLU -->
<!-- Courriers et mails : en-tête des courriers de réclamation, serveur d'envoi, résumé périodique. -->
<script>
  import { onMount } from 'svelte';
  import { api } from '../lib/api.js';
  import { app, toast } from '../lib/store.svelte.js';
  import { locale, t } from '../lib/i18n.svelte.js';

  let s = $state(null);
  let pw = $state('');
  let testTo = $state(app.me?.email ?? '');
  let busy = $state(false);
  let test = $state(null);

  onMount(async () => (s = await api.get('/api/envoi')));

  const KEYS = {
    company: ['company_name', 'company_address', 'company_city', 'company_phone', 'company_email', 'company_signatory'],
    smtp: ['smtp_host', 'smtp_port', 'smtp_security', 'smtp_user', 'smtp_from', 'smtp_from_name'],
    digest: ['digest_weekday', 'digest_hour', 'app_url'],
  };
  async function save(part) {
    const body = Object.fromEntries(KEYS[part].map((k) => [k, s[k]]));
    if (part === 'smtp' && pw) body.smtp_password = pw;
    try {
      s = await api.put('/api/envoi', body);
      pw = '';
      toast(t('mailset.saved'), 'ok');
      return true;
    } catch (e) {
      toast(e.message, 'error');
      return false;
    }
  }
  async function sendTest() {
    busy = true;
    test = null;
    try {
      if (await save('smtp')) {
        await api.post('/api/envoi/test', { to: testTo });
        test = { ok: true };
      }
    } catch (e) {
      test = { ok: false, error: e.message };
    }
    busy = false;
  }
  // jours de la semaine dans la langue de l'interface (1 = lundi)
  const days = $derived.by(() => {
    const f = new Intl.DateTimeFormat(locale(), { weekday: 'long' });
    return [1, 2, 3, 4, 5, 6, 7].map((d) => [String(d), f.format(new Date(2024, 0, d))]);  // 1er janvier 2024 : un lundi
  });
  const hours = Array.from({ length: 24 }, (_, h) => String(h));
</script>

{#if s}
  <div class="three">
    <form class="part" onsubmit={(e) => { e.preventDefault(); save('company'); }}>
      <h3>{t('mailset.company')}</h3>
      <p class="muted-2">{t('mailset.company_help')}</p>
      <label class="field">{t('mailset.company_name')}<input bind:value={s.company_name} autocomplete="organization" /></label>
      <label class="field">{t('mailset.company_address')}<textarea rows="3" bind:value={s.company_address} autocomplete="street-address"></textarea></label>
      <div class="grid">
        <label class="field">{t('mailset.company_city')}<input bind:value={s.company_city} placeholder={t('mailset.company_city_ph')} /></label>
        <label class="field">{t('mailset.company_phone')}<input bind:value={s.company_phone} autocomplete="tel" /></label>
      </div>
      <label class="field">{t('mailset.company_email')}<input type="email" bind:value={s.company_email} autocapitalize="none" spellcheck="false" /><small>{t('mailset.company_email_help')}</small></label>
      <label class="field">{t('mailset.signatory')}<input bind:value={s.company_signatory} placeholder={t('mailset.signatory_ph')} /></label>
      <div class="row end"><button class="primary" type="submit">{t('common.save')}</button></div>
    </form>

    <form class="part" onsubmit={(e) => { e.preventDefault(); save('smtp'); }}>
      <h3>{t('mailset.smtp')}</h3>
      {#if s.smtp_inherited}<p class="notice info">{t('co.smtp_inherited', { name: s.smtp_inherited_from || t('co.unnamed') })}</p>{/if}
      <p class="muted-2">{t('mailset.smtp_help')}</p>
      <div class="grid">
        <label class="field wide">{t('mailset.host')}<input bind:value={s.smtp_host} placeholder="smtp.example.fr" autocapitalize="none" spellcheck="false" /></label>
        <label class="field">{t('auto.port')}<input bind:value={s.smtp_port} inputmode="numeric" /></label>
        <label class="field">{t('auto.security')}
          <select bind:value={s.smtp_security}>
            <option value="starttls">STARTTLS</option><option value="ssl">SSL/TLS</option><option value="none">{t('auto.sec_none')}</option>
          </select>
        </label>
        <label class="field wide">{t('auto.user')}<input bind:value={s.smtp_user} autocomplete="off" autocapitalize="none" spellcheck="false" /></label>
        <label class="field wide">{t('login.password')}
          <input type="password" bind:value={pw} autocomplete="new-password" placeholder={s.smtp_password_set ? t('auto.pw_kept') : ''} />
          <small>{t('mailset.pw_help')}</small>
        </label>
        <label class="field wide">{t('mailset.from')}<input type="email" bind:value={s.smtp_from} placeholder={s.smtp_user || 'factures@example.fr'} autocapitalize="none" spellcheck="false" /></label>
        <label class="field wide">{t('mailset.from_name')}<input bind:value={s.smtp_from_name} placeholder={s.company_name || app.info?.edition.name} /></label>
      </div>
      <p class="muted status">{s.smtp_ready ? t('mailset.ready') : t('mailset.not_ready')}</p>
      <div class="test">
        <label class="field grow">{t('mailset.test_to')}<input type="email" bind:value={testTo} autocapitalize="none" spellcheck="false" /></label>
        <button type="button" onclick={sendTest} disabled={busy || !testTo.trim() || !s.smtp_host}>{busy ? t('common.loading') : t('mailset.test')}</button>
      </div>
      {#if test}<p class:money-good={test.ok} class:money-bad={!test.ok}>{test.ok ? t('mailset.test_ok', { to: testTo }) : test.error}</p>{/if}
      <div class="row end"><button class="primary" type="submit">{t('common.save')}</button></div>
    </form>

    <form class="part" onsubmit={(e) => { e.preventDefault(); save('digest'); }}>
      <h3>{t('mailset.digest')}</h3>
      <p class="muted-2">{t('mailset.digest_help')}</p>
      <div class="grid">
        <label class="field">{t('mailset.weekday')}
          <select bind:value={s.digest_weekday}>{#each days as [v, name] (v)}<option value={v}>{name}</option>{/each}</select>
        </label>
        <label class="field">{t('mailset.hour')}
          <select bind:value={s.digest_hour}>{#each hours as h (h)}<option value={h}>{h.padStart(2, '0')}:00</option>{/each}</select>
        </label>
      </div>
      <label class="field">{t('mailset.app_url')}<input bind:value={s.app_url} placeholder={s.app_url_guess} autocapitalize="none" spellcheck="false" /><small>{t('mailset.app_url_help')}</small></label>
      <p class="muted-2">{t('mailset.digest_who')}</p>
      <div class="row end"><button class="primary" type="submit">{t('common.save')}</button></div>
    </form>
  </div>
{/if}

<style>
  .three { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 1.4rem 2rem; }
  .part { display: grid; gap: 0.65rem; align-content: start; }
  .part h3, .part p { margin: 0; }
  .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 0.6rem 0.8rem; }
  .grid .wide { grid-column: 1 / -1; }
  small { font-weight: 400; }
  .status { font-size: 0.9rem; }
  .test { display: flex; gap: 0.6rem; align-items: flex-end; }
  textarea { width: 100%; font-family: inherit; }
</style>
