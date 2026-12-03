<!-- SPDX-License-Identifier: AGPL-3.0-or-later — Copyright (C) 2026 David HARPUTOGLU -->
<script>
  import { onMount } from 'svelte';
  import { api } from './lib/api.js';
  import { app, can, toast } from './lib/store.svelte.js';
  import { applyTheme } from './lib/theme.js';
  import { i18n, t, setLang, initialLang, LANGS } from './lib/i18n.svelte.js';
  import Dashboard from './pages/Dashboard.svelte';
  import Documents from './pages/Documents.svelte';
  import DocumentView from './pages/DocumentView.svelte';
  import Suppliers from './pages/Suppliers.svelte';
  import SupplierView from './pages/SupplierView.svelte';
  import Missing from './pages/Missing.svelte';
  import Chantiers from './pages/Chantiers.svelte';
  import ChantierView from './pages/ChantierView.svelte';
  import Settings from './pages/Settings.svelte';
  import Login from './pages/Login.svelte';
  import Setup from './pages/Setup.svelte';
  import Account from './pages/Account.svelte';
  import Users from './pages/Users.svelte';
  import Journal from './pages/Journal.svelte';
  import OcrReader from './pages/OcrReader.svelte';
  import Compare from './pages/Compare.svelte';
  import Modal from './components/Modal.svelte';
  import AllCompanies from './pages/AllCompanies.svelte';
  import { rememberCompany, switchCompany } from './lib/company.js';
  import ActivityChoice from './components/ActivityChoice.svelte';

  const parse = () => (location.hash.replace(/^#\/?/, '').split('?')[0] || '').split('/').filter(Boolean).map(decodeURIComponent);
  let route = $state(parse());
  let navOpen = $state(false);
  let ready = $state(false);
  let badge = $state({ manquants: 0 });

  // activité pas encore choisie (base d'avant le réglage) : on la demande une fois à qui peut la régler
  const ASKED = 'vdf-activity-asked';
  let askedNow = $state(false);
  try { askedNow = sessionStorage.getItem(ASKED) === '1'; } catch {}
  let actChoice = $state('autre');
  let actBusy = $state(false);
  const askActivity = $derived(!!app.info && app.info.activity_set === false && can('settings.edit') && !askedNow);
  $effect(() => { if (askActivity) actChoice = app.info.activity || 'autre'; });
  function closeActivity() {
    askedNow = true;
    try { sessionStorage.setItem(ASKED, '1'); } catch {}
  }
  async function saveActivity() {
    actBusy = true;
    try {
      const r = await api.put('/api/settings', { activity: actChoice });
      app.info = { ...app.info, activity: r.activity, activity_set: true };
      toast(t('act.saved', { n: r.reverifies }), 'ok');
      closeActivity();
    } catch (e) {
      toast(e.message, 'error');
    }
    actBusy = false;
  }

  // chaque entrée n'apparaît qu'avec le droit qui va avec
  const NAV = [
    { path: '', key: 'nav.dashboard' },
    { path: 'documents', key: 'nav.documents', right: 'docs.view' },
    { path: 'manquants', key: 'nav.missing', badge: true, right: 'docs.view' },
    { path: 'chantiers', key: 'nav.chantiers', right: 'docs.view' },
    { path: 'fournisseurs', key: 'nav.suppliers', any: ['prices.view', 'suppliers.edit'] },
    { path: 'comparer', key: 'nav.compare', show: () => can('prices.view') || (can('docs.view') && can('amounts.view')) },
    { path: 'ocr', key: 'nav.ocr', right: 'docs.import' },
    { path: 'utilisateurs', key: 'nav.users', right: 'users.manage' },
    { path: 'journal', key: 'nav.journal', right: 'audit.view' },
    { path: 'parametres', key: 'nav.settings' },
  ];
  const nav = $derived(NAV.filter((n) => (!n.right || can(n.right)) && (!n.any || n.any.some(can)) && (!n.show || n.show())));

  async function loadInfo() {
    app.info = await api.get('/api/info');
    app.loggedIn = app.info.logged_in;
    app.me = app.info.user;
    if (app.info.company) rememberCompany(app.info.company);
    const ed = app.info.edition;
    document.title = ed.name;
    document.documentElement.dataset.edition = ed.id;
    if (ed.id !== 'public') document.getElementById('favicon')?.setAttribute('href', `/brand/logo-${ed.id}-64.png`);
  }

  async function refreshBadges() {
    if (!app.loggedIn || app.me?.must_change_pw) return;
    try {
      const d = await api.get('/api/dashboard');
      badge.manquants = d.lignes_sans_prix;
    } catch {}
  }

  function onHash() {
    route = parse();
    navOpen = false;
    window.scrollTo(0, 0);
    refreshBadges();
  }

  onMount(() => {
    applyTheme();
    window.addEventListener('hashchange', onHash);
    (async () => {
      try {
        await loadInfo();
        await setLang(initialLang(app.info.ui_languages, app.info.default_language), app.info.ui_languages);
        if (app.loggedIn && !app.me?.must_change_pw) {
          app.suppliers = await api.get('/api/suppliers');
          refreshBadges();
        }
      } catch (e) {
        console.error(e);
        if (!i18n.ready) await setLang('fr');
      }
      ready = true;
    })();
    return () => window.removeEventListener('hashchange', onHash);
  });

  async function onLogged(user) {
    app.loggedIn = true;
    app.me = user;
    app.info = { ...app.info, setup_required: false, logged_in: true, user };
    try {
      const info = await api.get('/api/info');
      app.info = { ...info, user: info.user ?? user };
      if (info.company) rememberCompany(info.company);
    } catch {}
    if (user?.lang && langs.includes(user.lang) && user.lang !== i18n.lang) await setLang(user.lang, langs);
    if (!user?.must_change_pw) {
      app.suppliers = await api.get('/api/suppliers');
      refreshBadges();
    }
  }
  async function onSetupDone(r) {
    if (r.logged_in) return onLogged(r.user);
    app.info = { ...app.info, setup_required: false };
    app.loggedIn = false;
  }
  async function logout() {
    try { await api.post('/api/logout'); } catch {}
    app.loggedIn = false;
    app.me = null;
    location.hash = '#/';
  }
  const meName = $derived(app.me ? app.me.display_name || app.me.username : '');

  const active = (p) => (p === '' ? route.length === 0 : route[0] === p);
  // plusieurs entreprises : on change d'entreprise en haut du menu
  const companyList = $derived(app.info?.companies ?? []);
  const showAll = $derived(companyList.length > 1 && !!app.me?.all_companies_view);
  const onAll = $derived(route[0] === 'entreprises');
  const currentName = $derived(companyList.find((c) => c.id === app.info?.company)?.name || t('co.unnamed'));
  function pickCompany(ev) {
    const v = ev.target.value;
    if (v === 'all') {
      location.hash = '#/entreprises';
    } else if (Number(v) !== app.info.company) {
      switchCompany(Number(v));
    } else if (onAll) {
      location.hash = '#/';
    }
  }
  const logo = $derived(app.info ? `/brand/logo-${app.info.edition.id}-192.png` : '');
  const langs = $derived(app.info?.ui_languages ?? ['fr']);
</script>

{#if !ready}
  <div class="boot"></div>
{:else if app.info?.setup_required && !app.loggedIn}
  <Setup ondone={onSetupDone} />
{:else if !app.loggedIn}
  <Login onlogged={onLogged} />
{:else if app.me?.must_change_pw}
  <Account forced ondone={(u) => onLogged(u)} onlogout={logout} />
{:else}
  <div class="shell">
    <aside class:open={navOpen}>
      <a class="brand" href="#/">
        <img src={logo} alt="" onerror={(e) => (e.currentTarget.style.display = 'none')} />
        <span>
          <strong>{app.info?.edition.name}</strong>
          <small>{t('app.version', { v: app.info?.version })}</small>
        </span>
      </a>
      {#if companyList.length > 1}
        <label class="company">
          <span>{t('co.company')}</span>
          <select value={onAll ? 'all' : String(app.info.company)} onchange={pickCompany} aria-label={t('co.switch')}>
            {#each companyList as c (c.id)}<option value={String(c.id)}>{c.name || t('co.unnamed')}</option>{/each}
            {#if showAll}<option value="all">{t('co.all')}</option>{/if}
          </select>
        </label>
      {/if}
      <nav aria-label={t('nav.label')}>
        {#each nav as n}
          <a href={'#/' + n.path} class:active={active(n.path)} aria-current={active(n.path) ? 'page' : undefined}>
            {t(n.key)}
            {#if n.badge && badge.manquants > 0}<span class="badge" title={t('nav.missing_badge')}>{badge.manquants}</span>{/if}
          </a>
        {/each}
      </nav>
      <div class="foot">
        <div class="who">
          <a href="#/compte" class:active={route[0] === 'compte'} title={t('account.title')}>
            <span class="avatar" aria-hidden="true">{meName.slice(0, 1).toUpperCase()}</span>
            <span><strong>{meName}</strong><small>{app.me?.is_admin ? t('role.admin') : app.me?.role ? t('role.' + app.me.role) : t('role.custom')}</small></span>
          </a>
          <button class="link" onclick={logout}>{t('account.logout')}</button>
        </div>
        {#if langs.length > 1}
          <label class="lang">
            <span class="sr">{t('settings.ui_language')}</span>
            <select value={i18n.lang} onchange={(e) => setLang(e.target.value, langs)}>
              {#each langs as l}<option value={l}>{LANGS[l]?.name ?? l}</option>{/each}
            </select>
          </label>
        {/if}
        <div class="credits">
          {#if app.info?.edition.license_logo}
            <a href="#/parametres" title={t('license.agpl')}><img src={app.info.edition.license_logo} alt={t('license.agpl')} width="66" height="28" /></a>
          {/if}
          <p>{app.info?.edition.author ? t('app.credits', { name: app.info.edition.author }) : app.info?.edition.credits}</p>
        </div>
      </div>
    </aside>

    <div class="main">
      <header class="topbar">
        <button class="menu" onclick={() => (navOpen = !navOpen)} aria-expanded={navOpen} aria-label={t('nav.menu')}>☰</button>
        <strong>{app.info?.edition.name}</strong>
        {#if companyList.length > 1}<span class="top-company">{onAll ? t('co.all') : currentName}</span>{/if}
      </header>
      <main>
        {#key route.join('/') + i18n.lang}
          {#if route.length === 0}
            <Dashboard onchange={refreshBadges} />
          {:else if route[0] === 'documents' && route[1]}
            <DocumentView id={route[1]} onchange={refreshBadges} />
          {:else if route[0] === 'documents'}
            <Documents onchange={refreshBadges} />
          {:else if route[0] === 'fournisseurs' && route[1]}
            <SupplierView id={route[1]} onchange={refreshBadges} />
          {:else if route[0] === 'fournisseurs'}
            <Suppliers />
          {:else if route[0] === 'manquants'}
            <Missing onchange={refreshBadges} />
          {:else if route[0] === 'chantiers' && route.length > 1}
            <ChantierView norm={route[1] === '_' ? '' : route[1]} />
          {:else if route[0] === 'chantiers'}
            <Chantiers />
          {:else if route[0] === 'comparer'}
            <Compare />
          {:else if route[0] === 'ocr'}
            <OcrReader />
          {:else if route[0] === 'parametres'}
            <Settings />
          {:else if route[0] === 'compte'}
            <Account />
          {:else if route[0] === 'utilisateurs' && can('users.manage')}
            <Users />
          {:else if route[0] === 'journal' && can('audit.view')}
            <Journal />
          {:else if route[0] === 'entreprises' && companyList.length > 1}
            <AllCompanies />
          {:else}
            <div class="empty"><h3>{t('app.not_found')}</h3><a href="#/">{t('app.back_home')}</a></div>
          {/if}
        {/key}
      </main>
    </div>
  </div>
  {#if askActivity}
    <Modal title={t('act.ask_title')} onclose={closeActivity}>
      <p class="help">{t('act.ask_help')}</p>
      <ActivityChoice bind:value={actChoice} name="activity-ask" />
      <div class="row end" style="margin-top:1rem">
        <button class="primary" onclick={saveActivity} disabled={actBusy}>{t('common.save')}</button>
      </div>
    </Modal>
  {/if}
{/if}

<div class="toasts" aria-live="polite">
  {#each app.toasts as toastItem (toastItem.id)}
    <div class="toast {toastItem.kind}">{toastItem.text}</div>
  {/each}
</div>

<style>
  .boot { min-height: 100vh; }
  .shell { display: grid; grid-template-columns: 248px 1fr; min-height: 100vh; }
  aside {
    background: var(--feuille);
    border-inline-end: 1px solid var(--trait);
    padding: 1.1rem 0.9rem;
    display: flex;
    flex-direction: column;
    gap: 1.4rem;
    position: sticky;
    top: 0;
    height: 100vh;
  }
  .brand { display: flex; gap: 0.7rem; align-items: center; text-decoration: none; color: var(--encre); padding: 0 0.35rem; }
  .company { display: grid; gap: 0.2rem; margin: 0.9rem 0.35rem 0.2rem; }
  .company span { font-size: 0.78rem; color: var(--encre-3); }
  .company select {
    width: 100%; font-family: var(--f-titre); font-size: 1.02rem; font-weight: 600; color: var(--turquoise-fonce);
    border: 1px solid var(--turquoise); background: var(--turquoise-voile); border-radius: var(--r-m); padding: 0.4rem 0.5rem;
  }
  .top-company { margin-inline-start: auto; font-family: var(--f-titre); font-weight: 600; color: var(--turquoise-fonce);
    overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 55vw; }
  .brand img { width: 46px; height: 46px; object-fit: contain; }
  .brand span { display: flex; flex-direction: column; line-height: 1.15; }
  .brand strong { font-family: var(--f-titre); font-size: 1.12rem; }
  nav { display: flex; flex-direction: column; gap: 2px; }
  nav a {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 0.5rem 0.7rem;
    border-radius: var(--r-s);
    color: var(--encre-2);
    text-decoration: none;
    font-weight: 500;
    border-inline-start: 3px solid transparent;
  }
  nav a:hover { background: var(--calque); color: var(--encre); }
  nav a.active { background: var(--turquoise-voile); color: var(--turquoise-fonce); border-inline-start-color: var(--turquoise); font-weight: 600; }
  .badge { background: var(--manquant-voile); color: var(--manquant); font-size: 0.78rem; font-weight: 700; border-radius: 999px; padding: 0 0.5rem; }
  .foot { margin-top: auto; display: grid; gap: 0.6rem; padding: 0 0.4rem; }
  .lang select { width: 100%; }
  .foot { min-width: 0; }
  .who { display: flex; flex-direction: column; align-items: flex-start; gap: 0.1rem; padding-bottom: 0.6rem; border-bottom: 1px solid var(--trait); min-width: 0; }
  .who a { max-width: 100%; }
  .who .link { margin-inline-start: calc(30px + 0.25rem); }
  .who a { display: flex; gap: 0.55rem; align-items: center; text-decoration: none; color: var(--encre); min-width: 0; border-radius: var(--r-s); padding: 0.2rem 0.3rem 0.2rem 0; }
  .who a:hover strong, .who a.active strong { color: var(--turquoise-fonce); }
  .who a > span:last-child { display: flex; flex-direction: column; line-height: 1.15; min-width: 0; }
  .who strong { font-size: 0.92rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .who small { color: var(--encre-3); font-size: 0.76rem; }
  .avatar { flex: none; width: 30px; height: 30px; border-radius: 50%; display: grid; place-items: center; background: var(--turquoise-voile); color: var(--turquoise-fonce); font-weight: 700; }
  .who .link { font-size: 0.8rem; white-space: nowrap; }
  .credits { display: flex; gap: 0.6rem; align-items: center; font-size: 0.78rem; color: var(--encre-3); }
  .credits p { margin: 0; }
  .credits img { display: block; width: 66px; height: auto; }
  .sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
  .main { min-width: 0; }
  main { padding: 1.8rem 2.2rem 4rem; max-width: 1320px; }
  .topbar { display: none; }

  .toasts { position: fixed; bottom: 1rem; inset-inline-end: 1rem; display: flex; flex-direction: column; gap: 0.5rem; z-index: 50; }
  .toast { background: var(--encre); color: var(--feuille); padding: 0.6rem 0.9rem; border-radius: var(--r-s); box-shadow: var(--ombre); max-width: 380px; font-weight: 500; }
  .toast.error { background: var(--ecart); color: #fff; }
  .toast.ok { background: var(--ok); color: #fff; }

  @media (max-width: 860px) {
    .shell { grid-template-columns: 1fr; }
    aside { position: fixed; z-index: 40; width: 270px; transform: translateX(-100%); transition: transform 0.18s ease; box-shadow: var(--ombre); }
    :global([dir='rtl']) aside { transform: translateX(100%); inset-inline-end: 0; }
    aside.open, :global([dir='rtl']) aside.open { transform: none; }
    .topbar { display: flex; gap: 0.8rem; align-items: center; padding: 0.6rem 1rem; background: var(--feuille); border-bottom: 1px solid var(--trait); position: sticky; top: 0; z-index: 30; }
    .menu { padding: 0.3rem 0.6rem; }
    main { padding: 1.2rem 1rem 3rem; }
  }
</style>
