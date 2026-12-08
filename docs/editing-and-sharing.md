# Editing and sharing guides

## Guide library

Every recording lands here, newest first. Tabs switch between everything you can see, **My guides** (private to you) and
**Shared with everyone**; see [Accounts and libraries](accounts.md).

![Guide library](images/library-everything.png)

## Editor

![Editor](images/editor.png)

- **Title and summary**: click to edit. Saved as you type.
- **Steps**: edit the text directly. `**bold**` marks on-screen labels and `` `code` `` marks typed values; both render
  in the shared guide.
- **Reorder**: drag a step by its number, or use ↑ ↓.
- **+ Tip** adds a highlighted note under a step.
- **Hide highlight** shows the plain screenshot instead of the boxed one.
- **Delete** removes a step; **Delete guide** (top right) removes everything, after a confirmation.

A step with a highlighted field (the box and the click point are drawn by the server):

![Step with highlight](images/editor-step-highlight.png)

A step with a tip:

![Step with tip](images/editor-step-tip.png)

## Blur private information

Screenshots often show names, emails, customer data or account numbers. Click **Blur area** under a step, then drag
over anything private. Each box is pixelated and blurred on the server, so the original is never shown again:
not on the share page, in PDF/HTML/Markdown exports, in Racky, or to the AI model. **Remove blur (n)** takes the
boxes off again (the original is kept on the server so you can undo).

Dragging a box (the dashed outline means blur mode is on):

![Drawing a blur box](images/editor-blur-drawing.png)

After saving, the note text is unreadable everywhere:

![Blurred area](images/editor-blur-done.png)

Blurring changes the picture only. If the step text quotes what was typed (`` Type `...` into ``), edit the text
too, or turn off "Include what I type" in the recorder settings.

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

When it finishes, an **Undo** button puts everything back as it was. The badge in the header shows which model the
server uses. (These docs show the button and progress only; the wording depends on your model, so try it on your own
recordings.)

## Share

**Copy link** gives a read-only page anyone with the link can open, no sign-in:

![Shared guide page](images/share-page.png)

From that page (or the editor) people can:
- **Save as PDF**: the browser's print dialog, with a print layout (one step never splits across pages).
  Example: [example-guide.pdf](example-guide.pdf).
- **Download HTML**: one self-contained file with the screenshots inside; works offline and can be emailed.
- **Markdown**: a zip with `README.md` and an `images/` folder, for wikis and repos.

To publish into Racky instead, see [Racky integration](racky.md).
