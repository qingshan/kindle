# Qingshan's Kindle Repo

Personal [kpm](https://github.com/KindleModding/KPM) package catalog for
jailbroken Kindles, published to https://kindle.qingshan.dev/repo/.

Layout follows
[kpm-repository-template](https://github.com/KindleModding/kpm-repository-template)
(manifest v2, as used by current KPM and the official KMC repo).

Add this repo in kpm with:

```
;kpm add-repo https://kindle.qingshan.dev/repo/manifest.v2.json
```

then `;kpm install <package>`.

## Maintainers

The catalog neither builds nor hosts packages. To publish an app version:

1. Attach its `.kpkg` to a GitHub Release in the app's own repository.
2. Record the absolute artifact URL and version in `manifest.v2.json`.
3. Push to `main`.

Do not use `tools/kpm-helper.py repo add` for this: it copies the `.kpkg` into
the gitignored `repo/packages/` and records a relative URL, which is never
deployed.

The push builds `index.html` and deploys it with `manifest.v2.json` under
`/repo/`, which keeps the add-repo URL stable. From the git root:

```sh
just build               # regenerate repo/index.html from manifest.v2.json
just verify              # https://kindle.qingshan.dev/repo/manifest.v2.json
```

### Custom domain

Pages deployments from GitHub Actions ignore a `CNAME` file. To set the
domain up from scratch, after the first successful workflow run:

1. Repo **Settings → Pages → Custom domain**: `kindle.qingshan.dev`, Save.
   Do this **before** changing DNS.
2. In Cloudflare DNS for `qingshan.dev`, set (proxy status **DNS only**):

   | Type | Name | Value |
   |---|---|---|
   | `CNAME` | `kindle` | `qingshan.github.io.` |

   Point at `qingshan.github.io`, not `qingshan.github.io/kindle`.
3. Wait for DNS and for GitHub to issue the certificate, then enable
   **Enforce HTTPS**.
