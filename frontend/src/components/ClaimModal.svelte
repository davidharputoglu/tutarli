<!-- SPDX-License-Identifier: AGPL-3.0-or-later — Copyright (C) 2026 David HARPUTOGLU -->
<!-- Courrier de réclamation : une lettre au fournisseur pour une ou plusieurs de ses factures, à imprimer,
     à copier, à ouvrir dans la messagerie ou à envoyer par l'application. -->
<script>
  import { onMount } from 'svelte';
  import { api, qs, withCompany } from '../lib/api.js';
  import { app, toast } from '../lib/store.svelte.js';
  import { money } from '../lib/format.js';
  import { i18n, t, LANGS } from '../lib/i18n.svelte.js';
  import Modal from './Modal.svelte';

  let { documents, onclose, ondone } = $props();
  let draft = $state(null);
  let lang = $state(i18n.lang);
  let to = $state('');
  let saveEmail = $state(false);
  let subject = $state('');
  let text = $state('');
  let attach = $state(true);
  let mark = $state(true);
  let busy = $state(false);
  let error = $state('');

  const langs = $derived(app.info?.ui_languages ?? ['fr']);
  const ids = $derived(documents.join(','));
  const edited = $derived(draft && text !== draft.text);

  async function load() {
    error = '';
    try {
      draft = await api.get('/api/reclamations' + qs({ documents: ids, lang }));
      subject = draft.subject;
      text = draft.text;
      if (!to) to = draft.supplier.email ?? '';
    } catch (e) {
      error = e.message;
    }
  }
  onMount(load);

  const total = $derived(draft ? draft.totals.map((x) => money(x.amount, x.currency)).join(' + ') : '');
  const letterUrl = $derived(withCompany('/api/reclamations/lettre' + qs({ documents: ids, lang })));
  const mailto = $derived(`mailto:${encodeURIComponent(to.trim())}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(text)}`);

  async function markClaimed() {
    if (!mark) return;
    try {
      const r = await api.post('/api/reclamations/marquer', { documents });
      if (r.marked) toast(t('claimmail.marked', { n: r.marked }), 'ok');
      ondone?.();
    } catch (e) { toast(e.message, 'error'); }
  }
  async function printLetter() {
    window.open(letterUrl, '_blank', 'noopener');
    await markClaimed();
  }
  async function copy() {
    try {
      await navigator.clipboard.writeText(`${subject}\n\n${text}`);
      toast(t('claimmail.copied'), 'ok');
    } catch { toast(t('claimmail.copy_failed'), 'error'); }
  }
  async function openMail() {
    location.href = mailto;
    await markClaimed();
  }
  async function send() {
    busy = true;
    try {
      const r = await api.post('/api/reclamations/envoyer', {
        documents, lang, to, subject, text: edited ? text : null, attach_reports: attach, mark,
        save_email: saveEmail,
      });
      toast(t('claimmail.sent', { to: r.to.join(', ') }), 'ok');
      ondone?.();
      onclose?.();
    } catch (e) { toast(e.message, 'error'); }
    busy = false;
  }
</script>

<Modal wide title={draft ? t('claimmail.title', { supplier: draft.supplier.name }) : t('claimmail.title_short')} {onclose}>
  {#if error}
    <p class="notice">{error}</p>
  {:else if draft}
    <div class="sum">
      <p>
        {t('claimmail.summary', { n: draft.documents.length, total })}
        {#each draft.documents as d (d.id)}
          <span class="doc">{d.number ?? '—'} <b>{money(d.amount, d.currency)}</b></span>
        {/each}
      </p>
      {#if !draft.company_ready}<p class="notice">{app.me?.is_admin ? t('claimmail.no_company_admin') : t('claimmail.no_company')}</p>{/if}
    </div>

    <div class="grid">
      {#if langs.length > 1}
        <label class="field">{t('claimmail.lang')}
          <select value={lang} onchange={(e) => { lang = e.target.value; load(); }}>{#each langs as l}<option value={l}>{LANGS[l]?.name ?? l}</option>{/each}</select>
        </label>
      {/if}
      <label class="field wide">{t('claimmail.to')}
        <input type="email" bind:value={to} placeholder={t('claimmail.to_ph')} autocapitalize="none" spellcheck="false" />
        {#if to.trim() && to.trim() !== (draft.supplier.email ?? '')}
          <label class="check small"><input type="checkbox" bind:checked={saveEmail} /> {t('claimmail.save_email')}</label>
        {/if}
      </label>
      <label class="field full">{t('claimmail.subject')}<input bind:value={subject} /></label>
      <label class="field full">
        <span class="spread"><span>{t('claimmail.text')}</span>{#if edited}<button class="link" type="button" onclick={() => (text = draft.text)}>{t('claimmail.reset')}</button>{/if}</span>
        <textarea rows="13" bind:value={text} dir={lang === 'ar' || lang === 'ug' ? 'rtl' : 'ltr'}></textarea>
        {#if edited}<small class="muted-2">{t('claimmail.edited')}</small>{/if}
      </label>
    </div>

    <div class="opts">
      <label class="check"><input type="checkbox" bind:checked={attach} /> {t('claimmail.attach')}</label>
      <label class="check"><input type="checkbox" bind:checked={mark} /> {t('claimmail.mark')}</label>
    </div>

    <div class="actions">
      <div class="row">
        <button type="button" onclick={printLetter}>{t('claimmail.print')}</button>
        <button type="button" onclick={copy}>{t('claimmail.copy')}</button>
        <button type="button" onclick={openMail} disabled={!to.trim()}>{t('claimmail.open_mail')}</button>
      </div>
      <div class="row">
        {#if !draft.smtp_ready}<small class="muted-2">{app.me?.is_admin ? t('claimmail.no_smtp_admin') : t('claimmail.no_smtp')}</small>{/if}
        <button class="primary" type="button" onclick={send} disabled={busy || !draft.smtp_ready || !to.trim()}>{busy ? t('common.loading') : t('claimmail.send')}</button>
      </div>
    </div>
  {:else}
    <p class="muted">{t('common.loading')}</p>
  {/if}
</Modal>

<style>
  .sum p { margin: 0 0 0.6rem; }
  .doc { display: inline-block; margin-inline-start: 0.6rem; color: var(--encre-2); }
  .doc b { color: var(--ecart); }
  .grid { display: grid; grid-template-columns: 1fr 2fr; gap: 0.6rem 0.8rem; }
  .grid .full { grid-column: 1 / -1; }
  .grid .wide:only-child, .grid > .wide:first-child { grid-column: 1 / -1; }
  textarea { width: 100%; font-family: inherit; font-size: 0.92rem; line-height: 1.45; }
  .check.small { font-weight: 400; font-size: 0.88rem; margin-top: 0.25rem; }
  .opts { display: flex; flex-wrap: wrap; gap: 0.4rem 1.4rem; margin: 0.8rem 0; }
  .actions { display: flex; justify-content: space-between; align-items: center; gap: 0.8rem; flex-wrap: wrap; }
  .actions small { max-width: 34ch; }
  @media (max-width: 640px) { .grid { grid-template-columns: 1fr; } }
</style>
