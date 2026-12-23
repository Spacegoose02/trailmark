// Trailmark background worker: owns the recording, takes screenshots, uploads steps to the server.
// Server URL and preferences sync between your browsers; the sign-in key stays on this device only.
importScripts('private.js');
const DEFAULTS = { server_url: 'http://localhost:8080', record_typed_values: true, blur_before_capture: true,
  blur_words: '', blur_selectors: '' };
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

// ---------- Blur before the screenshot ----------
// Every frame of the tab lays blur boxes over private text (see __tmMask in content.js) before the picture is
// taken, so it never leaves the browser unblurred. They come off straight after.
const { lines, cleanEvent } = globalThis.__tmPrivate;
async function mask(tabId, s) {
  if (!s.blur_before_capture && s.record_typed_values) return false;
  const opts = s.blur_before_capture
    ? { words: lines(s.blur_words), selectors: lines(s.blur_selectors), hideTyped: !s.record_typed_values }
    : { words: [], selectors: [], hideTyped: true, onlyTyped: true };
  try {
    const res = await chrome.scripting.executeScript({ target: { tabId, allFrames: true }, args: [opts],
      func: (o) => window.__tmMask?.(o) || 0 });
    return res.some((r) => r.result > 0);
  } catch { return false; } // chrome:// pages and the like
}
async function unmask(tabId) {
  try { await chrome.scripting.executeScript({ target: { tabId, allFrames: true }, func: () => window.__tmUnmask?.() }); } catch { /* gone */ }
}

// ---------- Frames ----------
// Positions recorded inside an iframe are relative to that frame. Walk up to the tab, asking each parent frame
// where its child sits, so the click mark lands in the right place on the screenshot.
async function frameOffset(tabId, frameId) {
  let dx = 0, dy = 0, top = null;
  for (let f = frameId, i = 0; f && i < 10; i++) {
    const fr = await chrome.webNavigation.getFrame({ tabId, frameId: f }).catch(() => null);
    if (!fr || fr.parentFrameId < 0) return null;
    const token = crypto.randomUUID();
    const asked = chrome.tabs.sendMessage(tabId, { type: 'tm:frame-rect', frameId: f, token }, { frameId: fr.parentFrameId }).catch(() => null);
    await sleep(20);
    chrome.tabs.sendMessage(tabId, { type: 'tm:frame-ping', token }, { frameId: f }).catch(() => {});
    const r = await asked;
    if (!r) return null;
    dx += r.dx; dy += r.dy; top = r; f = fr.parentFrameId;
  }
  return top && { dx, dy, vw: top.vw, vh: top.vh, url: top.url, title: top.title };
}
const shift = (r, o) => (r && typeof r.x === 'number' ? { ...r, x: r.x + o.dx, y: r.y + o.dy } : r);
async function toTab(ev, sender) {
  if (!sender?.frameId) return ev;
  const o = await frameOffset(sender.tab.id, sender.frameId);
  ev.frame_url = ev.url;
  ev.url = sender.tab.url; ev.page_title = sender.tab.title;
  if (!o) { delete ev.click_x; delete ev.click_y; if (ev.target) delete ev.target.rect; return ev; }
  if (typeof ev.click_x === 'number') { ev.click_x += o.dx; ev.click_y += o.dy; }
  if (ev.target?.rect) ev.target.rect = shift(ev.target.rect, o);
  ev.vw = o.vw; ev.vh = o.vh; ev.frame_offset = { dx: o.dx, dy: o.dy };
  return ev;
}

// ---------- Drags ----------
// A click waits (only its upload, not its screenshot) until the button comes back up: if the pointer travelled,
// the content script reports where it was let go and the click becomes "Drag X onto Y".
const gestures = new Map();
function holdGesture(id) {
  let done;
  const p = new Promise((r) => { done = r; });
  const timer = setTimeout(() => done(null), 15000);
  gestures.set(id, { p, done: (v) => { clearTimeout(timer); gestures.delete(id); done(v); } });
  return p;
}
function endGesture(id, drop) {
  const g = gestures.get(id);
  if (g) g.done(drop || null);
}
function applyDrag(ev, drop) {
  const o = ev.frame_offset || { dx: 0, dy: 0 };
  ev.kind = 'drag';
  ev.target = { ...ev.target, drop: { label: drop.label, selector: drop.selector, x: drop.x + o.dx, y: drop.y + o.dy,
    rect: shift(drop.rect, o) } };
  return ev;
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

let lastEventAt = 0, lastTabId = null;
function handleEvents(evs, tab, sender) {
  lastEventAt = Date.now(); if (tab) lastTabId = tab.id;
  // Holds are set up straight away, before the button can come back up.
  const holds = evs.map((ev) => (ev.gesture ? holdGesture(ev.gesture) : null));
  const shot = (shots = shots.then(async () => {
    const rec = await getRec();
    if (!rec || rec.paused) return { skip: true };
    if (!tab) return { rec, dataUrl: null };
    const s = await settings();
    const masked = await mask(tab.id, s);
    const dataUrl = await capture(tab.windowId);
    if (masked) unmask(tab.id);
    return { rec, dataUrl };
  }).catch((e) => { console.error(e); return { skip: true }; }));
  const placed = Promise.all(evs.map((ev) => toTab(ev, sender).catch(() => ev)));
  return enqueue(async () => {
    const { skip, rec, dataUrl } = await shot;
    if (skip) return;
    const s = await settings();
    const ready = await placed;
    for (let i = 0; i < ready.length; i++) {
      let ev = ready[i];
      if (holds[i]) { const drop = await holds[i]; if (drop) ev = applyDrag(ev, drop); }
      delete ev.gesture; delete ev.frame_offset;
      ev = cleanEvent(ev, { blur: s.blur_before_capture, words: lines(s.blur_words), typed: s.record_typed_values });
      await upload(rec.guideId, ev, dataUrl);
    }
    const now = await getRec();
    if (now) await setRec({ ...now, steps: (now.steps || 0) + evs.length });
    updateBadge();
  });
}

async function ensureContentScript(tabId) {
  try { await chrome.scripting.executeScript({ target: { tabId, allFrames: true }, files: ['private.js', 'content.js'] }); } catch { /* chrome:// pages etc. */ }
}

async function start(title, library) {
  if (!library) library = (await chrome.storage.local.get('library')).library || 'private';
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  const guide = await api('/api/guides', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title, start_url: tab?.url || '', library }),
  });
  await setRec({ guideId: guide.id, title: guide.title, paused: false, steps: 0, failed: 0 });
  visited.clear();
  if (tab?.id) visited.set(tab.id, [tab.url]);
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

// ---------- Guide me: on-screen walkthroughs ----------
// The walkthrough belongs to one tab (and follows it into tabs that tab opens). guide.js asks for the state on
// every page load and moves it forward as the person does each step.
const getWalk = async () => (await chrome.storage.local.get('walkthrough')).walkthrough || null;
const setWalk = (walkthrough) => chrome.storage.local.set({ walkthrough });

async function guideStart(url, trust) {
  const u = new URL(url);
  const s = await settings();
  const { trusted_guide_origins: trusted = [] } = await chrome.storage.local.get('trusted_guide_origins');
  let server = null; try { server = new URL(s.server_url).origin; } catch { /* not set */ }
  if (u.origin !== server && !trusted.includes(u.origin)) {
    if (!trust) throw new Error('untrusted');
    await chrome.storage.local.set({ trusted_guide_origins: [...trusted, u.origin] });
  }
  const res = await fetch(u.href);
  if (!res.ok) throw new Error(`the guide couldn't be loaded (${res.status})`);
  const guide = await res.json();
  if (!guide.steps?.length) throw new Error('this guide has no steps');
  const first = guide.steps.find((x) => /^https?:/.test(x.url || ''))?.url || guide.start_url;
  if (!/^https?:/.test(first || '')) throw new Error("this guide wasn't recorded in a browser, so there's no page to open");
  const tab = await chrome.tabs.create({ url: first });
  await setWalk({ guide, index: 0, tabId: tab.id, started: Date.now() });
  return true;
}

chrome.tabs.onCreated.addListener(async (tab) => {
  const w = await getWalk();
  if (w && tab.openerTabId === w.tabId) await setWalk({ ...w, tabId: tab.id }); // a step opened a new tab
});
chrome.tabs.onRemoved.addListener(async (tabId) => {
  const w = await getWalk();
  if (w && w.tabId === tabId) await setWalk(null);
});

chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (msg.type === 'tm:events') { handleEvents(msg.evs, sender.tab, sender); return; }
  if (msg.type === 'tm:gesture-end') { endGesture(msg.id, msg.drop); return; }
  const forThisTab = async () => { const w = await getWalk(); return w && sender.tab && w.tabId === sender.tab.id ? w : null; };
  const run = {
    'tm:guide-start': () => guideStart(msg.url, msg.trust),
    'tm:guide-state': forThisTab,
    'tm:guide-set': async () => {
      const w = await forThisTab(); if (!w) return null;
      const index = Math.max(0, Math.min(msg.index, w.guide.steps.length));
      await setWalk({ ...w, index }); return { ...w, index };
    },
    'tm:guide-stop': async () => { if (await forThisTab()) await setWalk(null); return null; },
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

// ---------- Navigation and switching tabs ----------
// Pages reached by clicking are covered by the click. Typing an address, a bookmark, Back/Forward and Reload
// become their own steps, photographed once the page has loaded. So does switching to another tab.
const visited = new Map();   // tabId -> URLs seen in this recording, to tell Back from Forward
const navWaiting = new Map(); // tabId -> text for the step, sent when the page finishes loading

function navText(url, details, title) {
  const q = details.transitionQualifiers || [];
  const name = (title || url).replace(/\*/g, '');
  if (details.transitionType === 'reload') return 'Reload the page';
  if (q.includes('forward_back')) return `${(visited.get(details.tabId) || []).includes(url) ? 'Go back to' : 'Go forward to'} **${name}**`;
  return null; // "Go to **title**", written by the server
}
function userNavigation(details) {
  const q = details.transitionQualifiers || [];
  return ['typed', 'auto_bookmark', 'generated', 'keyword', 'reload'].includes(details.transitionType) ||
    q.includes('forward_back') || q.includes('from_address_bar');
}
async function navStep(tabId, url, text) {
  const rec = await getRec();
  if (!rec || rec.paused || !/^https?:/.test(url)) return;
  const tab = await chrome.tabs.get(tabId).catch(() => null);
  if (!tab) return;
  const ev = { kind: 'navigate', url, page_title: tab.title, target: {} };
  if (text) ev.text = text.replace('**' + url.replace(/\*/g, '') + '**', `**${(tab.title || url).replace(/\*/g, '')}**`);
  const list = visited.get(tabId) || []; if (!list.includes(url)) visited.set(tabId, [...list, url]);
  await ensureContentScript(tabId);
  handleEvents([ev], tab.active ? tab : null);
}
chrome.webNavigation.onCommitted.addListener(async (d) => {
  if (d.frameId !== 0 || !userNavigation(d) || !(await getRec())) return;
  navWaiting.set(d.tabId, navText(d.url, d, ''));
});
chrome.webNavigation.onCompleted.addListener((d) => {
  if (d.frameId !== 0 || !navWaiting.has(d.tabId)) return;
  const text = navWaiting.get(d.tabId); navWaiting.delete(d.tabId);
  navStep(d.tabId, d.url, text);
});
// Single-page apps: Back and Forward change the address without loading a page.
chrome.webNavigation.onHistoryStateUpdated.addListener(async (d) => {
  if (d.frameId !== 0 || !(d.transitionQualifiers || []).includes('forward_back') || !(await getRec())) return;
  await sleep(400); // let the app draw the page
  navStep(d.tabId, d.url, navText(d.url, d, ''));
});
// Record the visited pages of every tab, so "Go back to" knows what was seen.
chrome.webNavigation.onCompleted.addListener(async (d) => {
  if (d.frameId !== 0 || !(await getRec())) return;
  const list = visited.get(d.tabId) || []; if (!list.includes(d.url)) visited.set(d.tabId, [...list, d.url]);
});

async function switchedTo(tabId) {
  const rec = await getRec();
  if (!rec) return;
  ensureContentScript(tabId);
  if (rec.paused || tabId === lastTabId || Date.now() - lastEventAt < 1500) { lastTabId = tabId; return; } // opened by a click
  const tab = await chrome.tabs.get(tabId).catch(() => null);
  if (!tab || tab.status !== 'complete' || !/^https?:/.test(tab.url || '')) return;
  lastTabId = tabId;
  handleEvents([{ kind: 'navigate', url: tab.url, page_title: tab.title, target: {},
    text: `Switch to the **${(tab.title || tab.url).replace(/\*/g, '')}** tab` }], tab);
}
chrome.tabs.onActivated.addListener(({ tabId }) => switchedTo(tabId));
chrome.windows.onFocusChanged.addListener(async (windowId) => {
  if (windowId === chrome.windows.WINDOW_ID_NONE) return;
  const [tab] = await chrome.tabs.query({ active: true, windowId }).catch(() => []);
  if (tab) switchedTo(tab.id);
});
chrome.runtime.onStartup.addListener(updateBadge);
chrome.runtime.onInstalled.addListener(({ reason }) => { updateBadge(); if (reason === 'install') chrome.runtime.openOptionsPage(); });
