# Pitot for Mac

Pitot as an app you can double-click. It has its own database inside it and opens
in its own window, so whoever gets it doesn't need Python, Postgres or Terminal.

## Make the app (on your Mac, once per version)

From the Pitot folder:

```bash
./desktop/build_mac.sh
```

You need Homebrew's Python 3.12 (`brew install python@3.12`, which you already have).
The first run takes about 5 minutes. It doesn't touch your normal Pitot setup.

When it finishes, Finder opens `desktop/dist/` with two files:

| File | What it is |
|---|---|
| `Pitot.app` | The app. Drag it to Applications to use it yourself. |
| `Pitot.dmg` | The installer to share (roughly 100 MB). Send it by Drive, WeTransfer or AirDrop. It's too big for email. |

## What the person you send it to does

1. Open `Pitot.dmg` and drag Pitot onto the Applications folder.
2. Open Pitot from Applications. The first time, macOS says it can't check the
   developer. Click **Done** (or **OK**), then open **System Settings › Privacy & Security**,
   scroll down, click **Open Anyway** next to "Pitot was blocked", and confirm.
   They only do this once.
3. Pitot opens in its own window. The first opening takes about 10 seconds while it
   sets up the demo; after that it opens in 2 or 3 seconds.
4. They sign in with any demo account. The password for all of them is `demo-pass-1234`:

| Who | Email |
|---|---|
| Planner | rhea@demo.eidact.com |
| Manager (approves big orders) | vikram@demo.eidact.com |
| Store manager | pooja@demo.eidact.com |
| Viewer | meera@demo.eidact.com |
| Admin | admin@demo.eidact.com |

## Good to know

- **Apple Silicon only.** Built on your M-series Mac, the app runs on M1 and newer Macs
  (2020 onward) on macOS 12 or later. An older Intel Mac would need its own build, made on an Intel Mac.
- **Each copy stands alone.** Everyone gets their own database on their own Mac.
  Approvals made on one Mac don't show up on another. For a team working on the same
  plays, use the hosted version (see `docs/deploy.md`).
- **Where it keeps its data:** `~/Library/Pitot` (the database, uploaded files, and a
  log file, `pitot.log`, to send over if something goes wrong). To start fresh, quit
  Pitot and delete that folder.
- **The warning when people first open it** appears because the app isn't signed with an
  Apple Developer ID. To remove it, join the Apple Developer Program ($99 a year)
  and sign and notarize the app. That's worth doing before you send it to a client.
- **Quitting:** close the window (or press ⌘Q). Pitot shuts its database down cleanly.

## If something goes wrong

| What you see | Fix |
|---|---|
| "Pitot is damaged and can't be opened" | The download added a quarantine flag. In Terminal: `xattr -cr /Applications/Pitot.app`, then open it again. |
| The window stays blank | Quit and reopen. If it's still blank, send `~/Library/Pitot/pitot.log`. |
| The build stops at step 1 | Run `brew install python@3.12` and try again. |
| You want it in a browser instead | In Terminal: `PITOT_BROWSER=1 /Applications/Pitot.app/Contents/MacOS/Pitot` |
