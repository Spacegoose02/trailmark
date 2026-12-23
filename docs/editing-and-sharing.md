# Editing and sharing guides

## Guide library

Every recording lands here, newest first. Tabs switch between everything you can see, **My guides** (private to you) and
**Shared with everyone**; see [Accounts and libraries](accounts.md).

![Guide library](images/library-everything.png)

**Search** looks through titles, summaries, every step and every tip. Each word has to appear somewhere in the
guide, and the first matching step shows under the title.

![Searching the library](images/library-search.png)

**Folders** keep related guides together. Type a folder name under a guide's title (use `/` for subfolders, e.g.
`Accounts/Passwords`), then pick it from **All folders** on the list. A folder includes its subfolders, so
**Accounts** below also shows the guides in `Accounts/Passwords` and `Accounts/VPN`.

![Guides in the Accounts folder](images/library-folders.png)

## Editor

![Editor](images/editor.png)

- **Title and summary**: click to edit. Saved as you type.
- **Steps**: edit the text directly. `**bold**` marks on-screen labels and `` `code` `` marks typed values; both render
  in the shared guide.
- **Reorder**: drag a step by its number, or use ↑ ↓.
- **+ Tip** adds a highlighted note under a step.
- **Hide highlight** shows the plain screenshot instead of the boxed one.
- **Delete** removes a step; **Delete guide** (top right) moves the whole guide to the [trash](#trash).

A step with a highlighted field (the box and the click point are drawn by the server):

![Step with highlight](images/editor-step-highlight.png)

A step with a tip:

![Step with tip](images/editor-step-tip.png)

## Find private information

**🔍 Find private info** reads every screenshot (OCR on the server, nothing goes to the AI) and marks what looks
private with dashed red boxes: email addresses, phone numbers, ID and account numbers, IP addresses, anything typed
during the recording, and the full names of people with a Trailmark account. Hover a box to see why it was picked.
**Blur N found** under a step (or **Blur all** in the message) blurs them; **Ignore** drops the suggestions.

![Suggested blur boxes](images/editor-find-private.png)

It can't know everything (a customer name in a table, say), so still look over the screenshots. An admin can make
this automatic for every new screenshot, and add words to always look for: see
[Server setup](server-setup.md#settings-env).

## Blur, arrows, boxes, text and crop

Screenshots often show names, emails, customer data or account numbers. Click **✏️ Draw & blur** under a step,
choose **Blur**, then drag over anything private. Each box is pixelated and blurred on the server, so the original is never shown again:
not on the share page, in PDF/HTML/Markdown exports, in Racky, or to the AI model. **Remove blur (n)** takes the
boxes off again (the original is kept on the server so you can undo).

Dragging a box (the dashed outline means blur mode is on):

![Drawing a blur box](images/editor-blur-drawing.png)

After saving, the note text is unreadable everywhere:

![Blurred area](images/editor-blur-done.png)

The same toolbar draws on the screenshot: **Arrow** (drag from the tail to the point), **Box**, and **Text** (click
where the label goes), in the colour you pick, plus **Undo last drawing** and **Clear drawings**. **Crop** keeps
only the part you drag over; **Remove crop** brings the whole picture back. Blur is always applied first, so a crop
or a drawing never uncovers it.

![Arrow, text label and crop](images/editor-draw-comment.png)

Blur you add here changes the picture only. If the step text quotes something private, edit the text too. The
recorders already leave out values they blur themselves.

## Add your own steps and pictures

- **+ Step below** adds a step you write yourself, e.g. "Wait for the green confirmation".
- **Replace picture** swaps in another image (a cleaner screenshot, a diagram). **Add picture** does the same on a
  step that has none. A replaced picture has no click highlight and no blur boxes.

![A step added by hand](images/editor-manual-step.png)

## AI polish

**✨ Polish with AI** rewrites every step into a clear sentence, adds a tip where useful, and writes the title and
summary. With a vision model (default `gemma4:e4b`) it also looks at each screenshot, so it can say *where* a button
is. Progress shows next to the button:

![AI polish running](images/editor-ai-polishing.png)

Tips you wrote stay as they are, and so does anything you or a colleague edit while it runs.

When it finishes, or stops part of the way, an **Undo** button puts everything back as it was. The badge in the header shows which model the
server uses. (These docs show the button and progress only; the wording depends on your model, so try it on your own
recordings.)

## Comments

**💬** under a step opens comments on that step; **💬 Comments** above the steps is for the whole guide. Anyone who
can see the guide can comment and resolve, so a colleague can ask "is this still the new menu?" and the author can
fix it and resolve it. Only the writer or an admin deletes a comment. The button turns orange while there are open
comments.

A question on one step, and the author's answer:

![Comments on a step](images/editor-step-comments.png)

## History

**🕘 History** lists earlier versions: Trailmark saves a copy before edits (at most every 10 minutes) and always
before AI polish, deleting a step, replacing a picture or restoring. **Restore** brings back the text, order, tips,
blur, drawings and crops, deleted steps with their screenshots, and pictures that were replaced. Blur added to a
picture since then stays on, so an old version never uncovers something; **Remove blur** takes it off. Restoring saves the current version first, so it
can be undone too. **Delete** on a step also offers **Undo** straight away.

![History](images/editor-history.png)

## Translate

**🌐 Translate** makes a linked copy of the guide in another language with the AI. Screenshots, blur and drawings
carry over (text labels drawn on screenshots are translated too). Button and field names in `**bold**` stay as they
appear in the app, because the app itself isn't translated. The copy is a normal guide you can edit; the original
shows **Also in: Spanish**, the share pages link to each other, and if the original changes later the translation
offers **Update translation**.

![Comments, history, translation](images/editor-top.png)

The Spanish copy, linked back to the original. The step text is translated and the labels in `**bold**` aren't:

![A translated guide](images/editor-translation.png)

On the share page, readers switch between the languages:

![Languages on the share page](images/share-languages.png)

## Share

**Copy link** gives a read-only page anyone with the link can open, no sign-in:

![Shared guide page](images/share-page.png)

The editor shows how many times the link was opened (👁, also counted for embeds and Pages).

### Turn off or replace a link

A share link opens for anyone who has it, also when the guide is **Only me**. Next to the link in the editor:

- **Turn off** stops the link, its embeds and its downloads straight away. People who can see the guide in Trailmark
  still can, and **View** and **Download…** in the editor keep working. **Turn on** brings the same link back.
- **New link** makes a different link and stops the old one for good, for when it reached the wrong people.

Readers of a dead link see "This link doesn't work", without the guide's name. A guide whose link is off is also left
out of [Pages](#pages-several-guides-in-one-document) for readers, and of the language links on its translations.
Copies someone already downloaded, and notes published to Racky, are not affected. The person who made the guide can
change its link, and so can an admin if the guide is shared. Pages have the same buttons.

From the shared page (or **Download…** in the editor) people can:
- **▶ Guide me**: follow the guide on screen in the real app, with the browser extension. See
  [Guide me](extension.md#guide-me-follow-a-guide-on-screen).
- **Save as PDF**: the browser's print dialog, with a print layout (one step never splits across pages).
  Example: [example-guide.pdf](example-guide.pdf).
- **Download HTML**: one self-contained file with the screenshots inside; works offline and can be emailed.
- **Word**: a `.docx` with numbered steps, tips and screenshots, to edit further or attach to a change request.
- **Markdown**: a zip with `README.md` and an `images/` folder, for wikis and repos.
- **Copy Markdown link**: a link to the guide as plain Markdown, for an AI assistant or a script. Anyone with the link
  can read it, like the share link.

**Embed** copies an `<iframe>` for SharePoint, Confluence, Notion or any page that takes HTML. The embedded view is
compact, always shows the latest version, and links to the full guide.

![A guide embedded in an intranet page](images/embed.png)

## Check a guide again

Apps change and guides go stale. Under the title, **⏰ Check again** sets a reminder: every month, 3 months, 6 months
or year. When the date passes, the guide gets a **Check due** label, the guide list shows a **To check** tab, and the
editor asks whether the guide is still right. Fix what changed and click **Mark as checked** to start the next wait.
Everyone who can see the guide sees the reminder, and any of them can do the check. Trailmark doesn't send email.

## Trash

**Delete guide** moves a guide to the trash, with **Undo** straight away. **🗑 Trash** on the guide list shows deleted
guides for 30 days. **Restore** brings one back with its steps, pictures, history, comments and share link.
**Delete for good** removes it at once. While a guide is in the trash its link doesn't work, and Pages leave it out.
You see your own deleted guides; admins also see deleted shared guides. Admins can change the 30 days with
`TRAILMARK_TRASH_DAYS` (see [Server setup](server-setup.md#settings-env)).

## Pages: several guides in one document

**Pages** (top bar) gathers guides into one document with headings, notes and a table of contents, for things like a
new-starter pack or a runbook. Add guides you can see, **+ Heading** and **+ Text**, and order them with ↑ ↓. A page
is private until you share it, like a guide, and has its own link and PDF. It always shows the guides as they are
now.

![Page editor](images/page-editor.png)

![A shared page](images/page-share.png)

To publish into Racky instead, see [Racky integration](racky.md).
