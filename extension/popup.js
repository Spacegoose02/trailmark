const $ = (id) => document.getElementById(id);
const send = (msg) => chrome.runtime.sendMessage(msg);
const showErr = (e) => { $('err').hidden = false; $('err').textContent = e; };

async function render() {
  const { recording: r } = await chrome.storage.local.get('recording');
  $('idle').hidden = !!r; $('busy').hidden = !r;
  if (r) {
    $('busy').classList.toggle('paused', !!r.paused);
    $('rtitle').textContent = r.paused ? `Paused: ${r.title}` : r.title;
    $('count').textContent = `${r.steps || 0} actions captured${r.failed ? `, ${r.failed} failed to upload` : ''}`;
    $('pause').textContent = r.paused ? 'Resume' : 'Pause';
  } else $('title').focus();
}

$('start').onclick = async () => {
  const { server_url, token } = await chrome.storage.sync.get(['server_url', 'token']);
  if (!server_url) return chrome.runtime.openOptionsPage();
  $('start').disabled = true;
  const res = await send({ type: 'tm:start', title: $('title').value.trim() });
  $('start').disabled = false;
  if (!res.ok) return showErr(`Couldn't reach your server: ${res.error}`);
  window.close();
};
$('title').onkeydown = (e) => e.key === 'Enter' && $('start').click();
$('stop').onclick = async () => { $('stop').disabled = true; await send({ type: 'tm:stop' }); window.close(); };
$('pause').onclick = async () => { await send({ type: 'tm:pause' }); render(); };
$('opts').onclick = () => chrome.runtime.openOptionsPage();
$('library').onclick = async () => {
  const { server_url = 'http://localhost:8080' } = await chrome.storage.sync.get('server_url');
  chrome.tabs.create({ url: `${server_url.replace(/\/$/, '')}/app/` });
};
chrome.storage.onChanged.addListener(render);
render();
