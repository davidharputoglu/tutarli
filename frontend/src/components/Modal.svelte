<!-- SPDX-License-Identifier: AGPL-3.0-or-later — Copyright (C) 2026 David HARPUTOGLU -->
<script>
  import { t } from '../lib/i18n.svelte.js';
  let { title, onclose, children, wide = false } = $props();
  let dlg;
  $effect(() => {
    dlg?.showModal();
  });
</script>

<dialog bind:this={dlg} class:wide onclose={onclose} onclick={(e) => e.target === dlg && dlg.close()}>
  <div class="inner">
    <div class="head">
      <h2>{title}</h2>
      <button class="link" onclick={() => dlg.close()}>{t('common.close')}</button>
    </div>
    {@render children()}
  </div>
</dialog>

<style>
  dialog { border: 1px solid var(--trait); border-radius: var(--r-m); padding: 0; width: min(560px, calc(100vw - 2rem)); background: var(--feuille); color: var(--encre); box-shadow: var(--ombre); }
  dialog.wide { width: min(860px, calc(100vw - 2rem)); }
  dialog::backdrop { background: rgba(18, 28, 32, 0.45); }
  .inner { padding: 1.1rem 1.25rem 1.25rem; }
  .head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 0.9rem; }
</style>
