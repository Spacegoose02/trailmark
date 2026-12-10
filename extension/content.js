// Trailmark content script: turns clicks, typing, shortcuts, drags and scrolling into raw step events for the
// background worker. It runs in every frame (iframes too) and looks inside web components (shadow DOM).
(() => {
  if (window.__trailmark) return;
  window.__trailmark = true;

  let recording = false;
  chrome.storage.local.get('recording').then(({ recording: r }) => { recording = !!(r && !r.paused); });
  chrome.storage.onChanged.addListener((ch) => {
    if (ch.recording) { const r = ch.recording.newValue; recording = !!(r && !r.paused); if (!recording) { pending = null; gesture = null; } }
  });

  const INTERACTIVE = 'a,button,input,select,textarea,label,summary,[role=button],[role=link],[role=tab],[role=menuitem],' +
    '[role=checkbox],[role=radio],[role=option],[role=switch],[role=combobox],[contenteditable=""],[contenteditable=true],[onclick]';
  const clean = (s) => (s || '').replace(/\s+/g, ' ').trim();
  const cut = (s, n = 70) => (s.length > n ? `${s.slice(0, n - 1)}…` : s);
  const isField = (el) => el.matches?.('textarea,select,[contenteditable=""],[contenteditable=true],[role=combobox]') ||
    (el.tagName === 'INPUT' && !['button', 'submit', 'reset', 'checkbox', 'radio', 'image', 'file', 'range', 'color'].includes(el.type));
  const isMac = /Mac/.test(navigator.platform);

  // ---------- Shadow DOM: events from inside web components are retargeted to the component, so read the real
  // element from the event's path, and listen inside open shadow roots for events that don't cross them. ----------
  const hooked = new WeakSet();
  function hookRoots(path) {
    for (const n of path) {
      if (n instanceof ShadowRoot && !hooked.has(n)) { hooked.add(n); n.addEventListener('change', onChange, true); }
    }
  }
  const deepTarget = (e) => (e.composedPath ? e.composedPath()[0] : e.target);
  function interactiveFrom(e) {
    const path = e.composedPath ? e.composedPath() : [e.target];
    hookRoots(path);
    for (const n of path) {
      if (n === document.body || n === document.documentElement) break;
      if (n.nodeType === 1 && n.matches(INTERACTIVE)) return n;
    }
    return path[0]?.nodeType === 1 ? path[0] : e.target;
  }
  function deepElementFromPoint(x, y) {
    let el = document.elementFromPoint(x, y);
    while (el?.shadowRoot) { const inner = el.shadowRoot.elementFromPoint(x, y); if (!inner || inner === el) break; el = inner; }
    return el;
  }

  function labelOf(el) {
    const aria = el.getAttribute('aria-label');
    if (aria) return clean(aria);
    const by = el.getAttribute('aria-labelledby');
    if (by) {
      const root = el.getRootNode();
      const t = by.split(/\s+/).map((id) => (root.getElementById?.(id) || document.getElementById(id))?.innerText).filter(Boolean).join(' ');
      if (t) return clean(t);
    }
    if (isField(el) || el.type === 'checkbox' || el.type === 'radio' || el.type === 'range') {
      const l = el.labels?.[0]?.innerText || el.closest('label')?.innerText || el.placeholder || el.title || el.name;
      if (l) return clean(l);
    }
    if (el.tagName === 'INPUT' && el.value && ['button', 'submit', 'reset'].includes(el.type)) return clean(el.value);
    if (el.tagName === 'IMG') return clean(el.alt || el.title);
    const text = clean(el.innerText || el.textContent);
    if (text) return text;
    return clean(el.title || el.querySelector?.('img[alt]')?.alt || el.querySelector?.('svg title')?.textContent ||
      (el.getRootNode() instanceof ShadowRoot ? labelOf(el.getRootNode().host) : ''));
  }
  // Drop zones are often whole columns or panels: use their name or first line, not all of their text.
  function shortLabel(el) {
    for (let n = el, i = 0; n && n.nodeType === 1 && i < 6; n = n.parentElement || n.getRootNode().host, i++) {
      const a = n.getAttribute('aria-label') || n.querySelector?.(':scope > h1,:scope > h2,:scope > h3,:scope > h4,:scope > header,:scope > [role=heading]')?.innerText;
      if (a && clean(a)) return cut(clean(a), 50);
    }
    return cut(clean((el.innerText || el.textContent || '').split('\n').find((l) => l.trim()) || ''), 50);
  }

  function roleOf(el) {
    const r = el.getAttribute('role');
    if (r === 'checkbox' || r === 'switch' || el.type === 'checkbox') return 'checkbox';
    if (r === 'radio' || el.type === 'radio') return 'radio';
    if (r === 'tab') return 'tab';
    if (r === 'menuitem' || r === 'option') return 'menuitem';
    if (isField(el)) return 'field';
    if (el.tagName === 'A' || r === 'link') return 'link';
    return 'button';
  }

  // Inside a web component the selector is "host selector >> inner selector" (Guide me follows it into open roots).
  function selectorOf(el, depth = 0) {
    if (el.id && /^[A-Za-z][\w-]*$/.test(el.id) && el.getRootNode() === document) return `#${el.id}`;
    const parts = [];
    let n = el;
    for (; n && n.nodeType === 1 && parts.length < 6; n = n.parentElement) {
      if (n.id && /^[A-Za-z][\w-]*$/.test(n.id)) { parts.unshift(`#${n.id}`); break; }
      let i = 1; for (let s = n.previousElementSibling; s; s = s.previousElementSibling) if (s.tagName === n.tagName) i++;
      parts.unshift(`${n.tagName.toLowerCase()}:nth-of-type(${i})`);
    }
    const sel = parts.join('>');
    const root = el.getRootNode();
    return root instanceof ShadowRoot && depth < 5 ? `${selectorOf(root.host, depth + 1)} >> ${sel}` : sel;
  }

  function targetInfo(el) {
    const r = el.getBoundingClientRect();
    return {
      label: cut(labelOf(el)), tag: el.tagName.toLowerCase(), role: roleOf(el), selector: selectorOf(el),
      rect: { x: r.left, y: r.top, w: r.width, h: r.height },
      checked: el.type === 'checkbox' || el.getAttribute('role') === 'checkbox' ? (el.checked ?? el.getAttribute('aria-checked') === 'true') : undefined,
      field_type: el.type === 'password' ? 'password' : undefined,
    };
  }

  // Events from one user action (e.g. finishing typing + the click that left the field) are sent together,
  // so they share one screenshot. Chrome allows only ~2 screenshots a second.
  let batch = [];
  const send = (ev) => {
    ev.vw = window.innerWidth; ev.vh = window.innerHeight; ev.url = location.href; ev.page_title = document.title;
    batch.push(ev);
    if (batch.length > 1) return;
    queueMicrotask(() => {
      const evs = batch; batch = [];
      try { chrome.runtime.sendMessage({ type: 'tm:events', evs }); } catch { /* extension reloaded */ }
    });
  };
  const tell = (msg) => { try { chrome.runtime.sendMessage(msg); } catch { /* extension reloaded */ } };

  // ---------- Typing: buffered per field and sent when you leave it, press Enter, or click elsewhere ----------
  let pending = null;
  function flush(pressedEnter = false) {
    if (!pending) return;
    const el = pending; pending = null;
    const target = targetInfo(el);
    const ev = { kind: 'type', target, pressed_enter: pressedEnter,
      click_x: target.rect.x + target.rect.w / 2, click_y: target.rect.y + target.rect.h / 2 };
    if (el.type !== 'password') ev.value = el.isContentEditable ? clean(el.innerText) : el.value;
    send(ev);
  }

  // ---------- Clicks, right-clicks and drags ----------
  // A click is sent (and photographed) the moment the button goes down. If the pointer then travels and lets go
  // somewhere else, the background worker turns that click into a "Drag X onto Y" step instead.
  let gesture = null, gestureSeq = 0, lastDrag = null;
  const DRAG_MIN = 40;

  document.addEventListener('pointerdown', (e) => {
    if (!recording || !e.isTrusted || (e.button !== 0 && e.button !== 2)) return;
    const el = interactiveFrom(e);
    if (pending && pending !== el) flush();
    if (el.tagName === 'SELECT' && e.button === 0) return; // the change event records the choice
    const target = targetInfo(el);
    if (e.button === 2) { target.button = 'right'; send({ kind: 'click', target, click_x: e.clientX, click_y: e.clientY }); return; }
    const draggable = el.type !== 'range' && !isField(el);
    gesture = draggable ? { id: `${Date.now()}-${++gestureSeq}`, x: e.clientX, y: e.clientY, el } : null;
    send({ kind: 'click', target, click_x: e.clientX, click_y: e.clientY, gesture: gesture?.id });
  }, true);

  function endGesture(x, y, dropEl) {
    const g = gesture; gesture = null;
    if (!g) return;
    const moved = Math.hypot(x - g.x, y - g.y) >= DRAG_MIN;
    const selecting = clean(String(window.getSelection?.() || '')).length > 0;
    if (!moved || (selecting && !g.html5)) return tell({ type: 'tm:gesture-end', id: g.id });
    const drop = dropEl || deepElementFromPoint(x, y);
    const to = drop ? drop.closest?.(INTERACTIVE) || drop : null;
    const r = to?.getBoundingClientRect();
    tell({ type: 'tm:gesture-end', id: g.id, drop: {
      label: to ? shortLabel(to) : '', x, y, rect: r ? { x: r.left, y: r.top, w: r.width, h: r.height } : null,
      selector: to ? selectorOf(to) : '' } });
  }
  document.addEventListener('pointerup', (e) => { if (gesture && e.isTrusted && !gesture.html5) endGesture(e.clientX, e.clientY); }, true);
  document.addEventListener('pointercancel', () => { if (gesture && !gesture.html5) endGesture(gesture.x, gesture.y); }, true);
  // Native drag and drop cancels the pointer events, so follow the drag events instead.
  document.addEventListener('dragstart', (e) => { if (gesture && e.isTrusted) gesture.html5 = true; }, true);
  document.addEventListener('dragover', (e) => { if (gesture?.html5) lastDrag = { x: e.clientX, y: e.clientY, el: deepTarget(e) }; }, true);
  document.addEventListener('dragend', (e) => {
    if (!gesture?.html5) return;
    const p = lastDrag || { x: e.clientX, y: e.clientY }; lastDrag = null;
    endGesture(p.x, p.y, p.el);
  }, true);

  document.addEventListener('input', (e) => {
    const el = deepTarget(e);
    if (recording && e.isTrusted && isField(el) && el.tagName !== 'SELECT') pending = el;
  }, true);

  // "change" doesn't cross shadow roots, so it is also attached to each open root as the person reaches it.
  function onChange(e) {
    if (!recording) return;
    const el = deepTarget(e);
    if (e.__tmSeen) return; e.__tmSeen = true;
    if (el.tagName === 'SELECT') {
      const r = el.getBoundingClientRect();
      send({ kind: 'select', target: targetInfo(el), value: clean(el.selectedOptions[0]?.text || el.value),
        click_x: r.left + r.width / 2, click_y: r.top + r.height / 2 });
    } else if (el.type === 'range') {
      const r = el.getBoundingClientRect();
      send({ kind: 'select', target: targetInfo(el), value: el.value, click_x: r.left + r.width / 2, click_y: r.top + r.height / 2 });
    } else if (el === pending && !/^(date|time|datetime-local|month|week)$/.test(el.type)) flush();
    // Date and time inputs fire "change" for every segment typed; they flush when you leave the field.
  }
  document.addEventListener('change', onChange, true);

  document.addEventListener('focusout', (e) => { if (recording && deepTarget(e) === pending) flush(); }, true);

  // ---------- Keyboard shortcuts ----------
  // Ctrl/Alt/Cmd combinations become "Press Ctrl+S". Inside a text field, editing keys (copy, paste, undo,
  // select all, word jumps) are part of typing and aren't steps.
  const EDITING = new Set(['a', 'c', 'v', 'x', 'z', 'y', 'arrowleft', 'arrowright', 'arrowup', 'arrowdown', 'backspace', 'delete', 'home', 'end']);
  const KEY_NAMES = { ' ': 'Space', arrowleft: '←', arrowright: '→', arrowup: '↑', arrowdown: '↓', escape: 'Esc' };
  function shortcutName(e) {
    const k = e.key.toLowerCase();
    const mods = [e.ctrlKey && 'Ctrl', e.altKey && (isMac ? 'Option' : 'Alt'), e.shiftKey && 'Shift', e.metaKey && (isMac ? 'Cmd' : 'Win')].filter(Boolean);
    const key = KEY_NAMES[k] || (e.key.length === 1 ? e.key.toUpperCase() : e.key);
    return [...mods, key].join('+');
  }
  document.addEventListener('keydown', (e) => {
    if (!recording || !e.isTrusted) return;
    if (e.key === 'Enter' && pending && pending.tagName !== 'TEXTAREA' && !e.ctrlKey && !e.metaKey) { flush(true); return; }
    if (['Control', 'Alt', 'Shift', 'Meta', 'AltGraph'].includes(e.key) || e.repeat) return;
    if (!(e.ctrlKey || e.metaKey || e.altKey) || e.getModifierState?.('AltGraph')) return;
    const el = deepTarget(e);
    const inField = el?.nodeType === 1 && isField(el);
    if (inField && EDITING.has(e.key.toLowerCase())) return;
    if (!inField && e.altKey && !e.ctrlKey && !e.metaKey && e.key.length === 1 && !/^[a-z0-9]$/i.test(e.key)) return; // Alt+number pad characters
    flush();
    send({ kind: 'key', value: shortcutName(e), target: {} });
  }, true);

  // ---------- Scrolling ----------
  // A scroll becomes a step when you scroll (wheel, touch, keys or the scrollbar) at least most of a screen, and
  // it is sent once the scrolling stops, so the screenshot shows where you ended up. Scrolling the page does on
  // its own (smooth scroll after a link, infinite feeds loading) doesn't count.
  let intentAt = 0, active = null;
  const rest = new WeakMap(); // where each scrollable area last came to rest
  const intent = () => { intentAt = Date.now(); };
  for (const t of ['wheel', 'touchmove']) document.addEventListener(t, intent, { capture: true, passive: true });
  document.addEventListener('keydown', (e) => { if (/^(PageUp|PageDown|ArrowUp|ArrowDown|Home|End| )$/.test(e.key) && !isField(deepTarget(e))) intent(); }, true);
  document.addEventListener('pointerdown', (e) => { const t = deepTarget(e); if (t === document.documentElement || (t?.scrollHeight > t?.clientHeight + 4 && e.offsetX > t.clientWidth)) intent(); }, true);
  const scrollTop = (s) => (s === document ? window.scrollY : s.scrollTop);
  const viewHeight = (s) => (s === document ? window.innerHeight : s.clientHeight);
  function headingIn(s) {
    const box = s === document ? { top: 0, bottom: window.innerHeight } : s.getBoundingClientRect();
    const hs = (s === document ? document : s).querySelectorAll('h1,h2,h3,h4,[role=heading],legend,th');
    for (const h of hs) {
      const r = h.getBoundingClientRect();
      if (r.height > 0 && r.top >= box.top - 2 && r.top < box.top + (box.bottom - box.top) * 0.6 && clean(h.innerText)) return cut(clean(h.innerText), 60);
    }
    return '';
  }
  document.addEventListener('scroll', (e) => {
    const s = e.target === document || e.target === document.documentElement || e.target === document.scrollingElement ? document : e.target;
    if (s !== document && s.nodeType !== 1) return;
    if (active && active.s !== s) settle();
    // The browser may scroll before the wheel event reaches the page, so the start is where it last rested.
    if (!active) active = { s, start: rest.has(s) ? rest.get(s) : 0, begun: Date.now() };
    clearTimeout(active.timer);
    active.timer = setTimeout(settle, 700);
  }, { capture: true, passive: true });
  function settle() {
    const a = active; active = null;
    if (!a) return;
    clearTimeout(a.timer);
    const pos = scrollTop(a.s); rest.set(a.s, pos);
    const dy = pos - a.start;
    if (!recording || intentAt < a.begun - 1200 || Math.abs(dy) < viewHeight(a.s) * 0.6) return;
    flush();
    const s = a.s, r = s === document ? null : s.getBoundingClientRect();
    send({ kind: 'scroll', value: dy > 0 ? 'down' : 'up', anchor: headingIn(s),
      target: s === document ? {} : { label: shortLabel(s), rect: { x: r.left, y: r.top, w: r.width, h: r.height }, selector: selectorOf(s) } });
  }

  window.addEventListener('pagehide', () => {
    if (!recording) return;
    flush();
    if (gesture) { tell({ type: 'tm:gesture-end', id: gesture.id }); gesture = null; }
  });

  // ---------- Frames ----------
  // The background worker asks "where is frame N?" when a step comes from an iframe; the frame that holds that
  // iframe answers with its position, so the click lands in the right place on the tab's screenshot.
  function deepFrames(root = document, out = []) {
    for (const el of root.querySelectorAll('*')) {
      if (el.tagName === 'IFRAME' || el.tagName === 'FRAME') out.push(el);
      if (el.shadowRoot) deepFrames(el.shadowRoot, out);
    }
    return out;
  }
  // The child frame says hello to its parent with a one-time token; the parent finds the iframe whose window
  // sent it (this works across origins, where the parent can't look inside the frame).
  const frameRect = (f) => {
    const r = f.getBoundingClientRect(); const cs = getComputedStyle(f);
    return { dx: r.left + f.clientLeft + parseFloat(cs.paddingLeft || 0), dy: r.top + f.clientTop + parseFloat(cs.paddingTop || 0),
      vw: window.innerWidth, vh: window.innerHeight, url: location.href, title: document.title };
  };
  const expecting = new Map();
  window.addEventListener('message', (e) => {
    const token = e.data?.__trailmarkFrame;
    if (typeof token !== 'string' || !expecting.has(token)) return;
    const f = deepFrames().find((x) => x.contentWindow === e.source);
    if (!f) return;
    expecting.get(token)(frameRect(f)); expecting.delete(token);
  });
  chrome.runtime.onMessage.addListener((msg, _sender, reply) => {
    if (msg.type === 'tm:frame-ping') { window.parent.postMessage({ __trailmarkFrame: msg.token }, '*'); return; }
    if (msg.type !== 'tm:frame-rect') return;
    if (typeof chrome.runtime.getFrameId === 'function') {
      const f = deepFrames().find((x) => { try { return chrome.runtime.getFrameId(x) === msg.frameId; } catch { return false; } });
      if (f) { reply(frameRect(f)); return; }
    }
    expecting.set(msg.token, reply);
    setTimeout(() => { if (expecting.delete(msg.token)) reply(null); }, 1000);
    return true;
  });

  // ---------- Blur before the screenshot ----------
  // Just before each screenshot the background worker calls __tmMask in every frame: boxes that blur private
  // text are laid over the page (in the browser's top layer, above dialogs), and taken away right after.
  const PATTERNS = [
    /[\w.+-]+@[\w-]+(\.[\w-]+)+/g,                                  // email
    /\b\d{1,3}(\.\d{1,3}){3}\b/g,                                    // IP address
    /\b\d{4}[ -]\d{4}[ -]\d{4}[ -]\d{1,4}\b/g,                       // card or account number
    /\b\d{3}-\d{2}-\d{4}\b/g,                                        // ID number
    /(?<![\w.])\+?\(?\d{1,4}\)?[ .-]?\(?\d{2,4}\)?[ .-]\d{3,4}[ .-]?\d{3,4}(?![\w.])/g, // phone
    /(?<![\w.,])\d{6,}(?![\w.,])/g,                                  // long number
  ];
  const ALWAYS = '[data-private],[data-sensitive],.private,.sensitive,input[autocomplete^="cc-"],input[autocomplete="one-time-code"]';
  const esc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  let overlay = null;

  function textMatches(text, res) {
    const out = [];
    for (const re of res) { re.lastIndex = 0; for (let m; (m = re.exec(text));) { if (!m[0]) { re.lastIndex++; continue; } out.push([m.index, m.index + m[0].length]); } }
    return out;
  }
  function collect(opts) {
    // onlyTyped: blurring is off, but "Include what I type" is too, so only filled-in fields are hidden.
    const res = opts.onlyTyped ? [] : [...PATTERNS];
    const words = (opts.words || []).filter((w) => w.length > 1);
    if (words.length) res.push(new RegExp(words.map(esc).join('|'), 'gi'));
    const vw = window.innerWidth, vh = window.innerHeight;
    const boxes = [];
    const add = (r, pad = 2) => { if (r.width > 0 && r.height > 0 && r.bottom > 0 && r.right > 0 && r.top < vh && r.left < vw) boxes.push({ x: r.left - pad, y: r.top - pad, w: r.width + 2 * pad, h: r.height + 2 * pad }); };
    const valid = (sel) => { try { document.querySelector(sel); return true; } catch { return false; } }; // skip typos in settings
    const selectors = [ALWAYS, ...(opts.selectors || []).filter(valid)].join(',');
    const walk = (root) => {
      if (!opts.onlyTyped) {
        try { root.querySelectorAll(selectors).forEach((el) => add(el.getBoundingClientRect(), 0)); }
        catch { root.querySelectorAll(ALWAYS).forEach((el) => add(el.getBoundingClientRect(), 0)); } // a bad selector in settings
      }
      const tw = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
      for (let n = tw.nextNode(); n; n = tw.nextNode()) {
        if (n.nodeType === 3) {
          const p = n.parentElement;
          if (!n.nodeValue.trim() || p?.closest('script,style,noscript,textarea')) continue;
          for (const [a, b] of textMatches(n.nodeValue, res)) {
            const range = document.createRange(); range.setStart(n, a); range.setEnd(n, b);
            for (const r of range.getClientRects()) add(r);
          }
          continue;
        }
        if (n.shadowRoot) walk(n.shadowRoot);
        if (n.tagName === 'INPUT' || n.tagName === 'TEXTAREA') {
          if (n.type === 'password' || ['hidden', 'checkbox', 'radio', 'range', 'color', 'file'].includes(n.type)) continue;
          // Off "Include what I type": every filled-in field is blurred, not only ones that look private.
          if (n.value && (opts.hideTyped || textMatches(n.value, res).length)) add(n.getBoundingClientRect(), 0);
        } else if (opts.hideTyped && n.isContentEditable && n === pending) add(n.getBoundingClientRect(), 0);
      }
    };
    walk(document.body || document.documentElement);
    return boxes.slice(0, 400);
  }

  window.__tmMask = (opts = {}) => {
    window.__tmUnmask();
    let boxes;
    try { boxes = collect(opts); } catch (e) { console.warn('Trailmark blur failed', e); return 0; }
    if (!boxes.length) return 0;
    overlay = document.createElement('trailmark-blur');
    const root = overlay.attachShadow({ mode: 'closed' });
    root.innerHTML = `<style>:host{all:initial;position:fixed;inset:0;width:100vw;height:100vh;margin:0;padding:0;border:0;background:transparent;
      overflow:visible;pointer-events:none;z-index:2147483647}
      i{position:fixed;display:block;border-radius:4px;background:rgba(208,213,221,.55);backdrop-filter:blur(10px);-webkit-backdrop-filter:blur(10px)}</style>` +
      boxes.map((b) => `<i style="left:${b.x}px;top:${b.y}px;width:${b.w}px;height:${b.h}px"></i>`).join('');
    overlay.setAttribute('popover', 'manual');
    document.documentElement.appendChild(overlay);
    try { overlay.showPopover(); } catch { /* older browser: stays at the top z-index */ }
    // Wait until the boxes are on screen before the screenshot is taken.
    return new Promise((res) => requestAnimationFrame(() => requestAnimationFrame(() => res(boxes.length))));
  };
  window.__tmUnmask = () => { if (overlay) { try { overlay.hidePopover(); } catch { /* not shown */ } overlay.remove(); overlay = null; } };
})();
