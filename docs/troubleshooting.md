# Troubleshooting

Start with:

```bash
paperdrop doctor
paperdrop status
tail -n 50 ~/.local/state/paperdrop/paperdrop.log
```

`doctor` tells you whether the machine is ready; `status` tells you what is
cached, what succeeded last, and what the desktop currently reports.

## The wallpaper did not change

1. **Is today's run recorded?** `paperdrop status` shows the last success and its
   date. PaperDrop deliberately does nothing when today already succeeded *and*
   the desktop still shows the cached image.
   Note that this shortcut is keyed on the source URL: if you changed
   `source.url`, the next `paperdrop run` updates from the new source instead of
   reporting "already up to date". `paperdrop status` shows the source the last
   success came from, and flags it when it differs from the configured one.
2. **Did the source actually change?** Compare the cached image with the source:
   ```bash
   python3 tools/validate-manifest.py <your manifest URL> --check-image
   ```
   If the hash matches what you already have, there is nothing new to apply.
3. **Force it once:**
   ```bash
   paperdrop update
   ```
4. **Check which file the desktop thinks it has.** `paperdrop status` prints it.
   If the desktop shows a different path, the apply step is not reaching the
   desktop — see the platform sections below.
5. **Was there a check just after midnight?** A run between 00:00 and the daily
   publication succeeds against *yesterday's* manifest and, before 0.1.14, that
   alone made every later check that day answer "already up to date" without
   reading the source — so the wallpaper never changed that day.
   `paperdrop --json status` prints the last success's `source_date`: if it is
   missing, or older than `local_date` while the source has something newer,
   `paperdrop update` applies it now. 0.1.14 stops both cases from masking the day:
   it only trusts a padded ISO date, and it re-reads a manifest that carries no date
   at all.

## Download reports an incomplete response body or size mismatch

When the server declares a `Content-Length` but the connection ends before that
many bytes arrive, PaperDrop treats it as a retryable transfer failure and makes
the configured bounded number of attempts. If every attempt is still short, the
update fails safely: the incomplete image is not applied and the last good
wallpaper remains in place. Check `paperdrop status` and the log for the final
attempt; this behavior detects and retries truncation, but does not identify or
repair its cause (which may be in the server or network path).

From 0.3.3, PaperDrop no longer sends urllib's automatic `Connection: close`
request header. A reported affected-Mac comparison found truncation with that
header and complete downloads without it; the change avoids that trigger without
requiring a proxy-setting change. This is a client compatibility fix, not proof
that a particular proxy or server caused the original failure, nor a guarantee
against other network interruptions. Connections are still released after each
response; no persistent pool is kept. Existing transfer and image checks remain
enabled. Real-device acceptance on the affected Mac is still pending.

## "the desktop state could not be confirmed"

The image was cached and the apply command was accepted, but reading back the
current wallpaper did not return the cached file. The previous wallpaper is left
alone and the run exits non-zero.

- **macOS, occasionally, right after a fresh start:** some desktops keep
  reporting the *previous* wallpaper for a moment after the change. PaperDrop
  waits and re-reads — `apply.confirm_attempts` times, `apply.confirm_delay_seconds`
  apart (5 × 0.8 s by default). If you still see this message, the wallpaper may
  in fact have changed: check it, then raise those two values in your config.
- **Linux/Xfce:** usually means PaperDrop is not running inside your graphical
  session. `echo $DISPLAY` and `echo $DBUS_SESSION_BUS_ADDRESS` should both be
  set. Run it from your desktop session, or use the installed systemd user timer.
- **macOS:** the helper could not read the wallpaper back, which usually means it
  is not running in your Aqua session. LaunchAgents installed by
  `paperdrop install` run there; a plain SSH session does not.

## Linux: "No Xfce backdrop properties were found"

PaperDrop discovers the backdrop properties instead of hardcoding them, because
they embed the monitor name and the workspace index. If none are found:

```bash
xfconf-query -c xfce4-desktop -l -v | grep backdrop
```

- If that prints nothing, `xfdesktop` is probably not running in this session, or
  you are not in a graphical session.
- If it prints properties, please open an issue with the output: the discovery
  pattern may need to cover your layout.

## Linux: the wallpaper changes on one workspace only

Each workspace has its own backdrop property. PaperDrop sets every discovered
`/backdrop/.../last-image` property, so all workspaces should follow. If one does
not, check whether it appeared after the last run:

```bash
paperdrop update && xfconf-query -c xfce4-desktop -l -v | grep last-image
```

## Linux: the image is stretched, or has bars

PaperDrop intentionally **does not** change your background *style*: it replaces
the image file and leaves the scaling mode you configured. To get "fill the
screen, keep the aspect ratio, crop the excess", set that style once in
*Desktop Settings → Background → Style* (in Xfce the fitting choice is usually
labelled *Zoomed*).

If you would rather have PaperDrop set the style too, set
`apply.xfce_image_style` to the integer style value. Find it with:

```bash
xfconf-query -c xfce4-desktop -l -v | grep image-style
```

## macOS: "the macOS helper paperdrop-set was not found"

Build it on the Mac (it cannot be cross-compiled):

```bash
cd macos && bash build.sh --install
```

This needs the Command Line Tools (`xcode-select --install`). Afterwards
`paperdrop doctor` should report the helper path.

## macOS: "pipx: command not found" right after installing pipx

Expected, and nothing is broken. `pipx ensurepath` edits your shell
configuration, but the terminal window you are sitting in was started before
that edit, so it does not know the new path yet.

Two ways out — either is fine:

```bash
# 1. run pipx by its full path for this one command (no new window needed)
~/Library/Python/3.9/bin/pipx install <the wheel URL>

# 2. or open a brand-new terminal window, then "pipx ..." works normally
```

After a `pipx install`, the `paperdrop` command lands in `~/.local/bin`, which
is normally already on `PATH`; if it is not found either, use
`~/.local/bin/paperdrop` or open a new terminal window.

## macOS: only Python 3.9 is available (the Command Line Tools build)

Python 3.9 is no longer supported by PaperDrop 0.3.5. Install Python 3.11 or
newer, then reinstall PaperDrop with the updated interpreter. The bundled
Command Line Tools Python does not need to be removed; install a supported Python
alongside it and ensure `pipx` uses that interpreter. See the macOS install guide.

## macOS: nothing happens at the scheduled time

- Check that the agent is installed: `paperdrop status` lists the LaunchAgents.
- `launchctl list | grep paperdrop` shows whether they are loaded.
- The daily agent also runs at login (`RunAtLoad`), which is the catch-up path.
- A LaunchAgent only runs inside your Aqua session; it does not run while you are
  logged out.

## macOS: behaviour across Spaces

The AppKit call PaperDrop uses sets the wallpaper **per screen**. Whether every
desktop space follows is not promised by the API and is currently unverified in
this project. If you test it, a report would be very welcome.

## "Refusing to fetch a http URL"

Plain HTTP is off by default. If your source really is HTTP-only, set
`"http": {"allow_http": true}` — but prefer HTTPS: the image is the thing you are
going to look at all day, and plain HTTP can be tampered with in transit.

## "That looks like a repository or directory page"

You pointed `source.url` at something like `https://github.com/user/repo`. Point
it at the manifest file or the image file itself.

## "Manifest declares schema_version N ... Upgrade PaperDrop"

Your source uses a newer manifest format than this client understands. Upgrade
PaperDrop rather than working around it: silently misreading an unknown format is
worse than stopping.

## "Image is WxH, below the configured minimum"

Your `source.min_width` / `source.min_height` are higher than the image. Either
lower them, or pick a source that publishes larger images — a small image
stretched over a 4K screen looks bad, which is what the check exists to prevent.

## Downloads fail only sometimes

PaperDrop retries transient failures (timeouts, `429`, `5xx`) with backoff, and
does not retry permanent ones (`404`, hash mismatch). A failing run keeps the
previous wallpaper and exits non-zero, and the scheduler reports the failure.
Increase `http.retries` or `http.timeout_seconds` for a slow host.

## Uninstalling

```bash
paperdrop uninstall            # removes the schedule, keeps the cached wallpaper
paperdrop uninstall --purge    # also deletes the cached images
```

Your wallpaper stays as it is either way — uninstalling does not reset the
desktop to some default.

## Where are the logs, and can they grow without limit?

No. PaperDrop caps everything it can write at roughly **5 MB in total** by
default, so a bug that logs in a loop still cannot fill a disk.

| File | Ceiling |
|---|---|
| `~/.local/state/paperdrop/paperdrop.log` (rotates, `log.keep` backups) | `log.max_bytes` x (`log.keep` + 1) = 3 MB |
| macOS only: `~/Library/Logs/dev.paperdrop.{apply,watch}.{out,err}.log` | `log.max_bytes` each = 2 MB |

The rotating log is the useful one:

```bash
tail -30 ~/.local/state/paperdrop/paperdrop.log
```

The macOS files are written by launchd, which never rotates them, so PaperDrop
trims them itself at every run: once a file passes `log.max_bytes` it keeps the
newest half and writes one line noting the truncation. Lower `log.max_bytes` in
your config to shrink the whole budget; nothing else needs to change.
