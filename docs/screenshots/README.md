# Docs screenshots

`run.sh` retakes every screenshot in `docs/images` (except Racky's) and `docs/example-guide.pdf` from the real app:

1. starts a fresh server on port 8099 with an empty data folder, `stand-in-model.py` in place of Ollama, and the
   sample apps in `sample-apps/` on ports 8301 and 8302 (the second port makes the finance iframe cross-origin);
2. opens Chromium with `extension/` loaded, creates the admin and colleagues, signs the extension in, and records two
   guides by clicking through the sample apps: Harbor HR's time-off form, and a service desk ticket with a web
   component, a cross-origin iframe, a shortcut, a drag, scrolling and a right-click;
3. photographs the editor, library, share pages, Pages, Guide me and the extension pages.

```bash
# needs: the server's Python requirements, tesseract-ocr, Node with Playwright and Chromium, xvfb-run
docs/screenshots/run.sh                    # everything
docs/screenshots/run.sh editor share-page  # only these files (the whole flow still runs)
```

The stand-in model answers instantly with the draft text, so the AI polish shot shows the button and progress only,
and the Spanish translation comes from a short phrase list in `stand-in-model.py`, not a real model. Look through the
new pictures before committing: a UI change can move what a shot is aimed at.
