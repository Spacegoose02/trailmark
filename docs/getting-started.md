# Getting started: your first guide

This walks through Trailmark from a fresh server to a guide a new colleague can follow, in about fifteen minutes.
It uses the browser extension; the [Windows app](windows-app.md) works the same way for desktop programs.

## 1. Create the admin account

Once the server is running ([server setup](server-setup.md)), open `http://<server>:8080/`. The first page asks for
the setup key, which is printed in the server log (`docker logs trailmark`). Pick a username, your name and a
password.

![First-time setup](images/setup.png)

## 2. Invite your team

**People → Add someone**, then send the link Trailmark makes to that person. They choose their own password. See
[Accounts and libraries](accounts.md) for teams, admins and resetting passwords.

![People page with an invite link](images/admin-people.png)

## 3. Install the extension and sign in

Click **Get the recorder** at the top of Trailmark. It has the Windows app and the browser extension, the server URL
to copy, and the steps for each. Send your team there too.

![Get the recorder](images/get-the-recorder.png)

Download the extension and unzip it. Open `chrome://extensions` (Edge: `edge://extensions`), turn on **Developer
mode**, click **Load unpacked** and pick the `trailmark-extension` folder. The settings page opens: enter the server
URL, your username and password, and **Sign in**.

![Extension sign-in](images/extension-sign-in.png)

**Blur private info before each screenshot** is on from the start. Add customer names or project code names to the
list if your screens show them.

## 4. Record

Open the web app you want to document. Click the Trailmark icon, name the task, choose **My guides** while you're
trying things out, and press **Start recording** (or **Alt+Shift+R**).

![Popup before recording](images/extension-popup-idle.png)

Do the task at a normal pace. Each click, choice and piece of typing becomes a step with a screenshot. When you're
done, open the popup and press **Stop & edit**.

![Popup while recording](images/extension-popup-recording.png)

## 5. Tidy it up

The guide opens in the editor. The usual clean-up takes a minute or two:

- **✨ Polish with AI** rewrites the steps into plain sentences and writes a title and summary. **Undo** puts the old
  text back.
- **🔍 Find private info** marks names, emails and numbers in the screenshots. **Blur all** blurs them.
- **+ Tip** adds a note under a step, **+ Step below** adds a step you write yourself, **Delete** removes a stray
  click.
- Move the guide to **👥 Shared with everyone** under the title when it's ready, and give it a folder.

![The editor](images/editor.png)

Everything is in [Editing and sharing](editing-and-sharing.md).

## 6. Share it

**Copy link** gives a page anyone with the link can read, no sign-in needed. From there they can save a PDF, a Word
file, HTML or Markdown. **Embed** puts the guide inside SharePoint, Confluence or Notion.

![A shared guide](images/share-page.png)

If the reader also has the extension, **▶ Guide me** opens the app and points at each thing to click, one step at a
time. See [Guide me](extension.md#guide-me-follow-a-guide-on-screen).

![Guide me pointing at the next field](images/guide-me.png)

## 7. Put several guides together

For a new starter, gather the guides they need into a **Page** (top bar): headings, a few notes and the guides, with
one link and one PDF.

![A shared page](images/page-share.png)

Something not working? See [Troubleshooting](troubleshooting.md).
