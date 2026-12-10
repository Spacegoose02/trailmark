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

## Guide me: follow a guide on screen

With the extension installed, every guide recorded in the browser gets a **▶ Guide me** button on its share page.

![Guide me on the share page](images/share-guide-me.png)

It opens the app in a new tab and points at each button or field in turn, with the step's text and tip beside it.
Doing the step on the page moves on: clicking the button, choosing the option, or typing and pressing Enter or
leaving the field. It carries on across page loads and into tabs the app opens. **Next** and **Back** skip around,
and if a button isn't on screen (a menu that needs opening, a page that changed) the card says so, and **Open the
page** goes to where the step was recorded.

![Guide me pointing at the next field](images/guide-me.png)

![Guide me finished](images/guide-me-done.png)

New colleagues only need the extension for this; they don't have to sign in. Guides from the Trailmark server in
the extension's settings start straight away. For a guide on any other address, the extension asks first.

Guides recorded with the Windows app don't have a Guide me button (there's no web page to point at).

## Notes

- Chrome allows two screenshots a second. Finishing typing and the click that leaves the field share one screenshot,
  so normal-speed work keeps up.
- Pages like `chrome://` and the Chrome Web Store can't be recorded (browser rule).
- Tabs that were already open before installing are picked up when you start a recording or switch to them.
