<!-- SPDX-License-Identifier: AGPL-3.0-or-later — Copyright (C) 2026 David HARPUTOGLU -->
<!-- Comptes : création, rôle de départ, droits cochés, chantiers et fournisseurs autorisés, compte temporaire.
     Un compte qui gère des utilisateurs ne donne jamais plus que ses propres droits. -->
<script>
  import { onMount } from 'svelte';
  import { api } from '../lib/api.js';
  import { app, toast } from '../lib/store.svelte.js';
  import { date } from '../lib/format.js';
  import { t } from '../lib/i18n.svelte.js';
  import Modal from '../components/Modal.svelte';
  import { RIGHT_GROUPS, ROLE_ORDER, withRequired, dependents, scopeText } from '../lib/rights.js';

  let users = $state([]);
  let meta = $state({ rights: [], requires: {}, roles: {} });
  let chantiers = $state([]);
  let ed = $state(null);
  let busy = $state(false);

  const me = $derived(app.me);
  const giveable = $derived(new Set(me?.is_admin ? meta.rights : me?.rights ?? []));

  async function load() {
    [users, meta, chantiers] = await Promise.all([api.get('/api/users'), api.get('/api/roles'), api.get('/api/chantiers/noms')]);
  }
  onMount(load);

  function rolesRights(role) {
    return (meta.roles[role] ?? []).filter((r) => giveable.has(r));
  }
  function blank() {
    return {
      id: null, username: '', display_name: '', password: '', temporary_password: true, is_admin: false, role: 'lecture',
      rights: new Set(rolesRights('lecture')), all_chantiers: me?.chantiers == null, chantiers: new Set(),
      all_suppliers: me?.suppliers == null, suppliers: new Set(), active: true, expires_at: '', newChantier: '',
      email: '', digest: '', companies: new Set([app.info?.company].filter(Boolean)),
    };
  }
  function open(u) {
    if (!u.can_edit) return;
    ed = {
      id: u.id, username: u.username, display_name: u.display_name ?? '', password: '', temporary_password: true,
      is_admin: u.is_admin, role: u.is_admin ? 'admin' : u.role ?? '', rights: new Set(u.rights),
      all_chantiers: u.chantiers === null, chantiers: new Set(u.chantiers ?? []),
      all_suppliers: u.suppliers === null, suppliers: new Set(u.suppliers ?? []),
      active: u.active, expires_at: u.expires_at ?? '', newChantier: '', original: u,
      email: u.email ?? '', digest: u.digest ?? '', companies: new Set(u.companies ?? []),
    };
  }
  // plusieurs entreprises : celles que le compte peut ouvrir ; ses chantiers et fournisseurs valent pour celle ouverte
  const companyList = $derived(app.info?.companies ?? []);
  const several = $derived(companyList.length > 1);
  const myCompanies = $derived(new Set(app.me?.companies ?? []));
  const currentCompany = $derived(companyList.find((c) => c.id === app.info?.company)?.name || t('co.unnamed'));

  function setRole(role) {
    ed.role = role;
    ed.is_admin = role === 'admin';
    if (role && role !== 'admin') ed.rights = new Set(rolesRights(role));
    if (role === 'chantier' && !ed.id) ed.all_chantiers = false;
  }
  function toggleRight(r, on) {
    let next = new Set(ed.rights);
    if (on) next = new Set(withRequired([...next, r], meta.requires));
    else {
      next.delete(r);
      for (const d of dependents(r, meta.requires)) next.delete(d);
    }
    ed.rights = new Set([...next].filter((x) => giveable.has(x)));
  }
  function toggleIn(field, v, on) {
    const next = new Set(ed[field]);
    on ? next.add(v) : next.delete(v);
    ed[field] = next;
  }
  function addChantier() {
    const v = ed.newChantier.trim();
    if (!v) return;
    toggleIn('chantiers', v, true);
    ed.newChantier = '';
  }
  // chantiers proposés : ceux des documents, plus ceux déjà cochés (même sans document encore)
  const chantierChoices = $derived.by(() => {
    if (!ed) return [];
    const known = chantiers.map((c) => ({ norm: c.chantier_norm, label: c.chantier || t('chantier.none') }));
    for (const c of ed.chantiers) if (!known.some((k) => k.norm === c)) known.push({ norm: c, label: c || t('chantier.none') });
    return known;
  });

  async function save() {
    if (!ed.username.trim()) return toast(t('err.username_required'), 'error');
    if (!ed.id && !ed.password) return toast(t('users.pw_needed'), 'error');
    const body = {
      username: ed.username, display_name: ed.display_name, rights: [...ed.rights], role: ed.is_admin ? null : ed.role || null,
      all_chantiers: ed.all_chantiers, chantiers: [...ed.chantiers], all_suppliers: ed.all_suppliers, suppliers: [...ed.suppliers],
      active: ed.active, expires_at: ed.expires_at || null, email: ed.email, digest: ed.digest,
    };
    if (several) body.companies = [...ed.companies];
    if (me.is_admin) body.is_admin = ed.is_admin;
    if (ed.password) Object.assign(body, { password: ed.password, temporary_password: ed.temporary_password });
    busy = true;
    try {
      if (ed.id) await api.put(`/api/users/${ed.id}`, body);
      else await api.post('/api/users', body);
      toast(ed.id ? t('users.saved', { name: ed.username }) : t('users.created', { name: ed.username }), 'ok');
      ed = null;
      await load();
    } catch (e) {
      toast(e.message, 'error');
    }
    busy = false;
  }
  async function remove() {
    if (!confirm(t('users.confirm_delete', { name: ed.username }))) return;
    try {
      await api.del(`/api/users/${ed.id}`);
      toast(t('users.deleted', { name: ed.username }));
      ed = null;
      await load();
    } catch (e) {
      toast(e.message, 'error');
    }
  }
  async function resetTwofa() {
    const name = ed.display_name || ed.username;
    if (!confirm(t('users.twofa_reset_confirm', { name }))) return;
    try {
      const u = await api.post(`/api/users/${ed.id}/2fa/reset`, {});
      ed.original = { ...ed.original, twofa: u.twofa };
      toast(t('users.twofa_reset_done', { name }));
      await load();
    } catch (e) {
      toast(e.message, 'error');
    }
  }
  const roleName = (u) => (u.is_admin ? t('role.admin') : u.role ? t('role.' + u.role) : t('role.custom'));
  function statusOf(u) {
    if (!u.active) return ['off', t('users.st_disabled')];
    if (u.expired) return ['off', t('users.st_expired', { date: date(u.expires_at) })];
    if (u.must_change_pw) return ['wait', t('users.st_temp_pw')];
    if (u.expires_at) return ['ok', t('users.st_until', { date: date(u.expires_at) })];
    return ['ok', t('users.st_active')];
  }
  const lastLogin = (iso) => (iso ? `${date(iso)} ${iso.slice(11, 16)}` : t('users.never'));
</script>

<div class="page-head">
  <div>
    <h1>{t('nav.users')}</h1>
    <p>{me?.is_admin ? t('users.intro_admin') : t('users.intro_manager')}</p>
  </div>
  <button class="primary" onclick={() => (ed = blank())}>{t('users.new')}</button>
</div>

<section class="sheet" style="padding:.4rem .6rem">
  <div class="table-wrap">
    <table>
      <thead><tr><th>{t('users.account')}</th><th>{t('users.role')}</th><th>{t('users.chantiers')}</th><th>{t('users.suppliers')}</th><th>{t('users.state')}</th><th>{t('users.last_login')}</th><th>{t('users.created_by')}</th></tr></thead>
      <tbody>
        {#each users as u (u.id)}
          {@const st = statusOf(u)}
          <tr class:clickable={u.can_edit} class:dim={!u.active || u.expired} onclick={() => open(u)}>
            <td>
              {#if u.can_edit}<button class="link name" onclick={(e) => { e.stopPropagation(); open(u); }}>{u.display_name || u.username}</button>
              {:else}<strong>{u.display_name || u.username}</strong>{/if}
              {#if u.display_name}<small class="id">{u.username}</small>{/if}
              {#if u.id === me?.id}<small class="id">{t('users.you')}</small>{/if}
            </td>
            <td>{roleName(u)}</td>
            <td class="scope">{scopeText(u.chantiers, 'chantiers')}</td>
            <td class="scope">{scopeText(u.suppliers, 'suppliers', app.suppliers)}</td>
            <td><span class="ust ust-{st[0]}">{st[1]}</span>{#if u.twofa}<span class="tfa" title={t('users.twofa_on')}>{t('users.twofa_badge')}</span>{/if}</td>
            <td>{lastLogin(u.last_login)}</td>
            <td>{u.created_by_name ?? '—'}</td>
          </tr>
        {/each}
      </tbody>
    </table>
  </div>
</section>
{#if !me?.is_admin}<p class="muted" style="margin-top:.8rem">{t('users.limit_note')}</p>{/if}

{#if ed}
  <Modal title={ed.id ? t('users.edit', { name: ed.original.username }) : t('users.new')} onclose={() => (ed = null)} wide>
    <div class="editor">
      <fieldset>
        <legend>{t('users.identity')}</legend>
        <div class="two">
          <label class="field">{t('login.username')}<input bind:value={ed.username} autocapitalize="none" spellcheck="false" /></label>
          <label class="field">{t('users.display_name')}<input bind:value={ed.display_name} placeholder={t('users.display_name_ph')} /></label>
        </div>
        <div class="two">
          <label class="field">{t('digestui.email')}<input type="email" bind:value={ed.email} autocapitalize="none" spellcheck="false" /></label>
          <label class="field">{t('digestui.freq')}
            <select bind:value={ed.digest}>
              <option value="">{t('digestui.never')}</option><option value="weekly">{t('digestui.weekly')}</option><option value="daily">{t('digestui.daily')}</option>
            </select>
          </label>
        </div>
        <div class="two">
          <label class="field">{ed.id ? t('users.new_pw') : t('login.password')}
            <input type="text" bind:value={ed.password} autocomplete="off" spellcheck="false" placeholder={ed.id ? t('users.new_pw_ph') : ''} />
            <small>{t('account.pw_rule')}</small>
          </label>
          <label class="check temp"><input type="checkbox" bind:checked={ed.temporary_password} disabled={!ed.password && ed.id} /> {t('users.temporary_pw')}</label>
        </div>
      </fieldset>

      <fieldset>
        <legend>{t('users.role')}</legend>
        <div class="roles">
          {#if me.is_admin}
            <label class="role"><input type="radio" name="role" checked={ed.is_admin} onchange={() => setRole('admin')} /><span><strong>{t('role.admin')}</strong><small>{t('role.admin_help')}</small></span></label>
          {/if}
          {#each ROLE_ORDER as r}
            <label class="role"><input type="radio" name="role" checked={!ed.is_admin && ed.role === r} onchange={() => setRole(r)} /><span><strong>{t('role.' + r)}</strong><small>{t('role.' + r + '_help')}</small></span></label>
          {/each}
        </div>
      </fieldset>

      {#if !ed.is_admin}
        <fieldset>
          <legend>{t('users.rights')}</legend>
          <p class="muted">{t('users.rights_help')}</p>
          <div class="groups">
            {#each RIGHT_GROUPS as g}
              <div>
                <h3>{t('rgroup.' + g.id)}</h3>
                {#each g.rights as r}
                  <label class="check" class:locked={!giveable.has(r)} title={giveable.has(r) ? '' : t('users.not_yours')}>
                    <input type="checkbox" checked={ed.rights.has(r)} disabled={!giveable.has(r)} onchange={(e) => toggleRight(r, e.target.checked)} /> {t('right.' + r)}
                  </label>
                {/each}
              </div>
            {/each}
          </div>
        </fieldset>

        {#if several}
          <fieldset>
            <legend>{t('co.user_companies')}</legend>
            <p class="muted">{t('co.user_companies_help', { name: currentCompany })}</p>
            <div class="row wrap">
              {#each companyList as c (c.id)}
                <label class="check"><input type="checkbox" checked={ed.companies.has(c.id)} disabled={!myCompanies.has(c.id)} onchange={(e) => toggleIn('companies', c.id, e.target.checked)} /> {c.name || t('co.unnamed')}</label>
              {/each}
            </div>
          </fieldset>
        {/if}

        <fieldset>
          <legend>{t('users.chantiers')}</legend>
          <div class="row">
            <label class="check"><input type="radio" name="allch" checked={ed.all_chantiers} disabled={me.chantiers !== null} onchange={() => (ed.all_chantiers = true)} /> {t('users.all_chantiers')}</label>
            <label class="check"><input type="radio" name="allch" checked={!ed.all_chantiers} onchange={() => (ed.all_chantiers = false)} /> {t('users.only_these')}</label>
          </div>
          {#if !ed.all_chantiers}
            <div class="picks">
              {#each chantierChoices as c (c.norm)}
                <label class="check"><input type="checkbox" checked={ed.chantiers.has(c.norm)} onchange={(e) => toggleIn('chantiers', c.norm, e.target.checked)} /> {c.label}</label>
              {/each}
            </div>
            <div class="row add">
              <input class="grow" bind:value={ed.newChantier} placeholder={t('users.add_chantier_ph')} onkeydown={(e) => e.key === 'Enter' && (e.preventDefault(), addChantier())} />
              <button onclick={addChantier}>{t('users.add_chantier')}</button>
            </div>
            <p class="muted">{t('users.own_docs')}</p>
          {/if}
        </fieldset>

        <fieldset>
          <legend>{t('users.suppliers')}</legend>
          <div class="row">
            <label class="check"><input type="radio" name="allsu" checked={ed.all_suppliers} disabled={me.suppliers !== null} onchange={() => (ed.all_suppliers = true)} /> {t('users.all_suppliers')}</label>
            <label class="check"><input type="radio" name="allsu" checked={!ed.all_suppliers} onchange={() => (ed.all_suppliers = false)} /> {t('users.only_these')}</label>
          </div>
          {#if !ed.all_suppliers}
            <div class="picks">
              {#each app.suppliers as s (s.id)}
                <label class="check"><input type="checkbox" checked={ed.suppliers.has(s.id)} onchange={(e) => toggleIn('suppliers', s.id, e.target.checked)} /> {s.name}</label>
              {:else}
                <p class="muted">{t('sups.none')}</p>
              {/each}
            </div>
          {/if}
        </fieldset>
      {/if}

      <fieldset>
        <legend>{t('users.validity')}</legend>
        <div class="two">
          <label class="field">{t('users.expires')}<input type="date" bind:value={ed.expires_at} /><small>{t('users.expires_help')}</small></label>
          {#if ed.id}<label class="check temp"><input type="checkbox" bind:checked={ed.active} /> {t('users.active')}</label>{/if}
        </div>
      </fieldset>
      {#if ed.id && ed.original?.twofa && ed.id !== me?.id}
        <fieldset>
          <legend>{t('twofa.title')}</legend>
          <p class="muted">{t('users.twofa_on')}. {t('users.twofa_reset_help')}</p>
          <div class="row"><button onclick={resetTwofa}>{t('users.twofa_reset')}</button></div>
        </fieldset>
      {/if}
    </div>
    <div class="row foot">
      {#if ed.id}<button class="danger" onclick={remove}>{t('common.delete')}</button>{/if}
      <span class="grow"></span>
      <button onclick={() => (ed = null)}>{t('common.cancel')}</button>
      <button class="primary" onclick={save} disabled={busy}>{ed.id ? t('common.save') : t('users.create')}</button>
    </div>
  </Modal>
{/if}

<style>
  .name { padding: 0; font-size: inherit; }
  .id { display: block; color: var(--encre-3); }
  .scope { max-width: 16rem; color: var(--encre-2); }
  tr.dim td { color: var(--encre-3); }
  .ust { font-size: 0.86rem; font-weight: 600; white-space: nowrap; }
  .ust-ok { color: var(--ok); }
  .ust-off { color: var(--encre-3); }
  .ust-wait { color: var(--manquant); }
  .tfa { margin-left: 0.45rem; padding: 0 0.35rem; border: 1px solid var(--ok); border-radius: var(--r-s); color: var(--ok); font-size: 0.76rem; font-weight: 600; }
  .editor { display: grid; gap: 1rem; max-height: calc(100vh - 12rem); overflow: auto; padding-inline-end: 0.3rem; }
  fieldset { border: 1px solid var(--trait); border-radius: var(--r-s); padding: 0.6rem 0.9rem 0.8rem; margin: 0; display: grid; gap: 0.55rem; }
  legend { font-family: var(--f-titre); font-weight: 700; font-size: 1.02rem; padding: 0 0.3rem; }
  .two { display: grid; grid-template-columns: 1fr 1fr; gap: 0.7rem; align-items: start; }
  .temp { margin-top: 1.5rem; }
  small { font-weight: 400; }
  .roles { display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap: 0.45rem 0.9rem; }
  .role { display: flex; gap: 0.5rem; align-items: flex-start; cursor: pointer; }
  .role input { margin-top: 0.25rem; }
  .role span { display: flex; flex-direction: column; line-height: 1.25; }
  .role small { color: var(--encre-3); font-size: 0.82rem; }
  .groups { display: grid; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); gap: 0.6rem 1rem; }
  .groups h3 { font-size: 0.9rem; color: var(--encre-2); margin: 0 0 0.25rem; }
  .groups label { display: flex; align-items: flex-start; margin: 0.12rem 0; }
  .groups input { margin-top: 0.3rem; }
  .locked { color: var(--encre-3); cursor: not-allowed; }
  .picks { display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 0.25rem 1rem; max-height: 12rem; overflow: auto; }
  .add input { max-width: 22rem; }
  .foot { margin-top: 1rem; }
  @media (max-width: 640px) { .two { grid-template-columns: 1fr; } .temp { margin-top: 0; } }
</style>
