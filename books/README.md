# books

Host-side tools that build a **static OPDS catalog of AZW3s** for the
[ksync](https://github.com/qingshan/ksync) Kindle app.

Requires Python 3.9+ and, for conversion, Calibre's `ebook-convert` on PATH.

## Local directory

Each immediate subdirectory of `--dir` becomes an OPDS section containing all
files below it. Files directly in `--dir` are listed on the root feed. Hrefs
are relative, so the tree can sit on any static web server.

```sh
just books-opds --dir ~/books
just books-opds --dir ~/books --convert   # epub, html, and other ebooks → sibling .azw3 first
```

Feeds are written into `--dir` itself; pass `--out` to copy the books and
write the feeds elsewhere.

## Readeck

Unread bookmarks → one AZW3 per article under `books/out/Readeck/` → OPDS
at `books/out/opds.xml`. Files are named `<title>_<bookmark ID>.azw3`. Synced
IDs are remembered in
`books/out/.readeck-state.json`.

```sh
export READECK_TOKEN=…          # Profile → API Tokens, read/write
just books-readeck              # fetch, convert, write OPDS, archive in Readeck
just books-readeck --limit 10 --dry-run
```

The recipe always passes `--archive-after-sync`, so synced articles are
archived in Readeck. To leave them unread, run `python3 books/readeck.py`
directly. `--dry-run` skips conversion, archiving, and the state file, but
still fetches articles and rewrites the feeds.

`books/out/` is gitignored.

## Publish

Serve the output directory from any web server and add
`https://<host>/<path>/opds.xml` in the ksync WAF.
