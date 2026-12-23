# AI assistants

Claude and other AI assistants can search your guides, read them and write drafts. They connect to Trailmark's MCP
endpoint at `http://<server>:8080/mcp` with an API key you make.

## Connect Claude Code

1. Click your name (top right). Under **API keys and AI assistants**, name the key, choose its access and press
   **Make key**.
2. Copy the **Connect Claude Code** command and run it in a terminal.
3. Ask something like "How do I unlock an account? Check Trailmark."

![Making an API key](images/api-keys.png)

The key is shown once. If you lose it, revoke it and make a new one.

## Other assistants

Any assistant that supports MCP over Streamable HTTP and lets you set a request header will work:

```json
{
  "mcpServers": {
    "trailmark": {
      "type": "http",
      "url": "http://<server>:8080/mcp",
      "headers": { "Authorization": "Bearer tmk_..." }
    }
  }
}
```

The assistant has to be able to reach your server. Claude Code runs on your computer, so a server on the office network
is fine. **Connectors on claude.ai** connect from Anthropic's servers and usually sign in with OAuth, which Trailmark
doesn't have, so they don't work with it yet.

## What an assistant can do

| Tool | |
|---|---|
| `search_guides` | Find guides by words in titles, summaries, steps and tips |
| `read_guide` | Read one as Markdown, by id or share link |
| `view_screenshot` | Look at one step's screenshot, with blurred areas blurred |
| `create_draft` | Write a new guide into **My guides**. It has no screenshots until you add them, and nobody else sees it in Trailmark until you share it |

An assistant sees the guides you see: the shared library and your own private ones. It gets what a share page shows. It
doesn't get the recorded page addresses, or button names you have edited out of the text.

What an assistant reads is sent to the company that runs it. Blur private information first, as you would before sharing.

## API keys

| Access | Can do |
|---|---|
| **Read only** | Search and read the guides you can see |
| **Read and write drafts** | Also make guides in My guides and change the ones there. Can't change shared guides, share, publish or delete a guide |
| **Read and edit everything you can** | Also change shared guides, share, publish and delete your own. For scripts you trust |

No key has admin rights, and no key can manage accounts, devices or other keys. Keys can expire after 30 days, 90 days
or a year. **Revoke** on the account page stops one right away. Changing your password doesn't affect your keys.

Read-only keys can still read the full recording through the [API](api.md), including page addresses. The MCP tools and
Markdown links leave those out.

## Markdown links

Every share link has a plain Markdown version: add `/guide.md`, or choose **Download… → Copy Markdown link** in the
editor. Paste it to an assistant that can reach your server. Anyone with the link can read it, like the share link.
