# Chefai

Self-hosted recipe collection + shopping list web app. Modern, mobile-first,
installable on Android as a PWA. Python + Flask + SQLite, no external databases.

## Features

- Browse recipes with **categories** (Meat-based, Chicken, Fish, Vegetarian, Vegan — add your own)
- **Search** by name or ingredient; **sort** by A–Z, newest, quickest, or category; filter by category chip
- **Add / edit / delete** recipes with per-ingredient quantity, unit, and optional flag
- **Recipe photos**: upload a picture (from your phone's gallery or camera) when creating/editing a recipe; shown on the detail page and as a card thumbnail
- **Add a recipe's ingredients to the shopping list** in one tap
- **Shopping list**: tick items off, merge duplicates, add manual items, clear checked / all
- **PWA**: Android Chrome → *Add to Home screen* gives a full-screen app that works offline once cached
- **URL import**: paste a recipe link on the Add page to auto-fill title, ingredients, times, method, and photo (falls back to a generic dish image). Imperial measures (lb, oz, cups, tbsp, tsp, pints, etc.) are converted to metric (g/kg, ml/l) automatically.
- **Shared password**: set `RECIPES_PASSWORD` and every page/API requires sign-in (long-lived cookie per device)
- **Print**: a 🖨 Print button on each recipe and on the shopping list produces a tidy light-themed page headed with the app logo and "Chefai"
- Dark orange theme to match the desktop; responsive for phones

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
  Set to `0` in `~/.local/share/recipes-server/.env` and restart to keep the
  original units. Weights (oz/lb) become g/kg; volumes (cups/tbsp/tsp/pints/
  quarts/gallons) become ml/l; counts (cans, cloves, slices) are unchanged.

## Layout

```
app.py            flask app + SQLite schema + seed data
templates/        base, index, detail, add/edit form, shopping, manifest, sw
static/           style.css, app.js, form.js, icons/
setup.sh          one-shot installer for a home server (systemd user service)
```