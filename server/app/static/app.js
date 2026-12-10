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
  const res = await fetch(path, {
    ...opts,
    headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}), ...(opts.headers || {}) },
    body: opts.body && typeof opts.body !== 'string' ? JSON.stringify(opts.body) : opts.body,
  });
  if (res.status === 401 && !opts.public) { signedOut('You were signed out. Please sign in again.'); throw new Error('unauthorized'); }
  if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || res.statusText);
  return res.json();
}

let toastTimer;
function toast(msg, action) {
  const t = $('#toast');
  t.replaceChildren(h('span', {}, msg));
  if (action) t.append(h('button', { onclick: () => { t.hidden = true; action.run(); } }, action.label));
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (t.hidden = true), action ? 12000 : 3500);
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
  const [teams, folders] = await Promise.all([api('/api/teams'), api('/api/folders').catch(() => [])]);

  const tab = (key, label) => h('button', { class: `tab${lib === key ? ' on' : ''}`, onclick: () => go(key, team) }, label);
  const teamSel = h('select', { onchange: (e) => go(lib, e.target.value) }, h('option', { value: '' }, 'All teams'),
    teams.map((t) => h('option', { value: t, selected: t === team }, t)));
  const folderSel = h('select', { onchange: (e) => go(lib, team, e.target.value) }, h('option', { value: '' }, 'All folders'),
    folders.map((f) => h('option', { value: f, selected: f === folder }, f)));
  const results = h('div');
  const search = h('input', { type: 'search', class: 'search', placeholder: 'Search titles, steps and tips…', value: query,
    oninput: debounce((e) => { query = e.target.value.trim(); load(); }, 250) });

  async function load() {
    const q = new URLSearchParams(); if (lib !== 'all') q.set('library', lib); if (team) q.set('team', team);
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
          g.team ? h('span', { class: 'tag' }, g.team) : null)))));
    const emptyText = query ? `Nothing matches "${query}". Try fewer or shorter words.`
      : lib === 'private' ? 'Nothing in your library yet. New recordings land here until you move them to Shared.'
      : lib === 'shared' ? 'Nothing shared yet. Open one of your guides and switch it to Shared so the whole IT team can use it.'
      : 'Start a recording, click through the task, then stop. Each click becomes a step with a screenshot.';
    results.replaceChildren(guides.length ? grid : h('div', { class: 'empty' }, h('h3', {}, 'No guides here'), h('p', { class: 'muted' }, emptyText)));
  }
  view.replaceChildren(
    h('h1', {}, 'Guides'),
    h('p', { class: 'muted' }, 'Record a task with the Trailmark Windows app or browser extension, and it shows up here.'),
    search,
    h('div', { class: 'tabs' }, tab('all', 'Everything'), tab('private', 'My guides'), tab('shared', 'Shared with everyone'),
      h('span', { class: 'spacer' }), folders.length ? folderSel : null, teams.length ? teamSel : null),
    results);
  await load();
  if (query) search.focus();
}

// ---------- Account: password and signed-in devices ----------

async function showAccount() {
  const info = await api('/api/me');
  const devList = h('ul', { class: 'devices' });
  const renderDevices = (devs) => devList.replaceChildren(...devs.map((d) => h('li', {},
    h('div', {}, h('strong', {}, d.name), h('div', { class: 'muted' }, `Signed in ${fmtWhen(d.created_at)} · last used ${fmtWhen(d.last_used_at)}`)),
    h('button', { class: 'danger', onclick: async () => {
      await api(`/api/me/devices/${d.id}`, { method: 'DELETE' });
      renderDevices((await api('/api/me')).devices); toast(`Signed out ${d.name}`);
    } }, 'Sign out'))));
  renderDevices(info.devices);
  const cur = h('input', { type: 'password', autocomplete: 'current-password', required: true });
  const nw = h('input', { type: 'password', autocomplete: 'new-password', minlength: 10, required: true });
  const box = errBox();
  const pwForm = h('form', { class: 'panel', onsubmit: async (e) => {
    e.preventDefault(); box.hidden = true;
    try { await api('/api/me/password', { method: 'PUT', body: { current: cur.value, password: nw.value } }); cur.value = nw.value = ''; toast('Password changed'); }
    catch (x) { showErr(box, x); }
  } }, h('h2', {}, 'Change password'), field('Current password', cur), field('New password', nw, 'At least 10 characters.'), box,
    h('button', { class: 'primary', type: 'submit' }, 'Change password'));
  view.replaceChildren(
    h('h1', {}, info.display_name),
    h('p', { class: 'muted' }, `${info.username}${info.team ? ' · ' + info.team : ''}${info.is_admin ? ' · admin' : ''}`),
    info.system ? h('p', { class: 'panel' }, 'You are using the server key. Create a personal account from the Users page and sign in with that instead.') : h('div', { class: 'cols' },
      h('div', { class: 'panel' }, h('h2', {}, 'Signed-in devices'),
        h('p', { class: 'muted' }, 'Every browser, Windows app and extension you sign in from gets its own key. Sign out one you no longer use.'), devList),
      pwForm));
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
      h('code', {}, url), h('button', { onclick: () => navigator.clipboard.writeText(url).then(() => toast('Link copied')) }, 'Copy link'));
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
        u.id === me.id ? null : h('button', { class: u.disabled ? '' : 'danger', onclick: async () => { await patch({ disabled: !u.disabled }); showAdmin(); } },
          u.disabled ? 'Enable' : 'Disable')));
  };
  view.replaceChildren(
    h('h1', {}, 'People'),
    h('p', { class: 'muted' }, 'Everyone gets a private library and can share guides with the whole team. Teams are just labels for filtering.'),
    add, linkBox,
    h('table', { class: 'users' }, h('thead', {}, h('tr', {}, ['Person', 'Team', 'Status', 'Role', ''].map((t) => h('th', {}, t)))),
      h('tbody', {}, users.map(row))));
  function showLinkAgain(who, url) { showLink(who, url); linkBox.scrollIntoView({ block: 'center' }); }
  window.__showLink = showLinkAgain;
}

async function showGuide(id) {
  let g = await api(`/api/guides/${id}`);
  const integ = await api('/api/integrations').catch(() => ({ ai: { provider: 'none' }, racky: { enabled: false } }));
  const ai = integ.ai;
  const saveGuide = debounce((fields) => api(`/api/guides/${id}`, { method: 'PATCH', body: fields }));

  const title = h('input', { class: 'title-in', value: g.title, oninput: (e) => saveGuide({ title: e.target.value }) });
  const desc = h('textarea', { class: 'desc-in', rows: 1, placeholder: 'Add a short summary: what will the reader accomplish?',
    oninput: (e) => saveGuide({ title: title.value, description: e.target.value }) });
  desc.value = g.description;
  const list = h('ol', { class: 'steps' });

  const polishBtn = h('button', { class: 'primary', disabled: ai.provider === 'none' || !g.steps.length, onclick: polish },
    ai.provider === 'none' ? 'AI is off' : '✨ Polish with AI');
  const progress = h('div', { class: 'progress', hidden: true }, h('div', { style: 'width:0' }));

  async function polish() {
    polishBtn.disabled = true; polishBtn.textContent = 'Polishing…'; progress.hidden = false;
    try {
      let job = await api(`/api/guides/${id}/polish`, { method: 'POST' });
      while (job.status === 'running' || job.status === 'queued') {
        progress.firstChild.style.width = `${(100 * job.done) / job.total}%`;
        polishBtn.textContent = job.status === 'queued' ? 'Waiting for the AI…'
          : job.others ? `Polishing (sharing the AI with ${job.others} other${job.others > 1 ? 's' : ''})…` : 'Polishing…';
        await new Promise((r) => setTimeout(r, 1200));
        job = await api(`/api/jobs/${job.id}`);
      }
      if (job.status === 'error') throw new Error(job.error);
      await showGuide(id);
      toast('Steps rewritten by AI.', { label: 'Undo', run: async () => {
        await api(`/api/guides/${id}/bulk`, { method: 'PUT', body: job.before }); showGuide(id);
      } });
    } catch (e) {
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
        g = await api(`/api/guides/${id}`);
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

  const copyLink = () => navigator.clipboard.writeText(absolute(g.share_url)).then(() => toast('Link copied'));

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
    const save = debounce((fields) => api(`/api/steps/${s.id}`, { method: 'PATCH', body: fields }));
    const text = h('textarea', { rows: 1, oninput: (e) => { s.text = e.target.value; save({ text: s.text }); } });
    text.value = s.text;
    const tip = h('textarea', { class: 'tip-in', rows: 1, placeholder: 'Tip (optional)', hidden: !s.tip,
      oninput: (e) => { s.tip = e.target.value; save({ tip: s.tip }); } });
    tip.value = s.tip;
    const img = s.image_url ? h('img', { class: 'shot', src: `${s.image_url}&t=${Date.now()}`, alt: '', draggable: 'false' }) : null;
    const reload = (fresh) => { Object.assign(s, fresh); render(); };

    // Blur: drag rectangles over the screenshot. The server pixelates them in every copy it serves.
    let blurMode = false;
    const shotWrap = img ? h('div', { class: 'shot-wrap' }, img) : null;
    if (shotWrap) {
      let start = null, box = null;
      const frac = (e) => { const r = img.getBoundingClientRect();
        return { x: Math.min(Math.max((e.clientX - r.left) / r.width, 0), 1), y: Math.min(Math.max((e.clientY - r.top) / r.height, 0), 1) }; };
      shotWrap.addEventListener('pointerdown', (e) => {
        if (!blurMode) return;
        e.preventDefault(); shotWrap.setPointerCapture(e.pointerId);
        start = frac(e); box = h('div', { class: 'blur-box' }); shotWrap.append(box);
      });
      shotWrap.addEventListener('pointermove', (e) => {
        if (!start) return;
        const p = frac(e);
        Object.assign(box.style, { left: `${Math.min(p.x, start.x) * 100}%`, top: `${Math.min(p.y, start.y) * 100}%`,
          width: `${Math.abs(p.x - start.x) * 100}%`, height: `${Math.abs(p.y - start.y) * 100}%` });
      });
      shotWrap.addEventListener('pointerup', async (e) => {
        if (!start) return;
        const p = frac(e); const r = { x: Math.min(p.x, start.x), y: Math.min(p.y, start.y), w: Math.abs(p.x - start.x), h: Math.abs(p.y - start.y) };
        start = null;
        if (r.w < 0.01 || r.h < 0.01) { box.remove(); return; }
        box.classList.add('saving');
        reload(await api(`/api/steps/${s.id}`, { method: 'PATCH', body: { redactions: [...(s.redactions || []), r] } }));
        toast('Area blurred in every copy of this guide.');
      });
    }
    const filePick = h('input', { type: 'file', accept: 'image/*', hidden: true, onchange: async (e) => {
      const f = e.target.files[0]; if (!f) return;
      const form = new FormData(); form.append('screenshot', f);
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
        img ? h('button', { title: 'Drag over anything private (names, emails, numbers) to blur it', onclick: (e) => {
          blurMode = !blurMode; shotWrap.classList.toggle('blurring', blurMode);
          e.target.textContent = blurMode ? 'Done blurring' : 'Blur area';
          if (blurMode) toast('Drag over the screenshot to blur an area.');
        } }, 'Blur area') : null,
        s.redactions?.length ? h('button', { onclick: async () => reload(await api(`/api/steps/${s.id}`, { method: 'PATCH', body: { redactions: [] } })) },
          `Remove blur (${s.redactions.length})`) : null,
        h('button', { onclick: () => filePick.click() }, img ? 'Replace picture' : 'Add picture'),
        h('button', { onclick: addBelow, title: 'Add a step you write yourself, below this one' }, '+ Step below'),
        h('span', { class: 'spacer' }),
        h('button', { class: 'danger', onclick: async () => {
          await api(`/api/steps/${s.id}`, { method: 'DELETE' });
          g.steps.splice(i, 1); render();
        } }, 'Delete')));
    // Grow textareas to fit their text.
    requestAnimationFrame(() => [text, tip].forEach((t) => { t.style.height = 'auto'; t.style.height = `${t.scrollHeight + 2}px`; }));
    return card;
  }

  // Where the guide lives: the author's private library or the shared one. Teams are labels for filtering.
  function libraryRow() {
    const mine = g.is_mine || me.system;
    const lib = h('select', { disabled: !mine, title: mine ? '' : 'Only the person who made this guide can move it',
      onchange: async (e) => {
        try { g = await api(`/api/guides/${id}`, { method: 'PATCH', body: { library: e.target.value } });
          toast(g.library === 'shared' ? 'Shared with everyone' : 'Moved to your private library'); }
        catch (x) { toast(x.message); e.target.value = g.library; }
      } },
      h('option', { value: 'private', selected: g.library === 'private' }, '🔒 Only me'),
      h('option', { value: 'shared', selected: g.library === 'shared' }, '👥 Shared with everyone'));
    const team = h('input', { list: 'guide-teams', value: g.team || '', placeholder: 'No team', size: 14,
      onchange: (e) => api(`/api/guides/${id}`, { method: 'PATCH', body: { team: e.target.value } }).then(() => toast('Team saved')) });
    const dl = h('datalist', { id: 'guide-teams' });
    api('/api/teams').then((ts) => dl.replaceChildren(...ts.map((t) => h('option', { value: t }))));
    return h('div', { class: 'libline' }, lib, h('span', { class: 'muted' }, 'Team'), team, dl,
      g.owner ? h('span', { class: 'muted' }, `Recorded by ${g.is_mine ? 'you' : g.owner.display_name}`) : null);
  }

  const delGuide = !g.can_delete ? h('span') : h('button', { class: 'danger ghost', onclick: async () => {
    if (!confirm(`Delete "${g.title}" and all its screenshots? This can't be undone.`)) return;
    await api(`/api/guides/${id}`, { method: 'DELETE' }); location.hash = '#/';
  } }, 'Delete guide');
  view.replaceChildren(
    h('div', { class: 'crumbs' }, h('a', { href: '#/', class: 'muted', style: 'text-decoration:none' }, '← All guides'), delGuide),
    title, desc, libraryRow(),
    h('div', { class: 'toolbar' },
      polishBtn, progress,
      h('span', { class: 'spacer' }),
      h('div', { class: 'share' }, h('code', {}, absolute(g.share_url)), h('button', { onclick: copyLink }, 'Copy link')),
      h('button', { onclick: () => window.open(g.share_url, '_blank') }, 'View'),
      h('button', { onclick: () => window.open(`${g.share_url}?print=1`, '_blank') }, 'PDF'),
      h('button', { onclick: () => (location.href = `${g.share_url}/export.html`) }, 'HTML'),
      h('button', { onclick: () => (location.href = `${g.share_url}/export.md.zip`) }, 'Markdown')),
    rackyBox,
    g.steps.length ? list : h('div', { class: 'empty' }, 'No steps recorded yet.'));
  renderRacky();
  render();
}


async function route() {
  const inv = location.hash.match(/^#\/invite\/([\w-]+)/);
  if (inv) return showInvite(inv[1]);
  if (!token) return showLogin();
  if (!me) {
    try { me = (await api('/api/ping')).user; } catch { return; }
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
  try {
    if (m) await showGuide(m[1]);
    else if (location.hash.startsWith('#/account')) await showAccount();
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
