<!-- SPDX-License-Identifier: AGPL-3.0-or-later — Copyright (C) 2026 David HARPUTOGLU -->
<!-- Mon compte : nom affiché, mot de passe ; « forced » : mot de passe provisoire à remplacer avant d'entrer. -->
<script>
  import { api, withCompany } from '../lib/api.js';
  import { app, toast } from '../lib/store.svelte.js';
  import { date } from '../lib/format.js';
  import { t } from '../lib/i18n.svelte.js';
  import AuthCard from '../components/AuthCard.svelte';
  import TwofaSettings from '../components/TwofaSettings.svelte';
  import { RIGHT_GROUPS, scopeText } from '../lib/rights.js';
  let { forced = false, ondone, onlogout } = $props();
  let pw = $state({ current: '', new: '', confirm: '' });
  let name = $state(app.me?.display_name ?? '');
  let error = $state('');
  let busy = $state(false);

  async function changePw(e) {
    e?.preventDefault();
    error = '';
    if (pw.new !== pw.confirm) return (error = t('account.pw_mismatch'));
    busy = true;
    try {
      const r = await api.post('/api/me/password', { current: pw.current, new: pw.new });
      app.me = r.user;
      pw = { current: '', new: '', confirm: '' };
      toast(t('account.pw_changed'), 'ok');
      ondone?.(r.user);
    } catch (err) {
      error = err.message;
    }
    busy = false;
  }
  async function saveName() {
    app.me = await api.put('/api/me', { display_name: name });
    toast(t('account.saved'), 'ok');
  }

  // résumé périodique par mail
  let email = $state(app.me?.email ?? '');
  let digestFreq = $state(app.me?.digest ?? '');
  let sending = $state(false);
  async function saveDigest(e) {
    e?.preventDefault();
    try {
      app.me = await api.put('/api/me', { email, digest: digestFreq });
      toast(t('account.saved'), 'ok');
    } catch (err) { toast(err.message, 'error'); }
  }
  async function sendNow() {
    sending = true;
    try {
      if (email !== (app.me?.email ?? '')) app.me = await api.put('/api/me', { email });
      const r = await api.post('/api/me/resume/envoyer');
      toast(t('digestui.sent', { to: r.to }), 'ok');
    } catch (err) { toast(err.message, 'error'); }
    sending = false;
  }
  const me = $derived(app.me);

  // plusieurs entreprises : écran « Toutes les entreprises » dans le menu, au choix de chacun
  async function saveAllView(on) {
    try {
      app.me = await api.put('/api/me', { all_companies_view: on });
      toast(t('account.saved'), 'ok');
    } catch (err) { toast(err.message, 'error'); }
  }
</script>

{#if forced}
  <AuthCard title={t('account.forced_title')} onsubmit={changePw}>
    <p class="help">{t('account.forced_intro', { name: me?.display_name || me?.username })}</p>
    <label class="field">{t('account.pw_current')}<input type="password" bind:value={pw.current} autocomplete="current-password" required /></label>
    <label class="field">{t('account.pw_new')}<input type="password" bind:value={pw.new} autocomplete="new-password" minlength="8" required /><small>{t('account.pw_rule')}</small></label>
    <label class="field">{t('account.pw_confirm')}<input type="password" bind:value={pw.confirm} autocomplete="new-password" required /></label>
    {#if error}<p class="err" role="alert">{error}</p>{/if}
    <button class="primary" type="submit" disabled={busy}>{t('account.pw_submit')}</button>
    <button type="button" class="link" onclick={onlogout}>{t('account.logout')}</button>
  </AuthCard>
{:else if me}
  <div class="page-head"><div><h1>{t('account.title')}</h1><p>{t('account.intro')}</p></div></div>
  <div class="cols">
    <section class="sheet pad">
      <h2>{t('account.identity')}</h2>
      <dl>
        <dt>{t('login.username')}</dt><dd>{me.username}</dd>
        <dt>{t('users.role')}</dt><dd>{me.is_admin ? t('role.admin') : me.role ? t('role.' + me.role) : t('role.custom')}</dd>
        <dt>{t('users.chantiers')}</dt><dd>{scopeText(me.chantiers, 'chantiers')}</dd>
        <dt>{t('users.suppliers')}</dt><dd>{scopeText(me.suppliers, 'suppliers', app.suppliers)}</dd>
        {#if me.expires_at}<dt>{t('users.expires')}</dt><dd>{date(me.expires_at)}</dd>{/if}
      </dl>
      <label class="field">{t('users.display_name')}
        <span class="row"><input class="grow" bind:value={name} placeholder={t('users.display_name_ph')} /><button onclick={saveName}>{t('common.save')}</button></span>
      </label>
      {#if (app.info?.companies ?? []).length > 1}
        <label class="check all-view">
          <input type="checkbox" checked={me.all_companies_view} onchange={(e) => saveAllView(e.currentTarget.checked)} />
          <span>{t('co.show_all')}<small>{t('co.show_all_help')}</small></span>
        </label>
      {/if}
    </section>
    <form class="sheet pad digest" onsubmit={saveDigest}>
      <h2>{t('digestui.title')}</h2>
      <p class="muted-2">{t('digestui.help')}</p>
      <label class="field">{t('digestui.email')}<input type="email" bind:value={email} autocomplete="email" autocapitalize="none" spellcheck="false" /></label>
      <fieldset>
        <legend>{t('digestui.how_often')}</legend>
        <label class="check"><input type="radio" bind:group={digestFreq} value="" /> {t('digestui.never')}</label>
        <label class="check"><input type="radio" bind:group={digestFreq} value="weekly" /> {t('digestui.weekly')}</label>
        <label class="check"><input type="radio" bind:group={digestFreq} value="daily" /> {t('digestui.daily')}</label>
      </fieldset>
      <div class="row end">
        <a class="btn" href={withCompany('/api/me/resume')} target="_blank" rel="noopener">{t('digestui.preview')}</a>
        <button type="button" onclick={sendNow} disabled={sending || !email.trim()}>{sending ? t('common.loading') : t('digestui.send_now')}</button>
        <button class="primary" type="submit">{t('common.save')}</button>
      </div>
    </form>
    <form class="sheet pad pwform" onsubmit={changePw}>
      <h2>{t('account.pw_title')}</h2>
      <label class="field">{t('account.pw_current')}<input type="password" bind:value={pw.current} autocomplete="current-password" required /></label>
      <label class="field">{t('account.pw_new')}<input type="password" bind:value={pw.new} autocomplete="new-password" minlength="8" required /><small>{t('account.pw_rule')}</small></label>
      <label class="field">{t('account.pw_confirm')}<input type="password" bind:value={pw.confirm} autocomplete="new-password" required /></label>
      {#if error}<p class="money-bad" role="alert">{error}</p>{/if}
      <p class="muted">{t('account.pw_others')}</p>
      <div class="row end"><button class="primary" type="submit" disabled={busy}>{t('account.pw_submit')}</button></div>
    </form>
    <TwofaSettings />
    <section class="sheet pad rights">
      <h2>{t('account.rights')}</h2>
      {#each RIGHT_GROUPS as g}
        <h3>{t('rgroup.' + g.id)}</h3>
        <ul>
          {#each g.rights as r}
            <li class:off={!(me.is_admin || me.rights.includes(r))}><span aria-hidden="true">{me.is_admin || me.rights.includes(r) ? '✓' : '–'}</span> {t('right.' + r)}</li>
          {/each}
        </ul>
      {/each}
    </section>
  </div>
{/if}

<style>
  .all-view { align-items: flex-start; margin-top: 0.9rem; }
  .all-view span { display: grid; gap: 0.1rem; }
  .all-view small { color: var(--encre-3); }
  .cols { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 1rem; align-items: start; }
  .cols h2 { margin-bottom: 0.8rem; }
  dl { display: grid; grid-template-columns: max-content 1fr; gap: 0.35rem 1rem; margin: 0 0 1rem; }
  dt { color: var(--encre-3); }
  dd { margin: 0; font-weight: 600; }
  .pwform, .digest { display: grid; gap: 0.75rem; }
  .digest h2, .digest p { margin: 0; }
  fieldset { border: 0; padding: 0; margin: 0; display: grid; gap: 0.3rem; }
  legend { font-weight: 600; font-size: 0.92rem; margin-bottom: 0.2rem; padding: 0; }
  .pwform h2 { margin-bottom: 0; }
  small { font-weight: 400; }
  .rights h3 { font-size: 0.95rem; margin: 0.8rem 0 0.25rem; color: var(--encre-2); }
  .rights ul { list-style: none; padding: 0; margin: 0; display: grid; gap: 0.15rem; }
  .rights li span { display: inline-block; width: 1.1rem; color: var(--ok); font-weight: 700; }
  .rights li.off { color: var(--encre-3); }
  .rights li.off span { color: var(--encre-3); }
</style>
