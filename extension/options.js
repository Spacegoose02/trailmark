const $ = (id) => document.getElementById(id);
chrome.storage.sync.get({ server_url: 'http://localhost:8080', token: '', record_typed_values: true }).then((s) => {
  $('url').value = s.server_url; $('token').value = s.token; $('typed').checked = s.record_typed_values;
});
const save = () => chrome.storage.sync.set({
  server_url: $('url').value.trim().replace(/\/$/, ''), token: $('token').value.trim(), record_typed_values: $('typed').checked,
});
$('save').onclick = async () => { await save(); $('msg').textContent = 'Saved.'; };
$('test').onclick = async () => {
  await save();
  $('msg').textContent = 'Testing…';
  const res = await chrome.runtime.sendMessage({ type: 'tm:ping' });
  $('msg').textContent = res.ok
    ? `Connected. AI: ${res.data.ai.provider}${res.data.ai.model ? ` (${res.data.ai.model})` : ''}`
    : `Could not connect: ${res.error}`;
};
