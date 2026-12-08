// Trailmark background worker: owns the recording, takes screenshots, uploads steps to the server.
// Server URL and preferences sync between your browsers; the sign-in key stays on this device only.
const DEFAULTS = { server_url: 'http://localhost:8080', record_typed_values: true };
const settings = async () => ({ ...DEFAULTS, ...(await chrome.storage.sync.get(Object.keys(DEFAULTS))),
  ...(await chrome.storage.local.get(['token', 'user'])) });
const base = (s) => s.server_url.replace(/\/$/, '');
const getRec = async () => (await chrome.storage.local.get('recording')).recording || null;
const setRec = (recording) => chrome.storage.local.set({ recording });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function api(path, opts = {}) {
  const s = await settings();
  if (!s.token && !opts.public) throw new Error('Not signed in. Open Trailmark settings and sign in.');
  const res = await fetch(base(s) + path, {
    ...opts, headers: { ...(s.token ? { Authorization: `Bearer ${s.token}` } : {}), ...(opts.headers || {}) },
  });
  if (res.status === 401 && !opts.public) {
    await chrome.storage.local.remove(['token', 'user']);
    throw new Error('You were signed out. Open Trailmark settings and sign in again.');
  }
  if (!res.ok) {
    const body = await res.text();
    let detail; try { detail = JSON.parse(body).detail; } catch { /* not JSON */ }
    throw new Error(detail || `${res.status} ${body.slice(0, 200)}`);
  }
  return res.json();
}

async function login(username, password) {
  const r = await api('/api/auth/login', {
    method: 'POST', public: true, headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password, device: `Browser extension (${/Edg\//.test(navigator.userAgent) ? 'Edge' : 'Chrome'})` }),
  });
  await chrome.storage.local.set({ token: r.token, user: r.user });
  return r.user;
}

async function logout() {
  await api('/api/auth/logout', { method: 'POST' }).catch(() => {});
  await chrome.storage.local.remove(['token', 'user']);
}

// Chrome allows ~2 captureVisibleTab calls per second.
let lastCapture = 0;
async function capture(windowId) {
  const wait = lastCapture + 550 - Date.now();
  if (wait > 0) await sleep(wait);
  for (let i = 0; i < 2; i++) {
    try { lastCapture = Date.now(); return await chrome.tabs.captureVisibleTab(windowId, { format: 'jpeg', quality: 85 }); }
    catch (e) { await sleep(600); if (i) console.warn('capture failed', e); }
  }
  return null;
}

async function upload(guideId, ev, dataUrl) {
  const form = new FormData();
  form.append('event', JSON.stringify(ev));
  if (dataUrl) form.append('screenshot', await (await fetch(dataUrl)).blob(), 'shot.jpg');
  for (let i = 0; i < 4; i++) {
    try { return await api(`/api/guides/${guideId}/steps`, { method: 'POST', body: form }); }
    catch (e) { console.warn('upload failed', e); await sleep(1500 * (i + 1)); }
  }
  const rec = await getRec();
  if (rec) await setRec({ ...rec, failed: (rec.failed || 0) + 1 });
}

// Screenshots are taken right away (in order, rate-limited); uploads follow in their own queue so a
// slow network never delays the next screenshot. Both queues keep steps in sequence.
let shots = Promise.resolve();
let chain = Promise.resolve();
const enqueue = (fn) => (chain = chain.then(fn).catch((e) => console.error(e)));

function handleEvents(evs, tab) {
  const shot = (shots = shots.then(async () => {
    const rec = await getRec();
    if (!rec || rec.paused) return { skip: true };
    return { rec, dataUrl: tab ? await capture(tab.windowId) : null };
  }).catch((e) => { console.error(e); return { skip: true }; }));
  return enqueue(async () => {
    const { skip, rec, dataUrl } = await shot;
    if (skip) return;
    const s = await settings();
    for (const ev of evs) {
      if (!s.record_typed_values) delete ev.value;
      await upload(rec.guideId, ev, dataUrl);
    }
    const now = await getRec();
    if (now) await setRec({ ...now, steps: (now.steps || 0) + evs.length });
    updateBadge();
  });
}

async function ensureContentScript(tabId) {
  try { await chrome.scripting.executeScript({ target: { tabId }, files: ['content.js'] }); } catch { /* chrome:// pages etc. */ }
}

async function start(title, library) {
  if (!library) library = (await chrome.storage.local.get('library')).library || 'private';
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  const guide = await api('/api/guides', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title, start_url: tab?.url || '', library }),
  });
  await setRec({ guideId: guide.id, title: guide.title, paused: false, steps: 0, failed: 0 });
  if (tab?.id) await ensureContentScript(tab.id);
  if (tab && /^https?:/.test(tab.url || '')) {
    handleEvents([{ kind: 'navigate', url: tab.url, page_title: tab.title, target: {} }], tab);
  }
  updateBadge();
  return guide;
}

async function stop() {
  await shots; await chain; // let queued screenshots and uploads finish
  const rec = await getRec();
  await setRec(null);
  updateBadge();
  if (rec) {
    const s = await settings();
    chrome.tabs.create({ url: `${base(s)}/app/#/guide/${rec.guideId}` });
  }
  return rec;
}

async function updateBadge() {
  const rec = await getRec();
  await chrome.action.setBadgeText({ text: rec ? (rec.paused ? '❚❚' : 'REC') : '' });
  await chrome.action.setBadgeBackgroundColor({ color: rec?.paused ? '#667085' : '#d92d20' });
}

chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (msg.type === 'tm:events') { handleEvents(msg.evs, sender.tab); return; }
  const run = {
    'tm:start': () => start(msg.title, msg.library),
    'tm:login': () => login(msg.username, msg.password),
    'tm:logout': () => logout(),
    'tm:stop': () => stop(),
    'tm:pause': async () => { const r = await getRec(); if (r) await setRec({ ...r, paused: !r.paused }); updateBadge(); return getRec(); },
    'tm:ping': () => api('/api/ping'),
  }[msg.type];
  if (!run) return;
  run().then((data) => reply({ ok: true, data }), (e) => reply({ ok: false, error: String(e.message || e) }));
  return true;
});

chrome.commands.onCommand.addListener(async (cmd) => {
  if (cmd !== 'toggle-recording') return;
  if (await getRec()) stop(); else start('').catch((e) => console.error(e));
});

// Keep the content script alive in tabs that were open before install, and on new pages during a recording.
chrome.tabs.onActivated.addListener(async ({ tabId }) => { if (await getRec()) ensureContentScript(tabId); });
chrome.runtime.onStartup.addListener(updateBadge);
chrome.runtime.onInstalled.addListener(({ reason }) => { updateBadge(); if (reason === 'install') chrome.runtime.openOptionsPage(); });
