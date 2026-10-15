# Shared Kindle E2E and browser CLI

`kindle_e2e` is the host-side base for kmux, kpod, ksync, tailscale, and kfin.
It owns SSH options, foreground launch, status polling, framebuffer PNGs, and
XTEST gestures. Each app owns its status assertions and scenarios. The existing
app runners remain the entry points for `just e2e` in their repositories.

From this repository:

```sh
python3 -m kindle_e2e test all
python3 -m kindle_e2e test kmux
bin/kindle-browser smoke all
bin/kindle-browser smoke kfin --report target/e2e/kfin-smoke.json
bin/kindle-browser interact all
bin/kindle-browser interact kfin --report target/e2e/kfin-interactions.json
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
just e2e
just device-gate
just release-gate
```

`click` requires Tesseract OCR and refuses ambiguous labels. `tap` takes
framebuffer pixels. `snapshot` reports the foreground app and `status.json`;
fields named like tokens, passwords, API keys, and drafts are redacted. The CLI never
sends app daemon commands, so it cannot silently change app data. A scenario
can call `Page.expect` to assert app-specific state after a real tap.

`smoke` is the live, read-only device gate. For each selected app it opens the
installed WAF, checks app-specific status fields, validates the 1264×1680 PNG,
and verifies that foreground and screen-saver settings match the values seen
before the run. It writes `target/e2e/device-smoke.json` by default, updating
the report after each app so partial runs remain inspectable. The report stores
field names, a framebuffer hash, timings, and pass/fail stage; it stores no
status values or image pixels. It stops after a failure so a restoration
problem does not carry into the next app.
The app-specific tours remain responsible for checking visible controls and
transitions; the smoke gate checks launch, state shape, capture, and cleanup.

`interact` is the live control gate. It makes one reversible gesture in each
installed WAF, verifies the resulting view or status, restores the starting
view, and checks that foreground and screen-saver settings return to their
original values. The five checks are: kmux Settings and Diagnose, kpod Up Next
and Explore, ksync empty Add catalog validation followed by Cancel, two
Tailscale Refreshes, and kfin watchlist detail plus Settings diagnostics. They also
compare the relevant session, queue, catalog, connection, or watchlist state
before and after. The command stops at the first failure and writes
`target/e2e/device-interactions.json` by default, including partial results.
The report contains check names, timings, stages, and restoration results;
it contains no screenshot pixels, OCR text, or status values. This gate uses
Tesseract OCR for visible labels and Pillow for kpod control geometry. It
requires the apps to be installed and Tailscale to be connected; ksync must
be idle, and kfin needs a visible watchlist item for its detail check. The
measured touch coordinates target a 1264×1680 Oasis framebuffer.
OCR selectors locate text buttons, optionally in bounded screen regions, and reject
ambiguous matches. Icon-only Settings and Home controls use named reference
points scaled to the framebuffer size; a different aspect ratio is rejected
until those points are recalibrated. Kpod's Up Next button is measured from the
player chrome on each capture.

The live commands use passwordless `ssh kindle`; set `KINDLE_E2E_HOST` or pass
`--host`. Touch and keyboard commands need a cross-compiled `kindle_xinput`
binary, discovered in the sibling app build directories or supplied with
`KINDLE_XINPUT_BINARY` / `--input-binary`. The binary is copied to `/tmp` only
when its checksum differs. Host suites need their existing Node, Rust, and
fixture dependencies; `test` itself does not connect to the Kindle.
For an installed CLI outside this checkout, set `KINDLE_CODE_ROOT` to the
directory containing the five sibling app repositories.

To add an app scenario, use `Device(app)` and `Page(device)` for the shared
transport, then assert the app's own status fields. Wrap live work in
`KindleFixture(device)`: it records the screen-saver setting and foreground
app before changing either, then restores them even when an assertion fails.
It recognizes the Library and the five app IDs. If an unrelated app is open,
it refuses to start rather than leaving that app without a restoration path.
Use `fixture.preserve_file("/absolute/path")` before changing a temporary
device file, and `fixture.callback(fn, ...)` for app-specific configuration or
host fixture cleanup. Both existing files and files created by the test are
restored appropriately. For a scenario that intentionally keeps its app open,
pass `restore_foreground=False`.

Real device tours should verify state before saving a screenshot and avoid
controls that change the owner's data or SSH route.

## Gates

The shared base unit suite runs automatically on changes to this package in
GitHub Actions. App repositories with CI run their own host tests; kmux now
has a host Rust/WAF workflow. On a
development host with all five sibling repositories and their fixture
dependencies, `just e2e` runs the shared tests and all app host suites. Before
sideloading a release, run `just release-gate`: it requires the host suites,
then `smoke all` and `interact all` against the installed device. The live
gate is kept local because CI has no connected Kindle or private proxy host.
Check both JSON reports for five successful apps and a restored foreground
and screen-saver setting. A stopped run leaves a partial report for diagnosis.
