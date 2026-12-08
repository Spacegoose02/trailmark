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
  } else {
    const { user, library = 'private' } = await chrome.storage.local.get(['user', 'library']);
    $('who').textContent = user ? `Signed in as ${user.display_name}` : 'Not signed in';
    document.querySelector(`input[name=lib][value=${library}]`).checked = true;
    $('title').focus();
  }
}

$('start').onclick = async () => {
  const { token } = await chrome.storage.local.get('token');
  if (!token) return chrome.runtime.openOptionsPage();
  const library = document.querySelector('input[name=lib]:checked').value;
  await chrome.storage.local.set({ library });
  $('start').disabled = true;
  const res = await send({ type: 'tm:start', title: $('title').value.trim(), library });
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
