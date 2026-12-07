// Trailmark editor: list guides, edit steps, reorder, AI polish, share and export.
const $ = (sel, el = document) => el.querySelector(sel);
const view = $('#view');
let token = localStorage.getItem('tm_token') || '';

function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (k === 'class') el.className = v;
    else if (v !== false && v != null) el.setAttribute(k, v === true ? '' : v);
  }
  for (const k of kids.flat()) if (k != null) el.append(k.nodeType ? k : String(k));
  return el;
}

async function api(path, opts = {}) {
  const res = await fetch(path, {
    ...opts,
    headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}`, ...(opts.headers || {}) },
    body: opts.body && typeof opts.body !== 'string' ? JSON.stringify(opts.body) : opts.body,
  });
  if (res.status === 401) { showLogin('That access token was not accepted.'); throw new Error('unauthorized'); }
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
const absolute = (url) => new URL(url, location.origin).href;

function showLogin(err) {
  $('#logout').hidden = true;
  const input = h('input', { type: 'password', placeholder: 'Access token', autocomplete: 'current-password' });
  const go = async () => {
    token = input.value.trim();
    localStorage.setItem('tm_token', token);
    try { await api('/api/ping'); route(); } catch { /* showLogin already re-rendered */ }
  };
  input.addEventListener('keydown', (e) => e.key === 'Enter' && go());
  view.replaceChildren(h('div', { class: 'login' },
    h('h1', {}, 'Sign in'),
    h('p', { class: 'muted' }, 'Enter the access token set as TRAILMARK_TOKEN on your server.'),
    err ? h('p', { style: 'color:#b42318' }, err) : null,
    input, h('button', { class: 'primary', onclick: go }, 'Continue')));
  input.focus();
}

async function showList() {
  const guides = await api('/api/guides');
  const grid = h('div', { class: 'grid' }, guides.map((g) => h('div', { class: 'gcard', onclick: () => (location.hash = `#/guide/${g.id}`) },
    h('div', { class: 'cover', style: g.cover_url ? `background-image:url('${g.cover_url}')` : '' }),
    h('div', { class: 'body' }, h('h3', {}, g.title), h('div', { class: 'muted' }, `${g.step_count} steps · ${fmtDate(g.updated_at)}`)))));
  view.replaceChildren(
    h('h1', {}, 'Guides'),
    h('p', { class: 'muted' }, 'Record a task with the Trailmark Windows app or browser extension, and it shows up here.'),
    guides.length ? grid : h('div', { class: 'empty' }, h('h3', {}, 'No guides yet'),
      h('p', { class: 'muted' }, 'Start a recording, click through the task, then stop. Each click becomes a step with a screenshot.')));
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
      while (job.status === 'running') {
        progress.firstChild.style.width = `${(100 * job.done) / job.total}%`;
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

  const delGuide = h('button', { class: 'danger ghost', onclick: async () => {
    if (!confirm(`Delete "${g.title}" and all its screenshots? This can't be undone.`)) return;
    await api(`/api/guides/${id}`, { method: 'DELETE' }); location.hash = '#/';
  } }, 'Delete guide');
  view.replaceChildren(
    h('div', { class: 'crumbs' }, h('a', { href: '#/', class: 'muted', style: 'text-decoration:none' }, '← All guides'), delGuide),
    title, desc,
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
  if (!token) return showLogin();
  $('#logout').hidden = false;
  api('/api/ai').then((a) => {
    const b = $('#ai-badge');
    b.hidden = false;
    b.textContent = a.provider === 'none' ? 'AI off' : `AI: ${a.model}`;
  }).catch(() => {});
  const m = location.hash.match(/^#\/guide\/(\w+)/);
  try { m ? await showGuide(m[1]) : await showList(); } catch (e) { if (e.message !== 'unauthorized') toast(e.message); }
}

$('#logout').onclick = () => { localStorage.removeItem('tm_token'); token = ''; showLogin(); };
window.addEventListener('hashchange', route);
route();
