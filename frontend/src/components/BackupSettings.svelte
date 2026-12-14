<!-- SPDX-License-Identifier: AGPL-3.0-or-later — Copyright (C) 2026 David HARPUTOGLU -->
<!-- Sauvegarde chiffrée par mot de passe (tout : bases, documents d'origine, clé des mails) et restauration.
     Administrateurs seulement. Le mot de passe n'est gardé nulle part. -->
<script>
  import { api, withCompany } from '../lib/api.js';
  import { toast } from '../lib/store.svelte.js';
  import { date } from '../lib/format.js';
  import { t } from '../lib/i18n.svelte.js';
  import Modal from './Modal.svelte';

  const MIN = 10;
  let pw = $state('');
  let pw2 = $state('');
  let pwError = $state('');
  let preparing = $state(false);

  function onDownload(ev) {
    pwError = '';
    if (pw.length < MIN) pwError = t('err.backup_password_short', { n: MIN });
    else if (pw !== pw2) pwError = t('backup.mismatch');
    if (pwError) {
      ev.preventDefault();
      return;
    }
    // le formulaire part tel quel : le navigateur enregistre le fichier sans le garder en mémoire
    preparing = true;
    setTimeout(() => { pw = ''; pw2 = ''; }, 0);
    setTimeout(() => (preparing = false), 15000);
  }

  let file = $state(null);
  let rpw = $state('');
  let sure = $state(false);
  let restoring = $state(false);
  let done = $state(null);

  async function restore(ev) {
    ev.preventDefault();
    restoring = true;
    try {
      done = await api.upload('/api/backup/restaurer', file, { password: rpw });
      rpw = '';
    } catch (e) {
      toast(e.message, 'error');
    }
    restoring = false;
  }
</script>

<div class="block">
  <h3>{t('backup.enc_title')}</h3>
  <p class="muted">{t('backup.enc_help')}</p>
  <form method="post" action="/api/backup/chiffree" onsubmit={onDownload} class="fields">
    <input type="text" name="username" autocomplete="username" value="sauvegarde" hidden />
    <label class="field">{t('backup.password')}
      <input type="password" name="password" bind:value={pw} autocomplete="new-password" minlength={MIN} required />
    </label>
    <label class="field">{t('backup.password2')}
      <input type="password" bind:value={pw2} autocomplete="new-password" required />
    </label>
    <small class="span">{t('backup.password_help', { n: MIN })}</small>
    {#if pwError}<p class="span money-bad" role="alert">{pwError}</p>{/if}
    <div class="span row">
      <button class="primary">{t('backup.download')}</button>
      {#if preparing}<span class="muted" role="status">{t('backup.preparing')}</span>{/if}
    </div>
  </form>
</div>

<div class="block">
  <h3>{t('backup.restore_title')}</h3>
  <p class="muted">{t('backup.restore_help')}</p>
  <form onsubmit={restore} class="fields">
    <label class="field">{t('backup.file')}
      <input type="file" accept=".vdfbak" required onchange={(e) => (file = e.currentTarget.files?.[0] ?? null)} />
    </label>
    <label class="field">{t('backup.restore_password')}
      <input type="password" bind:value={rpw} autocomplete="off" required />
    </label>
    <label class="check span">
      <input type="checkbox" bind:checked={sure} />
      <span>{t('backup.restore_confirm')}</span>
    </label>
    <div class="span row">
      <button class="danger" disabled={!file || !rpw || !sure || restoring}>{t('backup.restore_go')}</button>
      {#if restoring}<span class="muted" role="status">{t('backup.restoring')}</span>{/if}
    </div>
  </form>
</div>

<p class="plain">
  <a href={withCompany('/api/backup')}>{t('backup.plain')}</a>
  <small>{t('settings.backup_help')}</small>
</p>

{#if done}
  <Modal title={t('backup.restored_title')} onclose={() => location.reload()}>
    <p>{t('backup.restored_text', { date: date(done.created_at), companies: done.companies.length, documents: done.documents })}</p>
    <p>{t('backup.relogin_help')}</p>
    <div class="row end"><button class="primary" onclick={() => location.reload()}>{t('backup.relogin')}</button></div>
  </Modal>
{/if}

<style>
  .block { padding: 0.9rem 0 1rem; border-top: 1px solid var(--trait); }
  .block:first-child { border-top: 0; padding-top: 0.2rem; }
  h3 { margin: 0 0 0.25rem; font-size: 1.02rem; }
  .fields { display: grid; grid-template-columns: repeat(2, minmax(0, 18rem)); gap: 0.5rem 0.9rem; margin-top: 0.6rem; align-items: end; }
  .span { grid-column: 1 / -1; margin: 0; }
  small.span { color: var(--encre-3); }
  .check { align-items: flex-start; }
  .plain { margin: 0.4rem 0 0; padding-top: 0.8rem; border-top: 1px solid var(--trait); display: grid; gap: 0.15rem; }
  .plain small { color: var(--encre-3); }
  @media (max-width: 700px) { .fields { grid-template-columns: 1fr; } }
</style>
