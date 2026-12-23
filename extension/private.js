// What counts as private, shared by the content script (blur on the page) and the background worker (step text), so
// a value hidden in the screenshot is never written out next to it.
globalThis.__tmPrivate ||= (() => {
  const PATTERNS = [
    /[\w.+-]+@[\w-]+(\.[\w-]+)+/g,                                  // email
    /\b\d{1,3}(\.\d{1,3}){3}\b/g,                                    // IP address
    /\b\d{4}[ -]\d{4}[ -]\d{4}[ -]\d{1,4}\b/g,                       // card or account number
    /\b\d{3}-\d{2}-\d{4}\b/g,                                        // ID number
    /(?<![\w.])\+?\(?\d{1,4}\)?[ .-]?\(?\d{2,4}\)?[ .-]\d{3,4}[ .-]?\d{3,4}(?![\w.])/g, // phone
    /(?<![\w.,])\d{6,}(?![\w.,])/g,                                  // long number
  ];
  // Fields whose value is a secret whatever it looks like. Never written into a step, like passwords.
  const SECRET_FIELDS = 'input[autocomplete*="cc-"],input[autocomplete~="one-time-code"],' +
    'input[autocomplete~="current-password"],input[autocomplete~="new-password"]';
  const ALWAYS = `[data-private],[data-sensitive],.private,.sensitive,${SECRET_FIELDS}`;
  const esc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const lines = (s) => (s || '').split(/[\n,]/).map((x) => x.trim()).filter(Boolean);
  function rules(words = []) {
    const w = words.filter((x) => x.length > 1);
    return w.length ? [...PATTERNS, new RegExp(w.map(esc).join('|'), 'gi')] : [...PATTERNS];
  }
  function textMatches(text, res) {
    const out = [];
    for (const re of res) { re.lastIndex = 0; for (let m; (m = re.exec(text));) { if (!m[0]) { re.lastIndex++; continue; } out.push([m.index, m.index + m[0].length]); } }
    return out;
  }
  // "Message jane@corp.com" -> "Message …". Text that is private from end to end becomes ''.
  function scrub(text, res) {
    if (!text) return text;
    let out = '', at = 0;
    for (const [a, b] of textMatches(text, res).sort((x, y) => x[0] - y[0])) {
      if (a >= at) out += `${text.slice(at, a)}…`;
      at = Math.max(at, b);
    }
    out += text.slice(at);
    return at && !/[\p{L}\p{N}]/u.test(out) ? '' : out;
  }
  // Clean one recorded step before it is uploaded. `blur` is "Blur private info before each screenshot".
  function cleanEvent(ev, { blur, words, typed }) {
    const hide = ev.private; delete ev.private;
    if (ev.kind === 'type' && (!typed || hide === 'secret')) delete ev.value;
    if (!typed && ev.kind !== 'key' && ev.kind !== 'scroll') delete ev.value;
    if (!blur) return ev;
    const res = rules(words);
    if (ev.kind === 'type') { if (hide || textMatches(ev.value || '', res).length) delete ev.value; }
    else if (hide) delete ev.value;
    else if (ev.value) ev.value = scrub(ev.value, res);
    for (const k of ['text', 'page_title', 'anchor']) if (ev[k]) ev[k] = scrub(ev[k], res);
    for (const t of [ev.target, ev.target?.drop]) if (t?.label) t.label = scrub(t.label, res);
    return ev;
  }
  return { ALWAYS, SECRET_FIELDS, lines, rules, textMatches, scrub, cleanEvent };
})();
