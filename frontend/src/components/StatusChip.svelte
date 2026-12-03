<!-- SPDX-License-Identifier: AGPL-3.0-or-later — Copyright (C) 2026 David HARPUTOGLU -->
<script>
  import { STATUS_MARK, ETAT_MARK, statusLabel, etatLabel } from '../lib/format.js';
  let { status, etat = false } = $props();
  const label = $derived(etat ? etatLabel(status) : statusLabel(status));
  const mark = $derived(etat ? ETAT_MARK[status] : STATUS_MARK[status]);
</script>

<span class="chip st-{status}"><span class="mk" aria-hidden="true">{mark}</span>{label}</span>
