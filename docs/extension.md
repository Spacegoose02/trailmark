# Browser extension (Chrome / Edge)

For web apps the extension gives the cleanest steps: it reads the exact button, link and field names from the page.

## Install

1. Get the code (`git clone` or **Code → Download ZIP** on GitHub).
2. Open `chrome://extensions` (Edge: `edge://extensions`) and turn on **Developer mode**.
3. **Load unpacked** → pick the `extension/` folder.
4. The settings page opens. Enter the server URL, then your Trailmark **username and password**, and **Sign in**.
   The password isn't stored; this browser gets its own key (it stays on this device and doesn't sync to your
   other browsers). **Test connection** checks it.

![Extension sign-in](images/extension-sign-in.png)

![Extension settings, signed in](images/extension-options.png)

## Record

Click the Trailmark icon in the toolbar, name the task, choose **My guides** (only you) or **Shared** (everyone),
and press **Start recording** (or **Alt+Shift+R**, which uses the last choice).

![Popup before recording](images/extension-popup-idle.png)

The icon shows a red **REC** badge while recording. Open the popup to pause or stop.

![Popup while recording](images/extension-popup-recording.png)

**Stop & edit** opens the guide in the editor.

## What gets recorded

| You do | Step |
|---|---|
| Start on a page | "Go to **Page title**" with a screenshot |
| Click a button or link | "Click **Save**" |
| Click a field and type | one step: "Type `sam@acme.io` into **Work email**" |
| Pick from a dropdown | "Select **Vacation** from **Leave type**" |
| Tick a checkbox | "Check **I agree to the terms**" |
| Type in a password field | "Enter your password in **Password**" (the value is never sent) |

Field names come from `<label>`, `aria-label`, placeholder or nearby text. Screenshots are of the visible tab, taken
the moment you click, with the element boxed and the click point marked.

## Notes

- Chrome allows two screenshots a second. Finishing typing and the click that leaves the field share one screenshot,
  so normal-speed work keeps up.
- Pages like `chrome://` and the Chrome Web Store can't be recorded (browser rule).
- Tabs that were already open before installing are picked up when you start a recording or switch to them.
