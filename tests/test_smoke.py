import os
import tempfile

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
    assert client.get("/").status_code == 302
    assert client.get("/api/recipes").status_code == 401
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
    assert milk and milk[0]["category"] == "Dairy & Eggs"
    r = client.post("/api/shopping/delete", json={"ids": [milk[0]["id"]]})
    assert r.get_json()["ok"] is True


def test_parse_and_metric():
    name, qty, unit = appmod.parse_ingredient_text("2 lbs ground beef")
    assert name == "ground beef"
    mqty, munit = appmod.to_metric(qty, unit)
    assert munit == "g" and mqty == 907
    assert appmod.infer_category("chicken stock") == "Pantry"
    assert appmod.infer_category("bacon") == "Deli & Chilled"
    assert appmod.infer_category("salmon fillet") == "Seafood"