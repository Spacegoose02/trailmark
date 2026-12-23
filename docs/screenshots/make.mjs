// Retakes the screenshots in docs/images from the real app. Run it through run.sh, which starts the server, a
// stand-in model and the sample apps first. Pass screenshot names (without .png) to write only those.
//
// Everything is recorded for real: the extension is loaded into Chromium, the sample apps in sample-apps/ are
// clicked through, and the editor, share pages, Pages and Guide me are photographed as they are.
import { createRequire } from 'node:module';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

// Playwright from the project or a global install (require honours NODE_PATH, import doesn't).
const { chromium } = createRequire(import.meta.url)('playwright');

const here = path.dirname(fileURLToPath(import.meta.url));
const repo = path.resolve(here, '../..');
const OUT = path.join(repo, 'docs/images');
const SERVER = 'http://localhost:8099';
const APPS = 'http://localhost:8301';
const PASSWORD = 'harbor-docs-2026';
const only = new Set(process.argv.slice(2));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const log = (...a) => console.log('·', ...a);

async function shot(target, name, opts = {}) {
  if (only.size && !only.has(name)) return;
  await sleep(250);
  await target.screenshot({ path: path.join(OUT, `${name}.png`), ...opts });
  log('wrote', `${name}.png`);
}

async function api(token, p, opts = {}) {
  const res = await fetch(SERVER + p, {
    ...opts, headers: { ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(opts.body && typeof opts.body === 'string' ? { 'Content-Type': 'application/json' } : {}), ...(opts.headers || {}) },
  });
  if (!res.ok) throw new Error(`${p}: ${res.status} ${await res.text()}`);
  return res.json();
}
const json = (o) => JSON.stringify(o);

// ---------- Browser with the extension ----------
const ext = path.join(repo, 'extension');
const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'tm-docs-'));
const ctx = await chromium.launchPersistentContext(profile, {
  headless: false, viewport: { width: 1280, height: 860 }, deviceScaleFactor: 2, locale: 'en-US', timezoneId: 'America/New_York',
  args: ['--disable-background-networking', '--no-first-run', `--disable-extensions-except=${ext}`, `--load-extension=${ext}`, '--hide-scrollbars'],
});
const sw = ctx.serviceWorkers()[0] || await ctx.waitForEvent('serviceworker');
const extId = new URL(sw.url()).host;
// A second, plain browser for colleagues (their own sign-in) and for the PDF.
const plainBrowser = await chromium.launch();
const plain = await plainBrowser.newContext({ viewport: { width: 1280, height: 860 }, deviceScaleFactor: 2, locale: 'en-US',
  timezoneId: 'America/New_York' });

try {
  // ---------- First admin ----------
  const web = ctx.pages()[0] || await ctx.newPage();
  await web.goto(`${SERVER}/app/`);
  await web.getByText('Set up Trailmark').waitFor();
  const field = (pg, label) => pg.locator('label.field').filter({ has: pg.locator('span', { hasText: new RegExp(`^${label}`) }) }).locator('input');
  await field(web, 'Setup key').fill('docs-setup-key');
  await field(web, 'Username').fill('alex');
  await field(web, 'Your name').fill('Alex Morgan');
  await field(web, 'Team').fill('Service desk');
  await field(web, 'Password').fill(PASSWORD);
  await shot(web, 'setup');
  await web.getByRole('button', { name: 'Create admin account' }).click();
  await web.getByRole('heading', { name: 'People', exact: true }).waitFor();
  const alex = await web.evaluate(() => localStorage.getItem('tm_token'));

  // ---------- Colleagues ----------
  const people = [['sam', 'Sam Rivera', 'Service desk'], ['priya', 'Priya Natarajan', 'Endpoints'],
    ['marcus', 'Marcus Webb', 'Networking'], ['ana', 'Ana Ruiz', 'Service desk'], ['lee', 'Lee Okafor', 'Networking']];
  const tokens = { alex };
  const invites = {};
  for (const [u, name, team] of people) {
    if (u === 'lee') continue; // added through the page below
    const r = await api(alex, '/api/admin/users', { method: 'POST', body: json({ username: u, display_name: name, team }) });
    invites[u] = r.invite_url.split('/invite/')[1];
    if (u !== 'sam') tokens[u] = (await api(null, `/api/auth/invite/${invites[u]}`, { method: 'POST', body: json({ password: PASSWORD }) })).token;
  }
  await web.reload();
  await field(web, 'Username').fill('lee');
  await field(web, 'Name').fill('Lee Okafor');
  await field(web, 'Team').fill('Networking');
  await web.getByRole('button', { name: 'Create invite link' }).click();
  await web.locator('.invite-link').waitFor();
  await shot(web, 'admin-people', { fullPage: true });

  // Sam accepts an invite in their own browser.
  const samPage = await plain.newPage();
  await samPage.goto(`${SERVER}/app/#/invite/${invites.sam}`);
  await samPage.getByText('Welcome, Sam Rivera').waitFor();
  await field(samPage, 'New password').fill(PASSWORD);
  await field(samPage, 'Repeat it').fill(PASSWORD);
  await shot(samPage, 'invite-accept');
  await samPage.getByRole('button', { name: 'Save password and sign in' }).click();
  await samPage.getByRole('heading', { name: 'Guides', exact: true }).waitFor();
  tokens.sam = await samPage.evaluate(() => localStorage.getItem('tm_token'));
  await samPage.goto(`${SERVER}/app/#/download`);
  await samPage.getByRole('heading', { name: 'Get the recorder' }).waitFor();
  await shot(samPage, 'get-the-recorder', { fullPage: true });

  // ---------- Extension: sign in and settings ----------
  const opt = await ctx.newPage();
  await opt.setViewportSize({ width: 760, height: 900 });
  await opt.goto(`chrome-extension://${extId}/options.html`);
  await opt.fill('#url', SERVER);
  await opt.locator('#url').dispatchEvent('change');
  await opt.fill('#user', 'alex');
  await opt.fill('#pass', PASSWORD);
  await shot(opt, 'extension-sign-in', { fullPage: true });
  await opt.click('#go');
  await opt.locator('#signedin:not([hidden])').waitFor();
  await opt.fill('#words', 'Dana Whitfield');
  await opt.locator('#words').dispatchEvent('change');
  await opt.fill('#sels', '.customer-name');
  await opt.locator('#sels').dispatchEvent('change');
  await opt.click('#test');
  await opt.getByText('Connected.').waitFor();
  await shot(opt, 'extension-options', { fullPage: true });
  await opt.close();

  // ---------- Popup ----------
  const popup = await ctx.newPage();
  await popup.setViewportSize({ width: 340, height: 300 });
  await popup.goto(`chrome-extension://${extId}/popup.html`);
  await popup.fill('#title', 'Request time off in Harbor HR');
  await popup.check('input[name=lib][value=shared]');
  await shot(popup, 'extension-popup-idle', { clip: await bodyClip(popup) });
  await popup.close();

  // ---------- Record: Harbor HR ----------
  const hr = await ctx.newPage();
  await hr.goto(`${APPS}/harbor-hr.html`);
  await hr.bringToFront();
  const g1 = await sw.evaluate(() => start('Request time off in Harbor HR', 'shared'));
  await sleep(1500);
  const act = async (fn) => { await fn(); await sleep(1300); };
  await act(() => hr.selectOption('#type', 'Vacation'));
  await act(async () => { await hr.click('#from'); await hr.keyboard.type('03102027'); });
  await act(async () => { await hr.click('#to'); await hr.keyboard.type('03142027'); });
  await act(async () => { await hr.click('#note'); await hr.keyboard.type('Family trip, back on Monday the 15th.'); });
  await act(() => hr.click('#cover'));
  await act(() => hr.click('button[type=submit]'));
  await sleep(1000);
  const ed1Promise = ctx.waitForEvent('page');
  await sw.evaluate(() => stop());
  const ed1 = await ed1Promise; await ed1.close();
  log('recorded', g1.id);

  // ---------- Record: Service desk (web component, iframe, shortcut, drag, scroll, right-click) ----------
  const sd = await ctx.newPage();
  await sd.goto(`${APPS}/service-desk.html`);
  await sd.frameLocator('#pay').locator('#approve').waitFor();
  await sd.bringToFront();
  const g2 = await sw.evaluate(() => start('Assign a VPN ticket and save it', 'shared'));
  await sleep(1500);
  await act(() => sd.selectOption('#assign', 'Sam Rivera'));
  await act(() => sd.locator('hd-priority').getByRole('button', { name: 'High' }).click());
  await act(async () => { await sd.click('#reply'); await sd.keyboard.type('Thanks Dana, I have reset your VPN profile. Please restart the laptop.'); });
  await act(() => sd.keyboard.press('Control+s'));
  await act(() => sd.frameLocator('#pay').locator('#cc').selectOption('IT-Hardware'));
  await act(() => sd.frameLocator('#pay').locator('#approve').click());
  await act(async () => { await sd.mouse.move(640, 500); await sd.mouse.wheel(0, 400); await sleep(400); });
  await act(() => sd.locator('#t1').dragTo(sd.locator('[data-col=done]')));
  await act(async () => { await sd.mouse.move(640, 500); for (let i = 0; i < 10; i++) { await sd.mouse.wheel(0, 250); await sleep(60); } });
  await act(() => sd.locator('td', { hasText: 'USB-C dock' }).click({ button: 'right' }));
  await sd.keyboard.press('Escape');
  await sleep(1500);
  const ed2Promise = ctx.waitForEvent('page');
  await sw.evaluate(() => stop());
  const ed2 = await ed2Promise; await ed2.close();
  log('recorded', g2.id);

  // The popup while recording (recording state shown on its own, so no extra tab switch lands in a guide).
  await sw.evaluate(() => setRec({ guideId: 'x', title: 'Request time off in Harbor HR', paused: false, steps: 4, failed: 0 }));
  const popup2 = await ctx.newPage();
  await popup2.setViewportSize({ width: 340, height: 300 });
  await popup2.goto(`chrome-extension://${extId}/popup.html`);
  await shot(popup2, 'extension-popup-recording', { clip: await bodyClip(popup2) });
  await popup2.close();
  await sw.evaluate(async () => { await setRec(null); updateBadge(); });

  // ---------- More guides for the library ----------
  const deskPng = await sd.screenshot();
  await hr.goto(`${APPS}/harbor-hr.html`);
  const hrPng = await hr.screenshot();
  const extra = [
    ['ana', "Unlock a user's AD account", 'shared', 'Service desk', 'Accounts', deskPng],
    ['marcus', 'Add a VLAN on the core switch', 'shared', 'Networking', 'Network', deskPng],
    ['priya', 'Enrol a laptop in Intune', 'shared', 'Endpoints', 'Endpoints/Laptops', hrPng],
    ['alex', 'New starter laptop checklist', 'private', 'Service desk', 'Onboarding', hrPng],
    ['sam', "Reset a user's VPN token", 'shared', 'Service desk', 'Accounts/Passwords', deskPng],
  ];
  for (const [who, title, library, team, folder, png] of extra) {
    const g = await api(tokens[who], '/api/guides', { method: 'POST', body: json({ title, library, team, folder, start_url: APPS }) });
    const form = new FormData();
    form.append('event', json({ kind: 'navigate', url: APPS, page_title: 'Harbor IT Service Desk', target: {} }));
    form.append('screenshot', new Blob([png], { type: 'image/png' }), 'shot.png');
    await api(tokens[who], `/api/guides/${g.id}/steps`, { method: 'POST', body: form });
    await sleep(1100);
  }
  await api(alex, `/api/guides/${g1.id}`, { method: 'PATCH', body: json({ folder: 'HR', team: 'Service desk',
    description: 'How to book vacation or other leave so your manager can approve it.' }) });
  await api(alex, `/api/guides/${g2.id}`, { method: 'PATCH', body: json({ folder: 'Accounts/VPN', team: 'Service desk',
    description: 'Take a VPN ticket, set its priority, reply to the requester and order a charger.' }) });

  // ---------- Library ----------
  await web.bringToFront();
  await web.goto(`${SERVER}/app/#/`);
  await web.locator('.gcard').first().waitFor();
  await sleep(800);
  await shot(web, 'library-everything');
  await web.goto(`${SERVER}/app/#/?lib=private`); await sleep(800);
  await shot(web, 'library-mine');
  await web.goto(`${SERVER}/app/#/?team=Networking`); await sleep(800);
  await shot(web, 'library-team-filter');
  await web.goto(`${SERVER}/app/#/?folder=Accounts`); await sleep(800);
  await shot(web, 'library-folders');
  await web.goto(`${SERVER}/app/#/`); await sleep(500);
  await web.locator('input.search').fill('vpn');
  await sleep(1200);
  await shot(web, 'library-search');

  // ---------- Editor: the HR guide ----------
  const g1full = await api(alex, `/api/guides/${g1.id}`);
  const s1 = g1full.steps;
  const step = (txt) => s1.find((s) => s.text.includes(txt));
  await api(alex, `/api/steps/${step('Check').id}`, { method: 'PATCH', body: json({ tip: 'Ask your team lead first if nobody can cover.' }) });
  await api(alex, `/api/guides/${g1.id}/steps/manual`, { method: 'POST', body: json({ text: 'Wait for the **Request sent** message', after: s1[s1.length - 1].id }) });
  await openGuide(web, g1.id);
  await shot(web, 'editor');
  await shot(web.locator('.libline'), 'editor-library', { omitBackground: false });
  await shot(await card(web, 'Select **Vacation**'), 'editor-step-highlight');
  await shot(await card(web, 'Check **'), 'editor-step-tip');
  await shot(await card(web, 'Request sent'), 'editor-manual-step');

  // Blur by hand: drag a box over the note.
  const note = await card(web, 'Family trip');
  await note.scrollIntoViewIfNeeded();
  await note.getByRole('button', { name: '✏️ Draw & blur' }).click();
  const img = note.locator('img.shot');
  const bb = await img.boundingBox();
  await web.mouse.move(bb.x + bb.width * 0.222, bb.y + bb.height * 0.362);
  await web.mouse.down();
  await web.mouse.move(bb.x + bb.width * 0.44, bb.y + bb.height * 0.405, { steps: 8 });
  await shot(note, 'editor-blur-drawing');
  await web.mouse.up();
  await sleep(1200);
  await (await card(web, 'Family trip')).getByRole('button', { name: 'Done' }).click();
  await sleep(400);
  await shot(await card(web, 'Family trip'), 'editor-blur-done');

  // Arrow, text label and crop on one step.
  const sel = step('Select **Vacation**');
  await api(alex, `/api/steps/${sel.id}`, { method: 'PATCH', body: json({
    annotations: [{ type: 'arrow', x1: 0.62, y1: 0.165, x2: 0.52, y2: 0.24, color: 'orange' },
      { type: 'text', x: 0.5, y: 0.11, text: 'Pick the kind of leave', color: 'orange' }],
    crop: { x: 0.15, y: 0.02, w: 0.7, h: 0.55 } }) });
  await openGuide(web, g1.id);
  await shot(await card(web, 'Select **Vacation**'), 'editor-draw-comment');

  // Find private info: typed values on the remaining steps.
  log('privacy', json(await api(alex, '/api/privacy')));
  log('suggest', json((await api(alex, `/api/guides/${g1.id}/redact/suggest`, { method: 'POST' })).steps.map((x) => x.boxes.map((b) => b.text))));
  await web.getByRole('button', { name: '🔍 Find private info' }).click();
  await web.locator('.suggest-box').first().waitFor({ timeout: 60000 });
  await sleep(500);
  await web.locator('#toast').evaluate((t) => { t.hidden = true; });
  await shot(await card(web, 'First day'), 'editor-find-private');
  await web.getByRole('button', { name: 'Blur all' }).click().catch(() => {});
  await sleep(1500);

  // AI polish (the stand-in model answers slowly enough to catch the progress bar).
  await openGuide(web, g1.id);
  await web.getByRole('button', { name: /Polish with AI/ }).click();
  await sleep(1800);
  await shot(web, 'editor-ai-polishing', { clip: { x: 0, y: 0, width: 1280, height: 420 } });
  await web.getByRole('button', { name: 'Undo' }).waitFor({ timeout: 60000 }).catch(() => {});
  await web.locator('#toast').evaluate((t) => { t.hidden = true; });

  // History: one more edit, then open the list.
  await openGuide(web, g1.id);
  await web.getByRole('button', { name: '🕘 History' }).click();
  await web.locator('.versions li').first().waitFor();
  await shot(web.locator('.panel', { hasText: 'History' }), 'editor-history');

  // ---------- Editor: the service desk guide ----------
  // Sam asks a question on the guide and on one step.
  const g2full = await api(alex, `/api/guides/${g2.id}`);
  const s2 = (txt) => g2full.steps.find((s) => s.text.includes(txt));
  log('service desk steps:\n  ' + g2full.steps.map((s) => s.text).join('\n  '));
  await api(tokens.sam, `/api/guides/${g2.id}/comments`, { method: 'POST',
    body: json({ body: 'Do we still note how we verified the requester, or is that in the ticket template now?' }) });
  await api(tokens.sam, `/api/guides/${g2.id}/comments`, { method: 'POST',
    body: json({ body: 'Finance renamed this cost centre to IT-Devices last week.', step_id: s2('IT-Hardware').id }) });
  await api(alex, `/api/guides/${g2.id}/comments`, { method: 'POST',
    body: json({ body: "Thanks, I'll re-record this step once the portal is updated.", step_id: s2('IT-Hardware').id }) });

  await openGuide(web, g2.id);
  await shot(web.locator('li.step').first(), 'extension-blur-before');
  await shot(await card(web, 'IT-Hardware'), 'extension-iframe-step');
  await shot(await card(web, 'Drag'), 'extension-drag-step');
  await shot(await card(web, 'Scroll'), 'extension-scroll-step');
  const cc = await card(web, 'IT-Hardware');
  await cc.locator('button[title="Comments on this step"]').click();
  await sleep(500);
  await shot(cc, 'editor-step-comments');

  // Translate, with the comments panel open.
  await openGuide(web, g2.id);
  await web.getByRole('button', { name: /Comments/ }).first().click();
  await web.getByRole('button', { name: '🌐 Translate' }).click();
  await web.locator('.translate-box input').fill('Spanish');
  await web.locator('.translate-box').getByRole('button', { name: 'Translate' }).click();
  await web.getByText('Spanish version ready.').waitFor({ timeout: 90000 });
  await web.locator('#toast').evaluate((t) => { t.hidden = true; });
  await web.evaluate(() => window.scrollTo(0, 0));
  await shot(web, 'editor-top');
  const es = (await api(alex, `/api/guides/${g2.id}`)).translations[0];
  await openGuide(web, es.id);
  await shot(web, 'editor-translation');

  // ---------- Share pages ----------
  const share = await ctx.newPage();
  await share.setViewportSize({ width: 1100, height: 900 });
  const g1share = (await api(alex, `/api/guides/${g1.id}`)).share_url;
  const g2share = (await api(alex, `/api/guides/${g2.id}`)).share_url;
  await share.goto(g1share);
  await share.locator('#tm-guide-me:not([hidden])').waitFor();
  await shot(share, 'share-page');
  await shot(share, 'share-guide-me', { clip: { x: 0, y: 0, width: 1100, height: 230 } });
  await share.goto(g2share);
  await sleep(500);
  await shot(share, 'share-languages', { clip: { x: 0, y: 0, width: 1100, height: 260 } });

  // Embed: the compact view inside an intranet page.
  const embedUrl = (await api(alex, `/api/guides/${g1.id}`)).embed_url;
  await share.goto(`${APPS}/intranet.html?src=${encodeURIComponent(embedUrl)}`);
  await sleep(1500);
  await shot(share, 'embed');

  // Example PDF, from the plain browser.
  const pdfPage = await plain.newPage();
  await pdfPage.goto(g1share);
  await pdfPage.emulateMedia({ media: 'print' });
  // Screenshots load lazily; load them all before printing.
  await pdfPage.evaluate(() => Promise.all([...document.images].map((i) => { i.loading = 'eager'; return i.decode().catch(() => {}); })));
  if (!only.size || only.has('example-guide')) {
    await pdfPage.pdf({ path: path.join(repo, 'docs/example-guide.pdf'), format: 'Letter', printBackground: true });
    log('wrote example-guide.pdf');
  }

  // ---------- Guide me ----------
  await share.goto(g1share);
  await share.locator('#tm-guide-me:not([hidden])').waitFor();
  const walkPromise = ctx.waitForEvent('page');
  await share.click('#tm-guide-me');
  const walk = await walkPromise;
  await walk.waitForLoadState('load');
  await walk.bringToFront();
  await sleep(1500);
  await walk.selectOption('#type', 'Vacation');
  await sleep(1200);
  await shot(walk, 'guide-me');
  await walk.click('#from'); await walk.keyboard.type('03102027'); await walk.keyboard.press('Tab'); await sleep(800);
  await walk.click('#to'); await walk.keyboard.type('03142027'); await walk.keyboard.press('Tab'); await sleep(800);
  await walk.click('#note'); await walk.keyboard.type('Family trip'); await walk.keyboard.press('Tab'); await sleep(800);
  await walk.click('#cover'); await sleep(800);
  await walk.click('button[type=submit]'); await sleep(1200);
  // The last step is a note ("Wait for…"); its Finish button is in a closed shadow root, so finish from the worker.
  await sw.evaluate(async () => { const w = await getWalk(); await setWalk({ ...w, index: w.guide.steps.length }); });
  await walk.reload();
  await sleep(1500);
  await shot(walk, 'guide-me-done');

  // ---------- Pages ----------
  const others = await api(alex, '/api/guides?library=shared');
  const byTitle = (t) => others.find((g) => g.title === t).id;
  const pg = await api(alex, '/api/pages', { method: 'POST', body: json({ title: 'New starter pack: Service desk', library: 'shared',
    description: 'Everything you need in your first week on the service desk.' }) });
  await api(alex, `/api/pages/${pg.id}`, { method: 'PATCH', body: json({ items: [
    { type: 'heading', text: 'Your first day' },
    { type: 'text', text: 'Book any leave you already have planned, then work through the tickets below with your buddy.' },
    { type: 'guide', guide_id: g1.id },
    { type: 'heading', text: 'Tickets you will see every week' },
    { type: 'guide', guide_id: byTitle("Unlock a user's AD account") },
    { type: 'guide', guide_id: g2.id },
    { type: 'guide', guide_id: byTitle("Reset a user's VPN token") }] }) });
  await web.goto(`${SERVER}/app/#/page/${pg.id}`);
  await sleep(1200);
  await shot(web, 'page-editor');
  const pshare = (await api(alex, `/api/pages/${pg.id}`)).share_url;
  await share.goto(pshare);
  await sleep(1000);
  await shot(share, 'page-share');

  // ---------- Sign-in and account ----------
  const signin = await (await plainBrowser.newContext({ viewport: { width: 1280, height: 860 }, deviceScaleFactor: 2 })).newPage();
  await signin.goto(`${SERVER}/app/`);
  await signin.getByRole('heading', { name: 'Sign in', exact: true }).waitFor();
  await field(signin, 'Username').fill('priya');
  await field(signin, 'Password').fill(PASSWORD);
  await shot(signin, 'sign-in');
  await web.goto(`${SERVER}/app/#/account`);
  await web.getByText('Signed-in devices').waitFor();
  await sleep(500);
  await shot(web, 'account');
  const keys = web.locator('#api-keys');
  await keys.locator('input').fill('Claude on my laptop');
  await keys.locator('select').first().selectOption('draft');
  await keys.getByRole('button', { name: 'Make key' }).click();
  await keys.locator('.new-key').waitFor({ state: 'visible' });
  await shot(keys, 'api-keys');

  console.log('done');
} finally {
  await ctx.close();
  await plainBrowser.close();
  fs.rmSync(profile, { recursive: true, force: true });
}

async function openGuide(page, id) {
  await page.goto(`${SERVER}/app/#/`);
  await page.goto(`${SERVER}/app/#/guide/${id}`);
  await page.locator('li.step').first().waitFor();
  await sleep(1000);
  // Tall step cards are photographed by scrolling; keep the sticky top bar from landing on top of them.
  await page.addStyleTag({ content: '.top{position:static!important}' });
  await markCards(page);
}

// The step card whose text contains `text` (step text lives in a textarea's value, not its text).
async function card(page, text) {
  await markCards(page);
  return page.locator('li.step').filter({ has: page.locator(`textarea[data-tm-text*="${text.replace(/"/g, '\\"')}"]`) }).first();
}
async function markCards(page) {
  await page.evaluate(() => document.querySelectorAll('li.step textarea:first-of-type').forEach((t) => t.setAttribute('data-tm-text', t.value)));
}

async function bodyClip(page) {
  const b = await page.evaluate(() => { const r = document.body.getBoundingClientRect(); return { width: r.width, height: r.height }; });
  return { x: 0, y: 0, width: Math.ceil(b.width), height: Math.ceil(b.height) };
}
