const $ = (id) => document.getElementById(id);
const msg = (t, err) => { $('msg').textContent = t; $('msg').className = err ? 'err' : 'muted'; };

async function render() {
  const s = await chrome.storage.sync.get({ server_url: 'http://localhost:8080', record_typed_values: true,
    blur_before_capture: true, blur_words: '', blur_selectors: '' });
  const { user } = await chrome.storage.local.get('user');
  $('url').value = s.server_url; $('typed').checked = s.record_typed_values;
  $('blur').checked = s.blur_before_capture; $('words').value = s.blur_words; $('sels').value = s.blur_selectors;
  $('signedin').hidden = !user; $('signin').hidden = !!user;
  if (user) { $('who').textContent = `${user.display_name} (${user.username})`; $('whoteam').textContent = user.team || ''; }
}
const saveUrl = () => chrome.storage.sync.set({ server_url: $('url').value.trim().replace(/\/$/, '') });
$('url').onchange = async () => {
  await saveUrl();
  // A different server means a different account.
  await chrome.storage.local.remove(['token', 'user']); render(); msg('Server saved. Sign in to it.');
};
$('typed').onchange = () => chrome.storage.sync.set({ record_typed_values: $('typed').checked });
$('blur').onchange = () => chrome.storage.sync.set({ blur_before_capture: $('blur').checked });
$('words').onchange = () => chrome.storage.sync.set({ blur_words: $('words').value });
$('sels').onchange = () => chrome.storage.sync.set({ blur_selectors: $('sels').value });

$('signin').onsubmit = async (e) => {
  e.preventDefault(); await saveUrl(); $('go').disabled = true; msg('Signing in…');
  const res = await chrome.runtime.sendMessage({ type: 'tm:login', username: $('user').value.trim(), password: $('pass').value });
  $('go').disabled = false; $('pass').value = '';
  if (!res.ok) return msg(`Could not sign in: ${res.error}`, true);
  msg('Signed in. You can close this tab and start recording.'); render();
};
$('signout').onclick = async () => { await chrome.runtime.sendMessage({ type: 'tm:logout' }); msg('Signed out.'); render(); };
$('test').onclick = async () => {
  msg('Testing…');
  const res = await chrome.runtime.sendMessage({ type: 'tm:ping' });
  if (!res.ok) return msg(`Could not connect: ${res.error}`, true);
  msg(`Connected. AI: ${res.data.ai.provider}${res.data.ai.model ? ` (${res.data.ai.model})` : ''}`);
};
render();
