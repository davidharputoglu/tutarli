<!-- SPDX-License-Identifier: AGPL-3.0-or-later — Copyright (C) 2026 David HARPUTOGLU -->
<!-- Choix de l'activité : bâtiment, commerce, particulier, autre. Chaque choix montre le mot qu'il donne aux
     regroupements de factures (chantiers, magasins, projets, dossiers) et des exemples d'articles. -->
<script>
  import { cap, t } from '../lib/i18n.svelte.js';
  let { value = $bindable('autre'), name = 'activity' } = $props();
  const ACTS = ['batiment', 'commerce', 'particulier', 'autre'];
</script>

<div class="acts" role="radiogroup">
  {#each ACTS as a}
    <label class="act" class:on={value === a}>
      <input type="radio" {name} value={a} bind:group={value} />
      <span class="name">{t('act.' + a)}</span>
      <span class="word">{cap(t(`grp.${a}.other`))}</span>
      <span class="ex">{t(`grp.${a}.ex`)}</span>
    </label>
  {/each}
</div>

<style>
  .acts { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0.6rem; }
  .act {
    position: relative; display: grid; align-content: start; gap: 0.15rem; padding: 0.7rem 0.8rem; padding-inline-start: 2.2rem; cursor: pointer;
    border: 1px solid var(--trait); border-radius: var(--r-m); background: var(--feuille);
  }
  .act:hover { border-color: var(--trait-fort); }
  .act.on { border-color: var(--turquoise); background: var(--turquoise-voile); }
  .act:has(input:focus-visible) { outline: 2px solid var(--turquoise); outline-offset: 2px; }
  .act input { position: absolute; inset-inline-start: 0.75rem; top: 0.85rem; margin: 0; }
  .name { font-weight: 600; }
  .word { font-family: var(--f-titre); color: var(--turquoise-fonce); font-size: 0.95rem; }
  .ex { color: var(--encre-3); font-size: 0.85rem; }
  @media (max-width: 560px) { .acts { grid-template-columns: 1fr; } }
</style>
