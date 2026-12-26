# Changelog

All notable changes to PaperDrop are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions use
[Semantic Versioning](https://semver.org/).

## [0.3.6] — 2026-12-26

GitHub pre-release for Windows 11 x64. The public installer asset is
`PaperDrop-Setup-win-x64.exe`. The Homebrew tap continues to package 0.3.5.
Windows 11 desktop and real scheduled-run acceptance remain pending; a packaging
or CI smoke test is not evidence of either.

### Added
- Per-user Windows installer with a bundled runtime and a Start menu entry for
  the browser settings. The installer is unsigned; do not bypass SmartScreen
  or organizational policy if it is blocked.
- Manual wallpaper changes and an opt-in daily schedule in Windows settings.
  The same user can get a missed-run check at login, no earlier than the
  configured time. The task does not wake the PC. Users can change the time,
  pause and resume; a pause survives restarting Windows.

### Changed
- Installing or upgrading from the manual-only Windows preview does not change
  the wallpaper or enable scheduling. Choose a time and confirm in settings to
  activate the schedule.
- Windows uninstallation removes PaperDrop's task and application, keeps user
  configuration, and does not restore the previous wallpaper.
- The source distribution includes the Windows build and smoke-test sources.

See the [Windows guide](windows/README.md) for installation and limitations.

## [0.3.5] — 2026-12-24

Still a pre-release. The minimum runtime is Python 3.11 and Pillow 13.0.0.
Older or unverifiable Pillow installations stop before PaperDrop handles remote
images; `doctor` remains available and explains the requirement. Existing
configuration and scheduled jobs are preserved. pipx users should reinstall this
release with a supported Python so pip installs the required Pillow. The Homebrew
tap initially remained on 0.3.4; it was later updated separately to 0.3.5.

### Security
- Require Pillow 13.0.0+ and Python 3.11+ before operational commands, and check
  the same requirements before the pipx self-upgrader contacts the release feed.
  Read the version from the actual `PIL` module used by the decoder, not only its
  installed distribution metadata; import the decoder lazily so `doctor` can
  diagnose a missing Pillow installation.
- Keep `doctor` available on unsupported environments so users can identify the
  missing or outdated runtime component.

## [0.3.4] — 2026-11-17

Still a pre-release. The owner approved the editorial HTML preview; the
redesigned installed settings page and OS desktop/scheduling behaviour have
separate browser, packaging and target-device acceptance scopes.

### Changed
- Restyled the existing local settings page with the approved single-column
  editorial layout, serif typography, generous spacing, deep-green accents and
  restrained borders. Chinese and English, light/dark/system themes, built-in
  and custom sources, configuration checks, quick actions and system information
  remain available.
- Bundle the settings typeface and its licence for local, offline rendering;
  fonts use the same token and Host protection as the settings page.
- Keep the production configuration and scheduling workflow: changes still
  require a valid check and explicit confirmation. Opening settings or upgrading
  the package does not change the configured source, time or paused state.

## [0.3.3] — 2026-11-10

Still a pre-release. Automated HTTP/1.1, proxy/TLS-routing and Python 3.9
regressions cover the changed transport; recovery on the affected Mac and the
identity of the component truncating the original transfers remain unverified.

### Fixed
- Stop urllib from forcing `Connection: close` on PaperDrop HTTP/HTTPS downloads,
  including redirected requests. Keep the standard proxy discovery, TLS
  verification and single-response connection cleanup; no connection pool or new
  dependency is introduced.
- Close unused redirect responses promptly instead of draining their bodies,
  including rejected redirects, so a redirect cannot stall on an unused body.
- Close temporary HTTPS CONNECT response parsers on older Python releases even
  when tunnel setup fails.
- Preserve bounded retries, size/length/hash/image checks and the last good
  wallpaper when an update fails.

## [0.3.2] — 2026-10-31

Still a pre-release; the truncated-response retry is covered by automated tests,
but the originating network path and real-device recovery remain unverified.

### Fixed
- Treat response bodies shorter than their declared `Content-Length` as retryable
  transfer failures, so the existing bounded retry policy runs before image
  verification. Failed updates continue to preserve the last good wallpaper.
- Reject malformed `Content-Length` values as a controlled fetch error rather than
  allowing invalid numeric text to escape as an uncaught conversion exception.

## [0.3.1] — 2026-10-25

Still a pre-release. Homebrew packaging and automated command checks do not imply
real-device wallpaper, monitor or scheduling acceptance.

### Added
- Homebrew installation support through the third-party `pelikanm400/tap` tap;
  the macOS Formula compiles and installs the native helper.

### Fixed
- A package-owned Homebrew marker makes `paperdrop upgrade` direct users to
  `brew upgrade pelikanm400/tap/paperdrop` without running pipx or accessing the
  release feed. Pipx installations retain their existing upgrade behavior.
- Homebrew-generated scheduler commands use the stable `opt/paperdrop` Python
  path, isolated imports and a helper-aware PATH, rather than a versioned Cellar
  path that `brew cleanup` can remove. Explicit helper configuration still wins.

### Changed
- README now recommends Brew; pipx remains documented as an alternative.
- Brew package installation/upgrade does not implicitly create configuration,
  enable a schedule, change paused state or launch the settings UI.

## [0.3.0] — 2026-10-25

Still a pre-release: first-run setup was verified through an isolated backend and real
Chromium; real OS scheduler installation, macOS/Xfce device acceptance and a real pipx
upgrade against the published release remain separate evidence.

### Added
- First-run settings: `paperdrop ui` opens without an existing configuration, checks a
  JSON manifest, then creates the configuration and schedules it only after explicit
  confirmation. Nothing is scheduled or written before Apply.
- `paperdrop upgrade`: checks the official GitHub release feed (including pre-releases),
  verifies the wheel checksum and installation type, and upgrades only a canonical pipx
  installation. Interactive desktop terminals open the new version's settings after
  success; `--no-ui`, JSON, SSH, CI and noninteractive terminals do not. Existing
  configuration and schedule state are untouched.
- `paperdrop install` opens first-run settings when no configuration exists in an
  interactive desktop terminal, and opens settings after a successful install otherwise.
  `--no-ui` keeps the direct scheduler-only path.

### Changed
- `paperdrop update` still means "fetch the wallpaper now"; software upgrades use
  `paperdrop upgrade`.
- README reduced to the project description, installation entry point and four everyday
  commands. Setup details moved to `docs/README.md` and the platform guides.

## [0.2.3] — 2026-10-25

Still a pre-release: the owner approved the offline UI preview visually. Installed
browser interactions and platform scheduling remain subject to real-device acceptance.

### Changed
- Reworked the local settings page with Chinese/English controls, light/dark/system
  themes, mutually exclusive preset/custom JSON sources, compact time/source controls,
  and collapsible system information. The Chinese brand is PaperDrop 纸落; English
  remains PaperDrop.
- Bundled Source Han Sans CN WOFF2 and its SIL Open Font License and source notice.
  The font is served locally with the same token/Host guards as the settings page.
- Added a combined source-check/config-preview action, including checks for an
  unchanged selected source; the legacy preview endpoint is retained.
- The terminal explains in Chinese and English that closing the browser does not
  stop the service and Ctrl+C exits it.

### Fixed
- Language switches preserve unsaved and checked drafts. Pending checks cannot
  re-enable an outdated preview; applying verifies the payload against the visible
  form, including edits, source-mode changes and refresh races.
- Reject repository-page URLs before fetching them, and close source-check HTTP
  responses and connections on all fetch paths.

## [0.2.2] — 2026-10-24

### Added
- `PAPERDROP_UI_PAGE=/path/page.html` makes `paperdrop ui` serve that file instead of the
  built-in page, so the layout can be edited without rebuilding the package — change the
  file, refresh the browser. Missing, unreadable, non-UTF-8 or larger than 2 MB falls back
  to the built-in page; the token, Host and CSRF guards are unchanged. The startup banner
  prints `page: … (override)` when it is active.

## [0.2.1] — 2026-10-24

### Fixed
- `paperdrop ui`: a non-ASCII token (a mangled `?t=`) raised `TypeError` inside
  `hmac.compare_digest`, which dropped the connection and printed a traceback. Tokens are
  now compared as UTF-8 bytes and a bad one is answered with 403.
- `paperdrop ui`: the source check now runs under a real wall-clock budget of 20 s that
  covers connect, response headers and body — a source that trickles a byte at a time can
  no longer stall a request — and the fetch happens outside the write lock, so it cannot
  block another save.
- `paperdrop ui`: redirects are only followed when their scheme is allowed by the
  configuration (`http` needs `http.allow_http`), matching the CLI's fetcher.
- `paperdrop ui`: `Host: [::1]:port` is parsed correctly, `/api/log?lines=abc` answers 400
  instead of 500, the page's escaper also escapes `'`, and the status rows are no longer
  double-escaped.

## [0.2.0] — 2026-10-24

### Added
- **`paperdrop ui`** — an optional local settings page. It listens on `127.0.0.1` only,
  needs a random per-run token, refuses cross-site writes, and edits the same
  `config.json` the command line uses: preview, backup, atomic write, then a read-back
  check. Changing the daily time re-runs `install` and rolls the config back if that
  fails. It can also trigger `run`/`update`, `pause`/`resume` and show the log tail.
  The command line and its behaviour are unchanged; `ui` never runs on its own.

## [0.1.14] — 2026-10-13

Still a pre-release: Python regressions are exercised off-device; the Swift helper
requires local compilation and real-Mac visual acceptance.

### Fixed
- **A machine that ran once between midnight and the daily publication stopped
  fetching that day's image.** The same-day shortcut asked "did a run succeed
  today?" — and a run at 00:41 that resolves *yesterday's* manifest records today
  as its local date, so every later check answered "already up to date" without
  reading the source: the 07:35 run and the 09:04 catch-up both did nothing and the
  wallpaper stayed on yesterday's image until someone ran `paperdrop update`.
  The shortcut now also requires the last success to have come from a source dated
  today or later. Reported from a real machine on 2026-10-13 (07:35 missed, 09:04
  check reported "already up to date", zero network requests). Upgrading is enough
  to repair such a machine: the next run finds the source stale, reads it, and
  applies today's image.
- The freshness comparison itself was too trusting, which the independent review of
  this release caught before it shipped. A manifest's `date` is only *recommended*
  in the spec and its value is never format-checked, so an unpadded date
  (`2026-1-1`) or a non-date string (`unknown`) sorted *after* today and masked the
  day exactly like the original bug; and an **undated** manifest — the spec's own
  minimal example — kept the old behaviour. Freshness now requires a padded ISO
  date whose digits are ASCII (Python's `\d` also matches other scripts' digits,
  and those sort after any ASCII date — a second review round caught that one),
  while a missing or unusable date counts as stale for a manifest source:
  re-reading a manifest is cheap (≤256 KiB) and its sha comparison suppresses the
  image download. The one exception is an `image` source with **no** ETag or
  Last-Modified recorded, where a check would re-download the whole picture — that
  case still counts as fresh, and it is called out here rather than claimed fixed.
- A non-string `source_date` in a hand-edited state file no longer raises.
- `paperdrop run --check` on a stale or undatable state now reports instead of
  repairing the desktop from the cache: nothing has confirmed that the cached image
  is today's. A plain `paperdrop run` (what the schedule uses) still repairs it.
- A source dated *ahead* of today still counts as fresh, on purpose: publisher and
  client timezones can differ, and a feed may date its next publication. A feed that
  moves its date backwards is therefore masked for that day. The `--check` wording
  in the command help and the README now matches what the flag actually does.

## [0.1.13] — 2026-10-12

Still a pre-release: Python regressions are exercised off-device; the Swift helper
requires local compilation and real-Mac visual acceptance.

Follow-ups from the independent review of 0.1.12, none of which blocked that
release:

### Fixed
- A repair tick that found the updater lock busy spent one of the three attempts,
  so a mismatch could stay unrepaired until the next hourly run — even though the
  holder of that lock applies the active image itself. Busy ticks no longer count.
- The attempt budget was keyed on the whole desktop state, so a display that
  alternated between two wrong wallpapers reset it on every poll. It is counted per
  (screen, wrong wallpaper) now.
- A screen with no wallpaper at all was reported as the path `(unknown)` — the
  literal the helper prints — which read like a real wallpaper in the log. It is
  reported as showing nothing.
- `paperdrop watch` had moved the native helper into a background thread, so the
  helper's own exit code was no longer what launchd saw. The helper owns the main
  thread again and the screen poll runs beside it as a daemon thread.

## [0.1.12] — 2026-10-12

Still a pre-release: Python regressions are exercised off-device; the Swift helper
requires local compilation and real-Mac visual acceptance.

### Fixed
- A second display that kept an older wallpaper is now noticed and repaired. The
  desktop state was read from the main screen alone, so the same-day check — and
  the hourly catch-up built on it — answered "already up to date" while an
  external screen stayed on the previous image, which is what a laptop docked
  after the daily run reported.
- The resident watcher now polls every screen as well as listening for the native
  events, because macOS never delivered the screen-parameter notification to the
  headless helper (its log held wake events only): a display reconnected after a
  run came back with the wallpaper it remembered and no event arrived to fix it.
  Each new desktop state is repaired at most three times, so a screen that cannot
  be fixed is not re-applied in a loop.

### Added
- `schedule.screen_poll_seconds` (default 30, `0` disables the poll and leaves the
  native events): how often the resident watcher asks the desktop for every screen.

## [0.1.11] — 2026-10-12

Still a pre-release: Python regressions are exercised off-device; the Swift helper
requires local compilation and real-Mac visual acceptance.

### Fixed
- `paperdrop pause` did not survive a restart on macOS: it only ran `launchctl
  bootout`, and launchd reloads every plist in `~/Library/LaunchAgents` at login,
  so a paused schedule quietly came back. The agent files are now parked outside
  that directory (`~/Library/Application Support/PaperDrop/paused`) and `resume`
  moves them back. `uninstall` removes parked copies too, and `status` / `doctor`
  report `paused` rather than `not installed`.
- `schedule.catch_up_on_login` and `schedule.watch_screen_changes` were accepted,
  validated and documented but never read by anything. The installer honours them
  now: the first controls `RunAtLoad` on macOS and `Persistent=` on the Linux
  timer, the second decides whether the resident macOS watcher is installed (and
  removes it when switched off). Both are installer settings, so change them and
  run `paperdrop install` again.

## [0.1.10] — 2026-10-12

Still a pre-release: Python regressions are exercised off-device; the Swift helper
requires local compilation and real-Mac visual acceptance.

### Fixed
- The resident watcher exited 1 whenever an updater held the lock at start-up
  (`paperdrop: Another PaperDrop run is already in progress.`), which is the normal
  case at login because both agents start at the same moment. launchd recorded a
  failure and relaunched on a ten-second throttle, leaving screen-change and wake
  protection off during the gap. The watcher now logs the contention and starts
  anyway: the native helper resolves and applies the active image inside the same
  lock on its first event.
- `Platform.watch()` takes the cache *directory* rather than deriving it from an
  image path, which is what the helper actually needs.

## [0.1.9] — 2026-10-12

Still a pre-release: Python regressions are exercised off-device; the Swift helper
requires local compilation and real-Mac visual acceptance.

### Fixed
- `paperdrop doctor` reported `configuration FAIL <path>` for a perfectly good
  config file and exited 1, because it read the second element of `_load()` —
  the *path* on success — as if it were an error object. Diagnostics now load
  through `_load_or_defaults()`, which returns `(config, config_file, error)` and
  says explicitly whether the example config was substituted. Anyone following the
  upgrade guide with `paperdrop doctor && …` was stopped at the first step.

## [0.1.8] — 2026-10-12

Still a pre-release: Python regressions are exercised off-device; the Swift helper
requires local compilation and real-Mac visual acceptance.

### Fixed
- The Mac helper did not compile at all with swiftc 6.4 (Apple Swift 6.4).
  `Darwin.flock(fd, LOCK_EX)` resolved to `struct flock` rather than the flock(2)
  syscall, so the build stopped with "argument passed to call that takes no
  arguments" and produced no helper; v0.1.7 could only report `last try: FAILED`
  once its schedule was reinstalled. The two calls are now unqualified, which is
  what makes the compiler select the function, and a source-contract test keeps
  the qualified form from returning. Compilation remains unverified off-device.

## [0.1.7] — 2026-10-12

Still a pre-release: Python regressions are exercised off-device; the updated
Swift helper requires local compilation and real-Mac visual acceptance.

### Fixed
- macOS could keep showing old pixels after `current.jpg` was replaced, even
  while AppKit reported that same pathname as current. Verified images now use
  immutable `image-<sha256>.<extension>` URLs with an atomic current/previous
  index; changing roles never renames image files. Only two images are retained
  after publication/recovery (private staging can temporarily use extra space).
- Existing v0.1.6 current/previous images migrate without downloading or changing
  their bytes. A same-day success recorded against a legacy fixed path forces
  one offline repair, including `run --check`, rather than repeating false success.
- The resident macOS helper reads the latest current index on every wake/display
  event, instead of capturing its startup image. Display notifications use the
  application notification center; wake notifications use the workspace center.
- Rejected/unconfirmed updates keep the old current image URL retained, including
  repeated failures and failed cleanup/rollback writes. The index separately
  retains the confirmed active URL; candidates cannot advance it until desktop
  confirmation. Cache IO failures record a failed attempt without hiding the
  original error behind a second cleanup failure.
- Cache role targets must exist as regular non-symlink files before any pruning;
  invalid targets fail closed without removing recoverable images.
- A legacy fixed-name entry (`current.*` / `previous.*`) that is a symlink or a
  directory instead of a regular file is now a hard error: nothing is migrated
  and nothing is pruned around it, so the image such an entry points at can no
  longer be deleted by the migration.
- A failure while writing the failure record no longer replaces the real error:
  the write is retried once carrying the original reason, which is kept in both
  the reported detail and the persisted `last_attempt`.
- Native resolve/apply callbacks take the exact configured updater flock for
  each event, not for the resident lifetime; waiting callbacks resolve afresh.
- Ordinary same-day desktop drift is repaired offline with bounded confirmation,
  without resolving or downloading the source.
- The source release includes the Swift helper, build script, upgrade guide and
  test fixtures. Release-archive acceptance checks these files before publishing.

### Upgrade / verification
- Rebuild and install the Swift helper and restart the resident watcher along
  with upgrading Python; the previous helper lacks the new `watch-cache` command.
- Path-caching desktop model, migration, pruning, failure and adapter tests run
  offline. Swift source assertions are **not** compilation, AppKit execution or
  visual proof. This change still needs macOS compilation and real-device checks.

## [0.1.6] — 2026-10-11

**Critical: the daily schedule never ran, on either platform.**

### Fixed
- The generated scheduler entry passed `--config` **after** the verb
  (`paperdrop run --config X`), but it is a global option, so argparse rejected
  it: the job exited 2 on every fire on both macOS (LaunchAgent) and Linux
  (systemd unit). It also failed before writing anything to PaperDrop's own log
  or state, so the schedule looked like it was simply doing nothing.
  The option now precedes the verb in both the plist and the unit file.

### Added
- The test suite now **executes** the generated LaunchAgent `ProgramArguments` as
  a subprocess, so argument order and parseability are covered rather than mere
  presence; the systemd `ExecStart=` order is asserted too.

## [0.1.5] — 2026-10-11

### Added
- **A hard ceiling on everything PaperDrop can write to disk**: about 5 MB in
  total by default. A bug that logs in a loop can no longer fill a disk.
  `log.max_bytes` is now 1 MB (was 256 KB) and `log.keep` stays 2, so the
  rotating log tops out at 3 MB. On macOS the four files launchd writes for the
  scheduled runs are capped at 1 MB each — launchd never rotates them, so
  PaperDrop trims the oldest half off whenever one goes over, at every entry
  point, including the resident watcher.

### Fixed
- The "no supported desktop" message named a hardcoded `v0.1.0` no matter what
  was running; it now reports the running version.
- Rebuilding the logger no longer leaves the previous log file open.

### Fixed
- The "no supported desktop" error message named a stale version (`v0.1.0`) from
  a hardcoded string. It now reports the version that is actually running, and a
  test pins it there.

## [0.1.4] — 2026-10-11

### Added
- **Every run now leaves a trace**, so "is my schedule firing?" has an answer.
  A run that finds today's image already in place used to touch nothing on disk,
  which made the question impossible to answer without reading a log file.
  `paperdrop status` prints `last check:` — the most recent run that had nothing
  to do. `last ok` keeps its stricter meaning: the last time the wallpaper
  actually changed.

## [0.1.3] — 2026-10-11

### Changed
- Default `schedule.daily_time` is now `07:35` (was `05:05`) — the author's own
  preference for both platforms. Anyone who wants a different time sets it in
  their config; a config that omits `schedule` now picks this up.
- README and the macOS install guide record the first real-hardware results:
  dual-screen fill, every desktop space updating, external-display reconnection,
  sleep/wake, and no Gatekeeper prompt for the locally built helper were all
  confirmed on one machine (MacBook Air M5, macOS 27.0.1). The scheduled run
  itself is still unverified, and that stays marked as such.

## [0.1.2] — 2026-10-11

Found by running PaperDrop on a real Mac for the first time. Still a
pre-release: most device behaviour remains unverified.

### Fixed
- **A successful apply was reported as a failure** when the desktop took a
  moment to report the new wallpaper. macOS does this: it accepts the change and
  keeps answering with the old file for a moment. The confirmation now re-reads
  the desktop state `apply.confirm_attempts` times, `apply.confirm_delay_seconds`
  apart (5 x 0.8 s by default) before giving up.
- Changing `source.url` is no longer masked by the same-day shortcut; it takes
  effect on the next `paperdrop run`.
- `paperdrop run --check` really never downloads now, as documented.
- A missing config file prints the two commands that create one, instead of
  pointing at a file that does not exist yet.
- `macos/build.sh` is executable in git, and the docs use
  `bash build.sh --install`, which survives a source tarball losing the bit.
- Xfce adapter: the `xfconf-query` and `systemctl` paths are injectable rather
  than looked up on every call, so a lookup failure can no longer mask a session
  problem.

### Added
- **macOS sleep handling.** launchd does not fire a calendar trigger while the
  Mac is asleep, so the daily agent also carries a periodic catch-up
  (`schedule.catch_up_interval_minutes`, 60 minutes by default; `0` disables it).
  Those runs are nearly free — with today already done there is no download and
  no re-apply. `paperdrop status` now reports the schedule.
- Off-device tests for the platform artifacts: the LaunchAgent plists (daily
  trigger, login, catch-up interval, Aqua session), the systemd unit and timer
  text, Xfce property discovery across monitors and workspaces, style
  preservation, and the enable/disable flows — all through fake command runners.
  The suite is now 120 tests.
- `paperdrop status` prints the source that the last success came from, and
  flags it when it no longer matches the configured source.
- Troubleshooting entries for `pipx: command not found` after `pipx ensurepath`,
  for macOS systems with only the Command Line Tools Python 3.9 (supported), and
  for the desktop-state confirmation above.

### Changed
- When the configured source changes but resolves to the same image (the same
  wallpaper published to two hosts), the run says so instead of a bare
  "already up to date".
- README is bilingual: English first, Chinese below.

## [0.1.1] — 2026-10-11

Two behaviour fixes found while setting PaperDrop up on a real Mac, plus the
documentation that came out of it. Still a pre-release: device behaviour on
real hardware is not verified yet.

### Fixed
- Changing `source.url` is no longer masked by the same-day shortcut. The
  "already succeeded today" check is now keyed on the source as well, so
  pointing PaperDrop at a different source takes effect on the next `run`
  instead of silently reporting "already up to date".
- `paperdrop run --check` now really never downloads, matching what the README
  has always claimed. Previously a missing or changed cached image made it fall
  through to a full update; it now reports that a full run is needed.
- `macos/build.sh` is recorded as executable in git, and the documentation uses
  `bash build.sh --install`, which works even when a source tarball loses the
  executable bit.

### Added
- `paperdrop status` prints the source recorded with the last success, and says
  so when it no longer matches the configured one.
- Troubleshooting entries for `pipx: command not found` right after
  `pipx ensurepath`, and for macOS systems that only have the Command Line
  Tools Python 3.9 (which is supported; pip selects the last compatible
  Pillow, 11.3.x).

### Changed
- README is now bilingual: English first, with a Chinese translation below.
  (Documentation only; no code or asset change, so v0.1.0 was not re-released.)

## [0.1.0] — 2026-10-11

First release. Scope deliberately small: one image a day, two platforms.

Published as a **pre-release**: the shared core is finished and exercised, but
the platform-specific behaviour on real hardware has not been verified yet.

### Added
- Manifest mode: read a JSON manifest that carries `image_url` plus `sha256`,
  verify the download against it, and skip the download entirely when the
  cached image already matches.
- Image mode: accept a plain always-updated image URL. Explicit opt-in, logged
  as a weak guarantee on every run, because there is no manifest to prove that
  the bytes match what the publisher intended.
- Refusal to treat a repository or directory page as a wallpaper source.
- Verification before publication: declared size, SHA-256, full decode, pixel
  budget, and the configured minimum resolution.
- Cache holding the current and the previous image, published atomically; a
  failed download or check never replaces the working wallpaper.
- Same-day idempotence: once today's run succeeded, a repeated run only checks
  the desktop state and repairs it from the cache without touching the network.
- Multi-screen support: one image on every screen, each scaled to fill without
  stretching and without spanning screens.
- `paperdrop run | update | status | install | uninstall | pause | resume |
  doctor | apply-cached | watch`.
- macOS adapter: a small AppKit helper plus user-level LaunchAgents (daily run,
  login catch-up, resident screen-change watcher).
- Xfce adapter: `xfconf-query` against dynamically discovered backdrop
  properties, with a systemd `--user` timer using `Persistent=true` for missed
  runs.
- Single-instance lock, bounded retries with backoff, rotating log.

### Notes
- No token, no credential, no repository cloning, no gallery synchronisation.
  The client only reads the public source the user configured.
- macOS: dual-screen fill, Spaces behaviour, external-display reconnection and
  wake-from-sleep have **not** been verified on real hardware yet. See the
  verification table in the README.
- Linux: verified against a real Xfce desktop only after the acceptance
  checklist in `docs/` has been run; the property paths are discovered, not
  hardcoded.
- Unknown platform behaviour is documented as unverified rather than assumed.
