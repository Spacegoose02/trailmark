# Browser extension (Chrome / Edge)

For web apps the extension gives the cleanest steps: it reads the exact button, link and field names from the page.

## Install

1. In Trailmark, open **Get the recorder** and click **Download extension**. Unzip it somewhere it can stay (Chrome
   loads it from that folder every time). Without a server, the `extension/` folder of the source works the same.
2. Open `chrome://extensions` (Edge: `edge://extensions`) and turn on **Developer mode**.
3. **Load unpacked** → pick the `trailmark-extension` folder you unzipped.
4. The settings page opens. Enter the server URL, then your Trailmark **username and password**, and **Sign in**.
   The password isn't stored; this browser gets its own key (it stays on this device and doesn't sync to your
   other browsers). **Test connection** checks it.

![Extension sign-in](images/extension-sign-in.png)

To update, download the new zip from **Get the recorder**, unzip it over the old folder and press **Reload** on the
extensions page. The server always offers the extension version it was built with.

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
| Right-click | "Right-click **Invoice 1042**" |
| Press a shortcut | "Press **Ctrl+S**" (copy, paste, undo and the like inside a text field are part of typing, not steps) |
| Drag something somewhere | "Drag **Fix login bug** onto **Done**", with an arrow on the screenshot |
| Scroll most of a screen or more | "Scroll down to **Billing history**" (the nearest heading), photographed where you stopped |
| Type an address, use a bookmark, Back, Forward or Reload | "Go to **Page title**", "Go back to **Page title**", "Reload the page" |
| Switch to another tab or window | "Switch to the **Page title** tab" |

Field names come from `<label>`, `aria-label`, placeholder or nearby text. Screenshots are of the visible tab, taken
the moment you click, with the element boxed and the click point marked.

Pages reached by clicking a link don't get an extra step (the click already says it). Neither does scrolling that
the page does by itself, like jumping to an anchor or a feed loading more.

A drag gets an arrow on its screenshot, from where you picked the item up to where you dropped it:

![A drag step with its arrow](images/extension-drag-step.png)

A scroll step is photographed where you stopped, and names the nearest heading:

![A scroll step](images/extension-scroll-step.png)

**Iframes and web components.** Clicks and typing inside embedded frames (payment forms, embedded apps, other
sites' widgets) and inside web components (Salesforce Lightning and other apps built from custom elements) are
recorded like any other, and the click mark lands in the right place on the tab's screenshot. Here the **Cost
centre** dropdown is inside the finance portal's iframe, and the **High** button before it was inside a web
component:

![A step recorded inside an iframe](images/extension-iframe-step.png)

## Blur private info before the screenshot

On by default (**Blur private info before each screenshot** in the extension's settings). Just before each picture
is taken, the extension covers these on the page, so they never leave your browser unblurred:

- emails, phone numbers, card and account numbers, ID numbers, IP addresses and long numbers;
- fields where you typed one of those;
- anything the page marks with `data-private`, `data-sensitive`, `.private` or `.sensitive`, and card-number and
  one-time-code fields;
- the words and names you list in the settings (customer names, a project code name);
- page elements matching CSS selectors you list (for example `.customer-name`).

What is covered in the picture is left out of the step too: the text says "Fill in **Email**" instead of quoting the
address, and private parts of button names and page titles become "…". Passwords, card numbers and one-time codes are
never written down, even with this setting off.

With **Include what I type** off, every filled-in field is blurred too.

Here the requester's name (listed in the settings), email, phone number and IP address were covered before the
picture was taken. The server never had the originals:

![Private details blurred before the screenshot](images/extension-blur-before.png)

The settings are on the extension's options page, under the sign-in:

![Extension settings with blur options](images/extension-options.png)

The boxes show for a split second while the screenshot is taken. You can still add or remove blur boxes in the
editor, and the server's **Find private info** checks the screenshot again with OCR.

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

Shortcut, scroll and drag steps are shown on the card for you to do; press **Next** when done. Steps recorded inside
an iframe show the card without the pointer ring (the ring only points into the page itself and into web
components).

## Notes

- Chrome allows two screenshots a second. Finishing typing and the click that leaves the field share one screenshot,
  so normal-speed work keeps up.
- Pages like `chrome://` and the Chrome Web Store can't be recorded (browser rule).
- Tabs that were already open before installing are picked up when you start a recording or switch to them.
- Hovering isn't a step of its own: when a menu opens on hover, the click inside it shows the open menu.
