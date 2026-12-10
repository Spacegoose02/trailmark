// Trailmark "Guide me": plays a guide as an on-screen walkthrough over the real web app. Each step points at
// the button or field to use; doing it moves on to the next step, across page loads.
(() => {
  if (window.top !== window || window.__trailmarkGuide) return;
  window.__trailmarkGuide = true;

  // Let Trailmark share pages know the extension is here, so they show their "Guide me" button.
  document.documentElement.dataset.trailmarkExtension = '1';
  window.dispatchEvent(new Event('trailmark:extension'));

  const send = (msg) => new Promise((resolve) => {
    try { chrome.runtime.sendMessage(msg, (r) => resolve(chrome.runtime.lastError ? null : r)); } catch { resolve(null); }
  });

  // A share page asks to start a walkthrough. Pages on your own Trailmark server are trusted; anywhere else, ask.
  window.addEventListener('message', async (e) => {
    if (e.source !== window || e.data?.type !== 'trailmark:guide-me' || typeof e.data.guide !== 'string') return;
    let url;
    try { url = new URL(e.data.guide); } catch { return; }
    if (url.origin !== location.origin || !/^\/g\/[\w-]+\/guide\.json$/.test(url.pathname)) return;
    const r = await send({ type: 'tm:guide-start', url: url.href });
    if (r && !r.ok) toastCard(r.error === 'untrusted'
      ? null : `Couldn't start the walkthrough: ${r.error}`, r.error === 'untrusted' ? url : null);
  });

  // ---------- Overlay (in a shadow root so the page's CSS can't touch it) ----------
  const host = document.createElement('trailmark-guide');
  const root = host.attachShadow({ mode: 'closed' });
  root.innerHTML = `<style>
    :host{all:initial}
    .ring{position:fixed;border:3px solid #f25c2a;border-radius:10px;box-shadow:0 0 0 4000px rgba(15,18,30,.28),0 0 0 6px rgba(242,92,42,.25);
      pointer-events:none;z-index:2147483646;transition:all .15s ease;display:none}
    .ring.pulse{animation:p 1.4s ease-in-out infinite}
    @keyframes p{50%{box-shadow:0 0 0 4000px rgba(15,18,30,.28),0 0 0 12px rgba(242,92,42,.12)}}
    .card{position:fixed;z-index:2147483647;width:340px;max-width:calc(100vw - 24px);background:#fff;color:#1d2333;border-radius:14px;
      box-shadow:0 12px 40px rgba(15,18,30,.3);font:14px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;padding:14px 16px 12px}
    .top{display:flex;align-items:center;gap:8px;font-size:12px;color:#667085;margin-bottom:6px}
    .top b{color:#f25c2a;letter-spacing:.06em;text-transform:uppercase;font-size:11px}
    .x{margin-left:auto;border:0;background:none;font-size:18px;line-height:1;color:#667085;cursor:pointer;padding:0 2px}
    .text{font-size:15px}
    .text code{background:#f1f2f6;padding:1px 5px;border-radius:4px;font-size:.92em}
    .tip{margin-top:8px;padding:7px 10px;border-left:3px solid #f25c2a;background:#fff6f2;border-radius:0 8px 8px 0;font-size:13px;color:#5b3a2e}
    .warn{margin-top:8px;font-size:13px;color:#8a5a00;background:#fff3dc;border-radius:8px;padding:7px 10px}
    .row{display:flex;gap:6px;margin-top:12px;align-items:center}
    .row .sp{flex:1}
    button.b{font:inherit;font-size:13px;border:1px solid #e6e8ef;background:#fff;color:#1d2333;border-radius:8px;padding:5px 11px;cursor:pointer}
    button.p{background:#f25c2a;border-color:#f25c2a;color:#fff;font-weight:600}
    .bar{height:3px;background:#eef0f6;border-radius:3px;margin-top:10px;overflow:hidden}.bar i{display:block;height:100%;background:#f25c2a}
  </style><div class="ring"></div><div class="card" hidden></div>`;
  const ring = root.querySelector('.ring');
  const card = root.querySelector('.card');
  const mount = () => { if (!host.isConnected) (document.body || document.documentElement).append(host); };

  const esc = (s) => String(s || '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const md = (s) => esc(s).replace(/\*\*(.+?)\*\*/g, '<b>$1</b>').replace(/`(.+?)`/g, '<code>$1</code>');

  function toastCard(text, untrustedUrl) {
    mount();
    card.hidden = false;
    if (untrustedUrl) {
      card.innerHTML = `<div class="top"><b>Trailmark</b><button class="x" data-a="close">×</button></div>
        <div class="text">Start a walkthrough from <b>${esc(untrustedUrl.host)}</b>? It isn't the Trailmark server set in the extension's settings.</div>
        <div class="row"><span class="sp"></span><button class="b" data-a="close">Cancel</button><button class="b p" data-a="trust">Start</button></div>`;
      card.querySelector('[data-a=trust]').onclick = async () => {
        const r = await send({ type: 'tm:guide-start', url: untrustedUrl.href, trust: true });
        if (r && !r.ok) toastCard(`Couldn't start the walkthrough: ${r.error}`);
      };
    } else {
      card.innerHTML = `<div class="top"><b>Trailmark</b><button class="x" data-a="close">×</button></div><div class="text">${esc(text)}</div>`;
    }
    card.querySelectorAll('[data-a=close]').forEach((b) => (b.onclick = () => { card.hidden = true; }));
    Object.assign(card.style, { right: '16px', bottom: '16px', left: 'auto', top: 'auto' });
  }

  // ---------- Finding the element a step points at ----------
  const INTERACTIVE = 'a,button,input,select,textarea,label,summary,[role=button],[role=link],[role=tab],[role=menuitem],' +
    '[role=checkbox],[role=radio],[role=option],[role=switch],[role=combobox],[contenteditable=""],[contenteditable=true],[onclick]';
  const norm = (s) => String(s || '').replace(/\s+/g, ' ').trim().toLowerCase().replace(/…$/, '');
  const visible = (el) => { const r = el.getBoundingClientRect(); const cs = getComputedStyle(el);
    return r.width > 1 && r.height > 1 && cs.visibility !== 'hidden' && cs.display !== 'none'; };
  function labelOf(el) {
    return norm(el.getAttribute('aria-label') || el.labels?.[0]?.innerText || el.placeholder || el.title ||
      (['button', 'submit'].includes(el.type) ? el.value : '') || el.innerText || el.textContent || el.alt || el.name);
  }
  const matches = (el, label) => { if (!label) return true; const l = labelOf(el); return l === label || l.startsWith(label) || (label.length > 3 && l.includes(label)); };

  // "host >> inner" selectors were recorded inside web components: follow them into open shadow roots.
  function deepQuery(selector) {
    let root = document, el = null;
    for (const part of selector.split(' >> ')) {
      if (!root) return null;
      el = root.querySelector(part);
      root = el?.shadowRoot;
    }
    return el;
  }

  const NO_TARGET = ['note', 'navigate', 'key', 'scroll'];

  function findTarget(step) {
    const t = step.target || {};
    const label = norm(t.label);
    if (t.selector) {
      try {
        const el = deepQuery(t.selector);
        // An id is reliable; a positional selector only counts when the label still matches.
        if (el && visible(el) && (/^#[\w-]+$/.test(t.selector) || matches(el, label))) return el;
      } catch { /* invalid selector */ }
    }
    if (!label) return null;
    const all = [...document.querySelectorAll(INTERACTIVE)].filter(visible);
    const exact = all.filter((el) => labelOf(el) === label);
    const pool = exact.length ? exact : all.filter((el) => matches(el, label));
    const sameKind = pool.filter((el) => !t.tag || el.tagName.toLowerCase() === t.tag.toLowerCase());
    return (sameKind[0] || pool[0]) || null;
  }

  // ---------- Walkthrough state (kept by the background worker, so it survives page loads) ----------
  let state = null, target = null, raf = 0, waitTimer = 0, advancing = false;

  const samePage = (a, b) => { try { const x = new URL(a), y = new URL(b); return x.origin === y.origin && x.pathname.replace(/\/$/, '') === y.pathname.replace(/\/$/, ''); } catch { return false; } };

  async function load() {
    const r = await send({ type: 'tm:guide-state' });
    state = r?.ok ? r.data : null;
    if (!state) return teardown();
    mount();
    show();
  }

  function teardown() {
    cancelAnimationFrame(raf); clearTimeout(waitTimer);
    target = null; ring.style.display = 'none'; card.hidden = true;
  }

  async function go(index) {
    if (advancing) return;
    advancing = true;
    const r = await send({ type: 'tm:guide-set', index });
    advancing = false;
    state = r?.ok ? r.data : null;
    if (!state) return teardown();
    show();
  }

  function show() {
    cancelAnimationFrame(raf); clearTimeout(waitTimer);
    const { guide, index } = state;
    const steps = guide.steps;
    if (index >= steps.length) return finished();
    const step = steps[index];
    if (step.kind === 'navigate' && samePage(step.url, location.href)) return go(index + 1);
    const noTarget = NO_TARGET.includes(step.kind);
    target = noTarget ? null : findTarget(step);
    renderCard(step, index, steps.length, !target && !noTarget);
    if (!target && !noTarget) {
      // Pages often draw their buttons a moment after loading: keep looking for a few seconds.
      const started = Date.now();
      const retry = () => {
        if (!state || state.index !== index) return;
        const el = findTarget(step);
        if (el) return show();
        if (Date.now() - started < 8000) waitTimer = setTimeout(retry, 400);
      };
      waitTimer = setTimeout(retry, 400);
    }
    track();
  }

  function renderCard(step, index, total, missing) {
    const label = step.target?.label;
    const elsewhere = step.url && !samePage(step.url, location.href);
    let warn = '';
    if (step.kind === 'navigate') warn = '';
    else if (missing && elsewhere) warn = `This step happens on another page.`;
    else if (missing) warn = label ? `Can't see <b>${esc(label)}</b> on this page yet. Scroll, open the right menu, or do it yourself and press Next.`
      : 'Do this step yourself, then press Next.';
    const actionHint = step.kind === 'type' ? 'Type it in, then press Next (or Enter).' : step.kind === 'note' ? ''
      : step.kind === 'key' || step.kind === 'scroll' || step.kind === 'drag' ? 'Do it on the page, then press Next.'
        : target ? 'Do it on the page to go on.' : '';
    card.hidden = false;
    card.innerHTML = `<div class="top"><b>Guide me</b><span>Step ${index + 1} of ${total} · ${esc(state.guide.title)}</span><button class="x" title="Stop the walkthrough" data-a="exit">×</button></div>
      <div class="text">${md(step.text)}</div>
      ${step.tip ? `<div class="tip">${md(step.tip)}</div>` : ''}
      ${warn ? `<div class="warn">${warn}</div>` : ''}
      <div class="row">${actionHint ? `<span style="font-size:12px;color:#667085">${actionHint}</span>` : ''}<span class="sp"></span>
        ${index ? '<button class="b" data-a="back">Back</button>' : ''}
        ${elsewhere && (missing || step.kind === 'navigate') ? '<button class="b p" data-a="open">Open the page</button>' : ''}
        <button class="b ${target && step.kind === 'click' && step.target?.button !== 'right' ? '' : 'p'}" data-a="next">${index + 1 === total ? 'Finish' : 'Next'}</button></div>
      <div class="bar"><i style="width:${((index + 1) / total) * 100}%"></i></div>`;
    card.querySelector('[data-a=exit]').onclick = () => { send({ type: 'tm:guide-stop' }); teardown(); };
    card.querySelector('[data-a=next]').onclick = () => go(index + 1);
    card.querySelector('[data-a=back]')?.addEventListener('click', () => go(index - 1));
    card.querySelector('[data-a=open]')?.addEventListener('click', () => { location.href = step.url; });
    place();
  }

  function finished() {
    target = null; ring.style.display = 'none'; card.hidden = false;
    card.innerHTML = `<div class="top"><b>Guide me</b><span>${esc(state.guide.title)}</span><button class="x" data-a="exit">×</button></div>
      <div class="text">All done. That's every step of this guide.</div>
      <div class="row"><span class="sp"></span><button class="b" data-a="again">Start over</button><button class="b p" data-a="exit">Close</button></div>`;
    card.querySelectorAll('[data-a=exit]').forEach((b) => (b.onclick = () => { send({ type: 'tm:guide-stop' }); teardown(); }));
    card.querySelector('[data-a=again]').onclick = () => go(0);
    Object.assign(card.style, { right: '16px', bottom: '16px', left: 'auto', top: 'auto' });
  }

  // Keep the ring on the element while the page scrolls or moves, and the card beside it.
  function track() {
    cancelAnimationFrame(raf);
    const tick = () => {
      if (target && !target.isConnected) { target = null; return show(); }
      place();
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
  }

  let scrolledTo = null;
  function place() {
    if (!target) {
      ring.style.display = 'none';
      Object.assign(card.style, { right: '16px', bottom: '16px', left: 'auto', top: 'auto' });
      return;
    }
    if (scrolledTo !== target) { scrolledTo = target; target.scrollIntoView({ block: 'center', inline: 'nearest', behavior: 'smooth' }); }
    const r = target.getBoundingClientRect();
    const pad = 6;
    Object.assign(ring.style, { display: 'block', left: `${r.left - pad}px`, top: `${r.top - pad}px`, width: `${r.width + pad * 2}px`, height: `${r.height + pad * 2}px` });
    ring.classList.add('pulse');
    const cw = card.offsetWidth || 340, ch = card.offsetHeight || 160, vw = innerWidth, vh = innerHeight, gap = 14;
    let left, top;
    if (r.bottom + gap + ch < vh) { top = r.bottom + gap; left = r.left; }
    else if (r.top - gap - ch > 0) { top = r.top - gap - ch; left = r.left; }
    else if (r.right + gap + cw < vw) { left = r.right + gap; top = r.top; }
    else { left = r.left - gap - cw; top = r.top; }
    left = Math.max(12, Math.min(left, vw - cw - 12)); top = Math.max(12, Math.min(top, vh - ch - 12));
    Object.assign(card.style, { left: `${left}px`, top: `${top}px`, right: 'auto', bottom: 'auto' });
  }

  // Doing the step on the page moves on: clicking the element, choosing an option, or finishing typing.
  const inTarget = (e) => target && (e.composedPath?.() || []).includes(target);
  document.addEventListener('click', (e) => {
    if (!state || !target || !inTarget(e)) return;
    const step = state.guide.steps[state.index];
    // Move on straight away: the click may load another page, and the next step shows up there.
    if (step.kind === 'click' && step.target?.button !== 'right') go(state.index + 1);
  }, true);
  document.addEventListener('contextmenu', (e) => {
    if (!state || !target || !inTarget(e)) return;
    const step = state.guide.steps[state.index];
    if (step.kind === 'click' && step.target?.button === 'right') go(state.index + 1);
  }, true);
  document.addEventListener('change', (e) => {
    if (!state || !target || !inTarget(e)) return;
    const step = state.guide.steps[state.index];
    if (step.kind === 'select' || (step.kind === 'click' && /^(checkbox|radio)$/.test(target.type))) go(state.index + 1);
  }, true);
  document.addEventListener('keydown', (e) => {
    if (!state || !target || !inTarget(e) || e.key !== 'Enter' || target.tagName === 'TEXTAREA') return;
    if (state.guide.steps[state.index].kind === 'type') { const idx = state.index; setTimeout(() => state?.index === idx && go(idx + 1), 150); }
  }, true);
  document.addEventListener('focusout', (e) => {
    if (!state || !target || (e.composedPath?.()[0] || e.target) !== target) return;
    const step = state.guide.steps[state.index];
    if (step.kind === 'type' && (target.value || target.innerText || '').trim()) go(state.index + 1);
  }, true);
  addEventListener('resize', () => place());

  chrome.storage.onChanged.addListener((ch, area) => { if (area === 'local' && ch.walkthrough && !advancing) load(); });
  load();
})();
