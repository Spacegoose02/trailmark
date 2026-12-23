// Trailmark editor: sign-in, guide libraries, editing steps, AI polish, sharing, account and admin pages.
const $ = (sel, el = document) => el.querySelector(sel);
const view = $('#view');
let token = localStorage.getItem('tm_token') || '';
let me = null;

function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (k === 'class') el.className = v;
    else if (k === 'value') el.value = v;
    else if (v !== false && v != null) el.setAttribute(k, v === true ? '' : v);
  }
  for (const k of kids.flat()) if (k != null) el.append(k.nodeType ? k : String(k));
  return el;
}

async function api(path, opts = {}) {
  // Whatever happens next (AI polish, deleting, reloading the guide) starts from what is on the screen.
  if (unsaved.size && !opts.saving && !opts.public) await saveNow();
  const res = await fetch(path, {
    ...opts,
    headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}), ...(opts.headers || {}) },
    body: opts.body && typeof opts.body !== 'string' ? JSON.stringify(opts.body) : opts.body,
  });
  if (res.status === 401 && !opts.public) { signedOut('You were signed out. Please sign in again.'); throw new Error('unauthorized'); }
  if (!res.ok) {
    const detail = (await res.json().catch(() => ({}))).detail;
    throw Object.assign(new Error(typeof detail === 'string' ? detail : res.statusText), { status: res.status });
  }
  return res.json();
}

// ---------- Saving while you type ----------
// Edits wait here until the server has them. Changes to different fields of the same thing add up, so none is
// dropped, and when the server can't be reached they stay here, a bar says so, and saving is tried again.
const unsaved = new Map(); // address -> { fields, who }
let saveTimer, saveChain = Promise.resolve();

function saveSoon(path, fields) {
  unsaved.set(path, { fields: { ...unsaved.get(path)?.fields, ...fields }, who: me?.id });
  clearTimeout(saveTimer);
  saveTimer = setTimeout(saveNow, 500);
}

function saveNow() {
  clearTimeout(saveTimer);
  return (saveChain = saveChain.then(async () => {
    if (!me) return; // signed out: they are saved after signing in again
    let failed = false;
    for (const [path, item] of [...unsaved]) {
      if (item.who !== me?.id) { unsaved.delete(path); continue; } // someone else signed in
      try {
        await api(path, { method: 'PATCH', body: item.fields, saving: true });
        const now = unsaved.get(path);
        if (now === item) unsaved.delete(path);
        else { // more was typed meanwhile: keep only what changed since
          now.fields = Object.fromEntries(Object.entries(now.fields).filter(([k, v]) => item.fields[k] !== v));
        }
      } catch (e) {
        if (e.message === 'unauthorized') return;
        if (e.status >= 400 && e.status < 500 && ![408, 425, 429].includes(e.status)) {
          unsaved.delete(path); toast(`This change couldn't be saved: ${e.message}`);
        } else { failed = true; break; }
      }
    }
    $('#unsaved').hidden = !failed;
    if (failed) { clearTimeout(saveTimer); saveTimer = setTimeout(saveNow, 5000); }
  }));
}
// What the server sent, with anything typed since then on top.
const withUnsaved = (path, fresh) => ({ ...fresh, ...unsaved.get(path)?.fields });

document.addEventListener('focusout', () => { if (unsaved.size) saveNow(); });
document.addEventListener('visibilitychange', () => { if (document.hidden && unsaved.size) saveNow(); });
window.addEventListener('beforeunload', (e) => { if (unsaved.size) { saveNow(); e.preventDefault(); } });
$('#unsaved button').onclick = () => saveNow();

let toastTimer;
function toast(msg, action) {
  const t = $('#toast');
  t.replaceChildren(h('span', {}, msg));
  if (action) t.append(h('button', { onclick: () => { t.hidden = true; action.run(); } }, action.label));
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (t.hidden = true), action ? 12000 : 3500);
}

// Browsers only offer navigator.clipboard on https and localhost, and many Trailmark servers run on plain http.
async function copyText(text) {
  if (navigator.clipboard) return navigator.clipboard.writeText(text);
  const box = h('textarea', { value: text, style: 'position:fixed;opacity:0' });
  document.body.append(box); box.select();
  const ok = document.execCommand('copy');
  box.remove();
  if (!ok) { toast('Copying failed. Select the text and copy it yourself.'); throw new Error('copy failed'); }
}

const debounce = (fn, ms = 500) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };
const fmtDate = (ts) => new Date(ts * 1000).toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' });
const fmtWhen = (ts) => (ts ? new Date(ts * 1000).toLocaleString(undefined, { month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }) : 'never');
const absolute = (url) => new URL(url, location.origin).href;
const field = (label, input, hint) => h('label', { class: 'field' }, h('span', {}, label), input, hint ? h('small', { class: 'muted' }, hint) : null);
const errBox = () => h('p', { class: 'err', hidden: true });
const showErr = (box, e) => { box.textContent = e.message || e; box.hidden = false; };

function useToken(t) { token = t; localStorage.setItem('tm_token', t); }

function signedOut(msg) {
  token = ''; me = null; localStorage.removeItem('tm_token');
  location.hash = '#/';
  showLogin(msg);
}

function authCard(title, lead, fields, button, onSubmit, err) {
  const box = err || errBox();
  const btn = h('button', { class: 'primary', type: 'submit' }, button);
  const form = h('form', { class: 'login', onsubmit: async (e) => {
    e.preventDefault(); box.hidden = true; btn.disabled = true;
    try { await onSubmit(); } catch (x) { if (x.message !== 'unauthorized') showErr(box, x); } finally { btn.disabled = false; }
  } }, h('h1', {}, title), lead ? h('p', { class: 'muted' }, lead) : null, ...fields, box, btn);
  $('#nav').hidden = true;
  view.replaceChildren(form);
  form.querySelector('input')?.focus();
}

async function showLogin(msg) {
  const st = await api('/api/auth', { public: true }).catch(() => ({ setup_needed: false }));
  if (st.setup_needed) return showSetup();
  const user = h('input', { autocomplete: 'username', required: true });
  const pass = h('input', { type: 'password', autocomplete: 'current-password', required: true });
  const box = errBox();
  if (msg) showErr(box, msg);
  authCard('Sign in', 'Use the account your Trailmark admin set up for you.', [field('Username', user), field('Password', pass)], 'Sign in',
    async () => {
      const r = await api('/api/auth/login', { method: 'POST', public: true, body: { username: user.value, password: pass.value, device: browserName() } });
      useToken(r.token); route();
    }, box);
}

function showSetup() {
  const key = h('input', { required: true, autocomplete: 'off' });
  const user = h('input', { required: true, autocomplete: 'username', placeholder: 'e.g. jsmith' });
  const name = h('input', { placeholder: 'Jamie Smith' });
  const team = h('input', { placeholder: 'e.g. Service desk' });
  const pass = h('input', { type: 'password', required: true, minlength: 10, autocomplete: 'new-password' });
  authCard('Set up Trailmark', 'Create the first admin account. You can invite everyone else afterwards.', [
    field('Setup key', key, 'Printed in the server log on first start: docker logs trailmark. It is also TRAILMARK_TOKEN if you set one.'),
    field('Username', user), field('Your name', name), field('Team (optional)', team),
    field('Password', pass, 'At least 10 characters.')], 'Create admin account',
  async () => {
    const r = await api('/api/auth/setup', { method: 'POST', public: true, body: { setup_key: key.value, username: user.value,
      password: pass.value, display_name: name.value, team: team.value } });
    useToken(r.token); location.hash = '#/admin'; route();
  });
}

async function showInvite(code) {
  let info;
  try { info = await api(`/api/auth/invite/${code}`, { public: true }); } catch (e) {
    $('#nav').hidden = true;
    return view.replaceChildren(h('div', { class: 'login' }, h('h1', {}, 'Link expired'), h('p', { class: 'muted' }, e.message),
      h('a', { href: '#/' }, 'Go to sign in')));
  }
  const pass = h('input', { type: 'password', required: true, minlength: 10, autocomplete: 'new-password' });
  const again = h('input', { type: 'password', required: true, autocomplete: 'new-password' });
  authCard(`Welcome, ${info.display_name}`, `Choose a password for your Trailmark account. Your username is ${info.username}.`,
    [field('New password', pass, 'At least 10 characters.'), field('Repeat it', again)], 'Save password and sign in',
    async () => {
      if (pass.value !== again.value) throw new Error("The passwords don't match.");
      const r = await api(`/api/auth/invite/${code}`, { method: 'POST', public: true, body: { password: pass.value, device: browserName() } });
      useToken(r.token); location.hash = '#/'; route();
    });
}

function browserName() {
  const ua = navigator.userAgent;
  const b = /Edg\//.test(ua) ? 'Edge' : /Chrome\//.test(ua) ? 'Chrome' : /Firefox\//.test(ua) ? 'Firefox' : /Safari\//.test(ua) ? 'Safari' : 'Browser';
  const os = /Windows/.test(ua) ? 'Windows' : /Mac OS/.test(ua) ? 'Mac' : /Linux/.test(ua) ? 'Linux' : '';
  return `Web: ${b}${os ? ' on ' + os : ''}`;
}

// ---------- Guide list: My guides / Shared, with a team filter ----------

async function showList() {
  const params = new URLSearchParams(location.hash.split('?')[1] || '');
  const lib = params.get('lib') || 'all';
  const team = params.get('team') || '';
  const folder = params.get('folder') || '';
  let query = params.get('q') || '';
  const go = (l, t, f = folder) => {
    const q = new URLSearchParams(); if (l !== 'all') q.set('lib', l); if (t) q.set('team', t); if (f) q.set('folder', f); if (query) q.set('q', query);
    location.hash = `#/${q.toString() ? '?' + q : ''}`;
  };
  const [teams, folders, toCheck] = await Promise.all([api('/api/teams'), api('/api/folders').catch(() => []),
    api('/api/guides?check_due=true').catch(() => [])]);

  const tab = (key, label) => h('button', { class: `tab${lib === key ? ' on' : ''}`, onclick: () => go(key, team) }, label);
  const teamSel = h('select', { onchange: (e) => go(lib, e.target.value) }, h('option', { value: '' }, 'All teams'),
    teams.map((t) => h('option', { value: t, selected: t === team }, t)));
  const folderSel = h('select', { onchange: (e) => go(lib, team, e.target.value) }, h('option', { value: '' }, 'All folders'),
    folders.map((f) => h('option', { value: f, selected: f === folder }, f)));
  const results = h('div');
  const search = h('input', { type: 'search', class: 'search', placeholder: 'Search titles, steps and tips…', value: query,
    oninput: debounce((e) => { query = e.target.value.trim(); load(); }, 250) });

  async function load() {
    const q = new URLSearchParams(); if (lib === 'check') q.set('check_due', 'true'); else if (lib !== 'all') q.set('library', lib); if (team) q.set('team', team);
    if (folder) q.set('folder', folder); if (query) q.set('q', query);
    const guides = await api(`/api/guides?${q}`);
    const grid = h('div', { class: 'grid' }, guides.map((g) => h('div', { class: 'gcard', onclick: () => (location.hash = `#/guide/${g.id}`) },
      h('div', { class: 'cover', style: g.cover_url ? `background-image:url('${g.cover_url}')` : '' },
        g.library === 'private' ? h('span', { class: 'pill' }, '🔒 Only you') : null),
      h('div', { class: 'body' }, h('h3', {}, g.title),
        g.match_text ? h('div', { class: 'match' }, g.match_text.replace(/\*\*|`/g, '')) : null,
        h('div', { class: 'muted' }, `${g.step_count} step${g.step_count === 1 ? '' : 's'} · ${fmtDate(g.updated_at)}`
          + (g.views ? ` · ${g.views} view${g.views === 1 ? '' : 's'}` : '')),
        h('div', { class: 'meta' }, g.owner_name ? h('span', {}, g.is_mine ? 'You' : g.owner_name) : null,
          g.folder ? h('span', { class: 'tag folder' }, `📁 ${g.folder}`) : null,
          g.language ? h('span', { class: 'tag' }, g.language) : null,
          g.team ? h('span', { class: 'tag' }, g.team) : null,
          g.check_due ? h('span', { class: 'tag amber' }, '⏰ Check due') : null)))));
    const emptyText = query ? `Nothing matches "${query}". Try fewer or shorter words.`
      : lib === 'check' ? 'Every guide with a "check again" reminder is up to date.'
      : lib === 'private' ? 'Nothing in your library yet. New recordings land here until you move them to Shared.'
      : lib === 'shared' ? 'Nothing shared yet. Open one of your guides and switch it to Shared so the whole IT team can use it.'
      : 'Start a recording, click through the task, then stop. Each click becomes a step with a screenshot.';
    results.replaceChildren(guides.length ? grid : h('div', { class: 'empty' }, h('h3', {}, 'No guides here'), h('p', { class: 'muted' }, emptyText),
      query ? null : h('a', { class: 'button', href: '#/download' }, 'Get the Windows app or browser extension')));
  }
  view.replaceChildren(
    h('h1', {}, 'Guides'),
    h('p', { class: 'muted' }, 'Record a task with the Trailmark Windows app or browser extension, and it shows up here.'),
    search,
    h('div', { class: 'tabs' }, tab('all', 'Everything'), tab('private', 'My guides'), tab('shared', 'Shared with everyone'),
      toCheck.length || lib === 'check' ? tab('check', `⏰ To check (${toCheck.length})`) : null,
      h('span', { class: 'spacer' }), folders.length ? folderSel : null, teams.length ? teamSel : null,
      h('a', { class: 'button', href: '#/trash' }, '🗑 Trash')),
    results);
  await load();
  if (query) search.focus();
}

// ---------- Trash: deleted guides, until they are restored or removed for good ----------

async function showTrash() {
  const { days, guides } = await api('/api/trash');
  view.replaceChildren(
    h('div', { class: 'crumbs' }, h('a', { href: '#/', class: 'muted', style: 'text-decoration:none' }, '← All guides')),
    h('h1', {}, 'Trash'),
    h('p', { class: 'muted' }, `Deleted guides stay here for ${days} days, then they are removed for good. Their share links don't work while they are here.`
      + (me.is_admin ? ' As an admin you also see deleted shared guides.' : '')),
    guides.length ? h('div', { class: 'panel' }, h('ul', { class: 'versions' }, guides.map((g) => h('li', {},
      h('div', {}, h('strong', {}, g.title),
        h('div', { class: 'muted small' }, [`${g.step_count} step${g.step_count === 1 ? '' : 's'}`,
          g.is_mine ? null : `made by ${g.owner_name || 'someone'}`,
          `deleted ${fmtWhen(g.deleted_at)}${g.deleted_by_name ? ' by ' + g.deleted_by_name : ''}`,
          `removed for good ${fmtDate(g.expires_at)}`].filter(Boolean).join(' · '))),
      h('div', { class: 'trash-actions' },
        h('button', { onclick: async () => {
          try { await api(`/api/trash/${g.id}/restore`, { method: 'POST' }); } catch (x) { return toast(x.message); }
          await showTrash();
          toast('Guide restored.', { label: 'Open it', run: () => { location.hash = `#/guide/${g.id}`; } });
        } }, 'Restore'),
        h('button', { class: 'danger', onclick: async () => {
          if (!confirm(`Delete "${g.title}" and all its screenshots for good? This can't be undone.`)) return;
          try { await api(`/api/trash/${g.id}`, { method: 'DELETE' }); } catch (x) { return toast(x.message); }
          await showTrash(); toast('Deleted for good.');
        } }, 'Delete for good')))))) : h('div', { class: 'empty' }, h('h3', {}, 'The trash is empty')));
}

// ---------- Share link: copy, turn off, turn on, replace (guides and pages) ----------

function shareBox(item, path, what, onChange) {
  const change = async (body, msg) => { try { onChange(await api(`${path}/link`, { method: 'PUT', body })); toast(msg); } catch (x) { toast(x.message); } };
  const url = absolute(item.share_url);
  const manage = item.can_manage_link;
  if (!item.link_on) {
    return h('div', { class: 'share off' }, h('span', { class: 'muted' }, '🔗 Link is off'),
      manage ? h('button', { title: 'The same link works again', onclick: () => change({ on: true }, 'The link works again.') }, 'Turn on') : null,
      manage ? h('button', { title: 'Turn on with a new link. The old one stays dead.', onclick: () => change({ replace: true }, 'New link ready to copy.') }, 'New link') : null);
  }
  return h('div', { class: 'share' }, h('code', {}, url),
    h('button', { onclick: () => copyText(url).then(() => toast('Link copied')) }, 'Copy link'),
    manage ? h('button', { title: 'Nobody can open the link until you turn it on again', onclick: () => change({ on: false },
      `Link turned off. Only people who can see this ${what} in Trailmark can open it.`) }, 'Turn off') : null,
    manage ? h('button', { title: 'Make a new link and stop the old one', onclick: () => {
      if (confirm(`Make a new link? The old one stops working for good, everywhere it was sent${what === 'guide' ? ' or embedded' : ''}.`)) change({ replace: true }, 'New link ready to copy. The old one no longer works.');
    } }, 'New link') : null);
}

// ---------- Account: password, signed-in devices and API keys ----------

const ACCESS = {
  read: ['Read only', 'Search and read the guides you can see'],
  draft: ['Read and write drafts', 'Also make guides in My guides, and change the ones there'],
  write: ['Read and edit everything you can', 'Also change shared guides, share, publish and delete'],
};

function keysPanel(server) {
  const list = h('ul', { class: 'devices' });
  const made = h('div', { class: 'invite-link new-key', hidden: true });
  const load = async () => {
    const keys = await api('/api/keys');
    list.replaceChildren(...keys.map((k) => h('li', {},
      h('div', {}, h('strong', {}, k.name), ' ', h('span', { class: 'tag' }, ACCESS[k.access][0]),
        h('div', { class: 'muted' }, `Ends in ${k.hint} · last used ${fmtWhen(k.last_used_at)} · `
          + (k.expired ? 'expired' : k.expires_at ? `expires ${fmtDate(k.expires_at)}` : 'never expires'))),
      h('button', { class: 'danger', onclick: async () => {
        if (!confirm(`Revoke "${k.name}"? Anything using it stops working right away.`)) return;
        try { await api(`/api/keys/${k.id}`, { method: 'DELETE' }); made.hidden = true; await load(); toast(`Revoked ${k.name}`); }
        catch (x) { toast(x.message); }
      } }, 'Revoke'))));
  };
  const copyRow = (label, text) => h('div', { class: 'copy-row' }, h('span', { class: 'muted small' }, label), h('code', {}, text),
    h('button', { type: 'button', onclick: () => copyText(text).then(() => toast('Copied')) }, 'Copy'));
  const name = h('input', { required: true, maxlength: 80, placeholder: 'e.g. Claude on my laptop' });
  const access = h('select', {}, Object.entries(ACCESS).map(([v, [label]]) => h('option', { value: v }, label)));
  const hint = h('small', { class: 'muted' }, ACCESS.read[1]);
  access.addEventListener('change', () => { hint.textContent = ACCESS[access.value][1]; });
  const expires = h('select', {}, [['30', '30 days'], ['90', '90 days'], ['365', '1 year'], ['', 'Never']].map(([v, l]) =>
    h('option', { value: v, selected: v === '90' }, l)));
  const box = errBox();
  const form = h('form', { onsubmit: async (e) => {
    e.preventDefault(); box.hidden = true;
    try {
      const k = await api('/api/keys', { method: 'POST',
        body: { name: name.value, access: access.value, expires_in_days: expires.value ? Number(expires.value) : null } });
      made.replaceChildren(
        h('div', {}, h('strong', {}, `Copy "${k.name}" now`), h('div', { class: 'muted' }, 'You won\u2019t be able to see this key again.')),
        copyRow('API key', k.key),
        copyRow('Connect Claude Code', `claude mcp add --transport http trailmark ${server}/mcp --header "Authorization: Bearer ${k.key}"`));
      made.hidden = false; name.value = '';
      await load();
    } catch (x) { showErr(box, x); }
  } },
    h('div', { class: 'row-key' }, field('Name', name), h('label', { class: 'field' }, h('span', {}, 'Access'), access, hint),
      field('Expires', expires), h('button', { class: 'primary', type: 'submit' }, 'Make key')), box);
  const panel = h('div', { class: 'panel', id: 'api-keys' }, h('h2', {}, 'API keys and AI assistants'),
    h('p', { class: 'muted' }, 'Let an AI assistant or a script use your guides without your password. AI assistants connect to ',
      h('code', {}, `${server}/mcp`), '.'),
    form, made, list);
  load().catch((x) => showErr(box, x));
  return panel;
}

async function showAccount() {
  const [info, d] = await Promise.all([api('/api/me'), api('/api/downloads')]);
  const devList = h('ul', { class: 'devices' });
  const renderDevices = (devs) => devList.replaceChildren(...devs.map((dev) => h('li', {},
    h('div', {}, h('strong', {}, dev.name), h('div', { class: 'muted' }, `Signed in ${fmtWhen(dev.created_at)} · last used ${fmtWhen(dev.last_used_at)}`)),
    h('button', { class: 'danger', onclick: async () => {
      await api(`/api/me/devices/${dev.id}`, { method: 'DELETE' });
      renderDevices((await api('/api/me')).devices); toast(`Signed out ${dev.name}`);
    } }, 'Sign out'))));
  renderDevices(info.devices);
  const cur = h('input', { type: 'password', autocomplete: 'current-password', required: true });
  const nw = h('input', { type: 'password', autocomplete: 'new-password', minlength: 10, required: true });
  const box = errBox();
  const pwForm = h('form', { class: 'panel', onsubmit: async (e) => {
    e.preventDefault(); box.hidden = true;
    try { const r = await api('/api/me/password', { method: 'PUT', body: { current: cur.value, password: nw.value } }); cur.value = nw.value = ''; renderDevices((await api('/api/me')).devices);
      toast(r.signed_out ? `Password changed. Signed out ${r.signed_out} other device${r.signed_out === 1 ? '' : 's'}.` : 'Password changed'); }
    catch (x) { showErr(box, x); }
  } }, h('h2', {}, 'Change password'), field('Current password', cur), field('New password', nw, 'At least 10 characters.'), box,
    h('button', { class: 'primary', type: 'submit' }, 'Change password'));
  view.replaceChildren(
    h('h1', {}, info.display_name),
    h('p', { class: 'muted' }, `${info.username}${info.team ? ' · ' + info.team : ''}${info.is_admin ? ' · admin' : ''}`),
    info.system ? h('p', { class: 'panel' }, 'You are using the server key. Create a personal account from the Users page and sign in with that instead.') : h('div', { class: 'cols' },
      h('div', { class: 'panel' }, h('h2', {}, 'Signed-in devices'),
        h('p', { class: 'muted' }, 'Every browser, Windows app and extension you sign in from gets its own key. Sign out one you no longer use.'), devList,
        h('p', { class: 'muted small' }, 'Recording on another computer? ', h('a', { href: '#/download' }, 'Get the Windows app or browser extension'), '.')),
      pwForm),
    info.system ? null : keysPanel(d.server_url || location.origin));
}

// ---------- Get the recorder: Windows app and browser extension downloads ----------

async function showDownloads() {
  const d = await api('/api/downloads');
  const server = d.server_url || location.origin;
  const copy = (text, what) => navigator.clipboard.writeText(text).then(() => toast(`${what} copied`));
  const serverBox = h('div', { class: 'share' }, h('code', {}, server), h('button', { onclick: () => copy(server, 'Server URL') }, 'Copy'));
  const user = me.system ? 'your username' : me.username;
  const steps = (...items) => h('ol', { class: 'install-steps' }, items.map((i) => h('li', {}, ...[i].flat())));
  const ext = d.extension;
  const onWindows = /Windows/.test(navigator.userAgent);

  const winCard = h('div', { class: 'panel dl' },
    h('div', { class: 'dl-head' }, h('div', {}, h('h2', {}, 'Windows app'),
      h('p', { class: 'muted' }, 'Records clicks and typing in any Windows program: the whole screen, one app window or a region you draw.')),
      h('a', { class: 'button primary', href: d.windows.url, download: 'TrailmarkSetup.exe' }, 'Download installer')),
    steps('Run TrailmarkSetup.exe. It installs just for you, with no admin rights needed, and adds Trailmark to the Start menu. '
        + 'If Windows SmartScreen warns, choose More info, then Run anyway.',
      ['Trailmark starts in the taskbar corner. Enter the server URL above, then sign in as ', h('strong', {}, user), ' with your Trailmark password.'],
      'Press Ctrl+Alt+R to start and stop a recording. The guide opens here when you stop.'),
    h('p', { class: 'muted small' },
      'To update, run the newest installer over the old one; you stay signed in. Uninstall from Windows Settings, Apps. ',
      'Can\u2019t run installers? Get the ', h('a', { href: d.windows.portable_url, download: 'Trailmark.exe' }, 'portable Trailmark.exe'),
      ' instead and keep it somewhere permanent, not in Downloads. ',
      d.windows.from_server ? 'Served from this Trailmark server.' : 'Downloads come from the latest Trailmark release on GitHub.'));

  const extCard = h('div', { class: 'panel dl' },
    h('div', { class: 'dl-head' }, h('div', {}, h('h2', {}, 'Browser extension'),
      h('p', { class: 'muted' }, 'For Chrome and Edge. Records web apps with exact button and field names, and plays guides with Guide me.')),
      ext ? h('a', { class: 'button primary', href: ext.url, download: '' }, `Download extension${ext.version ? ' ' + ext.version : ''} (.zip)`) : null),
    ext ? steps('Unzip the download somewhere it can stay, for example Documents. Chrome loads it from that folder every time.',
      ['Open ', h('code', {}, 'chrome://extensions'), ' (Edge: ', h('code', {}, 'edge://extensions'), ') and turn on Developer mode.'],
      'Click Load unpacked and pick the trailmark-extension folder you unzipped.',
      ['The settings page opens. Enter the server URL above, then sign in as ', h('strong', {}, user), '.'],
      'Press Alt+Shift+R, or click the Trailmark icon, to record.')
      : h('p', { class: 'muted' }, 'This server was built without the extension. Load the extension/ folder from the Trailmark source instead.'),
    ext ? h('p', { class: 'muted small' }, 'Updating? Unzip the new version over the old folder, then press Reload on the extensions page.') : null);

  view.replaceChildren(
    h('h1', {}, 'Get the recorder'),
    h('p', { class: 'muted' }, 'Install one of these, sign in with your Trailmark account, and every recording lands in your guides.'),
    h('div', { class: 'panel' }, h('h2', {}, 'Server URL'), h('p', { class: 'muted' }, 'Both recorders ask for this the first time.'), serverBox),
    ...(onWindows ? [winCard, extCard] : [extCard, winCard]));
}

// ---------- Admin: invite and manage people ----------

async function showAdmin() {
  if (!me.is_admin) { location.hash = '#/'; return; }
  const users = await api('/api/admin/users');
  const teams = await api('/api/teams');
  const teamList = h('datalist', { id: 'teams' }, teams.map((t) => h('option', { value: t })));
  const linkBox = h('div', { class: 'invite-link', hidden: true });
  const showLink = (who, url) => {
    linkBox.hidden = false;
    linkBox.replaceChildren(h('div', {}, h('strong', {}, `Send this link to ${who}`),
      h('div', { class: 'muted' }, 'It works once and expires in 7 days. They choose their own password.')),
      h('code', {}, url), h('button', { onclick: () => copyText(url).then(() => toast('Link copied')) }, 'Copy link'));
  };

  const uname = h('input', { required: true, placeholder: 'jsmith', autocomplete: 'off' });
  const dname = h('input', { placeholder: 'Jamie Smith' });
  const team = h('input', { list: 'teams', placeholder: 'e.g. Networking' });
  const isAdmin = h('input', { type: 'checkbox' });
  const box = errBox();
  const add = h('form', { class: 'panel add-user', onsubmit: async (e) => {
    e.preventDefault(); box.hidden = true;
    try {
      const r = await api('/api/admin/users', { method: 'POST', body: { username: uname.value, display_name: dname.value, team: team.value, is_admin: isAdmin.checked } });
      await showAdmin(); window.__showLink(r.user.display_name, r.invite_url);
    } catch (x) { showErr(box, x); }
  } }, h('h2', {}, 'Add someone'),
    h('div', { class: 'row4' }, field('Username', uname), field('Name', dname), field('Team', team),
      h('label', { class: 'check' }, isAdmin, 'Admin')), box, h('button', { class: 'primary', type: 'submit' }, 'Create invite link'), teamList);

  // Someone who left: give everything they own to a colleague. Only possible once they are disabled.
  const handBox = h('div', { class: 'panel', hidden: true });
  async function showHandover(u) {
    let n;
    try { n = await api(`/api/admin/users/${u.id}/handover`); } catch (x) { return toast(x.message); }
    const parts = [[n.private, 'private guide'], [n.shared, 'shared guide'], [n.pages, 'Page'], [n.trash, 'guide']].map(([k, w], i) =>
      (k ? `${k} ${w}${k === 1 ? '' : 's'}${i === 3 ? ' in the trash' : ''}` : null)).filter(Boolean);
    const to = h('select', {}, h('option', { value: '' }, 'Choose someone…'),
      users.filter((x) => !x.disabled && x.id !== u.id).map((x) => h('option', { value: x.id }, `${x.display_name} (${x.username})`)));
    const go = h('button', { class: 'primary', onclick: async () => {
      const who = users.find((x) => x.id === to.value);
      if (!who) return toast('Choose who gets them first.');
      if (!confirm(`Give everything ${u.display_name} owns to ${who.display_name}? This can't be undone in one go.`)) return;
      try { await api(`/api/admin/users/${u.id}/handover`, { method: 'POST', body: { to: who.id } }); } catch (x) { return toast(x.message); }
      handBox.hidden = true; toast(`${who.display_name} now owns ${u.display_name}'s guides.`);
    } }, 'Hand over');
    handBox.replaceChildren(h('h2', {}, `Hand over ${u.display_name}'s guides`),
      parts.length ? h('p', { class: 'muted' }, `${u.display_name} owns ${parts.join(', ').replace(/, ([^,]*)$/, ' and $1')}. The new owner gets all of it. Private guides stay private, but to the new owner.`)
        : h('p', { class: 'muted' }, `${u.display_name} doesn't own any guides or Pages.`),
      h('div', { class: 'hand-row' }, parts.length ? to : null, parts.length ? go : null,
        h('button', { onclick: () => { handBox.hidden = true; } }, parts.length ? 'Cancel' : 'Close')));
    handBox.hidden = false; handBox.scrollIntoView({ block: 'center' });
  }

  const row = (u) => {
    const patch = async (body) => { try { await api(`/api/admin/users/${u.id}`, { method: 'PATCH', body }); toast('Saved'); } catch (x) { toast(x.message); showAdmin(); } };
    const teamIn = h('input', { list: 'teams', value: u.team, onchange: (e) => patch({ team: e.target.value }) });
    return h('tr', { class: u.disabled ? 'off' : '' },
      h('td', {}, h('strong', {}, u.display_name), h('div', { class: 'muted' }, u.username)),
      h('td', {}, teamIn),
      h('td', {}, u.disabled ? h('span', { class: 'tag grey' }, 'Disabled') : u.invite_pending ? h('span', { class: 'tag amber' }, 'Invite sent')
        : h('span', { class: 'tag green' }, 'Active')),
      h('td', {}, h('label', { class: 'check' }, h('input', { type: 'checkbox', checked: u.is_admin, disabled: u.id === me.id,
        onchange: (e) => patch({ is_admin: e.target.checked }) }), 'Admin')),
      h('td', { class: 'actions' },
        h('button', { title: 'A new sign-up link. Use it if someone forgot their password. Signs them out everywhere.', onclick: async () => {
          const r = await api(`/api/admin/users/${u.id}/invite`, { method: 'POST' }); showLinkAgain(u.display_name, r.invite_url);
        } }, u.invite_pending ? 'New invite link' : 'Reset password'),
        u.disabled ? h('button', { title: 'Give their guides and Pages to a colleague', onclick: () => showHandover(u) }, 'Hand over guides') : null,
        u.id === me.id ? null : h('button', { class: u.disabled ? '' : 'danger', onclick: async () => { await patch({ disabled: !u.disabled }); showAdmin(); } },
          u.disabled ? 'Enable' : 'Disable')));
  };
  view.replaceChildren(
    h('h1', {}, 'People'),
    h('p', { class: 'muted' }, 'Everyone gets a private library and can share guides with the whole team. Teams are just labels for filtering. ',
      'Once they\u2019ve signed in, they can install a recorder from ', h('a', { href: '#/download' }, 'Get the recorder'), '.'),
    add, linkBox, handBox,
    h('table', { class: 'users' }, h('thead', {}, h('tr', {}, ['Person', 'Team', 'Status', 'Role', ''].map((t) => h('th', {}, t)))),
      h('tbody', {}, users.map(row))));
  function showLinkAgain(who, url) { showLink(who, url); linkBox.scrollIntoView({ block: 'center' }); }
  window.__showLink = showLinkAgain;
}

let drawColor = 'orange';

async function showGuide(id) {
  let g = await api(`/api/guides/${id}`);
  const [integ, priv, stats] = await Promise.all([
    api('/api/integrations').catch(() => ({ ai: { provider: 'none' }, racky: { enabled: false } })),
    api('/api/privacy').catch(() => ({ ocr: false })),
    api(`/api/guides/${id}/stats`).catch(() => null)]);
  let comments = await api(`/api/guides/${id}/comments`).catch(() => []);
  const suggestions = {};
  const openThreads = new Set();
  const drawing = {}; // step id -> current tool, for steps whose drawing tools are open (kept across re-renders)
  const ai = integ.ai;
  const saveGuide = (fields) => saveSoon(`/api/guides/${id}`, fields);

  const title = h('input', { class: 'title-in', value: g.title, oninput: (e) => saveGuide({ title: e.target.value }) });
  const desc = h('textarea', { class: 'desc-in', rows: 1, placeholder: 'Add a short summary: what will the reader accomplish?',
    oninput: (e) => saveGuide({ description: e.target.value }) });
  desc.value = g.description;
  const list = h('ol', { class: 'steps' });

  const polishBtn = h('button', { class: 'primary', disabled: ai.provider === 'none' || !g.steps.length, onclick: polish },
    ai.provider === 'none' ? 'AI is off' : '✨ Polish with AI');
  const progress = h('div', { class: 'progress', hidden: true }, h('div', { style: 'width:0' }));

  async function polish() {
    const here = () => location.hash.startsWith(`#/guide/${id}`);
    let job;
    const undo = { label: 'Undo', run: async () => {
      await api(`/api/guides/${id}/bulk`, { method: 'PUT', body: job.before }); if (here()) showGuide(id);
    } };
    polishBtn.disabled = true; polishBtn.textContent = 'Polishing…'; progress.hidden = false;
    try {
      job = await api(`/api/guides/${id}/polish`, { method: 'POST' });
      while (job.status === 'running' || job.status === 'queued') {
        progress.firstChild.style.width = `${(100 * job.done) / job.total}%`;
        polishBtn.textContent = job.status === 'queued' ? 'Waiting for the AI…'
          : job.others ? `Polishing (sharing the AI with ${job.others} other${job.others > 1 ? 's' : ''})…` : 'Polishing…';
        await new Promise((r) => setTimeout(r, 1200));
        job = await api(`/api/jobs/${job.id}`);
      }
      if (job.status === 'error') throw new Error(job.error);
      if (here()) await showGuide(id);
      toast('Steps rewritten by AI.', undo);
    } catch (e) {
      if (job?.before?.steps.length) { // it stopped part of the way: show what did change
        if (here()) await showGuide(id);
        return toast(`AI polish stopped after ${job.before.steps.length} of ${job.total - 1} steps: ${e.message}`, undo);
      }
      toast(`AI polish failed: ${e.message}`);
      polishBtn.disabled = false; polishBtn.textContent = '✨ Polish with AI'; progress.hidden = true;
    }
  }

  // Racky: publish the guide as a note (and doc-site page); later edits sync automatically.
  const rackyBox = h('div', { class: 'racky' });
  function renderRacky() {
    if (!integ.racky.enabled) return rackyBox.replaceChildren();
    const r = g.racky;
    const publish = async (force = false) => {
      btn.disabled = true; btn.textContent = 'Publishing…';
      try {
        g.racky = await api(`/api/guides/${id}/racky`, { method: 'POST', body: { force } });
        toast('Published to Racky');
      } catch (e) {
        if (/edited in Racky/.test(e.message) && confirm(`${e.message}\n\nOverwrite it with this version? Racky keeps the old one in its history.`)) return publish(true);
        toast(`Racky: ${e.message}`);
        g = { ...await api(`/api/guides/${id}`), steps: g.steps };
      }
      renderRacky();
    };
    const btn = h('button', { onclick: () => publish() }, r?.note_id ? 'Publish now' : 'Publish to Racky');
    const status = !r?.note_id ? null
      : r.error ? h('span', { class: 'racky-status err', title: r.error }, /edited_in_racky/.test(r.error) ? 'Edited in Racky, sync paused' : 'Last sync failed')
      : h('span', { class: 'racky-status' }, r.pending ? 'Changes sync shortly' : 'In sync');
    rackyBox.replaceChildren(h('span', { class: 'racky-label' }, '🦝 Racky'),
      r?.url ? h('a', { href: r.url, target: '_blank' }, 'Open note') : null,
      r?.public_url ? h('a', { href: r.public_url, target: '_blank' }, 'Doc site page') : null, status, btn,
      r?.note_id ? h('button', { class: 'ghost', title: 'Stop syncing. The note stays in Racky.', onclick: async () => {
        await api(`/api/guides/${id}/racky`, { method: 'DELETE' }); g.racky = null; renderRacky();
      } }, 'Unlink') : null);
  }

  const copyEmbed = () => navigator.clipboard.writeText(
    `<iframe src="${absolute(g.embed_url)}" title="${g.title.replace(/"/g, '&quot;')}" width="100%" height="640" style="border:1px solid #e6e8ef;border-radius:12px" loading="lazy"></iframe>`)
    .then(() => toast('Embed code copied. Paste it into SharePoint, Confluence, Notion or any page that takes HTML.'));

  // ----- Comments: on the guide (step_id null) or on one step -----
  async function reloadComments() { comments = await api(`/api/guides/${id}/comments`); render(); renderGuideComments(); }
  function commentThread(stepId) {
    const mine = comments.filter((c) => (c.step_id || null) === stepId);
    const input = h('textarea', { rows: 2, placeholder: stepId ? 'Comment on this step…' : 'Comment on the whole guide…' });
    return h('div', { class: 'comments' },
      mine.map((c) => h('div', { class: `comment${c.resolved ? ' resolved' : ''}` },
        h('div', { class: 'c-head' }, h('strong', {}, c.author || 'Someone'), h('span', { class: 'muted' }, fmtWhen(c.created_at)),
          c.resolved ? h('span', { class: 'tag green' }, 'Resolved') : null, h('span', { class: 'spacer' }),
          h('button', { class: 'ghost', onclick: async () => { await api(`/api/comments/${c.id}`, { method: 'PATCH', body: { resolved: !c.resolved } }); reloadComments(); } },
            c.resolved ? 'Reopen' : 'Resolve'),
          c.is_mine || me.is_admin ? h('button', { class: 'ghost danger', onclick: async () => { await api(`/api/comments/${c.id}`, { method: 'DELETE' }); reloadComments(); } }, 'Delete') : null),
        h('div', { class: 'c-body' }, c.body))),
      h('div', { class: 'c-new' }, input, h('button', { class: 'primary', onclick: async () => {
        if (!input.value.trim()) return;
        await api(`/api/guides/${id}/comments`, { method: 'POST', body: { body: input.value, step_id: stepId } });
        if (stepId) openThreads.add(stepId);
        reloadComments();
      } }, 'Comment')));
  }
  const guideComments = h('div', { class: 'panel', hidden: true });
  function renderGuideComments() {
    const n = comments.filter((c) => !c.resolved).length;
    commentsBtn.textContent = `💬 Comments${n ? ` (${n})` : ''}`;
    guideComments.replaceChildren(h('h2', {}, 'Comments'),
      h('p', { class: 'muted' }, 'Questions and fixes for this guide. Step comments are under each step (💬).'),
      comments.filter((c) => c.step_id).length ? h('p', { class: 'muted' }, `${comments.filter((c) => c.step_id && !c.resolved).length} open on steps.`) : null,
      commentThread(null));
  }
  const commentsBtn = h('button', { onclick: () => { guideComments.hidden = !guideComments.hidden; } }, '💬 Comments');

  // ----- Version history -----
  const historyBox = h('div', { class: 'panel', hidden: true });
  async function showHistory() {
    if (!historyBox.hidden) { historyBox.hidden = true; return; }
    const versions = await api(`/api/guides/${id}/versions`);
    historyBox.hidden = false;
    historyBox.replaceChildren(h('h2', {}, 'History'),
      h('p', { class: 'muted' }, 'Trailmark saves a copy before edits (at most every 10 minutes) and always before AI polish, deleting a step or restoring. Restoring saves the current version first, so you can always go back.'),
      versions.length ? h('ul', { class: 'versions' }, versions.map((v) => h('li', {},
        h('div', {}, h('strong', {}, fmtWhen(v.created_at)), h('span', { class: 'muted' }, ` · ${v.reason}${v.by ? ' · ' + v.by : ''}`),
          h('div', { class: 'muted small' }, `"${v.title}", ${v.step_count} step${v.step_count === 1 ? '' : 's'}: ${v.steps.slice(0, 3).map((t) => t.replace(/\*\*|`/g, '')).join(' / ')}${v.steps.length > 3 ? ' …' : ''}`)),
        h('button', { onclick: async () => {
          if (!confirm(`Restore the version from ${fmtWhen(v.created_at)}? The current version is saved in History first. Blur added since then stays on.`)) return;
          await api(`/api/guides/${id}/versions/${v.id}/restore`, { method: 'POST' }); await showGuide(id); toast('Restored.');
        } }, 'Restore')))) : h('p', {}, 'No earlier versions yet.'));
  }
  async function restoreLatest() {
    const [v] = await api(`/api/guides/${id}/versions`);
    if (v) { await api(`/api/guides/${id}/versions/${v.id}/restore`, { method: 'POST' }); await showGuide(id); toast('Undone.'); }
  }

  // ----- Find private information (OCR on the server) -----
  const findBtn = h('button', { hidden: !priv.ocr, title: 'Look for emails, phone and ID numbers, IP addresses, typed values and colleagues\' names in every screenshot', onclick: async () => {
    findBtn.disabled = true; findBtn.textContent = 'Reading screenshots…';
    try {
      const r = await api(`/api/guides/${id}/redact/suggest`, { method: 'POST' });
      for (const k of Object.keys(suggestions)) delete suggestions[k];
      for (const x of r.steps) suggestions[x.step_id] = x.boxes;
      render();
      if (!r.total) toast('Nothing private found. Still check the screenshots yourself.');
      else toast(`Found ${r.total} thing${r.total === 1 ? '' : 's'} to blur (dashed boxes).`, { label: 'Blur all', run: blurAllFound });
    } catch (e) { toast(e.message); }
    findBtn.disabled = false; findBtn.textContent = '🔍 Find private info';
  } }, '🔍 Find private info');
  async function blurAllFound() {
    for (const s of g.steps) {
      const f = suggestions[s.id]; if (!f) continue;
      Object.assign(s, await api(`/api/steps/${s.id}`, { method: 'PATCH', body: { redactions: [...(s.redactions || []), ...f.map(({ x, y, w, h: hh }) => ({ x, y, w, h: hh }))] } }));
      delete suggestions[s.id];
    }
    render(); toast('Blurred in every copy of this guide.');
  }

  // ----- Translation: a linked copy in another language -----
  const LANGS = ['Spanish', 'French', 'German', 'Portuguese', 'Italian', 'Dutch', 'Polish', 'Ukrainian', 'Arabic', 'Hindi', 'Chinese (Simplified)', 'Japanese', 'Korean', 'Vietnamese', 'Tagalog'];
  const langIn = h('input', { list: 'tm-langs', placeholder: 'Language', size: 12 });
  const translateBox = h('div', { class: 'translate-box', hidden: true }, langIn, h('datalist', { id: 'tm-langs' }, LANGS.map((l) => h('option', { value: l }))),
    h('button', { class: 'primary', onclick: () => translate(g.id, langIn.value) }, 'Translate'),
    h('span', { class: 'muted' }, 'Makes a linked copy. Screenshots, blur and drawings carry over; on-screen labels stay as they are in the app.'));
  async function translate(sourceId, language) {
    if (!language.trim()) return toast('Pick a language first.');
    toast(`Translating into ${language}…`);
    try {
      let job = await api(`/api/guides/${sourceId}/translate`, { method: 'POST', body: { language } });
      while (job.status === 'queued' || job.status === 'running') {
        await new Promise((r) => setTimeout(r, 1200)); job = await api(`/api/jobs/${job.id}`);
      }
      if (job.status === 'error') throw new Error(job.error);
      toast(`${language} version ready.`, { label: 'Open it', run: () => { location.hash = `#/guide/${job.guide_id}`; } });
      if (job.guide_id === id) showGuide(id); else { g = { ...await api(`/api/guides/${id}`), steps: g.steps }; renderLangs(); }
    } catch (e) { toast(`Translation failed: ${e.message}`); }
  }
  const langLine = h('div', { class: 'langline' });
  function renderLangs() {
    langLine.replaceChildren(...[
      g.source ? h('span', {}, `🌐 ${g.language} translation of `, h('a', { href: `#/guide/${g.source.id}` }, g.source.title),
        g.source.stale ? h('span', {}, ' · the original changed since. ', h('button', { onclick: () => translate(g.source.id, g.language) }, 'Update translation')) : null) : null,
      g.translations?.length ? h('span', {}, '🌐 Also in: ', ...g.translations.flatMap((t, k) => [k ? ' · ' : '', h('a', { href: `#/guide/${t.id}` }, t.language)])) : null].filter(Boolean));
  }


  function render() {
    list.replaceChildren(...g.steps.map((s, i) => stepCard(s, i)));
    polishBtn.disabled = ai.provider === 'none' || !g.steps.length;
  }

  async function saveOrder() {
    g = await api(`/api/guides/${id}/order`, { method: 'PUT', body: { step_ids: g.steps.map((s) => s.id) } });
    render();
  }

  let dragIdx = null;
  function stepCard(s, i) {
    const save = (fields) => saveSoon(`/api/steps/${s.id}`, fields);
    const text = h('textarea', { rows: 1, oninput: (e) => { s.text = e.target.value; save({ text: s.text }); } });
    text.value = s.text;
    const tip = h('textarea', { class: 'tip-in', rows: 1, placeholder: 'Tip (optional)', hidden: !s.tip,
      oninput: (e) => { s.tip = e.target.value; save({ tip: s.tip }); } });
    tip.value = s.tip;
    const img = s.image_url ? h('img', { class: 'shot', src: `${s.image_url}&t=${Date.now()}`, alt: '', draggable: 'false' }) : null;
    const reload = (fresh) => { Object.assign(s, withUnsaved(`/api/steps/${s.id}`, fresh)); render(); };

    // Drawing on the screenshot: blur, arrows, boxes, text labels and crop. Everything is stored as fractions
    // of the original picture; the server draws it (blur first) into every copy it serves.
    let tool = drawing[s.id] || null;
    const shotWrap = img ? h('div', { class: 'shot-wrap' }, img) : null;
    const crop = s.crop;
    const toOrig = (p) => (crop ? { x: crop.x + p.x * crop.w, y: crop.y + p.y * crop.h } : p);
    const toShown = (b) => (crop ? { x: (b.x - crop.x) / crop.w, y: (b.y - crop.y) / crop.h, w: b.w / crop.w, h: b.h / crop.h } : b);
    const patchStep = async (body, msg) => { reload(await api(`/api/steps/${s.id}`, { method: 'PATCH', body })); if (msg) toast(msg); };
    if (shotWrap) {
      let start = null, box = null, line = null;
      const frac = (e) => { const r = img.getBoundingClientRect();
        return { x: Math.min(Math.max((e.clientX - r.left) / r.width, 0), 1), y: Math.min(Math.max((e.clientY - r.top) / r.height, 0), 1) }; };
      shotWrap.addEventListener('pointerdown', async (e) => {
        if (!tool) return;
        e.preventDefault();
        if (tool === 'text') {
          const p = toOrig(frac(e));
          const text = prompt('Text to show on the screenshot:');
          if (text && text.trim()) await patchStep({ annotations: [...s.annotations, { type: 'text', x: p.x, y: p.y, text, color: drawColor }] });
          return;
        }
        shotWrap.setPointerCapture(e.pointerId);
        start = frac(e);
        if (tool === 'arrow') {
          line = h('div', { class: 'arrow-line' }); shotWrap.append(line);
        } else { box = h('div', { class: `blur-box ${tool}` }); shotWrap.append(box); }
      });
      shotWrap.addEventListener('pointermove', (e) => {
        if (!start) return;
        const p = frac(e);
        if (line) {
          const r = img.getBoundingClientRect();
          const dx = (p.x - start.x) * r.width, dy = (p.y - start.y) * r.height;
          Object.assign(line.style, { left: `${start.x * 100}%`, top: `${start.y * 100}%`, width: `${Math.hypot(dx, dy)}px`,
            transform: `rotate(${Math.atan2(dy, dx)}rad)` });
          return;
        }
        Object.assign(box.style, { left: `${Math.min(p.x, start.x) * 100}%`, top: `${Math.min(p.y, start.y) * 100}%`,
          width: `${Math.abs(p.x - start.x) * 100}%`, height: `${Math.abs(p.y - start.y) * 100}%` });
      });
      shotWrap.addEventListener('pointerup', async (e) => {
        if (!start) return;
        const p = frac(e); const st = start; start = null;
        if (line) {
          line.remove(); line = null;
          if (Math.hypot(p.x - st.x, p.y - st.y) < 0.02) return;
          const a = toOrig(st), b = toOrig(p);
          return patchStep({ annotations: [...s.annotations, { type: 'arrow', x1: a.x, y1: a.y, x2: b.x, y2: b.y, color: drawColor }] });
        }
        const lo = toOrig({ x: Math.min(p.x, st.x), y: Math.min(p.y, st.y) }), hi = toOrig({ x: Math.max(p.x, st.x), y: Math.max(p.y, st.y) });
        const r = { x: lo.x, y: lo.y, w: hi.x - lo.x, h: hi.y - lo.y };
        if (r.w < 0.01 || r.h < 0.01) { box.remove(); return; }
        box.classList.add('saving');
        if (tool === 'blur') return patchStep({ redactions: [...(s.redactions || []), r] }, 'Area blurred in every copy of this guide.');
        if (tool === 'box') return patchStep({ annotations: [...s.annotations, { type: 'box', ...r, color: drawColor }] });
        if (tool === 'crop') { tool = drawing[s.id] = null; return patchStep({ crop: r }, 'Cropped. Remove crop puts the whole picture back.'); }
      });
      // Suggested blur boxes from "Find private info", shown dashed until accepted.
      for (const b of suggestions[s.id] || []) {
        const v = toShown(b);
        shotWrap.append(h('div', { class: 'suggest-box', title: `${b.reason}: ${b.text}`,
          style: `left:${v.x * 100}%;top:${v.y * 100}%;width:${v.w * 100}%;height:${v.h * 100}%` }));
      }
    }
    const tools = h('div', { class: 'draw-tools', hidden: !(s.id in drawing) },
      ...[['blur', '▦ Blur'], ['arrow', '➜ Arrow'], ['box', '▢ Box'], ['text', 'T Text'], ['crop', '⛶ Crop']].map(([k, label]) =>
        h('button', { 'data-tool': k, onclick: () => { tool = drawing[s.id] = tool === k ? null : k; syncTools(true); } }, label)),
      h('select', { title: 'Colour for arrows, boxes and text', onchange: (e) => { drawColor = e.target.value; } },
        ['orange', 'red', 'blue', 'green', 'black'].map((c) => h('option', { value: c, selected: c === drawColor }, c))),
      s.annotations?.length ? h('button', { onclick: () => patchStep({ annotations: s.annotations.slice(0, -1) }) }, 'Undo last drawing') : null,
      s.annotations?.length ? h('button', { onclick: () => patchStep({ annotations: [] }) }, `Clear drawings (${s.annotations.length})`) : null,
      h('button', { class: 'primary', onclick: () => { tool = null; delete drawing[s.id]; tools.hidden = true; syncTools(); } }, 'Done'));
    function syncTools(announce) {
      tools.querySelectorAll('[data-tool]').forEach((b) => b.classList.toggle('on', b.dataset.tool === tool));
      shotWrap?.classList.toggle('blurring', !!tool);
      if (tool && announce) toast({ blur: 'Drag over anything private to blur it.', arrow: 'Drag from where the arrow starts to where it points.',
        box: 'Drag to draw a box.', text: 'Click where the text should go.', crop: 'Drag over the part of the picture to keep.' }[tool]);
    }
    syncTools();
    const found = suggestions[s.id] || [];
    const commentsHere = comments.filter((c) => c.step_id === s.id);
    const openComments = commentsHere.filter((c) => !c.resolved).length;
    const thread = h('div', { class: 'comment-box', hidden: !openThreads.has(s.id) }, commentThread(s.id));
    const filePick = h('input', { type: 'file', accept: 'image/*', hidden: true, onchange: async (e) => {
      const f = e.target.files[0]; if (!f) return;
      const form = new FormData(); form.append('screenshot', f);
      await saveNow();
      const res = await fetch(`/api/steps/${s.id}/screenshot`, { method: 'PUT', body: form, headers: { Authorization: `Bearer ${token}` } });
      if (!res.ok) return toast((await res.json().catch(() => ({}))).detail || 'Upload failed');
      reload(await res.json());
    } });
    const addBelow = async () => {
      const n = await api(`/api/guides/${id}/steps/manual`, { method: 'POST', body: { text: 'New step', after: s.id } });
      g.steps.splice(i + 1, 0, n); render();
      const t = list.children[i + 1]?.querySelector('textarea'); if (t) { t.focus(); t.select(); }
    };
    const move = (d) => { const j = i + d; if (j < 0 || j >= g.steps.length) return;
      [g.steps[i], g.steps[j]] = [g.steps[j], g.steps[i]]; saveOrder(); };

    // Only the number badge starts a drag, so selecting text or blurring an area never moves the step.
    const card = h('li', { class: 'step',
      ondragstart: (e) => { dragIdx = i; card.classList.add('dragging'); e.dataTransfer.effectAllowed = 'move'; },
      ondragend: () => { card.classList.remove('dragging'); card.draggable = false; },
      ondragover: (e) => { e.preventDefault(); card.classList.add('drop-above'); },
      ondragleave: () => card.classList.remove('drop-above'),
      ondrop: (e) => { e.preventDefault(); card.classList.remove('drop-above');
        if (dragIdx == null || dragIdx === i) return;
        const [m] = g.steps.splice(dragIdx, 1); g.steps.splice(dragIdx < i ? i - 1 : i, 0, m); dragIdx = null; saveOrder(); } },
      h('div', { class: 'num', title: 'Drag to reorder', onpointerdown: () => { card.draggable = true; },
        onpointerup: () => { card.draggable = false; } }, i + 1),
      h('div', {}, text, tip),
      shotWrap, filePick,
      h('div', { class: 'row' },
        h('button', { onclick: () => move(-1), disabled: i === 0, title: 'Move up' }, '↑'),
        h('button', { onclick: () => move(1), disabled: i === g.steps.length - 1, title: 'Move down' }, '↓'),
        h('button', { hidden: !tip.hidden, onclick: (e) => { tip.hidden = false; tip.focus(); e.target.hidden = true; } }, '+ Tip'),
        s.image_url && s.click_x != null ? h('button', { onclick: async () => {
          reload(await api(`/api/steps/${s.id}`, { method: 'PATCH', body: { highlight: !s.highlight } }));
        } }, s.highlight ? 'Hide highlight' : 'Show highlight') : null,
        img ? h('button', { title: 'Blur, arrows, boxes, text and crop', onclick: () => {
          tools.hidden = !tools.hidden;
          if (tools.hidden) { tool = null; delete drawing[s.id]; } else { tool = drawing[s.id] = 'blur'; }
          syncTools(!tools.hidden);
        } }, '✏️ Draw & blur') : null,
        s.redactions?.length ? h('button', { onclick: () => patchStep({ redactions: [] }) }, `Remove blur (${s.redactions.length})`) : null,
        s.crop ? h('button', { onclick: () => patchStep({ clear_crop: true }) }, 'Remove crop') : null,
        found.length ? h('button', { class: 'suggest', title: found.map((b) => `${b.reason}: ${b.text}`).join('\n'), onclick: async () => {
          await patchStep({ redactions: [...(s.redactions || []), ...found.map(({ x, y, w, h: hh }) => ({ x, y, w, h: hh }))] });
          delete suggestions[s.id]; render(); toast('Blurred.');
        } }, `Blur ${found.length} found`) : null,
        found.length ? h('button', { onclick: () => { delete suggestions[s.id]; render(); } }, 'Ignore') : null,
        h('button', { class: openComments ? 'has-comments' : '', title: 'Comments on this step', onclick: () => {
          thread.hidden = !thread.hidden; if (thread.hidden) openThreads.delete(s.id); else { openThreads.add(s.id); thread.querySelector('textarea')?.focus(); }
        } }, `💬${commentsHere.length ? ' ' + (openComments || '✓') : ''}`),
        h('button', { onclick: () => filePick.click() }, img ? 'Replace picture' : 'Add picture'),
        h('button', { onclick: addBelow, title: 'Add a step you write yourself, below this one' }, '+ Step below'),
        h('span', { class: 'spacer' }),
        h('button', { class: 'danger', onclick: async () => {
          await api(`/api/steps/${s.id}`, { method: 'DELETE' });
          g.steps.splice(i, 1); render(); toast('Step deleted.', { label: 'Undo', run: () => restoreLatest() });
        } }, 'Delete')),
      tools, thread);
    // Grow textareas to fit their text.
    requestAnimationFrame(() => [text, tip].forEach((t) => { t.style.height = 'auto'; t.style.height = `${t.scrollHeight + 2}px`; }));
    return card;
  }

  // The share link and everything that needs it. Downloads use their own addresses, so they work with the link off.
  const shareRow = h('span', { class: 'share-row' });
  function renderShare() {
    shareRow.replaceChildren(shareBox(g, `/api/guides/${id}`, 'guide', (x) => { g = { ...x, steps: g.steps }; renderShare(); }),
      h('button', { onclick: () => window.open(g.link_on ? g.share_url : g.downloads.view, '_blank') }, 'View'),
      ...(g.link_on ? [h('button', { onclick: copyEmbed, title: 'Copy HTML to put this guide inside a wiki or intranet page' }, 'Embed')] : []));
  }

  // "Check this guide again": how often, and a banner once the date has passed.
  const checkBanner = h('div', { class: 'check-due' });
  const CHECK_EVERY = [[0, 'Never'], [30, 'Every month'], [90, 'Every 3 months'], [180, 'Every 6 months'], [365, 'Every year']];
  const checkSel = h('select', { title: 'Remind people to check that this guide is still right', onchange: async (e) => {
    try { setCheck(await api(`/api/guides/${id}/review`, { method: 'PUT', body: { days: Number(e.target.value) } })); } catch (x) { setCheck(g); return toast(x.message); }
    toast(g.review_days ? `Trailmark will ask for a check on ${fmtDate(g.review_due)}.` : 'Reminder turned off.');
  } });
  function setCheck(x) {
    g = { ...x, steps: g.steps };
    const every = CHECK_EVERY.some(([d]) => d === g.review_days) ? CHECK_EVERY : [...CHECK_EVERY, [g.review_days, `Every ${g.review_days} days`]];
    checkSel.replaceChildren(...every.map(([d, label]) => h('option', { value: d, selected: d === g.review_days }, label)));
    checkBanner.hidden = !g.check_due;
    checkBanner.replaceChildren(h('span', {}, '⏰ ', h('strong', {}, 'Is this guide still right? '),
      g.reviewed_at ? `Last checked ${fmtDate(g.reviewed_at)}${g.reviewed_by ? ' by ' + g.reviewed_by : ''}.` : 'It hasn\u2019t been checked since the reminder was set.',
      ' Fix anything that changed, then mark it as checked.'),
      h('button', { class: 'primary', onclick: async () => {
        try { setCheck(await api(`/api/guides/${id}/reviewed`, { method: 'POST' })); } catch (x) { return toast(x.message); }
        toast(`Checked. Next check ${fmtDate(g.review_due)}.`);
      } }, 'Mark as checked'));
  }

  // Where the guide lives: the author's private library or the shared one. Teams are labels for filtering.
  function libraryRow() {
    const mine = g.is_mine || me.system;
    const lib = h('select', { disabled: !mine, title: mine ? '' : 'Only the person who made this guide can move it',
      onchange: async (e) => {
        try { g = { ...await api(`/api/guides/${id}`, { method: 'PATCH', body: { library: e.target.value } }), steps: g.steps };
          if (g.library === 'private' && g.link_on) toast('Moved to your private library. Anyone with the share link can still open it.', { label: 'Turn off link', run: async () => {
            const x = await api(`/api/guides/${id}/link`, { method: 'PUT', body: { on: false } }); g = { ...x, steps: g.steps }; renderShare(); toast('Link turned off.');
          } });
          else toast(g.library === 'shared' ? 'Shared with everyone' : 'Moved to your private library'); }
        catch (x) { toast(x.message); e.target.value = g.library; }
      } },
      h('option', { value: 'private', selected: g.library === 'private' }, '🔒 Only me'),
      h('option', { value: 'shared', selected: g.library === 'shared' }, '👥 Shared with everyone'));
    const team = h('input', { list: 'guide-teams', value: g.team || '', placeholder: 'No team', size: 14,
      onchange: (e) => api(`/api/guides/${id}`, { method: 'PATCH', body: { team: e.target.value } }).then(() => toast('Team saved')) });
    const dl = h('datalist', { id: 'guide-teams' });
    api('/api/teams').then((ts) => dl.replaceChildren(...ts.map((t) => h('option', { value: t }))));
    const folder = h('input', { list: 'guide-folders', value: g.folder || '', placeholder: 'No folder', size: 16,
      title: 'Use / for subfolders, e.g. Onboarding/Accounts',
      onchange: (e) => api(`/api/guides/${id}`, { method: 'PATCH', body: { folder: e.target.value } }).then((x) => { g = { ...x, steps: g.steps }; e.target.value = x.folder; toast('Folder saved'); }) });
    const fl = h('datalist', { id: 'guide-folders' });
    api('/api/folders').then((fs) => fl.replaceChildren(...fs.map((f) => h('option', { value: f }))));
    return h('div', { class: 'libline' }, lib, h('span', { class: 'muted' }, '📁'), folder, fl, h('span', { class: 'muted' }, 'Team'), team, dl,
      h('span', { class: 'muted' }, '⏰ Check again'), checkSel,
      stats ? h('span', { class: 'muted', title: 'Opens of the share link, embeds and Pages' }, `👁 ${stats.total} view${stats.total === 1 ? '' : 's'}${stats.total ? `, ${stats.last_30_days} in 30 days` : ''}`) : null,
      g.owner ? h('span', { class: 'muted' }, g.recorded_by
        ? `Recorded by ${g.recorded_by}, now owned by ${g.is_mine ? 'you' : g.owner.display_name}`
        : `Recorded by ${g.is_mine ? 'you' : g.owner.display_name}`) : null);
  }

  const delGuide = !g.can_delete ? h('span') : h('button', { class: 'danger ghost', onclick: async () => {
    try { await api(`/api/guides/${id}`, { method: 'DELETE' }); } catch (x) { return toast(x.message); }
    location.hash = '#/';
    toast('Moved to the trash. Its share link no longer works.', { label: 'Undo', run: async () => {
      await api(`/api/trash/${id}/restore`, { method: 'POST' }); location.hash = `#/guide/${id}`;
    } });
  } }, 'Delete guide');
  view.replaceChildren(
    h('div', { class: 'crumbs' }, h('a', { href: '#/', class: 'muted', style: 'text-decoration:none' }, '← All guides'), delGuide),
    title, desc, libraryRow(),
    langLine, checkBanner,
    h('div', { class: 'toolbar' },
      polishBtn, progress, findBtn,
      h('span', { class: 'spacer' }),
      shareRow),
    h('div', { class: 'toolbar2' },
      commentsBtn,
      h('button', { onclick: showHistory }, '🕘 History'),
      h('select', { class: 'export', onchange: (e) => {
        const v = e.target.value; e.target.value = '';
        if (v === 'pdf') window.open(g.downloads.pdf, '_blank');
        else if (v === 'md-link') { if (!g.link_on) toast('Turn the share link on first.'); else copyText(absolute(g.markdown_url)).then(() => toast('Markdown link copied. Paste it into an AI assistant or a script.')); }
        else if (v) location.href = g.downloads[v];
      } }, h('option', { value: '' }, 'Download…'), h('option', { value: 'pdf' }, 'PDF'), h('option', { value: 'export.docx' }, 'Word (.docx)'),
        h('option', { value: 'export.html' }, 'HTML'), h('option', { value: 'export.md.zip' }, 'Markdown (.zip)'),
        h('option', { value: 'md-link' }, 'Copy Markdown link')),
      g.source || ai.provider === 'none' ? null : h('button', { onclick: () => { translateBox.hidden = !translateBox.hidden; langIn.focus(); } }, '🌐 Translate'),
      translateBox),
    guideComments, historyBox,
    rackyBox,
    g.steps.length ? list : h('div', { class: 'empty' }, 'No steps recorded yet.'));
  renderShare();
  setCheck(g);
  renderRacky();
  renderLangs();
  renderGuideComments();
  render();
}

// ---------- Pages: several guides gathered into one document (onboarding packs, runbooks) ----------

async function showPages() {
  const pages = await api('/api/pages');
  const create = async () => {
    const p = await api('/api/pages', { method: 'POST', body: { title: 'Untitled page' } });
    location.hash = `#/page/${p.id}`;
  };
  view.replaceChildren(
    h('div', { class: 'crumbs' }, h('h1', {}, 'Pages'), h('button', { class: 'primary', onclick: create }, '+ New page')),
    h('p', { class: 'muted' }, 'A Page puts several guides in one document with headings, notes and a table of contents, like a new-starter pack. It has its own share link and PDF.'),
    pages.length ? h('div', { class: 'grid' }, pages.map((p) => h('div', { class: 'gcard', onclick: () => (location.hash = `#/page/${p.id}`) },
      h('div', { class: 'body' }, h('h3', {}, p.title),
        h('div', { class: 'muted' }, `${p.guide_count} guide${p.guide_count === 1 ? '' : 's'} · ${fmtDate(p.updated_at)}`),
        h('div', { class: 'meta' }, h('span', {}, p.is_mine ? 'You' : p.owner_name || ''),
          p.library === 'private' ? h('span', { class: 'tag' }, '🔒 Only you') : h('span', { class: 'tag' }, '👥 Shared'))))))
      : h('div', { class: 'empty' }, h('h3', {}, 'No pages yet'), h('p', { class: 'muted' }, 'Make one to hand a new colleague everything they need in one link.')));
}

async function showPage(pid) {
  let p = await api(`/api/pages/${pid}`);
  const guides = await api('/api/guides');
  // Keeps the items on the screen, which hold what is being typed; saveItems takes the server's (it adds titles).
  const save = async (fields) => { p = { ...await api(`/api/pages/${pid}`, { method: 'PATCH', body: fields }), items: p.items }; return p; };
  const saveText = (fields) => saveSoon(`/api/pages/${pid}`, fields);
  const items = h('ol', { class: 'page-items' });
  const saveItems = async () => { p = await api(`/api/pages/${pid}`, { method: 'PATCH', body: { items: p.items.map(({ type, text, guide_id }) => ({ type, text, guide_id })) } }); renderItems(); };

  function renderItems() {
    items.replaceChildren(...p.items.map((it, i) => {
      const move = (d) => { const j = i + d; if (j < 0 || j >= p.items.length) return; [p.items[i], p.items[j]] = [p.items[j], p.items[i]]; saveItems(); };
      let body;
      if (it.type === 'guide') {
        body = it.missing ? h('span', { class: 'muted' }, 'A guide that was deleted (it is left out of the page, and comes back if you restore it)')
          : it.hidden ? h('span', { class: 'muted' }, "Someone's private guide (only they can see its title)")
          : h('a', { href: `#/guide/${it.guide_id}` }, `📄 ${it.title}`);
        if (it.link_off) body = h('span', {}, body, h('span', { class: 'muted small' }, ' · its link is off, so readers don\u2019t see it here'));
      } else {
        const input = h(it.type === 'heading' ? 'input' : 'textarea', { class: it.type === 'heading' ? 'item-h' : 'item-t', rows: 3,
          placeholder: it.type === 'heading' ? 'Section heading' : 'Text (supports **bold** and `code`)',
          oninput: (e) => { it.text = e.target.value; saveText({ items: p.items.map(({ type, text, guide_id }) => ({ type, text, guide_id })) }); } });
        input.value = it.text || '';
        body = input;
      }
      return h('li', { class: `page-item ${it.type}` }, body, h('span', { class: 'spacer' }),
        h('button', { onclick: () => move(-1), disabled: i === 0 }, '↑'), h('button', { onclick: () => move(1), disabled: i === p.items.length - 1 }, '↓'),
        h('button', { class: 'danger', onclick: () => { p.items.splice(i, 1); saveItems(); } }, 'Remove'));
    }));
    if (!p.items.length) items.append(h('li', { class: 'empty' }, 'Add guides, headings and text below.'));
  }
  const pick = h('select', {}, h('option', { value: '' }, 'Add a guide…'), guides.map((g) => h('option', { value: g.id }, g.title)));
  pick.onchange = () => { if (!pick.value) return; p.items.push({ type: 'guide', guide_id: pick.value }); pick.value = ''; saveItems(); };
  const lib = h('select', { disabled: !p.is_mine && !me.system, onchange: async (e) => {
    try { await save({ library: e.target.value }); toast(p.library === 'shared' ? 'Shared with everyone' : 'Only you can see it now'); } catch (x) { toast(x.message); e.target.value = p.library; }
  } }, h('option', { value: 'private', selected: p.library === 'private' }, '🔒 Only me'), h('option', { value: 'shared', selected: p.library === 'shared' }, '👥 Shared with everyone'));
  const shareRow = h('span', { class: 'share-row' });
  const renderShare = () => shareRow.replaceChildren(
    shareBox(p, `/api/pages/${pid}`, 'page', (x) => { p = { ...x, items: p.items }; renderShare(); }),
    h('button', { disabled: !p.link_on, onclick: () => window.open(p.share_url, '_blank') }, 'View'),
    h('button', { disabled: !p.link_on, onclick: () => window.open(`${p.share_url}?print=1`, '_blank') }, 'PDF'));
  const title = h('input', { class: 'title-in', value: p.title, oninput: (e) => saveText({ title: e.target.value }) });
  const desc = h('textarea', { class: 'desc-in', rows: 2, placeholder: 'Introduction (optional)', oninput: (e) => saveText({ description: e.target.value }) });
  desc.value = p.description;
  view.replaceChildren(
    h('div', { class: 'crumbs' }, h('a', { href: '#/pages', class: 'muted', style: 'text-decoration:none' }, '← All pages'),
      p.can_delete ? h('button', { class: 'danger ghost', onclick: async () => {
        if (!confirm(`Delete the page "${p.title}"? The guides in it stay.`)) return;
        await api(`/api/pages/${pid}`, { method: 'DELETE' }); location.hash = '#/pages';
      } }, 'Delete page') : h('span')),
    title, desc, h('div', { class: 'libline' }, lib),
    h('div', { class: 'toolbar' }, h('span', { class: 'spacer' }),
      shareRow),
    items,
    h('div', { class: 'row add-items' }, pick,
      h('button', { onclick: () => { p.items.push({ type: 'heading', text: '' }); saveItems().then(() => items.lastChild?.querySelector('input')?.focus()); } }, '+ Heading'),
      h('button', { onclick: () => { p.items.push({ type: 'text', text: '' }); saveItems().then(() => items.lastChild?.querySelector('textarea')?.focus()); } }, '+ Text')));
  renderShare();
  renderItems();
}


async function route() {
  const inv = location.hash.match(/^#\/invite\/([\w-]+)/);
  if (inv) return showInvite(inv[1]);
  if (!token) return showLogin();
  if (!me) {
    try { me = (await api('/api/ping')).user; } catch { return; }
    if (unsaved.size) await saveNow();
  }
  $('#nav').hidden = false;
  $('#who').textContent = me.display_name;
  $('#admin-link').hidden = !me.is_admin;
  api('/api/ai').then((a) => {
    const b = $('#ai-badge');
    b.hidden = false;
    b.textContent = a.provider === 'none' ? 'AI off' : `AI: ${a.model}`;
  }).catch(() => {});
  const m = location.hash.match(/^#\/guide\/(\w+)/);
  const pm = location.hash.match(/^#\/page\/(\w+)/);
  try {
    if (m) await showGuide(m[1]);
    else if (pm) await showPage(pm[1]);
    else if (location.hash.startsWith('#/pages')) await showPages();
    else if (location.hash.startsWith('#/trash')) await showTrash();
    else if (location.hash.startsWith('#/account')) await showAccount();
    else if (location.hash.startsWith('#/download')) await showDownloads();
    else if (location.hash.startsWith('#/admin')) await showAdmin();
    else await showList();
  } catch (e) { if (e.message !== 'unauthorized') toast(e.message); }
}

$('#logout').onclick = async () => {
  await api('/api/auth/logout', { method: 'POST' }).catch(() => {});
  signedOut();
};
window.addEventListener('hashchange', route);
route();
