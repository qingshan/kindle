# Qingshan's Kindle apps

Apps for a jailbroken Kindle: sync your books, play podcasts, use a remote
terminal, and join your Tailscale network. Install them on the Kindle with
[KPM](https://github.com/KindleModding/KPM), the Kindle package manager.

| App | What it does | You also need |
|---|---|---|
| [**ksync**](https://github.com/qingshan/ksync) | Downloads books from OPDS catalogs into your Kindle Library, grouped into collections | An OPDS catalog URL ([make your own](#make-a-book-catalog-for-ksync)) |
| [**kpod**](https://github.com/qingshan/kpod) | Plays podcasts over Bluetooth, with a transcript that follows along | A paired Bluetooth speaker or headphones, and an OPML file of your subscriptions |
| [**kmux**](https://github.com/qingshan/kmux) | Shows and controls remote terminal sessions, such as tmux | A server running `kmux-proxy` |
| [**tailscale**](https://github.com/qingshan/tailscale) | Connects the Kindle to your tailnet, with SSH access to the Kindle | A Tailscale account and auth key |

Each app's page has a demo recorded on a real Kindle and a full setup guide.

## Will it work on my Kindle?

You need a **jailbroken** Kindle with KPM installed and Wi-Fi. The packages are
built for the `kindlehf` platform and tested only on a **Kindle Oasis 10th
generation** with firmware 5.16.x and KPM 0.2.x. Other models are untested, and
the screens are designed for the Oasis display.

## Install

1. In the Kindle's search bar, add this catalog. You only need to do this once:

   ```text
   ;kpm add-repo https://kindle.qingshan.dev/repo/manifest.v2.json
   ```

2. Install an app by name: `ksync`, `kpod`, `kmux`, or `tailscale`.

   ```text
   ;kpm install ksync
   ```

3. Open the app from the Kindle Home screen and follow the setup guide on its
   page, linked above.

You can browse the current packages at
[kindle.qingshan.dev/repo](https://kindle.qingshan.dev/repo/).

## Make a book catalog for ksync

If you don't have an OPDS catalog, you can build one on your computer from a
folder of ebooks. You need Python 3.9+, [just](https://just.systems/), and
[Calibre](https://calibre-ebook.com/) to convert formats such as EPUB.

```sh
git clone https://github.com/qingshan/kindle.git
cd kindle
just books-opds --dir ~/books --convert
```

Put the folder on any web server your Kindle can reach, then add the address of
its `opds.xml` in ksync. The [books guide](books/README.md) has the details,
including how to turn saved [Readeck](https://readeck.org/) articles into
Kindle books.

## Get help

For a problem with one app, open an issue in that app's repository. For the
catalog or the book tools,
[open an issue here](https://github.com/qingshan/kindle/issues).

## For developers

This repository holds the package catalog and tools that run on your computer.
App source code is in the app repositories.

- [Publish a package](repo/README.md) — catalog format, deployment, and domain setup.
- [Test on a Kindle](docs/kindle-e2e.md) — the shared E2E CLI and release checks.

Run `just` to list all commands.

## License

MIT licensed. See [LICENSE](LICENSE).
