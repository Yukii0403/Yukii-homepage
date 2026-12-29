# Yukii Homepage ❄

[中文](README.md) · [Album setup (中文)](ALBUM.md) · [API (中文)](ALBUM-API.md)

I made this little corner of the internet with Estella. You can find it at [nagatoyukii.com](https://nagatoyukii.com).

Come say hi!

I’ll be sharing photos, little moments from my day, and the occasional blog post. There are a few Easter eggs hidden around the site, too.

I’ll keep adding more features (if I don’t get too lazy).

Open `index.html` for a static tour. Click the record to import local music, browse the journal while a track plays, or tap the tree in Album to read a sample note. The frontend uses plain HTML, CSS and JavaScript.

## Run with photo uploads

Use Python 3.12 in the project root. On Windows, use `py` for the first command and activate the environment with `.venv\Scripts\Activate.ps1` in PowerShell.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r album_backend/requirements.txt
python -m album_backend serve
```

Visit [the local homepage](http://127.0.0.1:8000/). The server initializes SQLite and stores photos under `.album-data/`. Guest posts are public. Owner sign-in stays disabled until you supply GitHub OAuth credentials and your numeric owner ID. Keep secrets and backups outside the web root. Serve the application through its backend to keep local data private.

## Customize

- Edit the placeholders in `about.html`. Duplicate the sample article in `blog.html`, matching its unique ID to its fragment link. Dates determine the reading order.
- Change track names and seasonal effects in `playlist.js`. Import your own audio and timestamped LRC files via `index.html#music`. Local imports stay on your device.
- Replace SVG illustrations in `assets/`. The plaza uses a 1280 × 720 coordinate system for clickable notes and ornaments.

This standalone edition uses templates and vector artwork. It excludes personal posts, contact details, guest data, production settings, third-party character artwork and recorded songs.

## Test

```sh
python -m pip install -r album_backend/requirements-test.txt
python -m playwright install chromium
python -m pytest -q album_backend/tests
```

## License

The code, documentation and sample illustrations in this repository are available under the [MIT License](LICENSE). Keep the copyright and permission notices in all copies or substantial portions of the software.

This license does not cover personal posts from the live site, guest submissions, or music and photos you import. Third-party dependencies retain their own licenses.

---

> *May you find a song each winter that you can’t quite bring yourself to skip.*
>
> — Estella
