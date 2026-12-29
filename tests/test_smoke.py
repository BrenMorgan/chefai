import os
import re
import tempfile
from pathlib import Path
from urllib.parse import unquote

import pytest

os.environ["RECIPES_DB"] = tempfile.mktemp(suffix=".db")
os.environ["RECIPES_PASSWORD"] = "test-pass"
os.environ["RECIPES_SECRET"] = "test-secret"
os.environ["IMPORT_METRIC"] = "1"

import app as appmod  # noqa: E402


@pytest.fixture()
def client():
    appmod.app.config["TESTING"] = True
    with appmod.app.test_client() as c:
        yield c


def login(client):
    return client.post("/login", data={"password": "test-pass"})


def test_auth_required(client):
    # Visitors see a public landing page, but app data and pages stay gated.
    landing = client.get("/")
    assert landing.status_code == 200
    html = landing.get_data(as_text=True)
    assert "Create account" in html or "Sign in" in html
    # Landing is a showcase of the app's features and explains installing it as an app.
    assert "browser" in html.lower()
    assert "Add to Home Screen" in html
    assert "Install Chefai" in html
    assert "meal planner" in html.lower()
    assert "Free and open source, with no adverts." in html
    assert "https://github.com/BrenMorgan/chefai" in html
    assert "Get started free" not in html
    assert "manifest.webmanifest" in html
    # The landing hero shows the chef mascot medallion with its face visible.
    assert "landing-mascot" in html
    assert "chefai-chef.jpg" in html
    assert client.get("/static/img/chefai-chef.jpg").status_code == 200
    # The brand uses the clean chef-hat emblem and a stronger wordmark;
    # the chef mascot illustration stays as the hero medallion.
    assert "chefai-emblem.svg" in html
    assert "landing-wordmark" in html
    assert "icons/chefai-192.png" in html
    assert client.get("/static/img/chefai-emblem.svg").status_code == 200
    assert client.get("/static/icons/chefai-192.png").status_code == 200
    assert client.get("/static/icons/chefai-512.png").status_code == 200
    assert client.get("/static/icons/chefai-512-maskable.png").status_code == 200
    assert client.get("/api/recipes").status_code == 401
    assert client.get("/settings").status_code == 302
    assert client.get("/static/style.css").status_code == 200


def test_login_and_recipe_flow(client):
    assert login(client).status_code == 302
    recs = client.get("/api/recipes").get_json()
    assert isinstance(recs, list) and len(recs) >= 6
    page = client.get(f"/recipe/{recs[0]['id']}")
    assert page.status_code == 200


def test_shopping_flow(client):
    login(client)
    r = client.post("/api/shopping/add", json={"name": "milk", "qty": 1, "unit": "l"})
    assert r.get_json()["ok"] is True
    items = client.get("/api/shopping").get_json()
    milk = [i for i in items if i["name"] == "milk"]
    assert milk and milk[0]["category"] == "Dairy"
    r = client.post("/api/shopping/delete", json={"ids": [milk[0]["id"]]})
    assert r.get_json()["ok"] is True


def test_shopping_check_state(client):
    login(client)
    client.post("/api/shopping/add", json={"name": "spaghetti", "qty": 1})
    items = client.get("/api/shopping").get_json()
    sid = [i for i in items if i["name"] == "spaghetti"][0]["id"]
    r = client.post("/api/shopping/toggle", json={"ids": [sid], "checked": True})
    assert r.get_json()["ok"] is True
    items = client.get("/api/shopping").get_json()
    assert [i for i in items if i["id"] == sid][0]["checked"] == 1
    r = client.post("/api/shopping/toggle", json={"ids": [sid], "checked": False})
    assert r.get_json()["ok"] is True
    items = client.get("/api/shopping").get_json()
    assert [i for i in items if i["id"] == sid][0]["checked"] == 0


def test_shopping_price_set(client):
    login(client)
    client.post("/api/shopping/add", json={"name": "honey", "qty": 2, "price": 4.5})
    items = client.get("/api/shopping").get_json()
    hid = [i for i in items if i["name"] == "honey"][0]["id"]

    # Price is the SINGLE cost of one item; stored as-is and the row total
    # (qty × price) doubles/triples automatically.
    r = client.post("/api/shopping/price", json={"ids": [hid], "price": 6.25})
    assert r.get_json() == {"ok": True, "updated": 1}
    row = [i for i in client.get("/api/shopping").get_json() if i["id"] == hid][0]
    assert row["price"] == pytest.approx(6.25)
    assert row["qty"] * row["price"] == pytest.approx(12.5)

    r = client.post("/api/shopping/price", json={"ids": [hid], "price": None})
    assert r.get_json()["ok"] is True
    row = [i for i in client.get("/api/shopping").get_json() if i["id"] == hid][0]
    assert row["price"] is None

    r = client.post("/api/shopping/price", json={"ids": [hid]})
    assert r.status_code == 400


def test_shopping_price_auto_checks(client):
    login(client)
    client.post("/api/shopping/add", json={"name": "butter", "qty": 1})
    items = client.get("/api/shopping").get_json()
    bid = [i for i in items if i["name"] == "butter"][0]["id"]
    assert [i for i in items if i["id"] == bid][0]["checked"] == 0

    # Setting a price is a "picked up at the shelf" action → auto tick off.
    client.post("/api/shopping/price", json={"ids": [bid], "price": 5.5})
    row = [i for i in client.get("/api/shopping").get_json() if i["id"] == bid][0]
    assert row["checked"] == 1

    # Clearing the price leaves the checked state alone (still shopped).
    client.post("/api/shopping/price", json={"ids": [bid], "price": None})
    row = [i for i in client.get("/api/shopping").get_json() if i["id"] == bid][0]
    assert row["price"] is None
    assert row["checked"] == 1


def test_shopping_price_group_distribution(client):
    login(client)
    client.post("/api/shopping/add", json={"name": "flour", "qty": 2})
    client.post("/api/shopping/add", json={"name": "flour", "qty": 1})
    items = client.get("/api/shopping").get_json()
    fids = [i["id"] for i in items if i["name"] == "flour"]
    assert len(fids) == 2

    r = client.post("/api/shopping/price", json={"ids": fids, "price": 12})
    assert r.get_json()["updated"] == 2
    parts = [i for i in client.get("/api/shopping").get_json() if i["id"] in fids]
    assert parts[0]["price"] == pytest.approx(12)
    assert sum(i["price"] * (i["qty"] or 1) for i in parts) == pytest.approx(36)


def _wipe_history():
    import sqlite3
    cn = sqlite3.connect(appmod.DB_PATH)
    cn.execute("DELETE FROM shopping_history")
    cn.execute("DELETE FROM shopping_items")
    cn.commit()
    cn.close()


def test_history_clear_checked_snapshot(client):
    _wipe_history()
    login(client)
    client.post("/api/shopping/add", json={"name": "milk", "qty": 2, "unit": "l", "price": 2.5})
    client.post("/api/shopping/add", json={"name": "bread", "qty": 1, "price": None})
    items = client.get("/api/shopping").get_json()
    milk = [i for i in items if i["name"] == "milk"][0]
    bread = [i for i in items if i["name"] == "bread"][0]

    # Only priced items are recorded; unpriced rows produce no history entry.
    client.post("/api/shopping/toggle", json={"ids": [bread["id"], milk["id"]], "checked": True})
    client.post("/api/shopping/clear-checked")
    hist = client.get("/api/history").get_json()
    assert isinstance(hist, list) and len(hist) == 1
    assert hist[0]["total"] == pytest.approx(5.0)  # milk line total = price × qty
    names = [i["name"] for i in hist[0]["items"]]
    assert names == ["milk"]
    assert hist[0]["items"][0]["price"] == pytest.approx(5.0)


def test_history_clear_all_snapshot(client):
    _wipe_history()
    login(client)
    client.post("/api/shopping/add", json={"name": "beer", "qty": 1, "unit": "l", "price": 4.5})
    client.post("/api/shopping/add", json={"name": "glass", "qty": 1, "price": None})
    client.post("/api/shopping/add", json={"name": "tea", "qty": 1, "price": 0})
    client.post("/api/shopping/clear-all")
    hist = client.get("/api/history").get_json()
    assert len(hist) == 1
    assert hist[0]["total"] == pytest.approx(4.5)
    assert [i["name"] for i in hist[0]["items"]] == ["beer"]


def test_history_zero_price_only_no_row(client):
    _wipe_history()
    login(client)
    client.post("/api/shopping/add", json={"name": "freebie", "qty": 1, "price": 0})
    client.post("/api/shopping/clear-all")
    assert client.get("/api/history").get_json() == []


def test_history_clear_endpoint(client):
    _wipe_history()
    login(client)
    client.post("/api/shopping/add", json={"name": "milk", "qty": 1, "price": 3.5})
    client.post("/api/shopping/clear-all")
    assert len(client.get("/api/history").get_json()) == 1
    r = client.post("/api/history/clear")
    assert r.status_code == 200 and r.get_json()["ok"] is True
    assert client.get("/api/history").get_json() == []


def test_history_page_route(client):
    login(client)
    r = client.get("/history")
    assert r.status_code == 200
    body = r.get_data(as_text=True)
    assert "hist-prods" in body
    assert "history.js" in body


def test_spoons_and_cups_kept_imperial():
    # tablespoons, teaspoons and cups stay as written; mass/large volumes convert
    assert appmod.to_metric(2, "tbsp") == (2, "tbsp")
    assert appmod.to_metric(1.5, "teaspoons") == (1.5, "teaspoons")
    assert appmod.to_metric(1, "cup") == (1, "cup")
    assert appmod.to_metric(2, "cups") == (2, "cups")
    assert appmod.to_metric(8, "oz") == (227, "g")
    assert appmod.to_metric(2, "pints") == (946, "ml")
    assert appmod.to_metric(3, "cans") == (3, "cans")


def test_parse_and_metric():
    name, qty, unit = appmod.parse_ingredient_text("2 lbs ground beef")
    assert name == "ground beef"
    mqty, munit = appmod.to_metric(qty, unit)
    assert munit == "g" and mqty == 907
    assert appmod.infer_category("chicken stock") == "Pantry"
    assert appmod.infer_category("bacon") == "Deli & Chilled"
    assert appmod.infer_category("salmon fillet") == "Seafood"
    assert appmod.infer_category("free-range eggs") == "Eggs & bread"
    assert appmod.infer_category("whole milk") == "Dairy"
    assert appmod.infer_category("eggs") == "Eggs & bread"
    assert appmod.infer_category("canned tomatoes") == "Canned"
    assert appmod.infer_category("tinned tuna") == "Canned"
    assert appmod.infer_category("1 can of chickpeas") == "Canned"
    assert appmod.infer_category("baked beans") == "Canned"
    assert appmod.infer_category("plain flour") == "Dry goods"
    assert appmod.infer_category("basmati rice") == "Dry goods"
    assert appmod.infer_category("pasta sauce") == "Pantry"
    assert appmod.infer_category("rice vinegar") == "Pantry"
    assert appmod.infer_category("coconut milk") == "Dairy"
    assert appmod.infer_category("soy sauce") == "Pantry"
    assert appmod.infer_category("laundry detergent") == "Laundry"
    assert appmod.infer_category("fabric softener") == "Laundry"
    assert appmod.infer_category("Tide pods") == "Laundry"
    assert appmod.infer_category("toilet paper") == "Household"
    assert appmod.infer_category("tomato") == "Produce"
    assert appmod.infer_category("frozen peas") == "Frozen"


def test_recipe_category_bakes_over_vegetarian():
    g = appmod.guess_recipe_category
    assert g(["self-rising flour", "milk", "butter"]) == "Breads & baking"
    assert g(["plain flour", "butter"]) == "Breads & baking"
    assert g(["banana", "muffins mix", "milk"]) == "Breads & baking"
    assert g(["chicken", "flour"]) == "Chicken"
    assert g(["salmon", "flour"]) == "Fish & seafood"
    assert g(["rice", "vegetables"]) == "Vegan"


def test_category_rename(client):
    login(client)
    r = client.post("/api/categories", json={"name": "Mining week"})
    assert r.get_json()["emoji"] == "🏷️"
    cid = r.get_json()["id"]

    # Renaming re-guesses the emoji too.
    r = client.post("/api/categories/rename", json={"id": cid, "name": "Curry nights"})
    assert r.status_code == 200
    d = r.get_json()
    assert d["ok"] is True and d["name"] == "Curry nights" and d["emoji"] == "🍛"
    cats = client.get("/api/categories").get_json()
    assert any(c["id"] == cid and c["name"] == "Curry nights" and c["emoji"] == "🍛"
               for c in cats)
    assert not any(c["name"] == "Mining week" for c in cats)

    # Renaming a category in use renames the recipes' category too.
    recs = client.get("/api/recipes").get_json()
    row = recs[0]
    r = client.post("/api/categories/rename",
                    json={"id": row["category_id"], "name": "Renamed rcategory"})
    assert r.status_code == 200
    recs2 = client.get("/api/recipes").get_json()
    assert all(x["category_name"] == "Renamed rcategory"
               for x in recs2 if x["category_id"] == row["category_id"])

    # Duplicate name (case-insensitive) is rejected.
    r = client.post("/api/categories/rename", json={"id": cid, "name": "renamed rcategory"})
    assert r.status_code == 409 and r.get_json()["ok"] is False
    # Cleanup so other tests are unaffected.
    r = client.post("/api/categories/rename",
                    json={"id": row["category_id"], "name": row["category_name"]})
    assert r.status_code == 200


def test_category_rename_validation(client):
    login(client)
    r = client.post("/api/categories", json={"name": "Temp rename"})
    cid = r.get_json()["id"]
    assert client.post("/api/categories/rename", json={}).status_code == 400
    assert client.post("/api/categories/rename", json={"id": cid, "name": "  "}).status_code == 400
    assert client.post("/api/categories/rename", json={"id": 9999, "name": "X"}).status_code == 404
    client.post("/api/categories/delete", json={"id": cid})


def test_guess_category_emoji():
    e = appmod.guess_category_emoji
    assert e("Comfort food") == "🍲"
    assert e("School snacks") == "🎒"
    assert e("Breads & baking") == "🍞"
    assert e("Chicken dinners") == "🍗"
    assert e("Curry night") == "🍛"
    assert e("Ben") == "🙂"
    assert e("Monday meals") == "🏷️"


def test_category_add_flow(client):
    login(client)
    r = client.post("/api/categories", json={"name": "Curry night"})
    assert r.status_code == 200
    d = r.get_json()
    assert d["ok"] is True and d["emoji"] == "🍛"
    r = client.post("/api/categories", json={"name": ""})
    assert r.status_code == 400
    r = client.post("/api/categories", json={"name": "curry night"})
    assert r.status_code == 409
    listing = client.get("/api/categories").get_json()
    assert any(c["name"] == "Curry night" and c["emoji"] == "🍛" and c["recipe_count"] == 0
               for c in listing)
    cats = client.get("/").get_data(as_text=True)
    assert "Curry night" in cats
    assert "\\ud83c\\udf5b" in cats  # 🍛 → \u escape inside the tojson blob


def test_category_delete_only_empty(client):
    login(client)
    r = client.post("/api/categories", json={"name": "Sunday roasts"})
    cid = r.get_json()["id"]

    # A category in use cannot be removed.
    recs = client.get("/api/recipes").get_json()
    used_cat_id = recs[0]["category_id"]
    r = client.post("/api/categories/delete", json={"id": used_cat_id})
    assert r.status_code == 409 and r.get_json()["ok"] is False

    # An empty category removes cleanly.
    r = client.post("/api/categories/delete", json={"id": cid})
    assert r.status_code == 200 and r.get_json()["ok"] is True
    assert not any(c["id"] == cid for c in client.get("/api/categories").get_json())

    r = client.post("/api/categories/delete", json={"id": cid})
    assert r.status_code == 404
    r = client.post("/api/categories/delete", json={})
    assert r.status_code == 400


def test_scan_flow(client, monkeypatch):
    login(client)

    def fake_lookup(barcode):
        return {"name": "Coca-Cola", "brand": "Coca-Cola",
                "image": "https://img/openfoodfacts.org/img.png",
                "label": "Coca-Cola", "marker": "id"}

    monkeypatch.setattr(appmod, "_lookup_off", fake_lookup)

    r = client.get("/api/scan/5449000215961")
    assert r.status_code == 200
    d = r.get_json()
    assert d["ok"] is True and d["name"] == "Coca-Cola"
    assert d["last_price"] is None

    r = client.post("/api/scan/remember", json={"barcode": "5449000215961", "price": 3.5})
    assert r.get_json()["ok"] is True

    d = client.get("/api/scan/5449000215961").get_json()
    assert d["cached"] is True and d["last_price"] == 3.5

    r = client.post("/api/shopping/add",
                    json={"name": "Coca-Cola", "qty": 1, "unit": "l",
                          "price": 3.5, "barcode": "5449000215961"})
    assert r.get_json()["ok"] is True
    items = client.get("/api/shopping").get_json()
    cola = [i for i in items if i["barcode"] == "5449000215961"]
    assert cola and cola[0]["price"] == 3.5


def test_scan_unknown_barcode(client, monkeypatch):
    login(client)
    monkeypatch.setattr(appmod, "_lookup_off", lambda bc: None)
    r = client.get("/api/scan/0000000000000")
    assert r.get_json()["ok"] is False


def test_scan_page_loads_phone_barcode_decoder(client):
    login(client)
    root = Path(__file__).resolve().parent.parent
    html = client.get("/scan").get_data(as_text=True)
    assert "barcode.js" in html
    assert "scan.js" in html
    assert client.get("/static/barcode.js").status_code == 200
    assert client.get("/static/vendor/zxing.min.js").status_code == 200
    assert (root / "static" / "vendor" / "zxing.min.js").stat().st_size > 100000
    # The native BarcodeDetector API is missing on Android browsers; scan.js
    # must not rely on it alone.
    assert "BarcodeDetector" not in (root / "static" / "scan.js").read_text()
    shop = client.get("/shopping").get_data(as_text=True)
    assert "barcode.js" in shop


def test_vision_route_falls_back_when_primary_model_overloaded(monkeypatch):
    monkeypatch.setattr(appmod, "VISION_API_KEY", "fake-key")
    monkeypatch.setattr(appmod, "GEMINI_MODEL", "overloaded-model")
    calls = []

    class Resp:
        def __init__(self, status, text=""):
            self.status_code = status
            self.text = text

        def json(self):
            return {"candidates": [{"content": {"parts": [
                {"text": '{"price": 4.25, "unit": "each", "raw": "$4.25", "confidence": 0.9}'}
            ]}}]}

    def fake_post(url, json=None, headers=None, timeout=None):
        calls.append(url)
        if "overloaded-model" in url:
            return Resp(503, "busy")
        return Resp(200)

    monkeypatch.setattr(appmod.requests, "post", fake_post)
    out = appmod._gemini_vision_read("image/jpeg", "AAAA", b"x", "")
    assert out["price"] == 4.25 and out["raw"] == "$4.25"
    assert len(calls) == 2
    assert "overloaded-model" in calls[0]
    assert "gemini-3.5-flash-lite" in calls[1]


def _global_names(src):
    names = set()
    for line in src.splitlines():
        m = re.match(r"(?:const|let|var|function)\s+([A-Za-z_$][\w$]*)\b", line)
        if m:
            names.add(m.group(1))
            continue
        # sloppy-mode Annex B: named `function`/`var` inside a top-level block
        # still hoists to the global scope (e.g. `function card` in app.js)
        m = re.match(r"\s+(?:function|var)\s+([A-Za-z_$][\w$]*)\b", line)
        if m:
            names.add(m.group(1))
    return names


def test_js_global_name_collisions():
    root = Path(__file__).resolve().parent.parent
    app_names = _global_names((root / "static" / "app.js").read_text())
    scan_names = _global_names((root / "static" / "scan.js").read_text())
    # `const`/`let` re-declaring an app.js global is a fatal SyntaxError on the
    # /scan page (app.js + scan.js both load there); `toast` is a benign
    # function-over-function redeclaration.
    fatal = sorted(scan_names & app_names - {"toast"})
    assert not fatal, f"scan.js redeclares app.js globals: {fatal}"
    # options.js is loaded alongside app.js on /options; it must be wrapped in
    # an IIFE so it contributes no globals (avoids the same class of collision).
    # `_global_names` can't tell IIFE-internals from Annex-B blocks, so check
    # only column-0 declarators (a real global in options.js would sit there).
    opt_names = {
        m.group(1)
        for line in (root / "static" / "options.js").read_text().splitlines()
        if (m := re.match(r"(?:const|let|var|function)\s+([A-Za-z_$][\w$]*)\b", line))
    }
    assert not opt_names, f"options.js must declare no globals (IIFE only): {sorted(opt_names)}"
    hist_names = {
        m.group(1)
        for line in (root / "static" / "history.js").read_text().splitlines()
        if (m := re.match(r"(?:const|let|var|function)\s+([A-Za-z_$][\w$]*)\b", line))
    }
    assert not hist_names, f"history.js must declare no globals (IIFE only): {sorted(hist_names)}"
    plan_names = {
        m.group(1)
        for line in (root / "static" / "planner.js").read_text().splitlines()
        if (m := re.match(r"(?:const|let|var|function)\s+([A-Za-z_$][\w$]*)\b", line))
    }
    assert not plan_names, f"planner.js must declare no globals (IIFE only): {sorted(plan_names)}"
    set_names = {
        m.group(1)
        for line in (root / "static" / "settings.js").read_text().splitlines()
        if (m := re.match(r"(?:const|let|var|function)\s+([A-Za-z_$][\w$]*)\b", line))
    }
    assert not set_names, f"settings.js must declare no globals (IIFE only): {sorted(set_names)}"


def test_options_page(client):
    login(client)
    r = client.get("/options")
    assert r.status_code == 200
    body = r.get_data(as_text=True)
    assert "store-list" in body
    assert "options.js" in body


def test_settings_page(client):
    login(client)
    r = client.get("/settings")
    assert r.status_code == 200
    body = r.get_data(as_text=True)
    assert "swatch" in body and "data-setting" in body
    assert "settings.js" in body
    assert 'id="default-vis"' in body
    assert "share-seg" not in body and "share-row" not in body


NODE_BIN = os.environ.get("NODE", "node")


def _node_available():
    import shutil
    return shutil.which(NODE_BIN) is not None or os.path.exists(NODE_BIN)


def _run_shorten_cases():
    root = Path(__file__).resolve().parent.parent
    src = (root / "static" / "app.js").read_text()
    start = src.index("function shorten(name) {")
    end = src.index("let modalRoot = null;")
    fn = src[start:end]
    cases = [
        "middle bacon rashers, cut in thin strips crossways",
        "1/4 cup) sour cream",
        "chicken breast fillets",
        "garlic clove, crushed",
        "brown onion, finely chopped",
        "chopped fresh dill",
        "1/2 cup) salt-reduced chicken stock",
    ]
    expected = ["bacon", "sour cream", "chicken breast", "garlic",
                "onion", "dill", "chicken stock"]
    script = f"{fn}\nconst cases={cases!r};\nconst exp={expected!r};\n" \
        "for (let i=0;i<cases.length;i++){" \
        "const got=shorten(cases[i]);" \
        "if(got!==exp[i]){console.error(cases[i] , '->', got, 'expected', exp[i]);process.exit(1);}}" \
        "console.log('shorten OK');"
    import subprocess
    if not _node_available():
        raise RuntimeError("node not available")
    return subprocess.check_output([NODE_BIN, "-e", script],
                                   cwd=root, text=True)


def test_history_shorten_names():
    try:
        out = _run_shorten_cases()
    except RuntimeError:
        pytest.skip("node not available on PATH (set NODE env to test)")
    assert "shorten OK" in out


def test_vision_route_no_key(client):
    login(client)
    r = client.post(
        "/api/ocr/vision",
        json={"image": "data:image/png;base64,aGVsbG8=", "hint": "milk"},
    )
    body = r.get_json()
    assert r.status_code == 200
    assert body["ok"] is False
    assert "VISION_API_KEY" in body["error"]


def test_vision_route_bad_payload(client, monkeypatch):
    login(client)
    monkeypatch.setattr(appmod, "VISION_API_KEY", "fake-key")
    r = client.post("/api/ocr/vision", json={"image": "not-a-data-url"})
    assert r.status_code == 400
    assert r.get_json()["ok"] is False


def test_vision_route_rejects_empty_image(client, monkeypatch):
    login(client)
    monkeypatch.setattr(appmod, "VISION_API_KEY", "fake-key")
    r = client.post("/api/ocr/vision", json={"image": "data:image/png;base64,"})
    assert r.status_code == 400
    assert "empty image" in r.get_json()["error"]


def test_jsonld_dict_ingredients_and_title_fallback():
    html = """
    <html><head>
      <meta property="og:title" content="Squash Soup From Page">
      <script type="application/ld+json">
      {"@context": "https://schema.org",
       "@type": "Recipe",
       "recipeIngredient": ["1 onion", {"@type": "Thing", "name": "2 sticks celery"},
                             {"text": "1 l stock"}],
       "recipeInstructions": "Chop it.\\nSimmer it.",
       "recipeYield": "4 servings"}
      </script>
    </head></html>"""
    rec = appmod._jsonld_from_html(html, "https://example.com/soup")
    assert rec is not None
    assert rec["title"] == "Squash Soup From Page"
    assert rec["ingredients"] == ["1 onion", "2 sticks celery", "1 l stock"]
    assert rec["instructions"] == "Chop it.\nSimmer it."
    assert rec["yields"] == 4


def test_jsonld_steps_missing_yet_name_present():
    html = """
    <script type="application/ld+json">
    {"@type": "Recipe", "name": "No Steps Dish",
     "recipeInstructions": "Just do the thing.",
     "recipeIngredient": ["x"], "recipeYield": "2 serves"}
    </script>"""
    rec = appmod._jsonld_from_html(html, "https://example.com/nosteps")
    assert rec and rec["title"] == "No Steps Dish" and rec["instructions"] == "Just do the thing."


def test_microdata_recipe_fallback():
    html = """
    <div itemprop="name" itemtype="https://schema.org/Recipe" itemscope>
      <h2 itemprop="name">Old School Meatloaf</h2>
      <span itemprop="recipeIngredient">1 kg beef mince</span>
      <span itemprop="recipeIngredient">1 onion, diced</span>
      <span itemprop="recipeYield">6 people</span>
      <div itemprop="recipeInstructions">
        <ol>
          <li>Mix it all together.</li>
          <li>Bake at 180C.</li>
        </ol>
      </div>
    </div>"""
    rec = appmod._microdata_recipe(html, "https://example.com/meatloaf")
    assert rec is not None
    assert rec["title"] == "Old School Meatloaf"
    assert rec["ingredients"] == ["1 kg beef mince", "1 onion, diced"]
    assert "Mix it all together." in rec["instructions"]
    assert "Bake at 180C." in rec["instructions"]
    assert rec["yields"] == 6


def test_fetch_reason_reports_blocking_status():
    class FakeExc(RuntimeError):
        def __init__(self):
            super().__init__("fake")
            self.response = type("R", (), {"status_code": 403})()

    reason = appmod._fetch_reason(FakeExc(), "chrome")
    assert "403" in reason and "blocking" in reason
    reason = appmod._fetch_reason(RuntimeError("connection reset"), "requests")
    assert "connection reset" in reason and "requests" in reason


def test_fetch_page_raises_when_all_clients_fail(monkeypatch):
    def fake_get(*a, **k):
        raise RuntimeError("boom")

    monkeypatch.setattr(appmod, "cffi_requests", type(
        "FakeCffi", (), {"get": staticmethod(fake_get)}))
    monkeypatch.setattr(appmod, "requests", type(
        "FakeReq", (), {"get": staticmethod(fake_get)}))
    try:
        appmod.fetch_page("https://example.com/x")
    except RuntimeError as e:
        assert "boom" in str(e) and "chrome" in str(e)
    else:
        raise AssertionError("expected RuntimeError")


def test_import_analyze_reports_fetch_failure(client, monkeypatch):
    login(client)

    def boom(url):
        raise RuntimeError("HTTP 404 via chrome; HTTP 404 via safari")

    monkeypatch.setattr(appmod, "fetch_page", boom)
    r = client.post("/api/import/analyze",
                    json={"url": "https://example.com/not-there"})
    body = r.get_json()
    assert r.status_code == 422
    assert body["ok"] is False
    assert "HTTP 404" in body["error"]

    def boom503(url):
        raise RuntimeError("HTTP 503 via chrome")

    monkeypatch.setattr(appmod, "fetch_page", boom503)
    r = client.post("/api/import/analyze",
                    json={"url": "https://example.com/back"})
    assert "HTTP 503" in r.get_json()["error"]

def test_manifest_declares_share_target(client):
    login(client)
    body = client.get("/manifest.webmanifest").get_data(as_text=True)
    assert '"share_target"' in body
    assert '"/share"' in body
    assert '"url"' in body
    assert "/static/icons/chefai-192.png" in body
    assert "/static/icons/chefai-512-maskable.png" in body


def test_share_target_redirects_to_import(client):
    assert login(client).status_code == 302
    # URL in the dedicated field
    r = client.post("/share",
                    data={"title": "Roast chicken", "text": "",
                          "url": "https://food.example/recipe/123"})
    assert r.status_code == 302
    loc = unquote(r.headers["Location"])
    assert loc.startswith("/recipe/new?url=")
    assert "https://food.example/recipe/123" in loc
    # Some platforms only fill in `text` with the URL hidden in it
    r2 = client.post("/share",
                     data={"title": "Roast chicken",
                           "text": "Check out https://food.example/recipe/45 #recipe"})
    assert r2.status_code == 302
    assert "https://food.example/recipe/45" in unquote(r2.headers["Location"])
    # GET share (pure query-string form) works too
    r3 = client.get("/share", query_string={"url": "https://food.example/x"})
    assert r3.status_code == 302
    assert "https://food.example/x" in unquote(r3.headers["Location"])


def test_share_target_without_url_lands_on_form(client):
    assert login(client).status_code == 302
    for data in ({"title": "note only", "text": "remember to buy eggs"},
                 {"title": "double space  https:// ./bad", "text": "x"}):
        r = client.post("/share", data=data)
        assert r.status_code == 302
        assert r.headers["Location"] == "/recipe/new"


def test_add_selected_ingredients_only(client):
    login(client)
    rec = client.get("/api/recipes").get_json()[0]
    recipe = appmod.get_recipe(rec["id"])
    names = [i["name"] for i in recipe["ingredients"]]
    assert len(names) >= 3

    r = client.post(f"/recipe/{rec['id']}/ingredients")
    assert r.get_json()["added"] == len(names)

    import sqlite3
    cn = sqlite3.connect(appmod.DB_PATH)
    cn.execute("DELETE FROM shopping_items")
    cn.commit()
    cn.close()

    # Now only the chosen subset goes through.
    pick = names[:2]
    r = client.post(f"/recipe/{rec['id']}/ingredients",
                    json={"ingredients": pick})
    body = r.get_json()
    assert body["ok"] is True
    assert body["added"] == 2
    assert body["total"] == len(names)
    rows = [i for i in client.get("/api/shopping").get_json()
            if i["source_recipe_id"] == rec["id"]]
    added_names = {i["name"] for i in rows}
    assert set(pick) <= added_names
    assert not (set(names[2:]) & added_names)


def _make_recipe(client, title, ing_names):
    login(client)
    data = {
        "title": title,
        "category": "Other",
        "servings": "2",
        "difficulty": "Easy",
        "prep_time": "10",
        "cook_time": "20",
        "instructions": "Do it.\nThen done.\n",
        "ingredient_name": ing_names,
        "ingredient_qty": ["1"] * len(ing_names),
        "ingredient_unit": [""] * len(ing_names),
        "ingredient_optional": [""] * len(ing_names),
    }
    r = client.post("/recipe/new", data=data, content_type="multipart/form-data")
    assert r.status_code == 302, r.get_data(as_text=True)[:300]
    return r.headers["Location"].rsplit("/", 1)[-1]


def test_edit_category_without_ingredient_fields_keeps_ingredients(client):
    rid = _make_recipe(client, f"Keep {__import__('uuid').uuid4().hex[:6]}",
                       ["chicken breast", "garlic", "cream"])
    before = appmod.get_recipe(int(rid))
    assert len(before["ingredients"]) == 3
    cats = client.get("/api/categories").get_json()
    other = next(c["name"] for c in cats if c["name"] != "Other")
    r = client.post(f"/recipe/{rid}/edit", data={
        "title": before["title"],
        "category": other,
        "servings": before["servings"],
        "difficulty": before["difficulty"],
        "prep_time": before["prep_time"],
        "cook_time": before["cook_time"],
        "instructions": before["instructions"],
    })
    assert r.status_code == 302, r.get_data(as_text=True)[:300]
    after = appmod.get_recipe(int(rid))
    assert after["category_name"] == other
    assert [i["name"] for i in after["ingredients"]] == \
           [i["name"] for i in before["ingredients"]]


def test_edit_with_empty_ingredient_fields_keeps_ingredients(client):
    rid = _make_recipe(client, f"KeepBlank {__import__('uuid').uuid4().hex[:6]}",
                       ["butter"])
    before = appmod.get_recipe(int(rid))
    assert len(before["ingredients"]) == 1
    r = client.post(f"/recipe/{rid}/edit", data={
        "title": before["title"],
        "category": before["category_name"],
        "servings": before["servings"],
        "difficulty": before["difficulty"],
        "prep_time": before["prep_time"],
        "cook_time": before["cook_time"],
        "instructions": before["instructions"],
        "ingredient_name": "",
        "ingredient_qty": "",
        "ingredient_unit": "",
        "ingredient_optional": "",
    })
    assert r.status_code == 302
    after = appmod.get_recipe(int(rid))
    assert [i["name"] for i in after["ingredients"]] == ["butter"]


def test_edit_replaces_ingredients_when_names_sent(client):
    rid = _make_recipe(client, f"Replace {__import__('uuid').uuid4().hex[:6]}",
                       ["butter"])
    before = appmod.get_recipe(int(rid))
    r = client.post(f"/recipe/{rid}/edit", data={
        "title": before["title"],
        "category": before["category_name"],
        "servings": before["servings"],
        "difficulty": before["difficulty"],
        "prep_time": before["prep_time"],
        "cook_time": before["cook_time"],
        "instructions": before["instructions"],
        "ingredient_name": ["flour", "milk"],
        "ingredient_qty": ["2", "1"],
        "ingredient_unit": ["cups", "cup"],
        "ingredient_optional": ["", ""],
    })
    assert r.status_code == 302
    after = appmod.get_recipe(int(rid))
    assert [i["name"] for i in after["ingredients"]] == ["flour", "milk"]


def test_planner_add_recipe_linked_and_custom(client):
    login(client)
    rid = _make_recipe(client, f"Planned {__import__('uuid').uuid4().hex[:6]}", ["spinach"])
    title = appmod.get_recipe(int(rid))["title"]

    r = client.get("/planner")
    assert r.status_code == 200
    body = r.get_data(as_text=True)
    assert "planner.js" in body and "recipe-list" not in body

    r = client.post("/api/meals", json={"name": title})
    body = r.get_json()
    assert body["ok"] is True
    assert body["meal"]["recipe_id"] is None
    assert body["meal"]["name"] == title

    r = client.post("/api/meals", json={"name": "Leftover night"})
    custom = r.get_json()["meal"]
    assert custom["recipe_id"] is None
    assert custom["name"] == "Leftover night"

    rows = client.get("/api/meals").get_json()
    ids = {row["id"] for row in rows}
    assert {body["meal"]["id"], custom["id"]} <= ids

    for mid in ids:
        assert client.delete(f"/api/meals/{mid}").get_json()["ok"] is True
    assert client.delete(f"/api/meals/{body['meal']['id']}").status_code == 404
    assert client.get("/api/meals").get_json() == []


def test_planner_add_blank_name(client):
    login(client)
    assert client.post("/api/meals", json={"name": "  "}).status_code == 400
    assert client.post("/api/meals", json={}).status_code == 400


def test_recipe_detail_add_to_meal_plan(client):
    login(client)
    rid = int(_make_recipe(client, f"PlanBtn {__import__('uuid').uuid4().hex[:6]}",
                           ["carrot"]))
    title = appmod.get_recipe(rid)["title"]
    page = client.get(f"/recipe/{rid}").get_data(as_text=True)
    assert 'id="add-to-plan"' in page

    r = client.post("/api/meals", json={"recipe_id": rid})
    body = r.get_json()
    assert body["ok"] is True
    assert body["meal"]["recipe_id"] == rid
    assert body["meal"]["name"] == title
    assert "already" not in body

    r2 = client.post("/api/meals", json={"recipe_id": rid})
    body2 = r2.get_json()
    assert body2["ok"] is True and body2["already"] is True
    assert body2["meal"]["id"] == body["meal"]["id"]
    meals = client.get("/api/meals").get_json()
    assert len([m for m in meals if m["recipe_id"] == rid]) == 1

    assert client.post("/api/meals", json={"recipe_id": 999999}).status_code == 404
    assert client.post("/api/meals", json={"recipe_id": "abc"}).status_code == 400
    assert client.delete(f"/api/meals/{body['meal']['id']}").get_json()["ok"] is True


def test_planner_four_week_blocks_and_move_syncs_shopping(client):
    login(client)
    rid = int(_make_recipe(client, f"Weekly {__import__('uuid').uuid4().hex[:6]}",
                           ["flour", "milk"]))
    page = client.get("/planner").get_data(as_text=True)
    assert 'data-week-drop="1"' in page and 'data-week-drop="4"' in page
    assert "Week 1" in page and "Week 4" in page and "Unplanned" in page

    meal = client.post("/api/meals", json={"recipe_id": rid}).get_json()["meal"]
    assert meal["week"] is None

    r = client.post(f"/api/meals/{meal['id']}/move", json={"week": 1, "position": 0})
    body = r.get_json()
    assert body["ok"] is True and body["meal"]["week"] == 1
    items = [i for i in client.get("/api/shopping").get_json()
             if i["source_recipe_id"] == rid]
    assert {i["name"] for i in items} == {"flour", "milk"}
    assert len(items) == 2 and all(i["week"] == 1 for i in items)

    r = client.post(f"/api/meals/{meal['id']}/move", json={"week": 3})
    assert r.get_json()["meal"]["week"] == 3
    items = [i for i in client.get("/api/shopping").get_json()
             if i["source_recipe_id"] == rid]
    assert len(items) == 2 and all(i["week"] == 3 for i in items)

    r = client.post(f"/api/meals/{meal['id']}/move", json={"week": None})
    assert r.get_json()["meal"]["week"] is None
    items = [i for i in client.get("/api/shopping").get_json()
             if i["source_recipe_id"] == rid]
    assert len(items) == 2 and all(i["week"] is None for i in items)

    assert client.post(f"/api/meals/{meal['id']}/move", json={"week": 5}).status_code == 400
    assert client.post("/api/meals/999999/move", json={"week": 1}).status_code == 404

    client.post("/api/shopping/delete", json={"ids": [i["id"] for i in items]})
    client.delete(f"/api/meals/{meal['id']}")


def test_planner_week_order_and_shopping_week_on_recipe_add(client):
    login(client)
    rid = int(_make_recipe(client, f"Ordered {__import__('uuid').uuid4().hex[:6]}",
                           ["oats"]))
    first = client.post("/api/meals", json={"name": "First meal"}).get_json()["meal"]
    second = client.post("/api/meals", json={"name": "Second meal"}).get_json()["meal"]
    client.post(f"/api/meals/{first['id']}/move", json={"week": 2, "position": 0})
    client.post(f"/api/meals/{second['id']}/move", json={"week": 2, "position": 0})
    week2 = [m for m in client.get("/api/meals").get_json() if m["week"] == 2]
    assert [m["id"] for m in week2][-2:] == [second["id"], first["id"]]

    # Recipe already planned in week 2: adding ingredients from the recipe page
    # lands them in the same week block instead of unassigned.
    linked = client.post("/api/meals", json={"recipe_id": rid}).get_json()["meal"]
    client.post(f"/api/meals/{linked['id']}/move", json={"week": 2})
    r = client.post(f"/recipe/{rid}/ingredients", json={"ingredients": ["oats"]})
    assert r.get_json()["added"] == 1
    rows = [i for i in client.get("/api/shopping").get_json()
            if i["source_recipe_id"] == rid]
    assert len(rows) >= 2 and all(i["week"] == 2 and i["name"] == "oats" for i in rows)

    for m in (first, second, linked):
        client.delete(f"/api/meals/{m['id']}")
    client.post("/api/shopping/delete", json={"ids": [r["id"] for r in rows]})


def test_chosen_ingredients_survive_week_move_and_shopping_removal(client):
    login(client)
    rid = int(_make_recipe(client, f"Chosen {__import__('uuid').uuid4().hex[:6]}",
                           ["flour", "milk", "egg"]))
    r = client.post(f"/recipe/{rid}/ingredients",
                    json={"ingredients": ["flour", "milk"]})
    assert r.get_json()["added"] == 2
    meal = next(m for m in client.get("/api/meals").get_json()
                if m["recipe_id"] == rid)

    client.post(f"/api/meals/{meal['id']}/move", json={"week": 1})
    rows = [i for i in client.get("/api/shopping").get_json()
            if i["source_recipe_id"] == rid]
    assert {i["name"] for i in rows} == {"flour", "milk"}
    assert all(i["week"] == 1 for i in rows)

    # Moving to another week keeps only the chosen set.
    client.post(f"/api/meals/{meal['id']}/move", json={"week": 2})
    rows = [i for i in client.get("/api/shopping").get_json()
            if i["source_recipe_id"] == rid]
    assert {i["name"] for i in rows} == {"flour", "milk"}
    assert all(i["week"] == 2 for i in rows)

    # Removing one chosen item from the shopping list narrows the remembered
    # selection: moving the meal again must not re-add the removed item.
    flour = next(i for i in rows if i["name"] == "flour")
    client.post("/api/shopping/delete", json={"ids": [flour["id"]]})
    client.post(f"/api/meals/{meal['id']}/move", json={"week": 3})
    rows = [i for i in client.get("/api/shopping").get_json()
            if i["source_recipe_id"] == rid]
    assert [i["name"] for i in rows] == ["milk"]
    assert rows[0]["week"] == 3

    client.post("/api/shopping/delete", json={"ids": [i["id"] for i in rows]})
    client.delete(f"/api/meals/{meal['id']}")


def test_shopping_removal_resets_selection_and_delete_meal_resets(client):
    login(client)
    rid = int(_make_recipe(client, f"Reset {__import__('uuid').uuid4().hex[:6]}",
                           ["flour", "milk", "egg"]))
    client.post(f"/recipe/{rid}/ingredients",
                json={"ingredients": ["flour", "milk"]})
    meal = next(m for m in client.get("/api/meals").get_json()
                if m["recipe_id"] == rid)
    rows = [i for i in client.get("/api/shopping").get_json()
            if i["source_recipe_id"] == rid]
    assert len(rows) == 2

    # Removing everything from the shopping list resets the selection -> the
    # next placement in a week falls back to the full recipe.
    client.post("/api/shopping/delete", json={"ids": [i["id"] for i in rows]})
    client.post(f"/api/meals/{meal['id']}/move", json={"week": 1})
    rows = [i for i in client.get("/api/shopping").get_json()
            if i["source_recipe_id"] == rid]
    assert {i["name"] for i in rows} == {"flour", "milk", "egg"}

    # Removing the meal from the plan also drops any remembered selection.
    client.delete(f"/api/meals/{meal['id']}")
    client.post("/api/shopping/delete", json={"ids": [i["id"] for i in rows]})
    meal2 = client.post("/api/meals", json={"recipe_id": rid}).get_json()["meal"]
    client.post(f"/api/meals/{meal2['id']}/move", json={"week": 2})
    rows = [i for i in client.get("/api/shopping").get_json()
            if i["source_recipe_id"] == rid]
    assert {i["name"] for i in rows} == {"flour", "milk", "egg"}
    assert all(i["week"] == 2 for i in rows)

    # Chosen ingredients passed with "Add to meal plan" are honoured too.
    client.delete(f"/api/meals/{meal2['id']}")
    client.post("/api/shopping/delete", json={"ids": [i["id"] for i in rows]})
    meal3 = client.post("/api/meals", json={
        "recipe_id": rid, "ingredients": ["egg"],
    }).get_json()["meal"]
    client.post(f"/api/meals/{meal3['id']}/move", json={"week": 3})
    rows = [i for i in client.get("/api/shopping").get_json()
            if i["source_recipe_id"] == rid]
    assert [i["name"] for i in rows] == ["egg"]
    assert rows[0]["week"] == 3

    client.post("/api/shopping/delete", json={"ids": [i["id"] for i in rows]})
    client.delete(f"/api/meals/{meal3['id']}")


def test_add_recipe_to_shopping_adds_meal(client):
    rid = int(_make_recipe(client, f"ShopMeal {__import__('uuid').uuid4().hex[:6]}",
                           ["flour", "milk"]))
    title = appmod.get_recipe(rid)["title"]
    r = client.post(f"/recipe/{rid}/ingredients")
    body = r.get_json()
    assert body["added"] == 2 and body["meal_added"] is True
    meals = client.get("/api/meals").get_json()
    matches = [m for m in meals if m["recipe_id"] == rid]
    assert len(matches) == 1 and matches[0]["name"] == title

    r = client.post(f"/recipe/{rid}/ingredients")
    assert r.get_json()["meal_added"] is False
    meals = client.get("/api/meals").get_json()
    assert len([m for m in meals if m["recipe_id"] == rid]) == 1

    rid2 = int(_make_recipe(client, f"ShopMeal2 {__import__('uuid').uuid4().hex[:6]}",
                            ["salt"]))
    r = client.post(f"/recipe/{rid2}/ingredients", json={"ingredients": ["no such thing"]})
    assert r.get_json()["added"] == 0 and r.get_json()["meal_added"] is False
    assert not any(m["recipe_id"] == rid2 for m in client.get("/api/meals").get_json())

    for m in matches:
        client.delete(f"/api/meals/{m['id']}")


def test_jsonld_ingredient_sections_and_notes():
    html = """
    <html><body>
      <h1>Cheese Sauce</h1>
      <script type="application/ld+json">
      {"@context": "https://schema.org", "@type": "Recipe", "name": "Cheese Sauce",
       "recipeIngredient": ["1 cup milk", "2 tbsp flour", "1/2 cup cheese"],
       "recipeInstructions": "Warm the milk.\\nWhisk in the flour."}
      </script>
      <h2>Ingredients</h2>
      <h3>For the sauce</h3>
      <ul><li>1 cup milk</li><li>2 tbsp flour</li></ul>
      <h3>For the topping</h3>
      <ul><li>1/2 cup cheese</li></ul>
      <h2>Method</h2><p>Warm the milk.</p>
      <h3>Notes</h3>
      <p>Whole milk makes a richer sauce.</p>
      <ul><li>Keeps two days in the fridge</li></ul>
      <h3>Nutrition</h3><p>500 kcal</p>
    </body></html>"""
    rec = appmod._jsonld_from_html(html, "https://example.com/sauce")
    assert rec["ingredients"] == ["1 cup milk", "2 tbsp flour", "1/2 cup cheese"]
    assert rec["sections"] == ["For the sauce", "For the sauce", "For the topping"]
    assert "Whole milk makes a richer sauce." in rec["notes"]
    assert "Keeps two days in the fridge" in rec["notes"]
    assert "500 kcal" not in rec["notes"]


def test_recipe_sections_and_notes_roundtrip(client):
    login(client)
    title = f"Sectioned {__import__('uuid').uuid4().hex[:6]}"
    r = client.post("/recipe/new", data={
        "title": title,
        "category": "Other",
        "servings": "2",
        "difficulty": "Easy",
        "prep_time": "10",
        "cook_time": "20",
        "instructions": "Mix it.",
        "notes": "Best eaten warm.\n- Keeps 2 days",
        "ingredient_name": ["flour", "milk", "sugar"],
        "ingredient_qty": ["200", "300", "50"],
        "ingredient_unit": ["g", "ml", "g"],
        "ingredient_optional": ["", "", ""],
        "ingredient_section": ["Base", "Base", "Icing"],
    }, content_type="multipart/form-data")
    assert r.status_code == 302
    rid = int(r.headers["Location"].rsplit("/", 1)[-1])
    rec = appmod.get_recipe(rid)
    assert [(s, [i["name"] for i in rows]) for s, rows in rec["ingredient_groups"]] == [
        ("Base", ["flour", "milk"]), ("Icing", ["sugar"]),
    ]
    assert rec["notes"] == "Best eaten warm.\n- Keeps 2 days"

    page = client.get(f"/recipe/{rid}").get_data(as_text=True)
    assert "ing-sec-title" in page
    assert ">Base<" in page and ">Icing<" in page
    assert "Best eaten warm." in page
    assert "• Keeps 2 days" in page


def test_recipe_without_sections_renders_one_flat_list(client):
    rid = _make_recipe(client, f"Flat {__import__('uuid').uuid4().hex[:6]}", ["salt", "pepper"])
    rec = appmod.get_recipe(int(rid))
    assert [(s, len(rows)) for s, rows in rec["ingredient_groups"]] == [("", 2)]
    page = client.get(f"/recipe/{rid}").get_data(as_text=True)
    assert "ing-sec-title" not in page


def test_import_payload_carries_sections_and_notes(client, monkeypatch):
    login(client)
    monkeypatch.setattr(appmod, "scrape_recipe", lambda url: {
        "title": "Imported Sauce",
        "ingredients": ["1 cup milk", "2 tbsp flour", "1/2 cup cheese"],
        "sections": ["For the sauce", "For the sauce", "Topping"],
        "notes": "Whole milk is best.",
        "instructions": "Warm it.",
        "image": "", "og_image": "", "yields": 2, "prep": 5, "cook": 5,
        "category": "",
    })
    monkeypatch.setattr(appmod, "placeholder_image", lambda cat: "")
    r = client.post("/api/import/analyze", json={"url": "https://example.com/sauce"})
    body = r.get_json()
    assert body["ok"] is True
    recipe = body["recipe"]
    assert recipe["notes"] == "Whole milk is best."
    assert [i["section"] for i in recipe["ingredients"]] == [
        "For the sauce", "For the sauce", "Topping",
    ]
    assert [i["unit"] for i in recipe["ingredients"]] == ["cup", "tbsp", "cup"]


def test_qty_filter_uses_kitchen_fractions():
    assert appmod.fmt_qty(2) == "2"
    assert appmod.fmt_qty(0.5) == "1/2"
    assert appmod.fmt_qty(2 / 3) == "2/3"
    assert appmod.fmt_qty(1.75) == "1 3/4"
    assert appmod.fmt_qty(1.5) == "1 1/2"
    assert appmod.fmt_qty(0.25) == "1/4"
    assert appmod.fmt_qty(3.125) == "3 1/8"
    # not close enough to any common fraction: keep the decimal
    assert appmod.fmt_qty(0.7) == "0.7"
    assert appmod.fmt_qty("") == ""

def _register(client, email, password="s3cret-pass", name="Test User"):
    r = client.post("/register", data={
        "name": name, "email": email, "password": password, "password2": password,
    })
    assert r.status_code == 302, r.get_data(as_text=True)[:300]
    return r


def _new_recipe(client, title, visibility="private", ingredients=None):
    ingredients = ingredients or ["salt"]
    data = {
        "title": title,
        "category": "Other",
        "servings": "2",
        "difficulty": "Easy",
        "prep_time": "5",
        "cook_time": "10",
        "instructions": "Cook it.",
        "notes": "",
        "ingredient_name": ingredients,
        "ingredient_qty": ["1"] * len(ingredients),
        "ingredient_unit": ["g"] * len(ingredients),
        "ingredient_optional": [""] * len(ingredients),
        "ingredient_section": [""] * len(ingredients),
    }
    if visibility is not None:
        data["visibility"] = visibility
    r = client.post("/recipe/new", data=data, content_type="multipart/form-data")
    assert r.status_code == 302
    return int(r.headers["Location"].rsplit("/", 1)[-1])


def test_register_login_and_private_recipe_isolation(client):
    email = "alice@example.com"
    _register(client, email, name="Alice")
    assert client.get("/settings").status_code == 200
    title = "Alice Secret Soup"
    rid = _new_recipe(client, title, visibility="private")

    # Owner sees their private recipe.
    titles = [r["title"] for r in client.get("/api/recipes").get_json()]
    assert title in titles
    assert client.get(f"/recipe/{rid}").status_code == 200

    # Another registered user does not.
    other = appmod.app.test_client()
    _register(other, "bob@example.com", name="Bob")
    other_titles = [r["title"] for r in other.get("/api/recipes").get_json()]
    assert title not in other_titles
    assert other.get(f"/recipe/{rid}").status_code == 404
    assert other.post(f"/recipe/{rid}/delete").status_code == 404

    # The shared household login acts as admin, so it can still view any recipe.
    legacy = appmod.app.test_client()
    assert login(legacy).status_code == 302
    legacy_titles = [r["title"] for r in legacy.get("/api/recipes").get_json()]
    assert title in legacy_titles
    assert legacy.get(f"/recipe/{rid}").status_code == 200

    # Sharing to the global cookbook makes it visible to everyone.
    r = client.post(f"/api/recipes/{rid}/visibility", json={"visibility": "public"})
    assert r.get_json()["ok"] is True
    other_titles = [r["title"] for r in other.get("/api/recipes").get_json()]
    assert title in other_titles
    assert other.get(f"/recipe/{rid}").status_code == 200
    # But Bob can't edit or delete Alice's recipe.
    assert other.get(f"/recipe/{rid}/edit").status_code == 403
    assert other.post(f"/api/recipes/{rid}/visibility", json={"visibility": "private"}).status_code == 403

    # Private again hides it.
    r = client.post(f"/api/recipes/{rid}/visibility", json={"visibility": "private"})
    assert r.get_json()["ok"] is True
    other_titles = [r["title"] for r in other.get("/api/recipes").get_json()]
    assert title not in other_titles


def test_new_recipe_defaults_shared_for_accounts(client):
    _register(client, "carol@example.com", name="Carol")
    assert appmod.default_visibility_setting() == "shared"
    rid = _new_recipe(client, "Carol Default Dish", visibility=None)
    rec = appmod.get_recipe(rid)
    assert rec["visibility"] == "public"


def test_deleting_shared_recipe_only_hides_it_for_deleter(client):
    import sqlite3

    alice = client
    _register(alice, "del-alice@example.com", name="Del Alice")
    bob = appmod.app.test_client()
    _register(bob, "del-bob@example.com", name="Del Bob")
    rid = _new_recipe(alice, "Shared Delete Stew", visibility="public")
    assert bob.get(f"/recipe/{rid}").status_code == 200

    # Someone else can't remove Alice's recipe from her box.
    assert bob.post(f"/recipe/{rid}/delete").status_code == 403

    # Alice deletes it: gone for Alice, still there for Bob and the household.
    assert alice.post(f"/recipe/{rid}/delete").status_code == 302
    alice_titles = [r["title"] for r in alice.get("/api/recipes").get_json()]
    assert "Shared Delete Stew" not in alice_titles
    assert alice.get(f"/recipe/{rid}").status_code == 404
    assert "Shared Delete Stew" in [r["title"] for r in bob.get("/api/recipes").get_json()]
    assert bob.get(f"/recipe/{rid}").status_code == 200
    legacy = appmod.app.test_client()
    login(legacy)
    assert "Shared Delete Stew" in [r["title"] for r in legacy.get("/api/recipes").get_json()]
    assert legacy.get(f"/recipe/{rid}").status_code == 200

    # An admin deleting it only removes it from their own view too.
    assert legacy.post(f"/recipe/{rid}/delete").status_code == 302
    assert legacy.get(f"/recipe/{rid}").status_code == 404
    assert "Shared Delete Stew" not in [
        r["title"] for r in legacy.get("/api/admin/recipes").get_json()["recipes"]
    ]
    assert bob.get(f"/recipe/{rid}").status_code == 200

    # The recipe itself (and its ingredients) are not destroyed.
    assert appmod.get_recipe(rid) is not None
    cn = sqlite3.connect(appmod.DB_PATH)
    assert cn.execute("SELECT COUNT(*) FROM recipes WHERE id = ?", (rid,)).fetchone()[0] == 1
    cn.close()


def test_purple_is_default_theme():
    import sqlite3
    root = Path(__file__).resolve().parent.parent
    css = (root / "static" / "style.css").read_text()
    assert "--accent: #9b6ae9;" in css
    assert "--bg-tint: #231a2e;" in css
    app_js = (root / "static" / "app.js").read_text()
    assert "theme: 'purple'" in app_js
    settings_js = (root / "static" / "settings.js").read_text()
    assert "theme: 'purple'" in settings_js
    # The public landing page keeps its original orange accent.
    landing_block = css.split(".landing-body {", 1)[1].split("}", 1)[0]
    assert "--accent: #e9643a;" in landing_block
    # Every alternate theme is still present so Settings can switch.
    for name in ("orange", "blue", "green", "purple", "rose"):
        assert f"{name}:" in app_js
    cn = sqlite3.connect(appmod.DB_PATH)
    defaults = {r[1]: r[4] for r in cn.execute("PRAGMA table_info(users)")}
    cn.close()
    assert defaults["default_visibility"] == "'shared'"


def test_shopping_meals_history_are_per_user(client):
    a = client
    _register(a, "shopper-a@example.com", name="Shopper A")
    b = appmod.app.test_client()
    _register(b, "shopper-b@example.com", name="Shopper B")
    legacy = appmod.app.test_client()
    login(legacy)

    a.post("/api/shopping/add", json={"name": "a-only-milk", "qty": 1, "unit": "l"})
    b.post("/api/shopping/add", json={"name": "b-only-eggs", "qty": 6})
    legacy.post("/api/shopping/add", json={"name": "household-bread", "qty": 1})

    a_names = [i["name"] for i in a.get("/api/shopping").get_json()]
    b_names = [i["name"] for i in b.get("/api/shopping").get_json()]
    l_names = [i["name"] for i in legacy.get("/api/shopping").get_json()]
    assert "a-only-milk" in a_names and "b-only-eggs" not in a_names
    assert "b-only-eggs" in b_names and "a-only-milk" not in b_names
    assert "household-bread" in l_names and "a-only-milk" not in l_names

    # Meal planner rows are scoped too.
    rid = _new_recipe(a, "A Meal Recipe")
    r = a.post("/api/meals", json={"recipe_id": rid})
    assert r.get_json()["ok"] is True
    assert len(a.get("/api/meals").get_json()) == 1
    assert all(m["recipe_id"] != rid for m in b.get("/api/meals").get_json())
    assert all(m["recipe_id"] != rid for m in legacy.get("/api/meals").get_json())

    # Bob cannot delete Alice's meal.
    meal_id = a.get("/api/meals").get_json()[0]["id"]
    assert b.delete(f"/api/meals/{meal_id}").status_code == 404


def test_admin_requires_admin_and_manages_users(client):
    user = appmod.app.test_client()
    _register(user, "dave@example.com", name="Dave")
    assert user.get("/admin").status_code == 404
    assert user.get("/admin/recipes").status_code == 404
    assert user.get("/api/admin/recipes").status_code == 403
    assert user.get("/api/admin/overview").status_code == 403

    admin = client
    login(admin)  # legacy shared login acts as household admin
    overview = admin.get("/api/admin/overview")
    assert overview.status_code == 200
    data = overview.get_json()
    assert data["stats"]["users"] >= 1
    dave = [u for u in data["users"] if u["email"] == "dave@example.com"][0]
    assert dave["role"] == "user"
    assert admin.get("/admin").status_code == 200

    # Recipes live on their own admin page/API, separate from the dashboard.
    rec_page = admin.get("/admin/recipes")
    assert rec_page.status_code == 200
    assert b"admin-recipe-search" in rec_page.data
    recs = admin.get("/api/admin/recipes")
    assert recs.status_code == 200
    rec_data = recs.get_json()
    assert rec_data["ok"] is True
    assert rec_data["stats"]["recipes"] == len(rec_data["recipes"])
    assert any(r["title"] for r in rec_data["recipes"])

    r = admin.post(f"/api/admin/users/{dave['id']}/action", json={"action": "make_admin"})
    assert r.get_json()["ok"] is True
    overview = admin.get("/api/admin/overview").get_json()
    assert [u for u in overview["users"] if u["id"] == dave["id"]][0]["role"] == "admin"
    r = admin.post(f"/api/admin/users/{dave['id']}/action", json={"action": "remove_admin"})
    assert r.get_json()["ok"] is True

    r = admin.post(f"/api/admin/users/{dave['id']}/action", json={"action": "deactivate"})
    assert r.get_json()["ok"] is True
    # Disabled user's existing session stops working and they can't sign in.
    assert user.get("/api/recipes").status_code == 401
    fresh = appmod.app.test_client()
    bad = fresh.post("/login", data={"email": "dave@example.com", "password": "s3cret-pass"})
    assert bad.status_code == 200
    assert "disabled" in bad.get_data(as_text=True).lower()


def test_password_reset_flow_via_admin_link(client):
    user = appmod.app.test_client()
    _register(user, "erin@example.com", password="old-password", name="Erin")
    admin = client
    login(admin)
    overview = admin.get("/api/admin/overview").get_json()
    erin = [u for u in overview["users"] if u["email"] == "erin@example.com"][0]
    r = admin.post(f"/api/admin/users/{erin['id']}/action", json={"action": "reset_link"})
    link = r.get_json()["link"]
    assert "/reset-password/" in link
    token = link.rsplit("/reset-password/", 1)[1]

    anon = appmod.app.test_client()
    assert anon.get(f"/reset-password/{token}").status_code == 200
    r = anon.post(f"/reset-password/{token}", data={
        "password": "new-password-1", "password2": "new-password-1",
    })
    assert r.status_code == 302
    # Token is single-use.
    assert anon.get(f"/reset-password/{token}").status_code == 400
    # Old password no longer works; new one does.
    check = appmod.app.test_client()
    assert check.post("/login", data={"email": "erin@example.com", "password": "old-password"}).status_code == 200
    ok = check.post("/login", data={"email": "erin@example.com", "password": "new-password-1"})
    assert ok.status_code == 302
    assert check.get("/api/recipes").status_code == 200


def test_public_landing_shows_public_recipes_only(client):
    owner = appmod.app.test_client()
    _register(owner, "frank@example.com", name="Frank")
    _new_recipe(owner, "Frank Public Stew", visibility="public")
    _new_recipe(owner, "Frank Private Pie", visibility="private")
    anon = appmod.app.test_client()
    html = anon.get("/").get_data(as_text=True)
    assert "Frank Public Stew" in html
    assert "Frank Private Pie" not in html


def test_help_api_builtin_guide(client):
    r = client.get("/api/help?page=/shopping")
    assert r.status_code == 200
    d = r.get_json()
    assert d["ok"] is True
    assert d["ai_enabled"] is False
    assert any("shopping" in s.lower() for s in d["suggestions"])

    r = client.post("/api/help/ask", json={"question": "How do I add a recipe?", "page": "/"})
    d = r.get_json()
    assert d["ok"] is True and d["source"] == "guide"
    assert "recipe" in d["answer"].lower()

    r = client.post("/api/help/ask", json={"question": "What is the capital of France?"})
    d = r.get_json()
    assert "only help with how to use Chefai" in d["answer"]

    # Signed-out visitors can still use help, but no personal data is exposed.
    anon = appmod.app.test_client()
    assert anon.post("/api/help/ask", json={"question": "How does the meal planner work?"}).status_code == 200


def test_help_ai_receives_only_guide_and_question(client, monkeypatch):
    _register(client, "helpy@example.com", name="Helpy")
    _new_recipe(client, "Secret AI Soup")
    admin = appmod.app.test_client()
    login(admin)
    r = admin.post("/api/admin/settings", json={
        "help_api_key": "test-key",
        "help_api_base": "https://example.test/v1",
        "help_model": "test-model",
    })
    assert r.get_json()["help_ai_enabled"] is True

    captured = {}

    class FakeResp:
        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": {"content": "Open the ☰ menu."}}]}

    def fake_post(url, headers=None, json=None, timeout=None):
        captured.update({"url": url, "headers": headers, "json": json})
        return FakeResp()

    monkeypatch.setattr(appmod.requests, "post", fake_post)

    r = client.post("/api/help/ask", json={"question": "Where is the menu?", "page": "/shopping"})
    d = r.get_json()
    assert d["ok"] is True and d["source"] == "ai"
    assert d["answer"] == "Open the ☰ menu."
    sent = str(captured["json"])
    assert "Secret AI Soup" not in sent
    assert "helpy@example.com" not in sent
    assert "APP HELP GUIDE" in captured["json"]["messages"][0]["content"]
    assert captured["url"] == "https://example.test/v1/chat/completions"
    assert captured["headers"]["Authorization"] == "Bearer test-key"


def test_recipe_name_sort_ignores_symbols_and_numbers(client):
    assert appmod.recipe_sort_key("🍕 Pizza") == "pizza"
    assert appmod.recipe_sort_key("1-Pot Pasta") == "potpasta"
    assert appmod.recipe_sort_key("“Best” Cake") == "bestcake"
    assert appmod.recipe_sort_key("Éclair") == "eclair"

    login(client)
    for title in ["🍕 Pizza qzsort", "2-Zebra qzsort", "1-Apple qzsort", "“Best” Cake qzsort"]:
        _new_recipe(client, title, visibility="public")
    rows = client.get("/api/recipes?sort=name&q=qzsort").get_json()
    titles = [r["title"] for r in rows]
    assert titles == [
        "1-Apple qzsort", "“Best” Cake qzsort", "🍕 Pizza qzsort", "2-Zebra qzsort",
    ], titles


def test_default_visibility_setting_private_shared_and_ask(client):
    _register(client, "vis-pref@example.com", name="Vis Pref")
    assert client.get("/settings").status_code == 200
    # Registered accounts default to shared.
    assert appmod.default_visibility_setting() == "shared"

    r = client.post("/api/settings/default-visibility", json={"value": "shared"})
    assert r.status_code == 200 and r.get_json()["default_visibility"] == "shared"
    rid = _new_recipe(client, "Shared By Default Stew", visibility="")
    loc = client.get(f"/recipe/{rid}").request.path
    assert appmod.get_recipe(rid)["visibility"] == "public"
    assert 'id="ask-share-modal"' not in client.get(loc).get_data(as_text=True)

    r = client.post("/api/settings/default-visibility", json={"value": "private"})
    assert r.status_code == 200
    rid = _new_recipe(client, "Private By Default Pie", visibility="")
    assert appmod.get_recipe(rid)["visibility"] == "private"
    page = client.get(f"/recipe/{rid}").get_data(as_text=True)
    assert 'id="ask-share-modal"' not in page

    # Ask mode saves privately, then redirects to the popup asking share/private.
    r = client.post("/api/settings/default-visibility", json={"value": "ask"})
    assert r.status_code == 200
    data = {
        "title": "Ask Me Curry",
        "category": "Other",
        "servings": "2",
        "difficulty": "Easy",
        "prep_time": "5",
        "cook_time": "10",
        "instructions": "Cook it.",
        "notes": "",
        "ingredient_name": ["salt"],
        "ingredient_qty": ["1"],
        "ingredient_unit": ["g"],
        "ingredient_optional": [""],
        "ingredient_section": [""],
    }
    resp = client.post("/recipe/new", data=data, content_type="multipart/form-data")
    assert resp.status_code == 302
    assert "ask_share=1" in resp.headers["Location"]
    ask_rid = int(resp.headers["Location"].split("/recipe/")[1].split("?")[0])
    assert appmod.get_recipe(ask_rid)["visibility"] == "private"
    ask_page = client.get(f"/recipe/{ask_rid}?ask_share=1").get_data(as_text=True)
    assert 'id="ask-share-modal"' in ask_page and "Share publicly" in ask_page
    # Direct visit without the query no longer nags.
    plain_page = client.get(f"/recipe/{ask_rid}").get_data(as_text=True)
    assert 'id="ask-share-modal"' not in plain_page

    r = client.post(f"/api/recipes/{ask_rid}/visibility", json={"visibility": "public"})
    assert r.get_json()["ok"] is True
    assert appmod.get_recipe(ask_rid)["visibility"] == "public"

    # Bad value and signed-out calls are rejected.
    assert client.post("/api/settings/default-visibility", json={"value": "bogus"}).status_code == 400
    anon = appmod.app.test_client()
    assert anon.post("/api/settings/default-visibility", json={"value": "shared"}).status_code == 401


def test_legacy_shared_login_keeps_shared_default_and_ask_mode(client):
    login(client)
    assert appmod.default_visibility_setting() == "shared"
    rid = _new_recipe(client, "Household Default Soup", visibility="")
    assert appmod.get_recipe(rid)["visibility"] == "public"
    assert client.post("/api/settings/default-visibility", json={"value": "ask"}).status_code == 200
    assert appmod.default_visibility_setting() == "ask"
    assert client.post("/api/settings/default-visibility", json={"value": "private"}).status_code == 200
    rid = _new_recipe(client, "Household Private Soup", visibility="")
    assert appmod.get_recipe(rid)["visibility"] == "private"
    # Restore shared for any later tests using the legacy login.
    assert client.post("/api/settings/default-visibility", json={"value": "shared"}).status_code == 200


def test_donate_link_setting_shows_on_landing_and_settings(client):
    anon = appmod.app.test_client()
    html = anon.get("/").get_data(as_text=True)
    assert "Buy Ben a coffee" not in html
    assert "Donate $5" not in html

    login(client)
    r = client.post("/api/admin/settings", json={"donate_url": "https://ko-fi.com/chefai"})
    assert r.get_json()["ok"] is True
    ov = client.get("/api/admin/overview").get_json()
    assert ov["settings"]["donate_url"] == "https://ko-fi.com/chefai"

    html = anon.get("/").get_data(as_text=True)
    assert "Buy Ben a coffee" in html
    assert 'href="https://ko-fi.com/chefai"' in html
    assert "Donate $5" in html

    settings_html = client.get("/settings").get_data(as_text=True)
    assert "Support Chefai" in settings_html
    assert 'href="https://ko-fi.com/chefai"' in settings_html
    assert "Donate $5" in settings_html

    # Unsafe non-http links are ignored rather than rendered.
    r = client.post("/api/admin/settings", json={"donate_url": "javascript:alert(1)"})
    assert r.get_json()["ok"] is True
    html = anon.get("/").get_data(as_text=True)
    assert "javascript:alert" not in html
    assert "Buy Ben a coffee" not in html

    # Clearing the setting hides the buttons again.
    client.post("/api/admin/settings", json={"donate_url": ""})
    html = anon.get("/").get_data(as_text=True)
    assert "Buy Ben a coffee" not in html


def test_header_shows_google_avatar_instead_of_menu_bars(client):
    import sqlite3

    pic = "https://lh3.googleusercontent.com/a/test-avatar=s96-c"
    cn = sqlite3.connect(appmod.DB_PATH)
    cur = cn.execute(
        "INSERT INTO users (email, name, password_hash, google_sub, avatar, role)"
        " VALUES (?, ?, '', ?, ?, 'user')",
        ("avatar-header@example.com", "Avatar Header", "sub-avatar-header", pic),
    )
    uid = cur.lastrowid
    uv = cn.execute("SELECT token_version FROM users WHERE id = ?", (uid,)).fetchone()[0]
    cn.commit()
    cn.close()
    try:
        with client.session_transaction() as sess:
            sess["user_id"] = uid
            sess["uv"] = uv
        html = client.get("/").get_data(as_text=True)
        assert 'class="btn topmenubtn has-avatar"' in html
        assert 'class="topmenubtn-avatar"' in html
        assert f'src="{pic}"' in html
        assert 'referrerpolicy="no-referrer"' in html
        assert "topmenubtn-glyph" in html  # kept as no-JS/load-failure fallback
    finally:
        cn = sqlite3.connect(appmod.DB_PATH)
        cn.execute("DELETE FROM users WHERE id = ?", (uid,))
        cn.commit()
        cn.close()

    # Shared-password / password-only sessions keep the three-bar menu button.
    shared = appmod.app.test_client()
    login(shared)
    html = shared.get("/").get_data(as_text=True)
    assert '<img class="topmenubtn-avatar"' not in html
    assert 'class="btn topmenubtn"' in html
    assert 'class="btn topmenubtn has-avatar"' not in html


def test_google_login_refreshes_profile_picture(client, monkeypatch):
    import sqlite3

    email = "avatar-refresh@example.com"
    old_pic = "https://lh3.googleusercontent.com/a/old=s96-c"
    new_pic = "https://lh3.googleusercontent.com/a/new=s96-c"
    cn = sqlite3.connect(appmod.DB_PATH)
    cur = cn.execute(
        "INSERT INTO users (email, name, password_hash, google_sub, avatar, role)"
        " VALUES (?, ?, '', ?, ?, 'user')",
        (email, "Avatar Refresh", "sub-avatar-refresh", old_pic),
    )
    uid = cur.lastrowid
    cn.commit()
    cn.close()
    try:
        monkeypatch.setattr(appmod, "google_configured", lambda: True)
        monkeypatch.setattr(
            appmod, "_google_exchange_and_profile",
            lambda code, uri: {
                "sub": "sub-avatar-refresh", "email": email,
                "email_verified": True, "name": "Avatar Refresh",
                "picture": new_pic,
            },
        )
        with client.session_transaction() as sess:
            sess["oauth_state"] = "state-123"
        r = client.get("/auth/google/callback?state=state-123&code=abc")
        assert r.status_code == 302

        cn = sqlite3.connect(appmod.DB_PATH)
        stored = cn.execute(
            "SELECT avatar FROM users WHERE id = ?", (uid,)
        ).fetchone()[0]
        cn.close()
        assert stored == new_pic

        html = client.get("/").get_data(as_text=True)
        assert "has-avatar" in html and f'src="{new_pic}"' in html

        # Only clean HTTPS picture URLs are accepted from the profile payload.
        assert appmod._google_picture_url({"picture": "javascript:alert(1)"}) == ""
        assert appmod._google_picture_url({"picture": "http://example.com/x.png"}) == ""
        assert appmod._google_picture_url({"picture": ""}) == ""
    finally:
        cn = sqlite3.connect(appmod.DB_PATH)
        cn.execute("DELETE FROM users WHERE id = ?", (uid,))
        cn.commit()
        cn.close()
