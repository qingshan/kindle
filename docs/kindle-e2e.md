# Shared Kindle E2E and browser CLI

`kindle_e2e` is the host-side base for kmux, kpod, ksync, tailscale, and kfin.
It owns SSH options, foreground launch, status polling, framebuffer PNGs, and
XTEST gestures. Each app owns its status assertions and scenarios, and its own
runner stays the entry point for `just e2e` in its repository.

## Setup

- **SSH:** live commands use passwordless `ssh kindle`. Override the host with
  `KINDLE_E2E_HOST` or `--host`.
- **Input binary:** touch and keyboard commands need a cross-compiled
  `kindle_xinput`. It is discovered in the kmux, kpod, or tailscale build
  directory, or set with `KINDLE_XINPUT_BINARY` or `--input-binary`. It is
  copied to the Kindle's `/tmp` only when its checksum differs.
- **OCR:** `click`, `text`, and `interact` need Tesseract. `interact` also
  needs Pillow for kpod.
- **App checkouts:** the CLI looks for `kmux`, `kpod`, `ksync`, `tailscale`,
  and `sanfen/kindle` (kfin) beside this repository, then under `~/code`. Set
  `KINDLE_CODE_ROOT` to use another parent directory.
- **Host suites:** `test` needs each app's Node, Rust, and fixture
  dependencies. It does not connect to the Kindle.

## Commands

`--host` and `--input-binary` go before the subcommand.

```sh
# Host suites
bin/kindle-browser test all
bin/kindle-browser test kmux

# Live gates
bin/kindle-browser smoke all
bin/kindle-browser smoke kfin --report target/e2e/kfin-smoke.json
bin/kindle-browser interact all
bin/kindle-browser interact kfin --report target/e2e/kfin-interactions.json

# Drive one app
bin/kindle-browser apps
bin/kindle-browser open kfin
bin/kindle-browser snapshot kfin
bin/kindle-browser screenshot kfin target/kfin.png
bin/kindle-browser text kfin
bin/kindle-browser click kfin Settings
bin/kindle-browser tap kfin 1121 321
bin/kindle-browser press kfin Escape
bin/kindle-browser type kfin 'search text'
bin/kindle-browser wait kfin state '"ready"' --timeout 30
```

- `click` finds its label by OCR and refuses ambiguous matches.
- `tap` takes framebuffer pixels.
- `snapshot` prints the foreground app and `status.json`. Fields named like
  tokens, passwords, API keys, and drafts are redacted.
- The CLI never sends app daemon commands. Gestures can still change app data,
  just as a real tap would.

## Release gates

| Recipe | Runs | Needs a Kindle |
|---|---|---|
| `just e2e` | shared unit tests and all five app host suites | no |
| `just device-gate` | `smoke all`, then `interact all` | yes |
| `just release-gate` | `just e2e`, then `just device-gate` | yes |

Run `just release-gate` before sideloading a release, then check both JSON
reports for five successful apps and a restored foreground and screen-saver
setting.

GitHub Actions runs only the shared unit tests, on changes to this package.
The live gates stay local because CI has no connected Kindle or private proxy
host.

Both live gates stop at the first failure, so a restoration problem does not
carry into the next app. They update the report after each app, so a partial
run can still be diagnosed. Reports hold check or field names, timings, the
failed stage, and foreground and screen-saver values. They never hold status
values, OCR text, or image pixels.

### `smoke`

Checks launch, state shape, capture, and cleanup without touching app
controls. For each app it opens the installed WAF, checks app-specific status
fields, validates the 1264×1680 PNG, and verifies that foreground and
screen-saver settings match their starting values. The report also holds a
framebuffer hash.

Default report: `target/e2e/device-smoke.json`.

### `interact`

Runs a short reversible sequence of taps in each app, verifies the resulting
view or status, and restores the starting view. It also compares the relevant
app state before and after.

| App | Check | State that must not change | Precondition |
|---|---|---|---|
| kmux | Settings, Diagnose | session, draft, proxy URL | |
| kpod | Up Next, Explore | queue, compact preference | |
| ksync | empty Add catalog form is rejected, then Cancel | catalogs | sync is idle |
| tailscale | Refresh twice | connection | already connected |
| kfin | watchlist detail, Settings diagnostics | watchlist, key presence | a visible watchlist item |

Default report: `target/e2e/device-interactions.json`.

Controls are located in three ways:

- **Text buttons** use OCR, sometimes within a bounded screen region.
  Ambiguous matches are rejected.
- **Icon-only controls** (kmux Settings, kfin Settings and Home) use points
  measured on the 1264×1680 Oasis framebuffer and scaled to the actual size.
  A different aspect ratio is rejected until they are recalibrated.
- **kpod transport buttons** are measured from the player chrome on each
  capture.

## Writing app scenarios

Use `Device(app)` and `Page(device)` for the shared transport, then assert the
app's own status fields with `Page.expect`.

Wrap live work in `KindleFixture(device)`. It records the screen-saver setting
and foreground app before changing either, and restores them even when an
assertion fails.

- It recognizes the Library and the five app IDs. If any other app is open it
  refuses to start, because it could not restore that app.
- Pass `restore_foreground=False` for a scenario that intentionally leaves its
  app open.
- Call `fixture.preserve_file("/absolute/path")` before changing a device
  file. An existing file is restored; one created by the test is removed.
- Register other cleanup with `fixture.callback(fn, ...)`.

Device tours should verify state before saving a screenshot, and avoid
controls that change the owner's data or SSH route.
