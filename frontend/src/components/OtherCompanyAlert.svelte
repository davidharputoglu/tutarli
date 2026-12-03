<!-- SPDX-License-Identifier: AGPL-3.0-or-later — Copyright (C) 2026 David HARPUTOGLU -->
<!-- Fenêtre rouge : document adressé à une autre entreprise de l'application que celle ouverte.
     Le déplacer là-bas, le garder ici, ou le supprimer. -->
<script>
  import { api } from '../lib/api.js';
  import { app, can, toast } from '../lib/store.svelte.js';
  import { t } from '../lib/i18n.svelte.js';

  // doc : { id, number, supplier_name, autre_entreprise: { id, name, can_move } }
  let { doc, onclose, ondone } = $props();
  let dlg;
  let moveBtn = $state();
  let keepBtn = $state();
  let busy = $state(false);
  $effect(() => {
    dlg?.showModal();
    // Entrée déplace (ou garde) le document : jamais « supprimer » par mégarde
    (moveBtn ?? keepBtn)?.focus();
  });

  const other = $derived(doc.autre_entreprise);
  const current = $derived((app.info?.companies ?? []).find((c) => c.id === app.info?.company)?.name || t('co.unnamed'));

  async function move() {
    busy = true;
    try {
      const r = await api.post(`/api/documents/${doc.id}/deplacer`, { company_id: other.id });
      toast(t('co.moved', { name: r.company.name || other.name }), 'ok');
      ondone?.('moved');
      dlg.close();
    } catch (e) {
      toast(e.message, 'error');
    }
    busy = false;
  }
  async function remove() {
    busy = true;
    try {
      await api.del(`/api/documents/${doc.id}`);
      ondone?.('deleted');
      dlg.close();
    } catch (e) {
      toast(e.message, 'error');
    }
    busy = false;
  }
</script>

<dialog bind:this={dlg} class="alert" onclose={onclose} aria-labelledby="oc-title">
  <div class="bar" aria-hidden="true"></div>
  <div class="inner">
    <h2 id="oc-title">{t('co.wrong_title', { current })}</h2>
    <p class="lead">{t('co.wrong_text', { other: other.name, current })}</p>
    {#if doc.number || doc.supplier_name}
      <p class="doc">{[doc.supplier_name, doc.number].filter(Boolean).join(' — ')}</p>
    {/if}
    {#if !other.can_move}<p class="muted">{t('co.no_move_right', { other: other.name })}</p>{/if}
    <div class="row end">
      {#if can('docs.delete')}<button class="danger" disabled={busy} onclick={remove}>{t('co.delete_doc')}</button>{/if}
      <button bind:this={keepBtn} disabled={busy} onclick={() => dlg.close()}>{t('co.keep')}</button>
      {#if other.can_move}<button bind:this={moveBtn} class="primary" disabled={busy} onclick={move}>{t('co.move', { other: other.name })}</button>{/if}
    </div>
  </div>
</dialog>

<style>
  dialog.alert {
    border: 2px solid var(--ecart); border-radius: var(--r-m); padding: 0; width: min(520px, calc(100vw - 2rem));
    background: var(--feuille); color: var(--encre); box-shadow: var(--ombre); overflow: hidden;
  }
  dialog.alert::backdrop { background: rgba(60, 12, 10, 0.45); }
  .bar { height: 6px; background: var(--ecart); }
  .inner { padding: 1rem 1.2rem 1.15rem; }
  h2 { margin: 0 0 0.5rem; color: var(--ecart); font-size: 1.2rem; }
  .lead { margin: 0 0 0.5rem; font-size: 1.02rem; }
  .doc { margin: 0 0 0.7rem; padding: 0.35rem 0.6rem; background: var(--ecart-voile); border-radius: var(--r-s); font-weight: 600; }
  .row { margin-top: 0.9rem; }
</style>
