// Trailmark content script: turns clicks and typing into raw step events for the background worker.
(() => {
  if (window.__trailmark) return;
  window.__trailmark = true;

  let recording = false;
  chrome.storage.local.get('recording').then(({ recording: r }) => { recording = !!(r && !r.paused); });
  chrome.storage.onChanged.addListener((ch) => {
    if (ch.recording) { const r = ch.recording.newValue; recording = !!(r && !r.paused); if (!recording) pending = null; }
  });

  const INTERACTIVE = 'a,button,input,select,textarea,label,summary,[role=button],[role=link],[role=tab],[role=menuitem],' +
    '[role=checkbox],[role=radio],[role=option],[role=switch],[role=combobox],[contenteditable=""],[contenteditable=true],[onclick]';
  const clean = (s) => (s || '').replace(/\s+/g, ' ').trim();
  const cut = (s, n = 70) => (s.length > n ? `${s.slice(0, n - 1)}…` : s);
  const isField = (el) => el.matches?.('textarea,select,[contenteditable=""],[contenteditable=true],[role=combobox]') ||
    (el.tagName === 'INPUT' && !['button', 'submit', 'reset', 'checkbox', 'radio', 'image', 'file', 'range', 'color'].includes(el.type));

  function labelOf(el) {
    const aria = el.getAttribute('aria-label');
    if (aria) return clean(aria);
    const by = el.getAttribute('aria-labelledby');
    if (by) { const t = by.split(/\s+/).map((id) => document.getElementById(id)?.innerText).filter(Boolean).join(' '); if (t) return clean(t); }
    if (isField(el) || el.type === 'checkbox' || el.type === 'radio') {
      const l = el.labels?.[0]?.innerText || el.closest('label')?.innerText || el.placeholder || el.title || el.name;
      if (l) return clean(l);
    }
    if (el.tagName === 'INPUT' && el.value && ['button', 'submit', 'reset'].includes(el.type)) return clean(el.value);
    if (el.tagName === 'IMG') return clean(el.alt || el.title);
    const text = clean(el.innerText || el.textContent);
    if (text) return text;
    return clean(el.title || el.querySelector?.('img[alt]')?.alt || el.querySelector?.('svg title')?.textContent || '');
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

  function selectorOf(el) {
    if (el.id && /^[A-Za-z][\w-]*$/.test(el.id)) return `#${el.id}`;
    const parts = [];
    for (let n = el; n && n.nodeType === 1 && parts.length < 6; n = n.parentElement) {
      if (n.id && /^[A-Za-z][\w-]*$/.test(n.id)) { parts.unshift(`#${n.id}`); break; }
      let i = 1; for (let s = n.previousElementSibling; s; s = s.previousElementSibling) if (s.tagName === n.tagName) i++;
      parts.unshift(`${n.tagName.toLowerCase()}:nth-of-type(${i})`);
    }
    return parts.join('>');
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

  // Typing is buffered per field and sent when you leave it, press Enter, or click elsewhere.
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

  document.addEventListener('pointerdown', (e) => {
    if (!recording || e.button !== 0 || !e.isTrusted) return;
    const el = e.target.closest?.(INTERACTIVE) || e.target;
    if (pending && pending !== el) flush();
    if (el.tagName === 'SELECT') return; // the change event records the choice
    send({ kind: 'click', target: targetInfo(el), click_x: e.clientX, click_y: e.clientY });
  }, true);

  document.addEventListener('input', (e) => {
    if (recording && e.isTrusted && isField(e.target) && e.target.tagName !== 'SELECT') pending = e.target;
  }, true);

  document.addEventListener('change', (e) => {
    if (!recording) return;
    const el = e.target;
    if (el.tagName === 'SELECT') {
      const r = el.getBoundingClientRect();
      send({ kind: 'select', target: targetInfo(el), value: clean(el.selectedOptions[0]?.text || el.value),
        click_x: r.left + r.width / 2, click_y: r.top + r.height / 2 });
    } else if (el === pending && !/^(date|time|datetime-local|month|week)$/.test(el.type)) flush();
    // Date and time inputs fire "change" for every segment typed; they flush when you leave the field.
  }, true);

  document.addEventListener('focusout', (e) => { if (recording && e.target === pending) flush(); }, true);

  document.addEventListener('keydown', (e) => {
    if (recording && e.key === 'Enter' && pending && pending.tagName !== 'TEXTAREA') flush(true);
  }, true);

  window.addEventListener('pagehide', () => recording && flush());
})();
