# Chefai

Self-hosted recipe collection + shopping list web app. Modern, mobile-first,
installable on Android as a PWA. Python + Flask + SQLite, no external databases.

## Features

- Browse recipes with **categories** (Meat-based, Chicken, Fish, Vegetarian, Vegan — add your own)
- **Search** by name or ingredient; **sort** by A–Z, newest, quickest, or category; filter by category chip
- **Add / edit / delete** recipes with per-ingredient quantity, unit, and optional flag
- **Ingredient sections**: ingredients can sit under headings ("For the sauce", "Icing") — imported automatically from the source page when it has them, and editable with **+ Add section**
- **Recipe notes**: a notes/tips block is imported from the source page and shown under **Notes**; editable on the recipe form
- **Kitchen fractions**: amounts read as `1 3/4 cups`, `1/2 tsp`, `2/3 cup` rather than decimals, on both the recipe page and the shopping list
- **Recipe photos**: upload a picture (from your phone's gallery or camera) when creating/editing a recipe; shown on the detail page and as a card thumbnail
- **Add a recipe's ingredients to the shopping list** in one tap
- **Shopping list**: tick items off, merge duplicates, add manual items, clear checked / all
- **Supermarket layouts**: give each store its own aisle order, so the list groups items the way
  you actually walk that shop (per-device; edited on the **Supermarket** page)
- **PWA**: Android Chrome → *Add to Home screen* gives a full-screen app that works offline once cached
- **URL import**: paste a recipe link on the Add page to auto-fill title, ingredients (with their section headings), times, method, notes, and photo (falls back to a generic dish image). Imperial measures are converted to metric (lb/oz → g/kg, pints/quarts/gallons → ml/l) automatically — but tablespoons, teaspoons and cups are kept exactly as written, because "2 tbsp" is more use in a shop than "30 ml".
- **Shared password**: set `RECIPES_PASSWORD` and every page/API requires sign-in (long-lived cookie per device)
- **Print**: a 🖨 Print button on each recipe and on the shopping list produces a tidy light-themed page headed with the app logo and "Chefai"
- Dark purple-accented theme by default (orange, blue, green and rose selectable in Settings); responsive for phones

## Run locally (this PC, quick test)

```bash
cd ~/recipes-server
venv/bin/python app.py          # http://0.0.0.0:5000
venv/bin/python -m waitress --host=0.0.0.0 --port=5000 app:app   # production-ish
```

Data lives in `recipes.db` (reset: delete it and restart — seeds 6 demo recipes + categories).

## Install on the home server

1. Get the code onto the server (from this PC, no sudo needed):

   ```bash
   rsync -av --exclude venv --exclude recipes.db ~/recipes-server/ <server-ip>:~/
   ```

2. On the server, as your normal user:

   ```bash
   cd ~/recipes-server && bash setup.sh
   ```

   This creates a venv, installs the dependencies, copies files to
   `~/.local/share/recipes-server`, generates a **shared password** into
   `~/.local/share/recipes-server/.env`, and registers a **systemd user
   service** that auto-starts at boot (enables linger). The password is
   printed at the end of the run.

3. Management:

   ```bash
   systemctl --user status recipes-server
   journalctl --user -u recipes-server -f
   # to change port: RECIPES_PORT=8000 bash setup.sh
   ```

4. Change the password: edit `~/.local/share/recipes-server/.env`, then
   `systemctl --user restart recipes-server`. Set `RECIPES_PASSWORD=` (empty)
   to disable the login entirely. Re-running `setup.sh` keeps the existing
   password.

## Reach it from Android

- Same Wi-Fi: open `http://<server-ip>:5000` in Chrome, then
  **⋮ → Add to Home screen** → *Install*. It appears as an app.
- From anywhere (no VPN app needed): enable Tailscale **Funnel** on the server:
  `tailscale funnel --bg 5000`, then open
  `https://<host>.<tailnet>.ts.net` from any device — HTTPS, and the PWA
  installs properly. Requires HTTPS certs enabled in the tailnet.
- Or via the tailnet only: `tailscale serve --bg 5000` and open the same
  `ts.net` URL with the Tailscale app connected (private, not public).

## Security note

The app has a **shared-password login** (`RECIPES_PASSWORD`, stored in
`~/.local/share/recipes-server/.env`). On a LAN/tailnet it's optional; if you
expose it on the public internet via Funnel, keep the password set (and pick a
strong one). Set it empty to disable auth.

## Import options

- `IMPORT_METRIC` (default `1`): convert imported imperial measures to metric.
  Set to `0` in `~/.local/share/recipes-server/.env` and restart to keep every
  original unit. Weights (oz/lb) become g/kg; larger volumes (fl oz, pints,
  quarts, gallons) become ml/l; counts (cans, cloves, slices) are unchanged.
- `IMPORT_KEEP_IMPERIAL` (default `tbsp,tsp,cup`): units left **as written** on
  import. Spoons and cups are deliberately not converted — "2 tbsp" / "1 cup"
  are easier to use than "30 ml" / "237 ml", and they read the same in both
  measuring systems. Set it empty (`IMPORT_KEEP_IMPERIAL=`) to convert
  everything, or narrow it to e.g. `cup`. The same rule applies on the shopping
  list and recipe pages, so amounts aren't re-converted for display.

## Layout

```
app.py            flask app + SQLite schema + seed data
templates/        base, index, detail, add/edit form, shopping, manifest, sw
static/           style.css, app.js, form.js, icons/
setup.sh          one-shot installer for a home server (systemd user service)
requirements.txt  python dependencies (also used by CI)
scripts/release.sh  bump version + commit + tag + push
tests/            smoke tests (run with pytest)
.github/workflows/ci.yml  runs py_compile + pytest on every push
```

## Development & versioning

- Install deps: `pip install -r requirements.txt` (plus `pytest`).
- Tests: `pytest -q` (uses a throwaway SQLite DB; auth is "test-pass").
- Release: `bash scripts/release.sh` — bumps the version in `app.py`,
  commits, tags `vX.Y.Z` and pushes. CI runs automatically on every push.
- Runtime data (`recipes.db`, `uploads/`, `.env`, `.secret`) is git-ignored.

## Open source

Chefai is free and open-source software, released under the
[GNU Affero General Public License v3.0](LICENSE) (AGPL-3.0). You are free to
use, study, share and improve it. If you run a modified version as a network
service, the AGPL asks you to make your modified source available to its users
too. No adverts, no tracking, no paywalls.

Source code: <https://github.com/BrenMorgan/chefai>
