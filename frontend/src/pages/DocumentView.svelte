<!-- SPDX-License-Identifier: AGPL-3.0-or-later — Copyright (C) 2026 David HARPUTOGLU -->
<script>
  import { onMount } from 'svelte';
  import { api, xlsx, withCompany } from '../lib/api.js';
  import { app, toast, go, can } from '../lib/store.svelte.js';
  import { money, money4, num, date, signedMoney, signedMoney4, docType, sourceFormat, paidPrice, parseNum, inputNum, CURRENCIES } from '../lib/format.js';
  import { t, tm, ocrLangName } from '../lib/i18n.svelte.js';
  import StatusChip from '../components/StatusChip.svelte';
  import ItemPicker from '../components/ItemPicker.svelte';
  import Modal from '../components/Modal.svelte';
  import ClaimModal from '../components/ClaimModal.svelte';
  import OtherCompanyAlert from '../components/OtherCompanyAlert.svelte';
  import { shrinkPhoto, isImageName } from '../lib/photo.js';

  let { id, onchange } = $props();
  let doc = $state(null);
  let error = $state('');
  let filter = $state('tous');
  let editing = $state(false);
  let form = $state({});
  let picker = $state(null);       // ligne en cours d'association
  let adding = $state(null);       // { line, price, confirmed }
  let lineEdit = $state(null);     // ligne en cours de modification (ou nouvelle)
  let compare = $state(false);     // afficher l'original et le texte lu
  let seuil = $state(75);
  let follow = $state(null);       // suivi de la réclamation et du paiement
  let claiming = $state(false);    // courrier de réclamation ouvert
  let access = $state(null);       // document confidentiel : personnes autorisées
  let directory = $state([]);
  let page = $state(1);            // page de l'original affichée (photos ajoutées page par page)
  let pageInput;
  let addingPage = $state(false);

  const edit = $derived(can('docs.edit'));
  const amounts = $derived(can('amounts.view'));
  const mine = $derived(doc && app.me && doc.created_by === app.me.id);
  const seeFile = $derived(amounts || mine);
  const CLAIMS = ['', 'a_reclamer', 'reclame', 'obtenu', 'abandonne'];

  async function load() {
    try {
      doc = await api.get(`/api/documents/${id}`);
      resetPanels();
    } catch (e) {
      error = e.message;
    }
  }
  function resetPanels() {
    follow = { claim_status: doc.claim_status ?? '', claim_note: doc.claim_note ?? '', paid: !!doc.paid, paid_date: doc.paid_date ?? '' };
    access = { confidential: !!doc.confidential, ids: new Set((doc.access ?? []).map((a) => a.id)) };
  }
  async function saveFollow() {
    doc = await api.put(`/api/documents/${id}/suivi`, { ...follow, paid_date: follow.paid ? follow.paid_date || null : null });
    resetPanels();
    toast(t('follow.saved'), 'ok');
  }
  async function saveAccess() {
    doc = await api.put(`/api/documents/${id}/acces`, { confidential: access.confidential, user_ids: [...access.ids] });
    resetPanels();
    toast(access.confidential ? t('access.saved_private') : t('access.saved_public'), 'ok');
  }
  function toggleViewer(uid, on) {
    const next = new Set(access.ids);
    on ? next.add(uid) : next.delete(uid);
    access.ids = next;
  }
  const who = (u) => (u ? u.display_name || u.username : t('access.auto_import'));
  onMount(async () => {
    await load();
    try { seuil = parseFloat((await api.get('/api/settings')).ocr_min_conf) || 75; } catch {}
    if (doc?.can_set_access) {
      try { directory = await api.get('/api/users/annuaire'); } catch {}
    }
  });
  const pageName = $derived(doc?.page_names?.[page - 1] ?? doc?.file_name ?? '');
  const isImage = $derived(isImageName(pageName));
  const isPdf = $derived(/\.pdf$/i.test(pageName));
  const fileUrl = $derived(withCompany(`/api/documents/${id}/fichier${page > 1 ? '?page=' + page : ''}`));
  async function addPage(file) {
    if (!file) return;
    addingPage = true;
    try {
      const r = await api.upload('/api/documents/import', await shrinkPhoto(file), { page_of: id });
      await load();
      page = doc.pages;
      toast(t('import.page_added', { number: r.documents[0].number ?? '' }), 'ok');
      onchange?.();
    } catch (e) {
      toast(e.message, 'error');
    }
    addingPage = false;
  }

  const s = $derived(doc?.summary);
  const cur = $derived(doc?.currency || 'EUR');
  const FILTERS = ['tous', 'ecart', 'manquant', 'a_verifier', 'ok', 'ignore'];
  // avertissement OCR : codes de langues -> noms dans la langue de l'interface
  // adressé à une autre entreprise de l'application : bandeau rouge, avec de quoi le déplacer
  const otherWarn = $derived(doc?.warnings.find((w) => w?.k === 'w.other_company') ?? null);
  const otherWarnings = $derived(doc ? doc.warnings.filter((w) => w?.k !== 'w.other_company') : []);
  const canMoveTo = (cid) => !!cid && (app.me?.companies ?? []).includes(cid) && can('docs.import') && can('docs.delete');
  let moving = $state(false);
  const warnText = (w) => (w && w.k === 'w.ocr' ? t('w.ocr', { langs: (w.langs || '').split('+').filter(Boolean).map((c) => ocrLangName(c)).join(', ') || '—' }) : tm(w));
  const count = (k) => (k === 'tous' ? doc.lines.length : doc.lines.filter((l) => l.status === k).length);
  const shown = $derived(doc ? (filter === 'tous' ? doc.lines : doc.lines.filter((l) => l.status === filter)) : []);

  function startEdit() {
    form = { supplier_id: doc.supplier_id ?? 0, doc_type: doc.doc_type, number: doc.number ?? '', doc_date: doc.doc_date ?? '', chantier: doc.chantier ?? '', currency: doc.currency ?? 'EUR' };
    editing = true;
  }
  async function saveHeader() {
    doc = await api.put(`/api/documents/${id}`, { ...form, supplier_id: Number(form.supplier_id) });
    editing = false;
    toast(t('doc.saved'), 'ok');
    onchange?.();
  }
  async function setSupplier(sid) {
    doc = await api.put(`/api/documents/${id}`, { supplier_id: Number(sid) });
    onchange?.();
  }

  async function updateLine(ln, body) {
    doc = await api.put(`/api/lines/${ln.id}`, body);
    onchange?.();
  }
  async function pick(item) {
    const ln = picker;
    picker = null;
    await updateLine(ln, { forced_item_id: item.id });
    toast(can('prices.edit') ? t('doc.learned') : t('doc.line_linked'), 'ok');
  }
  async function confirmMatch(ln) {
    await updateLine(ln, { forced_item_id: ln.match_item_id });
    if (can('prices.edit')) toast(t('doc.learned'), 'ok');
  }
  async function confirmAdd() {
    const price = parseNum(adding.price);
    if (price === null || price < 0) return toast(t('common.invalid_price'), 'error');
    const r = await api.post(`/api/lines/${adding.line.id}/add-price`, { price, confirmed: adding.confirmed });
    doc = r.document;
    adding = null;
    toast(t('doc.added_to_list', { n: r.reverifies }), 'ok');
    onchange?.();
  }
  async function saveLine() {
    const b = {
      reference: lineEdit.reference || null, designation: lineEdit.designation || null, unit: lineEdit.unit || null,
      quantity: parseNum(lineEdit.quantity), unit_price: parseNum(lineEdit.unit_price), amount: parseNum(lineEdit.amount),
    };
    doc = lineEdit.id ? await api.put(`/api/lines/${lineEdit.id}`, b) : await api.post(`/api/documents/${id}/lines`, b);
    lineEdit = null;
    onchange?.();
  }
  async function deleteLine(ln) {
    if (!confirm(t('doc.confirm_delete_line'))) return;
    doc = await api.del(`/api/lines/${ln.id}`);
    onchange?.();
  }
  async function deleteDoc() {
    if (!confirm(t('doc.confirm_delete'))) return;
    await api.del(`/api/documents/${id}`);
    toast(t('doc.deleted'));
    onchange?.();
    go('/documents');
  }
  const verdictClass = $derived(!s ? '' : s.a_reclamer > 0 ? 'bad' : s.manquant || s.a_verifier ? 'warn' : 'good');
</script>

{#if error}
  <div class="empty"><h3>{error}</h3><a href="#/documents">{t('common.back_list')}</a></div>
{:else if doc}
  <div class="page-head">
    <div>
      <p class="crumb"><a href="#/documents">{t('nav.documents')}</a></p>
      <h1>{docType(doc.doc_type)} {doc.number ?? t('doc.no_number')}
        {#if doc.confidential}<span class="chip tag-private" title={t('access.private_help')}>{t('access.private')}</span>{/if}
        {#if doc.claim_status}<span class="chip tag-claim">{t('claim.' + doc.claim_status)}</span>{/if}
        {#if doc.paid && doc.doc_type === 'facture'}<span class="chip tag-paid">{t('follow.paid_on', { date: date(doc.paid_date) })}</span>{/if}
      </h1>
      <p>
        {t('doc.from', { supplier: doc.supplier_name ?? t('doc.supplier_unknown'), date: date(doc.doc_date) })}{#if doc.chantier}{t('doc.chantier_sep')}<a href={'#/chantiers/' + encodeURIComponent(doc.chantier_norm)}>{doc.chantier}</a>{/if}{doc.currency && doc.currency !== 'EUR' ? t('doc.amounts_in', { cur: doc.currency }) : ''}.
        <br /><small>{sourceFormat(doc.source_format)} : {doc.file_name}</small>
      </p>
    </div>
    <div class="row">
      {#if seeFile && (doc.raw_text || isImage || isPdf)}<button onclick={() => (compare = !compare)}>{compare ? t('doc.hide_original') : t('doc.compare')}</button>{/if}
      {#if edit}<button onclick={startEdit}>{t('doc.edit_header')}</button>{/if}
      {#if seeFile}<a class="btn" href={fileUrl} target="_blank" rel="noopener">{t('doc.view_original')}</a>{/if}
      {#if can('docs.import') && can('docs.edit')}
        <button onclick={() => pageInput.click()} disabled={addingPage}>{addingPage ? t('import.busy') : t('doc.add_page')}</button>
        <input bind:this={pageInput} type="file" accept="image/*,.pdf" hidden onchange={(e) => { addPage(e.target.files[0]); e.target.value = ''; }} />
      {/if}
      {#if doc.doc_type === 'devis' && can('amounts.view')}<a class="btn" href={'#/comparer?devis=' + doc.id}>{t('cmp.with_others')}</a>{/if}
      {#if can('exports')}<a class="btn primary" href={xlsx(`/api/documents/${id}/rapport.xlsx`)}>{t('doc.export')}</a>{/if}
    </div>
  </div>

  {#if !doc.supplier_id && edit}
    <div class="notice" style="margin-bottom:1rem">
      <strong>{t('doc.supplier_unknown')}.</strong> {t('doc.choose_supplier')}
      <select onchange={(e) => e.target.value && setSupplier(e.target.value)} style="margin-inline-start:.4rem">
        <option value="">{t('common.choose_ellipsis')}</option>
        {#each app.suppliers as sp (sp.id)}<option value={sp.id}>{sp.name}</option>{/each}
      </select>
      <a href="#/fournisseurs">{t('doc.or_create')}</a>
    </div>
  {/if}

  <section class="verdict sheet {verdictClass}">
    <div class="main-v">
      {#if s.a_reclamer > 0}
        <span class="big">{money(s.a_reclamer, cur)}</span>
        <span class="lbl">{doc.doc_type === 'devis' ? t('doc.v_over_quote') : t('doc.v_over')}</span>
        {#if doc.doc_type === 'facture' && can('claims.edit')}
          <button class="claim" onclick={() => (claiming = true)}>{doc.claim_status === 'reclame' ? t('claimmail.again') : t('claimmail.open')}</button>
        {/if}
      {:else if s.manquant || s.a_verifier}
        <span class="big">{t('doc.v_lines', { n: s.manquant + s.a_verifier })}</span>
        <span class="lbl">{t('doc.v_lines_lbl')}</span>
      {:else if s.n_lines}
        <span class="big">{t('etat.conforme')}</span>
        <span class="lbl">{t('doc.v_ok_lbl')}</span>
      {:else}
        <span class="big">{t('etat.vide')}</span>
        <span class="lbl">{t('doc.v_empty_lbl')}</span>
      {/if}
    </div>
    <dl>
      <div><dt>{t('doc.s_ok')}</dt><dd>{s.ok} / {s.n_lines}</dd></div>
      <div><dt>{t('doc.s_diffs')}</dt><dd class:money-bad={s.ecart}>{s.ecart}</dd></div>
      <div><dt>{t('doc.s_missing')}</dt><dd>{s.manquant}{#if s.manquant && amounts} <small>({money(s.sans_prix_montant, cur)})</small>{/if}</dd></div>
      {#if amounts}
      <div><dt>{t('doc.s_favor')}</dt><dd class:money-good={s.en_votre_faveur}>{money(s.en_votre_faveur, cur)}</dd></div>
      <div>
        <dt>{t('doc.s_total')}</dt>
        <dd>{money(s.total_lines, cur)}
          {#if s.total_coherent === false}<small class="money-bad">{t('doc.total_differs', { total: money(s.total_doc, cur) })}</small>
          {:else if s.total_coherent}<small class="money-good">{t('doc.total_matches')}</small>{/if}
        </dd>
      </div>
      {/if}
    </dl>
  </section>

  {#if claiming}
    <ClaimModal documents={[doc.id]} onclose={() => (claiming = false)} ondone={() => { load(); onchange?.(); }} />
  {/if}

  {#if otherWarn}
    <div class="wrong-co" role="alert">
      <strong>{warnText(otherWarn)}</strong>
      {#if canMoveTo(otherWarn.id)}<button class="primary" onclick={() => (moving = true)}>{t('co.move', { other: otherWarn.name })}</button>{/if}
    </div>
  {/if}
  {#if moving}
    <OtherCompanyAlert doc={{ id: doc.id, number: doc.number, supplier_name: doc.supplier_name, autre_entreprise: { id: otherWarn.id, name: otherWarn.name, can_move: true } }}
      onclose={() => (moving = false)} ondone={() => { onchange?.(); go('/documents'); }} />
  {/if}

  {#if otherWarnings.length}
    <div class="notice info" style="margin-top:1rem">
      {#each otherWarnings as w}<div>{warnText(w)}</div>{/each}
    </div>
  {/if}

  {#if compare}
    {#if doc.pages > 1}
      <div class="tabs pages" role="tablist" aria-label={t('doc.pages')}>
        {#each Array.from({ length: doc.pages }, (_, i) => i + 1) as n}
          <button role="tab" aria-selected={page === n} class:on={page === n} onclick={() => (page = n)}>{t('doc.page_n', { n })}</button>
        {/each}
      </div>
    {/if}
    <div class="compare">
      {#if isImage}
        <figure class="sheet"><img src={fileUrl} alt={t('doc.original')} /></figure>
      {:else if isPdf}
        <figure class="sheet"><iframe src={fileUrl} title={t('doc.original')}></iframe></figure>
      {/if}
      {#if doc.raw_text}
        <section class="sheet raw">
          <h3>{doc.ocr_conf !== null ? t('doc.text_ocr', { conf: Math.round(doc.ocr_conf) }) : t('doc.text_pdf')}</h3>
          <pre dir="auto">{doc.raw_text}</pre>
        </section>
      {/if}
    </div>
  {/if}

  <div class="spread" style="margin:1.4rem 0 .6rem">
    <div class="tabs" role="tablist">
      {#each FILTERS as k}
        {#if k === 'tous' || count(k)}
          <button role="tab" aria-selected={filter === k} class:on={filter === k} onclick={() => (filter = k)}>{t('doc.f_' + k)} <span>{count(k)}</span></button>
        {/if}
      {/each}
    </div>
    {#if edit}<button onclick={() => (lineEdit = { reference: '', designation: '', quantity: '', unit: '', unit_price: '', amount: '' })}>{t('doc.add_line')}</button>{/if}
  </div>

  <section class="sheet lines">
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th>{t('col.status')}</th><th>{t('col.code')}</th><th>{t('col.designation')}</th><th class="n">{t('col.qty')}</th><th>{t('col.unit_short')}</th>
            {#if amounts}<th class="n">{t('col.paid')}</th><th class="n">{t('col.agreed')}</th><th class="n">{t('col.diff_unit')}</th><th class="n">{t('col.error')}</th><th class="n">{t('col.amount')}</th>{/if}<th></th>
          </tr>
        </thead>
        <tbody>
          {#each shown as ln (ln.id)}
            <tr class="st-row-{ln.status}">
              <td><StatusChip status={ln.status} /></td>
              <td class="code">{ln.reference ?? ''}</td>
              <td class="des">
                {ln.designation ?? ''}
                {#if ln.ocr_conf !== null && ln.ocr_conf < seuil}<span class="chip st-a_verifier" title={t('doc.ocr_conf_title')}>OCR {Math.round(ln.ocr_conf)} %</span>{/if}
                {#each ln.notes ?? [] as n}<small class="note">{tm(n)}</small>{/each}
                {#if edit}
                <div class="acts">
                  {#if ln.status === 'manquant' && doc.supplier_id}
                    {#if can('prices.edit')}<button class="link" onclick={() => (adding = { line: ln, price: inputNum(paidPrice(ln)), confirmed: false })}>{t('doc.a_add_price')}</button>{/if}
                    {#if can('prices.view')}<button class="link" onclick={() => (picker = ln)}>{t('doc.a_link')}</button>{/if}
                  {/if}
                  {#if ln.match_type === 'designation' && ln.status !== 'ignore'}
                    <button class="link" onclick={() => confirmMatch(ln)}>{t('doc.a_confirm')}</button>
                    {#if can('prices.view')}<button class="link" onclick={() => (picker = ln)}>{t('doc.a_other')}</button>{/if}
                  {/if}
                  {#if ln.match_type === 'manuel' || (ln.match_type === 'appris' && can('prices.edit'))}
                    <button class="link" onclick={() => updateLine(ln, { forced_item_id: 0 })}>{t('doc.a_unlink')}</button>
                  {/if}
                  <button class="link" onclick={() => updateLine(ln, { ignored: !ln.ignored })}>{ln.ignored ? t('doc.a_restore') : t('doc.a_ignore')}</button>
                  <button class="link" onclick={() => (lineEdit = { ...ln, quantity: inputNum(ln.quantity), unit_price: inputNum(ln.unit_price), amount: inputNum(ln.amount) })}>{t('doc.a_fix')}</button>
                  <button class="link danger" onclick={() => deleteLine(ln)}>{t('common.delete')}</button>
                </div>
                {/if}
              </td>
              <td class="n">{num(ln.quantity)}</td>
              <td>{ln.unit ?? ''}</td>
              {#if amounts}
              <td class="n">{money4(paidPrice(ln), cur)}</td>
              <td class="n">{money4(ln.expected_price, cur)}</td>
              <td class="n" class:money-bad={ln.status === 'ecart' && ln.diff_unit > 0} class:money-good={ln.status === 'ecart' && ln.diff_unit < 0} class:muted={ln.status !== 'ecart'}>{ln.diff_unit ? signedMoney4(ln.diff_unit, cur) : ''}</td>
              <td class="n" class:money-bad={ln.status === 'ecart' && ln.diff_amount > 0} class:money-good={ln.status === 'ecart' && ln.diff_amount < 0} class:muted={ln.status !== 'ecart'}>{ln.diff_amount ? signedMoney(ln.diff_amount, cur) : ''}</td>
              <td class="n">{money(ln.amount, cur)}</td>
              {/if}
              <td></td>
            </tr>
          {:else}
            <tr><td colspan={amounts ? 11 : 6} class="empty">{t('doc.no_lines_cat')}</td></tr>
          {/each}
        </tbody>
      </table>
    </div>
  </section>

  {#if (can('claims.edit') || (amounts && (doc.claim_status || doc.paid))) || doc.can_set_access}
    <div class="panels">
      {#if can('claims.edit') || (amounts && (doc.claim_status || doc.paid))}
        <section class="sheet pad">
          <h2>{t('follow.title')}</h2>
          <p class="muted-2">{t('follow.help')}</p>
          <fieldset disabled={!can('claims.edit')}>
            <label class="field">{t('follow.claim')}
              <select bind:value={follow.claim_status}>
                {#each CLAIMS as c}<option value={c}>{c ? t('claim.' + c) : t('claim.none')}</option>{/each}
              </select>
              {#if doc.claim_date}<small>{t('follow.since', { date: date(doc.claim_date) })}</small>{/if}
            </label>
            <label class="field">{t('follow.note')}<input bind:value={follow.claim_note} placeholder={t('follow.note_ph')} /></label>
            {#if doc.doc_type === 'facture'}
              <div class="row">
                <label class="check"><input type="checkbox" bind:checked={follow.paid} /> {t('follow.paid')}</label>
                {#if follow.paid}<label class="field inline">{t('follow.paid_date')}<input type="date" bind:value={follow.paid_date} /></label>{/if}
              </div>
            {/if}
          </fieldset>
          {#if can('claims.edit')}<div class="row end"><button class="primary" onclick={saveFollow}>{t('common.save')}</button></div>{/if}
        </section>
      {/if}
      {#if doc.can_set_access}
        <section class="sheet pad">
          <h2>{t('access.title')}</h2>
          <p class="muted-2">{t('access.author', { name: who(doc.author) })}</p>
          <label class="check"><input type="checkbox" bind:checked={access.confidential} /> {t('access.private_check')}</label>
          <p class="muted">{t('access.private_help')}</p>
          {#if access.confidential}
            <div class="viewers">
              {#each directory.filter((u) => u.id !== doc.created_by) as u (u.id)}
                <label class="check"><input type="checkbox" checked={access.ids.has(u.id)} onchange={(e) => toggleViewer(u.id, e.target.checked)} /> {u.display_name || u.username}{#if u.display_name}<small>{u.username}</small>{/if}</label>
              {:else}
                <p class="muted">{t('access.nobody')}</p>
              {/each}
            </div>
          {/if}
          <div class="row end"><button class="primary" onclick={saveAccess}>{t('common.save')}</button></div>
        </section>
      {/if}
    </div>
  {/if}

  {#if can('docs.delete')}
    <div class="row" style="margin-top:1.4rem">
      <button class="danger" onclick={deleteDoc}>{t('doc.delete')}</button>
    </div>
  {/if}

  {#if editing}
    <Modal title={t('doc.edit_header')} onclose={() => (editing = false)}>
      <div class="form-grid">
        <label class="field">{t('col.supplier')}
          <select bind:value={form.supplier_id}>
            <option value={0}>{t('doc.not_recognized')}</option>
            {#each app.suppliers as sp (sp.id)}<option value={sp.id}>{sp.name}</option>{/each}
          </select>
        </label>
        <label class="field">{t('col.type')}
          <select bind:value={form.doc_type}><option value="facture">{t('doctype.facture')}</option><option value="avoir">{t('doctype.avoir')}</option><option value="devis">{t('doctype.devis')}</option></select>
        </label>
        <label class="field">{t('col.number')}<input bind:value={form.number} /></label>
        <label class="field">{t('col.date')}<input type="date" bind:value={form.doc_date} /></label>
        <label class="field">{t('col.chantier')}<input bind:value={form.chantier} /></label>
        <label class="field">{t('col.currency')}
          <select bind:value={form.currency}>{#each CURRENCIES as c}<option value={c}>{c}</option>{/each}</select>
        </label>
      </div>
      <div class="row end" style="margin-top:1rem"><button onclick={() => (editing = false)}>{t('common.cancel')}</button><button class="primary" onclick={saveHeader}>{t('common.save')}</button></div>
    </Modal>
  {/if}

  {#if adding}
    <Modal title={t('doc.a_add_price')} onclose={() => (adding = null)}>
      <p><strong>{adding.line.reference ?? ''}</strong> {adding.line.designation}</p>
      <p class="muted-2">{t('doc.add_help', { price: money4(paidPrice(adding.line), cur), unit: adding.line.unit ?? t('common.unit') })}</p>
      <div class="row">
        <label class="field">{t('col.agreed')}<input class="num" bind:value={adding.price} inputmode="decimal" /></label>
        <label class="check" style="margin-top:1.2rem"><input type="checkbox" bind:checked={adding.confirmed} /> {t('common.price_confirmed')}</label>
      </div>
      <p class="muted" style="margin-top:.6rem">{t('doc.add_reverify')}</p>
      <div class="row end"><button onclick={() => (adding = null)}>{t('common.cancel')}</button><button class="primary" onclick={confirmAdd}>{t('doc.add_confirm')}</button></div>
    </Modal>
  {/if}

  {#if picker}
    <ItemPicker supplierId={doc.supplier_id} currency={cur} initial={picker.reference || picker.designation || ''} onpick={pick} onclose={() => (picker = null)} />
  {/if}

  {#if lineEdit}
    <Modal title={lineEdit.id ? t('doc.fix_line') : t('doc.add_line')} onclose={() => (lineEdit = null)}>
      <div class="form-grid">
        <label class="field">{t('col.code')}<input bind:value={lineEdit.reference} /></label>
        <label class="field">{t('col.unit')}<input bind:value={lineEdit.unit} /></label>
        <label class="field wide">{t('col.designation')}<input bind:value={lineEdit.designation} /></label>
        <label class="field">{t('col.qty_long')}<input bind:value={lineEdit.quantity} inputmode="decimal" /></label>
        <label class="field">{t('col.net_price')}<input bind:value={lineEdit.unit_price} inputmode="decimal" /></label>
        <label class="field">{t('col.amount')}<input bind:value={lineEdit.amount} inputmode="decimal" placeholder={t('doc.amount_auto')} /></label>
      </div>
      <div class="row end" style="margin-top:1rem"><button onclick={() => (lineEdit = null)}>{t('common.cancel')}</button><button class="primary" onclick={saveLine}>{t('common.save')}</button></div>
    </Modal>
  {/if}
{/if}

<style>
  .wrong-co {
    display: flex; flex-wrap: wrap; gap: 0.6rem 1rem; align-items: center; justify-content: space-between;
    margin-top: 1rem; padding: 0.75rem 0.9rem; border: 2px solid var(--ecart); border-radius: var(--r-m);
    background: var(--ecart-voile); color: var(--ecart);
  }
  .crumb { margin: 0 0 0.2rem !important; font-size: 0.9rem; }
  .verdict { display: grid; grid-template-columns: minmax(240px, 1fr) 2fr; gap: 1.2rem; padding: 1.1rem 1.3rem; border-inline-start: 6px solid var(--trait-fort); }
  .verdict.bad { border-inline-start-color: var(--ecart); }
  .verdict.warn { border-inline-start-color: var(--manquant); }
  .verdict.good { border-inline-start-color: var(--ok); }
  .main-v { display: flex; flex-direction: column; justify-content: center; }
  .big { font-family: var(--f-titre); font-weight: 700; font-size: 2.6rem; line-height: 1.05; }
  .bad .big { color: var(--ecart); }
  .warn .big { color: var(--manquant); }
  .good .big { color: var(--ok); }
  .lbl { color: var(--encre-2); margin-top: 0.2rem; }
  dl { display: grid; grid-template-columns: repeat(auto-fit, minmax(125px, 1fr)); gap: 0.6rem 1rem; margin: 0; align-content: center; }
  dt { font-size: 0.84rem; color: var(--encre-3); }
  dd { margin: 0; font-weight: 600; font-size: 1.08rem; }
  dd small { font-weight: 500; display: block; font-size: 0.8rem; }
  .tabs { display: flex; flex-wrap: wrap; gap: 0.3rem; }
  .tabs button { font-weight: 500; }
  .tabs button span { color: var(--encre-3); font-weight: 600; }
  .tabs button.on { background: var(--encre); color: var(--feuille); border-color: var(--encre); }
  .tabs button.on span { color: inherit; opacity: 0.75; }
  .lines { padding: 0.3rem 0.5rem; }
  .code { white-space: nowrap; font-weight: 500; }
  .des { min-width: 260px; }
  .note { display: block; color: var(--encre-2); margin-top: 0.15rem; }
  .acts { display: flex; flex-wrap: wrap; gap: 0 0.2rem; margin-top: 0.15rem; margin-inline-start: -0.3rem; opacity: 0; transition: opacity 0.12s; }
  tr:hover .acts, tr:focus-within .acts, .st-row-manquant .acts, .st-row-a_verifier .acts { opacity: 1; }
  .acts .link { font-size: 0.84rem; font-weight: 500; }
  .acts .danger { color: var(--ecart); }
  tr.st-row-ecart td:first-child { box-shadow: inset 3px 0 var(--ecart); }
  tr.st-row-manquant td:first-child { box-shadow: inset 3px 0 var(--manquant); }
  tr.st-row-a_verifier td:first-child { box-shadow: inset 3px 0 var(--verifier); }
  tr.st-row-ignore td { color: var(--encre-3); }
  .form-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 0.7rem; }
  .pages { margin-top: 1rem; }
  .compare { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 1rem; margin-top: 1rem; }
  .compare:has(> :only-child) { grid-template-columns: 1fr; }
  .compare figure { margin: 0; padding: 0.4rem; height: 560px; overflow: auto; }
  .compare img { width: 100%; display: block; }
  .compare iframe { width: 100%; height: 100%; border: 0; }
  .raw { padding: 0.8rem 1rem; height: 560px; overflow: auto; }
  .raw pre { white-space: pre-wrap; font-family: var(--f-texte); font-size: 0.9rem; margin: 0.5rem 0 0; }
  .form-grid .wide { grid-column: 1 / -1; }
  h1 .chip { font-family: var(--f-texte); font-size: 0.8rem; vertical-align: middle; margin-inline-start: 0.4rem; }
  .panels { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 1rem; margin-top: 1.4rem; }
  .panels h2 { margin-bottom: 0.3rem; }
  .panels fieldset { border: 0; padding: 0; margin: 0.6rem 0; display: grid; gap: 0.7rem; }
  .panels small { color: var(--encre-3); font-weight: 400; }
  .field.inline { flex-direction: row; align-items: center; gap: 0.5rem; }
  .viewers { display: grid; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); gap: 0.3rem 1rem; margin: 0.6rem 0; }
  .viewers small { margin-inline-start: 0.35rem; }
  @media (max-width: 800px) { .verdict { grid-template-columns: 1fr; } .acts { opacity: 1; } .compare { grid-template-columns: 1fr; } }
  @media (hover: none) { .acts { opacity: 1; } }
  .main-v .claim { margin-top: 0.6rem; align-self: flex-start; }
</style>
