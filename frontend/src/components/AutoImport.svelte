<!-- SPDX-License-Identifier: AGPL-3.0-or-later — Copyright (C) 2026 David HARPUTOGLU -->
<!-- Réglages de l'import automatique : boîte mail (IMAP) et dossier surveillé. -->
<script>
  import { onMount } from 'svelte';
  import { api } from '../lib/api.js';
  import { toast } from '../lib/store.svelte.js';
  import { date } from '../lib/format.js';
  import { t, tm } from '../lib/i18n.svelte.js';

  let s = $state(null);       // réglages
  let st = $state({});        // derniers passages
  let pw = $state('');
  let busy = $state('');
  let test = $state(null);

  function apply(r) {
    s = { ...r.settings, mail_enabled: r.settings.mail_enabled === '1', watch_enabled: r.settings.watch_enabled === '1' };
    st = r.status;
  }
  onMount(async () => apply(await api.get('/api/auto')));

  async function save(part) {
    const keys = part === 'mail'
      ? ['mail_enabled', 'mail_host', 'mail_port', 'mail_security', 'mail_user', 'mail_folder', 'mail_after', 'mail_move_to', 'mail_senders', 'mail_interval']
      : ['watch_enabled', 'watch_dir', 'watch_interval'];
    const body = Object.fromEntries(keys.map((k) => [k, s[k]]));
    if (part === 'mail' && pw) body.mail_password = pw;
    try {
      apply(await api.put('/api/auto', body));
      pw = '';
      toast(t('auto.saved'), 'ok');
    } catch (e) {
      toast(e.message, 'error');
    }
  }
  async function testMail() {
    busy = 'test';
    test = null;
    try {
      await save('mail');
      test = { ok: true, ...(await api.post('/api/auto/mail/test')) };
    } catch (e) {
      test = { ok: false, error: e.message };
    }
    busy = '';
  }
  async function run(kind) {
    busy = kind;
    try {
      const r = await api.post(`/api/auto/${kind}/run`);
      st = r.status;
      const res = r.result;
      if (res.ok === false) toast(tm(res.error), 'error');
      else toast(t('auto.run_done', { n: res.documents ?? 0 }), 'ok');
    } catch (e) {
      toast(e.message, 'error');
    }
    busy = '';
  }
  const when = (iso) => (iso ? `${date(iso)} ${iso.slice(11, 16)}` : '');
  function summary(last) {
    if (!last) return t('auto.never');
    if (last.ok === false) return t('auto.last_error', { when: when(last.at), error: tm(last.error) });
    return t('auto.last_ok', { when: when(last.at), n: last.documents ?? 0, files: last.files ?? 0 });
  }
</script>

{#if s}
  <div class="two">
    <form class="part" onsubmit={(e) => { e.preventDefault(); save('mail'); }}>
      <h3>{t('auto.mail')}</h3>
      <p class="muted-2">{t('auto.mail_help')}</p>
      <label class="check"><input type="checkbox" bind:checked={s.mail_enabled} /> {t('auto.mail_on')}</label>
      <div class="grid">
        <label class="field wide">{t('auto.host')}<input bind:value={s.mail_host} placeholder="imap.example.fr" autocapitalize="none" spellcheck="false" /></label>
        <label class="field">{t('auto.port')}<input bind:value={s.mail_port} inputmode="numeric" /></label>
        <label class="field">{t('auto.security')}
          <select bind:value={s.mail_security}>
            <option value="ssl">SSL/TLS</option><option value="starttls">STARTTLS</option><option value="none">{t('auto.sec_none')}</option>
          </select>
        </label>
        <label class="field wide">{t('auto.user')}<input bind:value={s.mail_user} autocomplete="off" autocapitalize="none" spellcheck="false" /></label>
        <label class="field wide">{t('login.password')}
          <input type="password" bind:value={pw} autocomplete="new-password" placeholder={s.mail_password_set ? t('auto.pw_kept') : ''} />
          <small>{t('auto.pw_help')}</small>
        </label>
        <label class="field">{t('auto.folder')}<input bind:value={s.mail_folder} /></label>
        <label class="field">{t('auto.every')}<input bind:value={s.mail_interval} inputmode="numeric" /></label>
        <label class="field wide">{t('auto.after')}
          <select bind:value={s.mail_after}><option value="seen">{t('auto.after_seen')}</option><option value="move">{t('auto.after_move')}</option></select>
        </label>
        {#if s.mail_after === 'move'}<label class="field wide">{t('auto.move_to')}<input bind:value={s.mail_move_to} /></label>{/if}
        <label class="field wide">{t('auto.senders')}<input bind:value={s.mail_senders} placeholder="@pointp.fr, factures@negoce.fr" /><small>{t('auto.senders_help')}</small></label>
      </div>
      {#if test}
        <p class:money-good={test.ok} class:money-bad={!test.ok}>{test.ok ? t('auto.test_ok', { n: test.messages, unseen: test.unseen }) : test.error}</p>
      {/if}
      <p class="muted status">{summary(st.mail?.last)}</p>
      <div class="row end">
        <button type="button" onclick={testMail} disabled={!!busy}>{busy === 'test' ? t('common.loading') : t('auto.test')}</button>
        <button type="button" onclick={() => run('mail')} disabled={!!busy}>{busy === 'mail' ? t('common.loading') : t('auto.mail_now')}</button>
        <button class="primary" type="submit">{t('common.save')}</button>
      </div>
    </form>

    <form class="part" onsubmit={(e) => { e.preventDefault(); save('dossier'); }}>
      <h3>{t('auto.watch')}</h3>
      <p class="muted-2">{t('auto.watch_help')}</p>
      <label class="check"><input type="checkbox" bind:checked={s.watch_enabled} /> {t('auto.watch_on')}</label>
      <div class="grid">
        <label class="field wide">{t('auto.watch_dir')}
          <input bind:value={s.watch_dir} placeholder={t('auto.watch_dir_ph')} spellcheck="false" />
          {#if s.watch_dir_env}<small>{t('auto.watch_env', { path: s.watch_dir_env })}</small>{/if}
        </label>
        <label class="field">{t('auto.every')}<input bind:value={s.watch_interval} inputmode="numeric" /></label>
      </div>
      <ul class="how">
        <li>{t('auto.watch_how_1')}</li>
        <li>{t('auto.watch_how_2')}</li>
        <li>{t('auto.watch_how_3')}</li>
      </ul>
      <p class="muted status">{summary(st.watch?.last)}</p>
      <div class="row end">
        <button type="button" onclick={() => run('dossier')} disabled={!!busy}>{busy === 'dossier' ? t('common.loading') : t('auto.watch_now')}</button>
        <button class="primary" type="submit">{t('common.save')}</button>
      </div>
    </form>
  </div>
{/if}

<style>
  .two { display: grid; grid-template-columns: repeat(auto-fit, minmax(330px, 1fr)); gap: 1.4rem 2rem; }
  .part { display: grid; gap: 0.65rem; align-content: start; }
  .part h3 { margin: 0; }
  .part p { margin: 0; }
  .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 0.6rem 0.8rem; }
  .grid .wide { grid-column: 1 / -1; }
  small { font-weight: 400; }
  .how { margin: 0; padding-inline-start: 1.1rem; color: var(--encre-2); font-size: 0.92rem; display: grid; gap: 0.2rem; }
  .status { font-size: 0.9rem; }
</style>
