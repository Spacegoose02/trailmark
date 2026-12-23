# Accounts and libraries

Everyone on the IT team gets their own Trailmark account. Nobody needs the server key except the person who sets
the server up, and nothing depends on SAML. (LDAP / Active Directory sign-in may come later.)

## First admin

On a new server, `http://<server>:8080/` opens **Set up Trailmark**. Paste the setup key from `docker logs trailmark`
(it is also `TRAILMARK_TOKEN` if you set one), pick a username and password, and you are the first admin. Guides
recorded before accounts existed become yours, and stay in the shared library.

![First-time setup](images/setup.png)

## Inviting people

**People → Add someone**: username, name, team (optional) and whether they are an admin. Trailmark makes an invite
link; copy it and send it to them by chat or email. It works once and expires after 7 days.

![People page with an invite link](images/admin-people.png)

They open the link, choose their own password (at least 10 characters) and are signed in.

![Accepting an invite](images/invite-accept.png)

On the People page an admin can also:

- change someone's **team** (just a label, see below);
- make someone an **admin** (admins manage people and can delete any shared guide);
- **Reset password**: a fresh invite link. It signs them out on every device until they set a new password;
- **Disable** someone who left. They are signed out everywhere and can't sign in. Their shared guides stay.
- **Hand over guides** of someone you disabled (next section).

You can't disable yourself or remove your own admin rights, so there is always at least one admin.

## When someone leaves

Disable them, then click **Hand over guides** on their row and pick a colleague. That person becomes the owner of
everything the leaver had: private and shared guides, guides in the trash, and Pages. Private guides stay private, but
to the new owner. The editor then says "Recorded by Sam Lee, now owned by you".

This only works for a disabled account, so an admin can't open the private guides of someone who still works here. It
moves everything at once and can't be undone in one go. Enabling the account again doesn't give the guides back.

## Signing in

People sign in once per place they record from:

| Where | How |
|---|---|
| Editor (web) | Username and password at `http://<server>:8080/` |
| Windows app | Tray → **Settings…** → username and password → **Sign in** |
| Browser extension | Extension settings → username and password → **Sign in** |

![Sign in](images/sign-in.png)

The password is never stored by the Windows app or the extension. Each sign-in creates a separate device key, listed
on your account page (click your name, top right). Lost a laptop? **Sign out** that device there. The page also has
**Change password**, which signs out all your other devices. API keys keep working until you revoke them.

![Account page](images/account.png)

Eight wrong passwords for one username within five minutes blocks sign-in for that username for a few minutes.

## Libraries: My guides and Shared

- **My guides** is private. Only you see your private guides, admins included. New recordings land here by default,
  so you can tidy up a guide before others see it.
- **Shared with everyone** is the team's library. Everyone can open and edit a shared guide (fix a typo, blur a
  name, polish it). Only the person who recorded it, or an admin, can delete it, and only they can move it back to
  private.

Move a guide with the selector under its title: **🔒 Only me** or **👥 Shared with everyone**. Both recorders
also ask where to save when you start a recording.

![Library and team on a guide](images/editor-library.png)

The guide list has tabs for **Everything**, **My guides** and **Shared with everyone**.

![Guide library](images/library-everything.png)

![My guides](images/library-mine.png)

Share links (`/g/...`) work the same for private and shared guides: anyone with the link can read the guide. You can
[turn off or replace a link](editing-and-sharing.md#turn-off-or-replace-a-link).

## Teams

The 3 or 4 IT teams all work together, so there are no team libraries. A team is a label: each person has a default
team (set by an admin), new guides get the recorder's team, and you can change a guide's team under its title. Use the
**All teams** filter on the guide list to see one team's guides.

![Filtering shared guides by team](images/library-team-filter.png)

## AI for everyone

Every signed-in person can use **Polish with AI**. The GPU handles one request at a time, so when several people
polish at once their guides take turns step by step; the button shows "sharing the AI with N others". See
[Server setup: the GPU](server-setup.md#the-gpu-nvidia-t1000-8-gb).

## API keys, scripts and the server key

Give a script or an AI assistant its own **API key** from your account page (click your name, top right). A key acts as
you with less access: read only, read and write drafts, or read and edit. It can't manage people, devices or other
keys, even if you are an admin. See [AI assistants](ai-assistants.md#api-keys).

Disabling someone, or resetting their password from **People**, also deletes their API keys.

The server key (`TRAILMARK_TOKEN`) acts as an admin that sees every guide. Keep it on the server and use it only for
setup.
