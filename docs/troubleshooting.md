# Troubleshooting

## Server and sign-in

**I don't have the setup key.** It is printed in the server log the first time the server starts:
`docker logs trailmark`. If you set `TRAILMARK_TOKEN` in `.env`, that is the key.

**An invite link says it expired.** Invite links work once and last 7 days. An admin can make a new one on
**People** (**New invite link**, or **Reset password** for someone who already signed up).

**"Too many wrong passwords" when signing in.** Eight wrong passwords for one username within five minutes block
that username for 5 minutes. Wait, then try again, or ask an admin to **Reset password**.

**Share links point at the wrong address** (`localhost` or an internal IP). Set `TRAILMARK_PUBLIC_URL` in `.env` to
the address people use, then `docker compose up -d`. See [Server setup](server-setup.md#settings-env).

## Recording in the browser

**The popup says "Couldn't reach your server", or "Not signed in".** Click **Settings** in the popup, check the server URL and press **Test connection**. If you were signed out (an admin disabled
the account, or you signed this browser out from your account page), sign in again.

**Nothing is recorded on a tab.** Chrome doesn't let extensions record `chrome://` pages or the Chrome Web Store.
Tabs that were open before the extension was installed are picked up when you start recording or switch to them;
reload the tab if one still isn't.

**Some steps have no screenshot, or the screenshot shows the next page.** Chrome allows about two screenshots a
second. Work at a normal pace; very fast clicking can outrun it.

**A step says "the highlighted element" instead of a name.** The page gave the button no text or label. Fix the
wording in the editor, or let **Polish with AI** describe it from the screenshot.

**Something private wasn't blurred before the screenshot.** The extension looks for emails, phone, card and ID
numbers, IP addresses and long numbers. Add names and words to **Also blur these words or names** in its settings,
or CSS selectors for whole page areas. In the editor, **🔍 Find private info** checks again on the server, and
**✏️ Draw & blur** blurs by hand.

## The editor

**There's no "Find private info" button.** It needs Tesseract OCR on the server. It is part of the Docker image; if
you run the server some other way, install `tesseract-ocr`.

**Polish with AI or Translate fails, or the header says "AI off".** `TRAILMARK_AI=none` turns the AI off. With
Ollama, check `docker logs trailmark-ollama`; if the model doesn't fit on the card, see
[the GPU section](server-setup.md#the-gpu-nvidia-t1000-8-gb). Polishing is optional: recording, editing and sharing
never wait for it.

**"This guide is already a translation."** Translate the original instead. Its translations update from there with
**Update translation**.

**I deleted the wrong step.** Press **Undo** in the message that appears, or open **🕘 History** and **Restore** an
earlier version. Deleted steps come back with their screenshots.

**I deleted a whole guide.** Open **🗑 Trash** on the guide list and **Restore** it. Guides stay there for 30 days.

## Guide me

**There's no ▶ Guide me button on the share page.** The reader needs the Trailmark extension in Chrome or Edge (no
sign-in needed). Guides recorded with the Windows app never have the button, because there's no web page to point
at.

**The card says it can't see a button.** The page changed, or the button is behind a menu. Open the menu, or press
**Open the page** to go where the step was recorded, or do the step yourself and press **Next**.

**The extension asks before starting a walkthrough.** It starts straight away only for guides from the Trailmark
server in its settings. For any other address it asks first, so a random website can't start one.

## Windows app

**SmartScreen blocks `TrailmarkSetup.exe` or `Trailmark.exe`.** The file isn't code-signed: choose **More info → Run
anyway**.

**Trailmark disappears, or Windows says it found a threat.** Antivirus can mistake an unsigned recorder for a
keylogger and quarantine it. Check **Windows Security → Protection history**. Install with `TrailmarkSetup.exe`
rather than running the portable exe from Downloads, and see [If Windows deletes Trailmark](windows-app.md#if-windows-deletes-trailmark)
for the real fixes (signing, reporting, an exclusion).

**Clicks in one program aren't recorded.** Programs running as administrator can't be read by a recorder that
isn't. Run Trailmark as administrator to record them. See [Known limits](windows-app.md#known-limits).
