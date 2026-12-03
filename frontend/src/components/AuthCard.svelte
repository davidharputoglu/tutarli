<!-- SPDX-License-Identifier: AGPL-3.0-or-later — Copyright (C) 2026 David HARPUTOGLU -->
<!-- Cadre des écrans d'accueil (connexion, premier administrateur, mot de passe provisoire) avec le choix de la langue. -->
<script>
  import { app } from '../lib/store.svelte.js';
  import { i18n, setLang, LANGS, t } from '../lib/i18n.svelte.js';
  let { title, onsubmit, children, wide = false } = $props();
  const langs = $derived(app.info?.ui_languages ?? ['fr']);
</script>

<div class="wrap">
  <form class="sheet" class:wide {onsubmit}>
    <img src={`/brand/logo-${app.info?.edition.id ?? 'public'}-192.png`} alt="" onerror={(e) => (e.currentTarget.style.display = 'none')} />
    <p class="app">{app.info?.edition.name}</p>
    <h1>{title}</h1>
    {@render children()}
  </form>
  {#if langs.length > 1}
    <label class="lang">
      <span class="sr">{t('settings.ui_language')}</span>
      <select value={i18n.lang} onchange={(e) => setLang(e.target.value, langs)}>
        {#each langs as l}<option value={l}>{LANGS[l]?.name ?? l}</option>{/each}
      </select>
    </label>
  {/if}
</div>

<style>
  .wrap { min-height: 100vh; display: grid; place-content: center; justify-items: center; gap: 1rem; padding: 1.5rem 1rem; }
  form { width: min(380px, calc(100vw - 2rem)); padding: 1.6rem 1.6rem 1.4rem; display: grid; gap: 0.85rem; }
  form.wide { width: min(500px, calc(100vw - 2rem)); }
  img { width: 72px; height: 72px; margin: 0 auto -0.2rem; object-fit: contain; }
  .app { text-align: center; margin: 0; color: var(--encre-3); font-size: 0.9rem; font-weight: 600; }
  h1 { font-size: 1.55rem; text-align: center; margin-bottom: 0.2rem; }
  .lang select { min-width: 11rem; }
  .sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
  form :global(button[type='submit']) { justify-content: center; }
  form :global(.help) { font-size: 0.88rem; color: var(--encre-2); margin: 0; }
  form :global(.err) { color: var(--ecart); font-weight: 600; margin: 0; }
</style>
