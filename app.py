import hashlib
import hmac
import io
import json
import os
import re
import secrets
import smtplib
import sqlite3
import ssl
import time
import unicodedata
from datetime import date, datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path
from urllib.parse import urlencode, urljoin, urlparse

from flask import (Flask, abort, g, jsonify, redirect, render_template, request,
                   send_from_directory, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

from help_content import (
    HELP_TOPICS, guide_context_text, help_suggestions, page_label, search_help,
)

try:
    from PIL import Image as PILImage, ImageDraw as PILImageDraw, ImageOps
except ImportError:  # Pillow optional; uploads keep original bytes instead
    PILImage = None
    ImageOps = None
    PILImageDraw = None

try:
    import requests
except ImportError:
    requests = None
try:
    from curl_cffi import requests as cffi_requests
except Exception:  # browser-impersonating client (best effort)
    cffi_requests = None
try:
    from bs4 import BeautifulSoup
except ImportError:
    BeautifulSoup = None
try:
    from recipe_scrapers import scrape_me as _scrape_me, scrape_html as _scrape_html
except Exception:  # recipe-scrapers/tldextract optional
    _scrape_me = None
    _scrape_html = None

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("RECIPES_DB", BASE_DIR / "recipes.db"))
UPLOAD_DIR = BASE_DIR / "uploads"
PORT = int(os.environ.get("RECIPES_PORT", "5000"))


def _load_secret_key():
    """Stable session key from env, or a generated file next to the app."""
    env = os.environ.get("RECIPES_SECRET", "").strip()
    if env:
        return env
    path = BASE_DIR / ".secret"
    try:
        if path.exists():
            val = path.read_text().strip()
            if val:
                return val
        val = secrets.token_hex(32)
        path.write_text(val)
        os.chmod(path, 0o600)
        return val
    except OSError:
        return secrets.token_hex(32)


APP_PASSWORD = os.environ.get("RECIPES_PASSWORD", "").strip()
VISION_API_KEY = os.environ.get("VISION_API_KEY", "").strip()

_RESET_TOKEN_TTL = timedelta(hours=1)
_SETTING_ENV = {
    "public_url": "RECIPES_PUBLIC_URL",
    "google_client_id": "GOOGLE_CLIENT_ID",
    "google_client_secret": "GOOGLE_CLIENT_SECRET",
    "smtp_host": "RECIPES_SMTP_HOST",
    "smtp_port": "RECIPES_SMTP_PORT",
    "smtp_user": "RECIPES_SMTP_USER",
    "smtp_password": "RECIPES_SMTP_PASSWORD",
    "smtp_from": "RECIPES_SMTP_FROM",
    "resend_api_key": "RESEND_API_KEY",
    "allow_registration": "RECIPES_ALLOW_REGISTRATION",
    "help_api_key": "RECIPES_HELP_API_KEY",
    "help_api_base": "RECIPES_HELP_API_BASE",
    "help_model": "RECIPES_HELP_MODEL",
    "donate_url": "RECIPES_DONATE_URL",
}
_GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
_GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
_GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _env_admin_emails():
    raw = os.environ.get("RECIPES_ADMIN_EMAILS", "")
    return {e.strip().lower() for e in raw.split(",") if e.strip()}

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024
app.secret_key = _load_secret_key()
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=timedelta(days=365),
)

SEED_CATEGORIES = [
    ("Meat-based", "🥩"),
    ("Chicken", "🍗"),
    ("Fish & seafood", "🐟"),
    ("Breads & baking", "🍞"),
    ("Vegetarian", "🥬"),
    ("Vegan", "🌱"),
]

SEED_RECIPES = [
    {
        "title": "Classic Beef Stir Fry",
        "category": "Meat-based",
        "servings": 4,
        "difficulty": "Easy",
        "prep_time": 15,
        "cook_time": 10,
        "instructions": (
            "Slice the beef thinly against the grain and toss with soy sauce and cornflour.\n"
            "Heat a wok on high, add oil and sear the beef in batches until browned. Set aside.\n"
            "Stir-fry the vegetables for 2–3 minutes until crisp-tender.\n"
            "Return the beef to the wok, pour in the sauce and toss for 1 minute until glossy.\n"
            "Serve hot over steamed rice."
        ),
        "ingredients": [
            ("beef sirloin", 500, "g", 0),
            ("broccoli", 2, "heads", 0),
            ("red bell pepper", 1, "", 0),
            ("carrot", 2, "", 0),
            ("soy sauce", 3, "tbsp", 0),
            ("cornflour", 1, "tbsp", 0),
            ("garlic", 3, "cloves", 0),
            ("ginger", 1, "thumb", 0),
            ("cooking oil", 2, "tbsp", 0),
            ("steamed rice", 4, "servings", 0),
        ],
    },
    {
        "title": "Hearty Beef Chili",
        "category": "Meat-based",
        "servings": 6,
        "difficulty": "Medium",
        "prep_time": 20,
        "cook_time": 90,
        "instructions": (
            "Brown the beef in a large pot, then set aside.\n"
            "Sauté onion, garlic and chili until fragrant.\n"
            "Add beef back with tomatoes, beans and spices.\n"
            "Simmer covered for 1 hour, adding stock as needed.\n"
            "Season to taste and serve with sour cream and grated cheese."
        ),
        "ingredients": [
            ("minced beef", 750, "g", 0),
            ("onion", 1, "", 0),
            ("garlic", 4, "cloves", 0),
            ("red kidney beans", 400, "g", 0),
            ("chopped tomatoes", 800, "g", 0),
            ("beef stock", 250, "ml", 0),
            ("chili powder", 2, "tbsp", 0),
            ("cumin", 1, "tsp", 0),
            ("olive oil", 2, "tbsp", 0),
            ("sour cream", 1, "tub", 1),
            ("cheddar cheese", 100, "g", 1),
        ],
    },
    {
        "title": "Creamy Chicken & Mushroom Pasta",
        "category": "Chicken",
        "servings": 4,
        "difficulty": "Easy",
        "prep_time": 10,
        "cook_time": 25,
        "instructions": (
            "Cook the pasta in salted water until al dente.\n"
            "Sear chicken breast seasoned with salt and pepper, then slice.\n"
            "Sauté garlic and mushrooms in the same pan.\n"
            "Add cream and stock, simmer until slightly thickened.\n"
            "Toss with pasta and chicken, season and serve with parmesan."
        ),
        "ingredients": [
            ("chicken breast", 500, "g", 0),
            ("penne", 400, "g", 0),
            ("mushrooms", 250, "g", 0),
            ("garlic", 2, "cloves", 0),
            ("double cream", 200, "ml", 0),
            ("chicken stock", 150, "ml", 0),
            ("parmesan", 50, "g", 1),
            ("butter", 1, "tbsp", 0),
        ],
    },
    {
        "title": "Baked Salmon with Lemon Butter",
        "category": "Fish & seafood",
        "servings": 2,
        "difficulty": "Easy",
        "prep_time": 5,
        "cook_time": 15,
        "instructions": (
            "Preheat the oven to 200°C.\n"
            "Place salmon fillets on a lined tray.\n"
            "Melt butter with garlic and lemon juice, brush over the salmon.\n"
            "Bake for 12–15 minutes until just cooked through.\n"
            "Garnish with dill and lemon wedges."
        ),
        "ingredients": [
            ("salmon fillet", 2, "", 0),
            ("butter", 40, "g", 0),
            ("garlic", 1, "clove", 0),
            ("lemon", 1, "", 0),
            ("dill", 1, "handful", 0),
            ("asparagus", 200, "g", 1),
        ],
    },
    {
        "title": "Garden Vegetable Curry",
        "category": "Vegetarian",
        "servings": 4,
        "difficulty": "Medium",
        "prep_time": 15,
        "cook_time": 30,
        "instructions": (
            "Toast the spices for 1 minute in a dry hot pan.\n"
            "Add oil, onion and garlic, cook until soft.\n"
            "Add coconut milk, tomatoes and all the vegetables.\n"
            "Simmer 20 minutes until the veg are tender.\n"
            "Finish with spinach and coriander, serve with rice or naan."
        ),
        "ingredients": [
            ("potatoes", 3, "", 0),
            ("carrots", 2, "", 0),
            ("cauliflower", 0.5, "head", 0),
            ("green beans", 200, "g", 0),
            ("cherry tomatoes", 200, "g", 0),
            ("onion", 1, "", 0),
            ("garlic", 3, "cloves", 0),
            ("coconut milk", 400, "ml", 0),
            ("curry powder", 2, "tbsp", 0),
            ("cumin", 1, "tsp", 0),
            ("spinach", 100, "g", 0),
            ("fresh coriander", 1, "handful", 0),
        ],
    },
    {
        "title": "Chickpea & Spinach Coconut Soup",
        "category": "Vegan",
        "servings": 4,
        "difficulty": "Easy",
        "prep_time": 10,
        "cook_time": 25,
        "instructions": (
            "Sauté onion and garlic in oil until translucent.\n"
            "Add cumin, turmeric and a pinch of chili.\n"
            "Pour in coconut milk and maybe 300 ml water.\n"
            "Add chickpeas and simmer 15 minutes.\n"
            "Stir in spinach until wilted. Season with lemon and salt."
        ),
        "ingredients": [
            ("chickpeas", 400, "g", 0),
            ("spinach", 150, "g", 0),
            ("coconut milk", 400, "ml", 0),
            ("onion", 1, "", 0),
            ("garlic", 2, "cloves", 0),
            ("turmeric", 1, "tsp", 0),
            ("cumin", 1, "tsp", 0),
            ("chili flakes", 0.5, "tsp", 0),
            ("lemon", 1, "", 0),
        ],
    },
]

# Ordered shopping-list food groups (aisle order), used to auto-categorise items.
SHOP_THEME_PRESETS = [
    ("purple", "#9b6ae9"),
    ("orange", "#e9643a"),
    ("blue", "#3a8de9"),
    ("green", "#4caf6a"),
    ("rose", "#e95a8d"),
]
SHOP_CURRENCIES = ["NZD", "AUD", "USD", "GBP", "EUR", "CAD"]

SHOP_CATEGORIES = [
    ("🧅 Produce",),
    ("🌾 Eggs & bread",),
    ("🥩 Meat & Poultry",),
    ("🥛 Dairy",),
    ("🐟 Seafood",),
    ("🥓 Deli & Chilled",),
    ("❄️ Frozen",),
    ("🥫 Canned",),
    ("🍚 Dry goods",),
    ("🛒 Pantry",),
    ("🥤 Drinks",),
    ("🧴 Household",),
    ("🧺 Laundry",),
    ("🧂 Other",),
]

_PANTRY_KW = [
    "salt", "pepper", "spice", "oil", "vinegar", "soy", "sauce", "stock",
    "broth", "stock cube", "mustard", "ketchup", "mayonnaise", "turmeric",
    "cumin", "paprika", "curry", "cinnamon", "nutmeg", "coconut milk",
    "paste", "taco", "seasoning", "lemon juice", "soda water", "tonic",
    "olive", "powder", "dressing", "peanut",
]

_CANNED_KW = [
    "canned", "tinned", "tin", "tins", "can of", "cans", "spam",
    "baked bean", "baked beans", "potted",
]

_DRY_GOODS_KW = [
    "flour", "self raising flour", "bread flour", "cornflour", "corn starch",
    "starch", "sugar", "brown sugar", "caster sugar", "icing sugar",
    "rice", "pasta", "spaghetti", "noodle", "vermicelli", "quinoa",
    "couscous", "bulgur", "barley", "oats", "porridge", "oatmeal",
    "cereal", "muesli", "granola", "chickpea", "chick peas", "lentil",
    "kidney bean", "pinto bean", "black bean", "mixed bean", "cannellini",
    "butter bean", "borlotti", "adzuki", "split pea", "breadcrumb",
    "yeast", "baking", "honey", "syrup", "jam", "preserve", "chocolate",
    "cocoa", "vanilla", "desiccated", "popped",
]

_LAUNDRY_KW = [
    "laundry", "detergent", "fabric softener", "softener", "washing powder",
    "wash powder", "stain remover", "prewash", "pre-wash", "persil", "surf",
    "omo", "dynamo", "tide",
]

_PRODUCE_KW = [
    "broccoli", "cauliflower", "cabbage", "brussel", "leek", "onion",
    "shallot", "garlic", "ginger", "celery", "carrot", "turnip", "beet",
    "beetroot", "radish", "potato", "sweet potato", "yam", "avocado", "tomato",
    "pepper", "cucumber", "aubergine", "eggplant", "zucchini", "courgette",
    "squash", "pumpkin", "green bean", "snap pea", "peas", "corn",
    "mushroom", "asparagus", "spinach", "kale", "lettuce", "salad",
    "rocket", "arugula", "coriander", "parsley", "dill", "basil", "mint",
    "chive", "thyme", "rosemary", "sage", "oregano", "spring onion",
    "scallion", "chili", "chilli", "lemon", "lime", "orange", "apple",
    "banana", "berry", "berries", "grape", "fruit", "watermelon", "melon",
    "pineapple", "mango", "peach", "plum", "nectarine", "pear", "carrot",
]

_MEAT_KW = [
    "beef", "chicken", "pork", "lamb", "turkey", "duck", "goose", "veal",
    "venison", "steak", "tenderloin", "brisket", "rib", "skewer", "mince",
    "minced meat", "mincemeat", "minced beef", "minced pork", "minced lamb",
    "ground beef", "ground pork", "ground turkey", "ground chicken",
    "ground meat", "meat", "meatball", "burger", "chop", "breast",
    "drumstick", "thigh", "liver", "kebab", "banger",
]

_DELI_KW = [
    "bacon", "ham", "gammon", "salami", "chorizo", "prosciutto",
    "mortadella", "pepperoni", "pastrami", "pancetta", "speck",
    "guanciale", "sausage", "hot dog", "frankfurter", "bratwurst",
    "cabanossi", "kransky", "cold cuts", "deli", "luncheon", "pate",
]

_FISH_KW = [
    "fish", "salmon", "tuna", "cod", "haddock", "trout", "shrimp", "prawn",
    "scallop", "mussel", "crab", "oyster", "anchovy", "anchovies", "sardine",
    "sardines", "mackerel", "seafood", "calamari", "squid", "basa",
    "lobster", "crayfish", "clams", "octopus", "eel", "whitebait", "fishcake",
]

_RECIPE_BAKERY_KW = [
    "biscuit", "biscuit mix", "scone", "muffin", "muffins", "donut", "donuts",
    "doughnut", "doughnuts", "banana bread", "sweet bread", "pancake",
    "pancakes", "waffle", "waffles", "crumpet", "crumpets", "yeast", "flour",
    "self raising flour", "self-rising flour", "bread flour", "cornflour",
    "baking powder", "baking soda", "bicarbonate of soda", "shortcrust",
    "puff pastry", "shortbread", "cookie dough", "cake flour", "jam drops",
]

_DRINKS_KW = [
    "juice", "soda", "cola", "lemonade", "soft drink", "cordial", "coffee",
    "tea", "beer", "cider", "wine", "water", "sparkling water", "tonic",
    "smoothie", "energy drink",
]

_HOUSEHOLD_KW = [
    "toilet paper", "paper towel", "kitchen towel", "soap", "shampoo",
    "conditioner", "toothpaste", "toothbrush", "deodorant", "dish wash",
    "dish soap", "dishwasher", "cleaning", "bleach", "bin bag",
    "garbage bag", "rubbish bag", "battery", "batteries", "foil",
    "cling film", "cling wrap", "glad wrap", "plastic wrap", "tissue",
    "tissues", "aluminium",
]

_CONDIMENT_KW = ["fish sauce", "oyster sauce", "worcestershire sauce",
                 "stock", "broth", "bouillon", "consomme", "consommé"]

_DAIRY_KW = [
    "milk", "cream", "butter", "cheese", "yogurt", "yoghurt",
    "mozzarella", "parmesan", "cheddar", "feta", "ricotta", "greek",
    "sour cream", "brie", "camembert", "philadelphia", "mascarpone",
    "quark", "crème", "creme fraiche", "margarine",
]

_BAKERY_KW = [
    "bread", "baguette", "roll", "bagel", "pita", "tortilla", "flatbread",
    "bun", "loaf", "toast", "croissant", "crumpet", "ciabatta", "naan",
    "kaiser", "wraps", "chapati", "naan", "english muffin", "bagel",
    "cracker", "egg",
]

_FROZEN_KW = ["frozen", "ice cream", "icecream", "peas frozen"]


def _kw_match(text, words):
    """Whole-word keyword match (plural-tolerant), avoiding substring traps
    like 'mince' in 'minced garlic' or 'ham' in 'graham'."""
    for w in words:
        if re.search(r"\b" + re.escape(w) + r"(?:e?s)?\b", text):
            return True
    return False


def infer_category(name):
    """Guess a supermarket aisle from an ingredient name."""
    lower = (name or "").lower()

    def _has(words):
        return _kw_match(lower, words)

    if _has(_FROZEN_KW):
        return "Frozen"
    if _has(_CANNED_KW):
        return "Canned"
    if _has(_LAUNDRY_KW):
        return "Laundry"
    if _has(_HOUSEHOLD_KW):
        return "Household"
    if _has(_CONDIMENT_KW):
        return "Pantry"
    if _has(_DELI_KW):
        return "Deli & Chilled"
    if _has(_MEAT_KW):
        return "Meat & Poultry"
    if _has(_FISH_KW):
        return "Seafood"
    if _has(_DAIRY_KW):
        return "Dairy"
    if _has(_BAKERY_KW):
        return "Eggs & bread"
    if _has(_DRINKS_KW) and not _has(["water chestnut", "watermelon", "melon"]):
        return "Drinks"
    if _has(_PANTRY_KW):
        return "Pantry"
    if _has(_DRY_GOODS_KW):
        return "Dry goods"
    if _has(_PRODUCE_KW):
        return "Produce"
    return "Other"


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
        g.db.execute("PRAGMA journal_mode = WAL")
        g.db.execute("PRAGMA synchronous = FULL")
    return g.db


@app.teardown_appcontext
def close_db(exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def get_setting(key, default=""):
    """Read a site setting: environment overrides the admin-editable DB value."""
    env_name = _SETTING_ENV.get(key)
    if env_name:
        val = os.environ.get(env_name)
        if val is not None and val.strip() != "":
            return val.strip()
    row = get_db().execute(
        "SELECT value FROM app_settings WHERE key = ?", (key,)
    ).fetchone()
    if row is not None and row["value"] is not None:
        return str(row["value"]).strip()
    return default


def donate_link():
    """Public donation link for the coffee buttons; blank disables them."""
    url = get_setting("donate_url").strip()
    if not url.lower().startswith(("http://", "https://")):
        return ""
    return url


def set_setting(key, value):
    db = get_db()
    db.execute(
        "INSERT INTO app_settings (key, value) VALUES (?, ?)"
        " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, str(value or "")),
    )


def current_user():
    """The signed-in registered user row as a dict, or None."""
    # Cache within the app context, keyed by the session identity. In production
    # each request has a fresh app context; keying also keeps tests (and any
    # long-lived context) from leaking one client's user into another's request.
    key = (session.get("user_id"), session.get("uv"), session.get("auth"))
    if getattr(g, "_current_user_key", None) == key:
        return g._current_user
    user = None
    uid = key[0]
    if uid:
        row = get_db().execute(
            "SELECT * FROM users WHERE id = ?", (uid,)
        ).fetchone()
        if (row is not None and row["is_active"]
                and session.get("uv") == row["token_version"]):
            user = dict(row)
    g._current_user_key = key
    g._current_user = user
    return user


def legacy_session_active():
    return bool(session.get("auth")) and current_user() is None


def is_authenticated():
    return current_user() is not None or legacy_session_active()


def is_admin():
    user = current_user()
    if user is not None:
        return user.get("role") == "admin"
    return legacy_session_active()


def data_owner_id():
    """Personal-data scope: the registered user's id, or NULL for the shared household login."""
    user = current_user()
    return user["id"] if user else None


_DEFAULT_VISIBILITY_CHOICES = ("private", "shared", "ask")


def default_visibility_setting():
    """Preference for newly added recipes: 'private', 'shared' or 'ask'.

    Shared is the default for both registered accounts and the legacy
    shared-household login. Accounts can still choose private or ask.
    """
    user = current_user()
    if user is not None:
        raw = user.get("default_visibility") or "shared"
        fallback = "shared"
    elif legacy_session_active():
        raw = get_setting("legacy_default_visibility") or "shared"
        fallback = "shared"
    else:
        return "shared"
    val = str(raw).strip().lower()
    if val == "public":
        val = "shared"
    return val if val in _DEFAULT_VISIBILITY_CHOICES else fallback


def account_payload(user):
    if not user:
        return None
    return {
        "id": user["id"],
        "email": user["email"],
        "name": user.get("name") or "",
        "role": user.get("role") or "user",
        "avatar": user.get("avatar") or "",
        "has_password": bool(user.get("password_hash")),
        "google_linked": bool(user.get("google_sub")),
    }


def safe_next(raw, default=None):
    nxt = raw or ""
    if nxt.startswith("/") and not nxt.startswith("//") and not nxt.startswith("/\\"):
        return nxt
    return default or url_for("index")


def recipe_viewer_key():
    """Stable key for per-user recipe hides, or None for signed-out visitors."""
    user = current_user()
    if user is not None:
        return f"user:{user['id']}"
    if legacy_session_active():
        return "legacy"
    return None


def is_recipe_hidden(recipe_id, viewer_key=None):
    """True when this viewer previously removed the recipe from their box."""
    if recipe_id is None:
        return False
    key = recipe_viewer_key() if viewer_key is None else viewer_key
    if key is None:
        return False
    row = get_db().execute(
        "SELECT 1 FROM recipe_hides WHERE recipe_id = ? AND viewer_key = ?",
        (recipe_id, key),
    ).fetchone()
    return row is not None


def recipe_visibility_sql(alias="r"):
    """SQL predicate + params limiting recipes to what the current viewer may see."""
    key = recipe_viewer_key()
    hide_sql, hide_params = "", []
    if key is not None:
        hide_sql = (
            f" AND NOT EXISTS (SELECT 1 FROM recipe_hides rh"
            f" WHERE rh.recipe_id = {alias}.id AND rh.viewer_key = ?)"
        )
        hide_params = [key]
    if is_admin():
        return "1=1" + hide_sql, hide_params
    if not is_authenticated():
        return f"{alias}.visibility = 'public'", []
    user = current_user()
    if user is not None:
        return (
            f"({alias}.visibility = 'public' OR {alias}.owner_id = ?)" + hide_sql,
            [user["id"]] + hide_params,
        )
    return (
        f"({alias}.visibility = 'public' OR {alias}.owner_id IS NULL)" + hide_sql,
        hide_params,
    )


def can_view_recipe(recipe):
    if not recipe:
        return False
    if is_recipe_hidden(recipe.get("id")):
        return False
    if is_admin():
        return True
    if (recipe.get("visibility") or "public") == "public":
        return True
    if not is_authenticated():
        return False
    user = current_user()
    if user is not None:
        return recipe.get("owner_id") == user["id"]
    return recipe.get("owner_id") is None


def can_edit_recipe(recipe):
    if not recipe or not is_authenticated():
        return False
    if is_admin():
        return True
    user = current_user()
    if user is not None:
        return recipe.get("owner_id") == user["id"]
    return recipe.get("owner_id") is None


def _client_base_url():
    configured = get_setting("public_url").rstrip("/")
    if configured:
        return configured
    proto = (request.headers.get("X-Forwarded-Proto") or "").split(",")[0].strip()
    if not proto:
        proto = request.scheme
    host = (request.headers.get("X-Forwarded-Host") or request.host).strip()
    return f"{proto}://{host}"


def google_configured():
    return bool(get_setting("google_client_id") and get_setting("google_client_secret"))


def google_redirect_uri():
    return _client_base_url() + url_for("google_callback")


def registration_enabled():
    val = get_setting("allow_registration", "1").strip().lower()
    return val not in ("0", "false", "no", "off")


def mail_configured():
    return bool(get_setting("smtp_host") or get_setting("resend_api_key"))


def _send_email(to, subject, body):
    """Send via Resend (if configured) or SMTP; returns True on success."""
    resend_key = get_setting("resend_api_key")
    sender = get_setting("smtp_from")
    if resend_key:
        if requests is None:
            app.logger.warning("Email not sent: requests library unavailable")
            return False
        try:
            resp = requests.post(
                "https://api.resend.com/emails",
                headers={"Authorization": f"Bearer {resend_key}",
                         "Content-Type": "application/json"},
                json={"from": sender or "Chefai <onboarding@resend.dev>",
                      "to": [to], "subject": subject, "text": body},
                timeout=10,
            )
            if 200 <= resp.status_code < 300:
                return True
            app.logger.warning("Resend email failed: HTTP %s", resp.status_code)
            return False
        except Exception as exc:
            app.logger.warning("Resend email failed: %s", exc)
            return False
    host = get_setting("smtp_host")
    if not host:
        return False
    user = get_setting("smtp_user")
    password = get_setting("smtp_password")
    sender = sender or user
    if not sender:
        app.logger.warning("SMTP sender not configured")
        return False
    try:
        port = int(get_setting("smtp_port") or "587")
    except ValueError:
        port = 587
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = to
    msg.set_content(body)
    try:
        context = ssl.create_default_context()
        if port == 465:
            with smtplib.SMTP_SSL(host, port, timeout=12, context=context) as srv:
                if user:
                    srv.login(user, password)
                srv.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=12) as srv:
                srv.ehlo()
                try:
                    srv.starttls(context=context)
                    srv.ehlo()
                except smtplib.SMTPNotSupportedError:
                    pass
                if user:
                    srv.login(user, password)
                srv.send_message(msg)
        return True
    except Exception as exc:
        app.logger.warning("SMTP email failed: %s", exc)
        return False


def _hash_reset_token(token):
    return hashlib.sha256(str(token).encode("utf-8")).hexdigest()


def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _fmt_dt(dt):
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def _create_password_reset(db, user_id):
    db.execute("DELETE FROM password_resets WHERE user_id = ?", (user_id,))
    token = secrets.token_urlsafe(32)
    expires = _fmt_dt(_utcnow() + _RESET_TOKEN_TTL)
    db.execute(
        "INSERT INTO password_resets (user_id, token_hash, expires_at) VALUES (?, ?, ?)",
        (user_id, _hash_reset_token(token), expires),
    )
    return token


def _reset_link_for(token):
    return f"{_client_base_url()}/reset-password/{token}"


def _login_user(user_id):
    db = get_db()
    row = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if row is None:
        return False
    session.clear()
    session.permanent = True
    session["user_id"] = row["id"]
    session["uv"] = row["token_version"]
    db.execute(
        "UPDATE users SET last_login_at = datetime('now') WHERE id = ?", (row["id"],)
    )
    db.commit()
    g._current_user_key = None  # force a clean re-read if called again this request
    return True


def _validate_email(email):
    return bool(_EMAIL_RE.match(email or "")) and len(email) <= 254


def init_db():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT NOT NULL UNIQUE COLLATE NOCASE,
            name TEXT DEFAULT '',
            password_hash TEXT DEFAULT '',
            google_sub TEXT UNIQUE,
            avatar TEXT DEFAULT '',
            role TEXT DEFAULT 'user',
            is_active INTEGER DEFAULT 1,
            default_visibility TEXT DEFAULT 'shared',
            token_version INTEGER DEFAULT 0,
            created_at TEXT DEFAULT (datetime('now')),
            last_login_at TEXT
        );

        CREATE TABLE IF NOT EXISTS password_resets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            token_hash TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            used_at TEXT,
            created_at TEXT DEFAULT (datetime('now')),
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS app_settings (
            key TEXT PRIMARY KEY,
            value TEXT DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS content_reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            recipe_id INTEGER,
            message TEXT NOT NULL,
            status TEXT DEFAULT 'open',
            created_at TEXT DEFAULT (datetime('now')),
            resolved_at TEXT
        );

        CREATE TABLE IF NOT EXISTS categories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            emoji TEXT DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS recipes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            category_id INTEGER,
            servings INTEGER DEFAULT 2,
            difficulty TEXT DEFAULT 'Easy',
            prep_time INTEGER DEFAULT 10,
            cook_time INTEGER DEFAULT 20,
            instructions TEXT DEFAULT '',
            image TEXT DEFAULT '',
            notes TEXT DEFAULT '',
            owner_id INTEGER,
            visibility TEXT DEFAULT 'public',
            created_at TEXT DEFAULT (datetime('now')),
            FOREIGN KEY (category_id) REFERENCES categories(id) ON DELETE SET NULL
        );

        -- Per-viewer removals: deleting a shared recipe hides it only for the
        -- person who deleted it; the recipe stays for everyone else.
        CREATE TABLE IF NOT EXISTS recipe_hides (
            recipe_id INTEGER NOT NULL,
            viewer_key TEXT NOT NULL,
            hidden_at TEXT DEFAULT (datetime('now')),
            PRIMARY KEY (recipe_id, viewer_key),
            FOREIGN KEY (recipe_id) REFERENCES recipes(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS ingredients (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            recipe_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            qty REAL DEFAULT 1,
            unit TEXT DEFAULT '',
            is_optional INTEGER DEFAULT 0,
            section TEXT DEFAULT '',
            FOREIGN KEY (recipe_id) REFERENCES recipes(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS shopping_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            qty REAL DEFAULT 1,
            unit TEXT DEFAULT '',
            checked INTEGER DEFAULT 0,
            category TEXT DEFAULT 'Other',
            source_recipe_id INTEGER,
            price REAL,
            barcode TEXT,
            week INTEGER,
            user_id INTEGER,
            created_at TEXT DEFAULT (datetime('now')),
            FOREIGN KEY (source_recipe_id) REFERENCES recipes(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS products (
            barcode TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            brand TEXT DEFAULT '',
            image TEXT DEFAULT '',
            last_price REAL,
            created_at TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS shopping_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT DEFAULT (datetime('now')),
            total REAL DEFAULT 0,
            items TEXT NOT NULL,
            user_id INTEGER
        );

        CREATE TABLE IF NOT EXISTS meals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            recipe_id INTEGER,
            week INTEGER,
            position INTEGER DEFAULT 0,
            ingredients TEXT DEFAULT '',
            user_id INTEGER,
            created_at TEXT DEFAULT (datetime('now')),
            FOREIGN KEY (recipe_id) REFERENCES recipes(id) ON DELETE SET NULL
        );

        CREATE INDEX IF NOT EXISTS idx_history_created ON shopping_history(created_at);
        CREATE INDEX IF NOT EXISTS idx_ingredients_recipe ON ingredients(recipe_id);
        CREATE INDEX IF NOT EXISTS idx_recipes_category ON recipes(category_id);
        """
    )

    UPLOAD_DIR.mkdir(exist_ok=True)

    # Migration: add category to shopping_items on existing databases.
    cols = [r[1] for r in db.execute("PRAGMA table_info(shopping_items)").fetchall()]
    if "category" not in cols:
        db.execute("ALTER TABLE shopping_items ADD COLUMN category TEXT DEFAULT 'Other'")
    if "price" not in cols:
        db.execute("ALTER TABLE shopping_items ADD COLUMN price REAL")
    if "barcode" not in cols:
        db.execute("ALTER TABLE shopping_items ADD COLUMN barcode TEXT")
    if "week" not in cols:
        db.execute("ALTER TABLE shopping_items ADD COLUMN week INTEGER")
    mcols = [r[1] for r in db.execute("PRAGMA table_info(meals)").fetchall()]
    if "week" not in mcols:
        db.execute("ALTER TABLE meals ADD COLUMN week INTEGER")
    if "position" not in mcols:
        db.execute("ALTER TABLE meals ADD COLUMN position INTEGER DEFAULT 0")
    if "ingredients" not in mcols:
        db.execute("ALTER TABLE meals ADD COLUMN ingredients TEXT DEFAULT ''")
    if "user_id" not in mcols:
        db.execute("ALTER TABLE meals ADD COLUMN user_id INTEGER")
    if "user_id" not in cols:
        db.execute("ALTER TABLE shopping_items ADD COLUMN user_id INTEGER")
    hcols = [r[1] for r in db.execute("PRAGMA table_info(shopping_history)").fetchall()]
    if "user_id" not in hcols:
        db.execute("ALTER TABLE shopping_history ADD COLUMN user_id INTEGER")
    ucols = [r[1] for r in db.execute("PRAGMA table_info(users)").fetchall()]
    if "default_visibility" not in ucols:
        db.execute(
            "ALTER TABLE users ADD COLUMN default_visibility TEXT DEFAULT 'shared'"
        )
    # One-time migration: the site default moved from private to shared.
    # Accounts still carrying the old default are switched once; any choice
    # made after this migration is preserved.
    mig = db.execute(
        "SELECT value FROM app_settings WHERE key = 'default_visibility_shared_migrated'"
    ).fetchone()
    if mig is None:
        db.execute(
            "UPDATE users SET default_visibility = 'shared'"
            " WHERE default_visibility IS NULL OR default_visibility = ''"
            " OR default_visibility = 'private'"
        )
        db.execute(
            "INSERT OR REPLACE INTO app_settings (key, value)"
            " VALUES ('default_visibility_shared_migrated', '1')"
        )

    # Migration: add photo column to recipes on existing databases.
    rcols = [r[1] for r in db.execute("PRAGMA table_info(recipes)").fetchall()]
    if "image" not in rcols:
        db.execute("ALTER TABLE recipes ADD COLUMN image TEXT DEFAULT ''")
    if "owner_id" not in rcols:
        db.execute("ALTER TABLE recipes ADD COLUMN owner_id INTEGER")
    if "visibility" not in rcols:
        db.execute("ALTER TABLE recipes ADD COLUMN visibility TEXT DEFAULT 'public'")
    db.execute("UPDATE recipes SET visibility = 'public' WHERE visibility IS NULL OR visibility = ''")

    # Migration: recipe notes (a "Notes"/"Tips" block from the source page) and
    # per-ingredient section headings ("For the sauce", "Icing", …).
    if "notes" not in rcols:
        db.execute("ALTER TABLE recipes ADD COLUMN notes TEXT DEFAULT ''")
    icols = [r[1] for r in db.execute("PRAGMA table_info(ingredients)").fetchall()]
    if "section" not in icols:
        db.execute("ALTER TABLE ingredients ADD COLUMN section TEXT DEFAULT ''")

    # Seed the default categories ONLY on a fresh database. Earlier versions
    # ran INSERT OR IGNORE here on every startup, so a category the user
    # deleted from the manage panel (Vegetarian, Vegan, Meat-based…)
    # silently came back after the next restart. Empty table = fresh DB.
    if db.execute("SELECT COUNT(*) FROM categories").fetchone()[0] == 0:
        for name, emoji in SEED_CATEGORIES:
            db.execute(
                "INSERT OR IGNORE INTO categories (name, emoji) VALUES (?, ?)",
                (name, emoji),
            )

    # Re-run the recipe guesser on recipes sitting in the old default-fallback
    # categories so bakery/bread items (biscuits, scones, muffins…) stop
    # landing under "Vegetarian". Only touches those fallback buckets on
    # purpose — manual categories (Ben, Bread, School snacks…) are left alone.
    fallback_ids = [
        r["id"]
        for r in db.execute("SELECT id FROM categories WHERE name IN ('Vegetarian', 'Vegan')")
    ]
    if fallback_ids:
        for r in db.execute(
            f"SELECT r.id, c.name AS cat FROM recipes r JOIN categories c ON c.id=r.category_id"
            f" WHERE r.category_id IN ({','.join('?' * len(fallback_ids))})",
            fallback_ids,
        ):
            ings = [
                i["name"] for i in db.execute(
                    "SELECT name FROM ingredients WHERE recipe_id=?", (r["id"],)
                )
            ]
            guessed = guess_recipe_category(ings)
            if guessed != r["cat"]:
                cat_id = db.execute(
                    "SELECT id FROM categories WHERE name=?", (guessed,)
                ).fetchone()
                if cat_id:
                    db.execute(
                        "UPDATE recipes SET category_id=? WHERE id=?",
                        (cat_id["id"], r["id"]),
                    )

    # Migration: re-tag shopping items that used the old aisle names after the
    # "Dairy & Eggs" → "Dairy" + "Eggs & bread" split (eggs moved in with
    # bread). Re-runs the guesser on items still sitting in the old buckets.
    if "category" in cols:
        for r in db.execute(
            "SELECT id, name, category FROM shopping_items WHERE category IN ('Dairy & Eggs', 'Bakery')"
        ).fetchall():
            guessed = infer_category(r["name"])
            if guessed != r["category"]:
                db.execute(
                    "UPDATE shopping_items SET category=? WHERE id=?",
                    (guessed, r["id"]),
                )

    # Migration: best-guess an emoji for categories that predate emoji assignment
    # (they render as a generic 🏷️ tag today) and re-apply the keyword rules on
    # every start so recent rule improvements (e.g. Pantry→🛒, School→🎒) reach
    # existing rows. Idempotent: seeds already match, so nothing changes.
    for r in db.execute("SELECT id, name, emoji FROM categories").fetchall():
        guessed = guess_category_emoji(r["name"])
        if guessed != (r["emoji"] or ""):
            db.execute(
                "UPDATE categories SET emoji=? WHERE id=?",
                (guessed, r["id"]),
            )

    db.executescript(
        """
        CREATE INDEX IF NOT EXISTS idx_recipes_owner ON recipes(owner_id);
        CREATE INDEX IF NOT EXISTS idx_recipes_visibility ON recipes(visibility);
        CREATE INDEX IF NOT EXISTS idx_recipe_hides_viewer ON recipe_hides(viewer_key);
        CREATE INDEX IF NOT EXISTS idx_shopping_user ON shopping_items(user_id);
        CREATE INDEX IF NOT EXISTS idx_meals_user ON meals(user_id);
        CREATE INDEX IF NOT EXISTS idx_history_user ON shopping_history(user_id);
        """
    )
    for email in _env_admin_emails():
        db.execute(
            "UPDATE users SET role = 'admin' WHERE lower(email) = ?", (email,)
        )
    db.commit()

    has_recipes = db.execute("SELECT COUNT(*) FROM recipes").fetchone()[0]
    if not has_recipes:
        for seed in SEED_RECIPES:
            cat = db.execute(
                "SELECT id FROM categories WHERE name = ?", (seed["category"],)
            ).fetchone()
            cur = db.execute(
                """INSERT INTO recipes (title, category_id, servings, difficulty,
                   prep_time, cook_time, instructions)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    seed["title"],
                    cat["id"],
                    seed["servings"],
                    seed["difficulty"],
                    seed["prep_time"],
                    seed["cook_time"],
                    seed["instructions"],
                ),
            )
            rid = cur.lastrowid
            for name, qty, unit, opt in seed["ingredients"]:
                db.execute(
                    """INSERT INTO ingredients (recipe_id, name, qty, unit, is_optional)
                       VALUES (?, ?, ?, ?, ?)""",
                    (rid, name, qty, unit, opt),
                )
    db.commit()
    db.close()


def recipe_sort_key(title):
    """Alphabetical key that ignores emoji, symbols, punctuation and numbers.

    The key is the remaining letters (case/accent-folded), so “🍕 Pizza”
    sorts under P, “1-Pot Pasta” under P and ““Best” Cake” under B. Titles
    with no letters at all sort at the end.
    """
    text = unicodedata.normalize("NFKD", str(title or ""))
    letters = "".join(ch for ch in text.casefold() if ch.isalpha())
    if letters:
        return letters
    return "\uffff" + str(title or "").casefold()


def sort_recipes_by_name(rows):
    """Sort recipe rows/mappings alphabetically using recipe_sort_key."""
    return sorted(rows, key=lambda r: (
        recipe_sort_key(r["title"]), str(r["title"] or "").casefold(),
    ))


def load_recipes():
    """Return recipes with category, ingredient count and total time."""
    db = get_db()
    clause, params = recipe_visibility_sql("r")
    rows = db.execute(
        f"""
        SELECT r.*, c.name AS category_name, c.emoji AS category_emoji,
               (SELECT COUNT(*) FROM ingredients i WHERE i.recipe_id = r.id) AS ingredient_count
        FROM recipes r
        LEFT JOIN categories c ON c.id = r.category_id
        WHERE {clause}
        """,
        params,
    ).fetchall()
    return [dict(r) for r in sort_recipes_by_name(rows)]


def get_recipe(recipe_id):
    db = get_db()
    row = db.execute(
        """
        SELECT r.*, c.name AS category_name, c.emoji AS category_emoji
        FROM recipes r
        LEFT JOIN categories c ON c.id = r.category_id
        WHERE r.id = ?
        """,
        (recipe_id,),
    ).fetchone()
    if row is None:
        return None
    recipe = dict(row)
    recipe["ingredients"] = [
        dict(i) for i in db.execute(
            "SELECT * FROM ingredients WHERE recipe_id = ? ORDER BY id",
            (recipe_id,),
        )
    ]
    recipe["ingredient_groups"] = group_ingredients(recipe["ingredients"])
    return recipe


def group_ingredients(rows):
    """Split an ordered ingredient list into contiguous ``(section, rows)`` runs."""
    groups = []
    for row in rows:
        section = (row.get("section") or "").strip()
        if not groups or groups[-1][0] != section:
            groups.append((section, []))
        groups[-1][1].append(row)
    return groups


def fetch_categories():
    db = get_db()
    clause, params = recipe_visibility_sql("r")
    rows = db.execute(
        "SELECT c.*,"
        f" (SELECT COUNT(*) FROM recipes r WHERE r.category_id = c.id AND ({clause})) AS recipe_count"
        " FROM categories c ORDER BY c.name COLLATE NOCASE",
        params,
    ).fetchall()
    return [dict(r) for r in rows]


def parse_ingredient_rows():
    """Read ingredient arrays from a multipart/form POST."""
    names = request.form.getlist("ingredient_name")
    qty = request.form.getlist("ingredient_qty")
    unit = request.form.getlist("ingredient_unit")
    optional = request.form.getlist("ingredient_optional")
    section = request.form.getlist("ingredient_section")
    out = []
    for idx, name in enumerate(names):
        clean = (name or "").strip()
        if not clean:
            continue
        try:
            q = float((qty[idx] if idx < len(qty) else "") or 0)
        except ValueError:
            q = 0.0
        u = (unit[idx] if idx < len(unit) else "").strip()
        opt = 1 if (idx < len(optional) and optional[idx]) else 0
        sec = (section[idx] if idx < len(section) else "").strip()[:60]
        out.append((clean, q if q else 1, u, opt, sec))
    return out


ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}

_IMAGE_CTYPES = {
    "image/jpeg": ".jpg", "image/jpg": ".jpg", "image/png": ".png",
    "image/webp": ".webp", "image/gif": ".gif", "image/avif": ".avif",
    "image/heic": ".heic", "image/heif": ".heif", "image/bmp": ".bmp",
}


def save_recipe_image(file_storage):
    """Validate and store an uploaded recipe photo. Returns the stored name."""
    if file_storage is None or not file_storage.filename:
        return None
    if (file_storage.mimetype or "").lower() not in ALLOWED_IMAGE_TYPES:
        return None
    name = f"{secrets.token_hex(8)}.jpg"
    dest = UPLOAD_DIR / name
    if PILImage is not None:
        try:
            img = PILImage.open(file_storage.stream)
            img = ImageOps.exif_transpose(img)
            img.thumbnail((1400, 1400))
            if img.mode not in ("RGB", "L"):
                img = img.convert("RGB")
            img.save(dest, "JPEG", quality=86, optimize=True)
            return name
        except Exception:
            return None
    # Pillow unavailable: keep the original bytes under the .jpg name.
    file_storage.save(dest)
    return name


def remove_stored_image(name):
    if name:
        (UPLOAD_DIR / name).unlink(missing_ok=True)


# --------------------------------------------------------------------------
# URL import (recipe scraping)
# --------------------------------------------------------------------------

IMPORT_HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/131.0 Safari/537.36")
}
IMPORT_TIMEOUT = 15
IMPORT_IMAGE_MAX = 16 * 1024 * 1024
# Convert imported imperial measures (lb, oz, pints, ...) to metric.
IMPORT_METRIC = (os.environ.get("IMPORT_METRIC", "1").strip().lower()
                 not in ("0", "false", "no", "off"))

# Spoon and cup measures are left exactly as written on import: "2 tbsp",
# "1 tsp" and "1 1/2 cups" are what a cook reads straight off the page, and
# "30 ml" / "7 ml" / "355 ml" in a shopping list is harder to use, not easier.
# Mass (oz/lb) and larger volumes (fl oz, pint, quart, gallon) still convert.
# Override with IMPORT_KEEP_IMPERIAL: a comma list of units to keep, or "" to
# convert everything (the old v1.13.x behaviour).
_KEEP_IMPERIAL_ALIASES = {
    "tbsp": {"tbsp", "tablespoon", "tablespoons"},
    "tsp": {"tsp", "teaspoon", "teaspoons"},
    "cup": {"cup", "cups"},
}


def _keep_imperial_units(raw):
    keep = set()
    for name in (raw or "").split(","):
        name = name.strip().lower()
        if name:
            keep |= _KEEP_IMPERIAL_ALIASES.get(name, {name})
    return keep


IMPORT_KEEP_IMPERIAL = _keep_imperial_units(
    os.environ.get("IMPORT_KEEP_IMPERIAL", "tbsp,tsp,cup"))

_FRACS = {"½": 0.5, "¼": 0.25, "¾": 0.75, "⅓": 1 / 3, "⅔": 2 / 3,
          "⅛": 0.125, "⅜": 0.375, "⅝": 0.625, "⅞": 0.875}

_UNITS = {
    "g", "kg", "ml", "l", "cl", "dl", "mg",
    "tbsp", "tablespoon", "tablespoons", "tsp", "teaspoon", "teaspoons",
    "cup", "cups", "oz", "ounce", "ounces", "floz", "fl oz", "lb", "lbs",
    "pound", "pounds", "pint", "pints", "quart", "quarts", "gallon",
    "gallons",
    "clove", "cloves", "bunch", "bunches", "handful", "handfuls",
    "splash", "splashes", "stick", "sticks", "slice", "slices", "pinch",
    "pinches", "tin", "tins", "can", "cans", "jar", "jars", "packet",
    "packets", "bag", "bags", "dash", "dashes", "knob", "knobs", "whole",
    "medium", "large", "small", "piece", "pieces", "wedge", "wedges",
    "fillet", "fillets", "rasher", "rashers", "sprig", "sprigs",
    "comment", "punnet", "punnets", "leaf", "leaves",
}

# Imperial -> metric conversion factors (mass in g, volume in ml).
_METRIC_MASS = {
    "oz": 28.3495, "ounce": 28.3495, "ounces": 28.3495,
    "lb": 453.592, "lbs": 453.592, "pound": 453.592, "pounds": 453.592,
}
_METRIC_VOLUME = {
    "cup": 236.588, "cups": 236.588,
    "tbsp": 14.7868, "tablespoon": 14.7868, "tablespoons": 14.7868,
    "tsp": 4.92892, "teaspoon": 4.92892, "teaspoons": 4.92892,
    "floz": 29.5735, "fl oz": 29.5735,
    "pint": 473.176, "pints": 473.176,
    "quart": 946.353, "quarts": 946.353,
    "gallon": 3785.41, "gallons": 3785.41,
}

_PLACEHOLDER_PALETTES = {
    "Meat-based": ("#4a201a", "#7a3a26"),
    "Chicken": ("#5a3417", "#8a5723"),
    "Fish & seafood": ("#16313f", "#2c5a6e"),
    "Vegetarian": ("#1d3a26", "#3f6b42"),
    "Vegan": ("#1e4022", "#467b3e"),
}


def _to_number(token):
    token = (token or "").strip()
    if token in _FRACS:
        return _FRACS[token]
    m = re.fullmatch(r"(\d+)\s+(\d+)/(\d+)", token)          # 1 1/2
    if m:
        return int(m.group(1)) + int(m.group(2)) / int(m.group(3))
    m = re.fullmatch(r"(\d+)/(\d+)", token)                  # 1/2
    if m:
        return int(m.group(1)) / int(m.group(2))
    m = re.fullmatch(r"(\d+)([¼½¾⅓⅔])", token)              # 1½
    if m:
        return int(m.group(1)) + _FRACS[m.group(2)]
    try:
        return float(token)
    except ValueError:
        return None


def to_metric(qty, unit):
    """Convert an imperial qty/unit to metric. Returns (qty, unit)."""
    u = (unit or "").strip().lower()
    try:
        qty = float(qty)
    except (TypeError, ValueError):
        return qty, unit
    if u in IMPORT_KEEP_IMPERIAL:      # tbsp / tsp / cup stay as written
        return qty, unit
    if not qty or u not in _METRIC_MASS and u not in _METRIC_VOLUME:
        return qty, unit
    if u in _METRIC_MASS:
        g = qty * _METRIC_MASS[u]
        if g >= 1000:
            return round(g / 1000, 2), "kg"
        return round(g), "g"
    ml = qty * _METRIC_VOLUME[u]
    if ml >= 1000:
        return round(ml / 1000, 2), "l"
    return round(ml), "ml"


def parse_ingredient_text(text):
    """Split an ingredient string like '125g plain flour' / '2 tbsp oil'.

    Returns (name, qty, unit) or None for empty strings.
    """
    t = (text or "").strip()
    if not t:
        return None
    t = re.sub(r"\bfl\.?\s*oz\b\.?", "floz", t, flags=re.IGNORECASE)
    t = re.sub(r"\bfluid\s+ounces?\b", "floz", t, flags=re.IGNORECASE)

    qty = 1
    rest = t
    m = re.match(r"^(\d+\s*[¼½¾⅓⅔]|\d+(?:\s+\d+/\d+|\d*\.\d+|/\d+)?|\d+|[¼½¾⅓⅔])", t)
    if m and "/" not in m.group(1).replace(" ", "") or (m and _to_number(m.group(1)) is not None):
        num = _to_number(m.group(1))
        if num is not None:
            qty = num
            rest = t[m.end():].strip()
    # drop a leading can-size like (400g), (28 ounce) or 400 g
    m = re.match(
        r"^(?:\(\s*\d+(?:\.\d+)?\s*[- ]?\s*"
        r"(?:fl\.?\s*oz|g|kg|ml|l|oz|lb|ounce|pound|gram)s?\.?\s*\)"
        r"|\d+(?:\.\d+)?\s*[- ]?\s*(?:g|kg|ml|l|oz|lb)s?\.?)"
        r"\s*", rest)
    if m:
        rest = rest[m.end():].strip()

    # drop any remaining can sizes, e.g. "1 can (400g) chopped tomatoes"
    rest = re.sub(
        r"\(\s*\d+(?:\.\d+)?\s*[- ]?\s*"
        r"(?:fl\.?\s*oz|g|kg|ml|l|oz|lb|ounce|pound|gram)s?\.?\s*\)",
        " ", rest).strip()
    rest = re.sub(r"\s{2,}", " ", rest)

    words = rest.split()
    unit_parts = []
    i = 0
    while i < len(words) and words[i].strip("()").lower() in _UNITS:
        unit_parts.append(words[i].strip("()").lower())
        i += 1
    while i < len(words) and words[i].strip("()").lower() == "of":
        i += 1
    unit = " ".join(unit_parts)
    name = " ".join(words[i:]).strip()
    name = re.sub(r"\s{2,}", " ", name)
    name = name.strip("*(,;-")

    if not name:
        name = rest
    if not name:
        name = text
    return name, qty, unit


def _split_instructions(raw):
    if not raw:
        return []
    return [s for s in (line.strip() for line in raw.split("\n")) if s]


def _parse_duration(iso):
    if not iso:
        return None
    m = re.match(r"P(?:(?:(\d+)W)|(?:(\d+)D))?(?:T(?:(\d+)H)?(?:(\d+)M)?)?", iso.strip().upper())
    if not m:
        return None
    weeks, days, hours, mins = m.groups()
    total = (int(mins or 0) + int(hours or 0) * 60 + int(days or 0) * 1440
             + int(weeks or 0) * 10080)
    return total


def _jsonld_recipe(data):
    """Walk parsed JSON-LD looking for a Recipe node."""
    if isinstance(data, dict):
        typ = data.get("@type")
        is_recipe = typ == "Recipe" or (isinstance(typ, list) and "Recipe" in typ)
        if is_recipe and ("recipeIngredient" in data or "name" in data):
            return data
        for node in data.get("@graph", []) or []:
            found = _jsonld_recipe(node)
            if found:
                return found
        for key in ("mainEntity", "itemListElement"):
            node = data.get(key)
            if node:
                found = _jsonld_recipe(node)
                if found:
                    return found
    elif isinstance(data, list):
        for node in data:
            found = _jsonld_recipe(node)
            if found:
                return found
    return None


def _first_image(field):
    if isinstance(field, list):
        for v in field:
            got = _first_image(v)
            if got:
                return got
        return None
    if isinstance(field, dict):
        return field.get("url")
    if isinstance(field, str):
        return field.strip() or None
    return None


def _fetch_reason(exc, client):
    """Turn a request exception into a short human-readable reason."""
    response = getattr(exc, "response", None)
    status = getattr(response, "status_code", None)
    if status is not None:
        if status in (401, 403, 429):
            return (f"HTTP {status} via {client} - the site seems to be "
                    f"blocking the importer")
        return f"HTTP {status} via {client}"
    msg = " ".join(str(exc).split())
    if not msg:
        msg = type(exc).__name__
    if len(msg) > 100:
        msg = msg[:97] + "..."
    return f"{msg} (via {client})"


def fetch_page(url):
    """Fetch a page's HTML, impersonating a browser to dodge bot blocks.

    Tries several browser fingerprints then the plain requests client, and
    raises a RuntimeError with a readable combined reason when every attempt
    fails.
    """
    headers = dict(IMPORT_HEADERS)
    headers.update({
        "Accept": ("text/html,application/xhtml+xml,application/xml;q=0.9,"
                   "image/avif,image/webp,*/*;q=0.8"),
        "Accept-Language": "en-US,en;q=0.9",
        "Upgrade-Insecure-Requests": "1",
    })
    reasons = []
    if cffi_requests is not None:
        for fingerprint in ("chrome", "safari", "firefox"):
            try:
                r = cffi_requests.get(url, impersonate=fingerprint,
                                      headers=headers, timeout=IMPORT_TIMEOUT,
                                      allow_redirects=True)
                r.raise_for_status()
                return r.text, str(r.url)
            except Exception as exc:
                reasons.append(_fetch_reason(exc, fingerprint))
    if requests is not None:
        try:
            resp = requests.get(url, headers=headers, timeout=IMPORT_TIMEOUT,
                                allow_redirects=True)
            resp.raise_for_status()
            return resp.text, resp.url
        except Exception as exc:
            reasons.append(_fetch_reason(exc, "requests"))
    if not reasons:
        raise RuntimeError("no HTTP client available")
    raise RuntimeError("; ".join(reasons))


def og_image_from_html(html, base):
    """og:image (and twitter:image) fallback from raw HTML."""
    if BeautifulSoup is None or not html:
        return None
    soup = BeautifulSoup(html, "html.parser")
    for attr in ("property", "name"):
        meta = soup.find("meta", attrs={attr: "og:image"}) or \
            soup.find("meta", attrs={attr: "twitter:image"})
        if meta and meta.get("content"):
            return _abs_url(meta["content"], base)
    return None


_HEADING_TAGS = ("h1", "h2", "h3", "h4", "h5", "h6")
# Headings that are structure, not ingredient sections ("Ingredients", "Method").
_SECTION_DENY_RE = re.compile(
    r"^(?:ingredients?|method|instructions?|directions|steps?|notes?|tips?|"
    r"nutrition\w*|equipment|video|comments?|reviews?|save|rate|print|share|"
    r"you may also like|more recipes|advertisement)\b", re.I)
_NOTES_RE = re.compile(
    r"^(?:(?:recipe|cook'?s?|chef'?s?|nagi'?s?)\s+)?notes?\b|"
    r"^(?:top\s+)?tips?\b|^variations?\b|^serving suggestions?\b", re.I)
_BLOCK_TAGS = ("p", "li", "span", "div")


def _squash(el):
    return " ".join(el.get_text(" ", strip=True).split())


def _clean_label(text):
    """Normalise a heading into a usable section name, or '' if it isn't one."""
    label = (text or "").strip().rstrip(":").strip()
    if not label or len(label) > 60 or not re.search(r"[A-Za-z]", label):
        return ""
    if _SECTION_DENY_RE.match(label):
        return ""
    return label


def _norm_ingredient(text):
    return " ".join(str(text or "").lower().split()).strip(" .,;:-()")


def _dedupe_lines(lines):
    """Drop lines already contained in a longer one (nested markup repeats text)."""
    kept = []
    for raw in lines:
        body = raw.lstrip("- ").strip()
        if not body or any(body == k[1] or body in k[1] for k in kept):
            continue
        kept = [k for k in kept if k[1] not in body]
        kept.append((raw.startswith("- "), body))
    return [("- " if bullet else "") + body for bullet, body in kept]


def _block_lines(node):
    """Text of a block element as a list of lines, bullets preserved."""
    if node.name in ("ul", "ol"):
        return ["- " + _squash(li) for li in node.find_all("li", recursive=False)
                if _squash(li)]
    if not node.find(True):
        text = _squash(node)
        return [text] if text else []
    lines = []
    for child in node.find_all(_BLOCK_TAGS):
        if child.find(_BLOCK_TAGS):       # container: its leaves are picked up
            continue
        text = _squash(child)
        if text:
            lines.append("- " + text if child.name == "li" else text)
    return lines


def _notes_from_html(html):
    """Pull a "Notes"/"Tips"/"Variations" block out of the page as plain text."""
    if BeautifulSoup is None or not html:
        return ""
    soup = BeautifulSoup(html, "html.parser")
    heading = None
    for el in soup.find_all(_HEADING_TAGS):
        if _NOTES_RE.match(_squash(el).strip()):
            heading = el
            break
    if heading is None:
        return ""
    level = int(heading.name[1])
    lines = []
    for sib in heading.find_next_siblings():
        if sib.name in _HEADING_TAGS and int(sib.name[1]) <= level:
            break
        lines.extend(_block_lines(sib))
        if sum(len(x) for x in lines) > 1800:
            break
    text = "\n".join(_dedupe_lines(lines))
    return text[:2000].strip() if len(text) > 20 else ""


def _ingredient_sections(html, items):
    """Section heading each ingredient string sits under ('' when there is none).

    Walks the page once: the "Ingredients" heading opens the region, headings
    inside it name the sections ("For the sauce", "Icing"), and the next heading
    at the same or higher level closes it again.
    """
    if BeautifulSoup is None or not html or not items:
        return ["" for _ in items]
    soup = BeautifulSoup(html, "html.parser")
    wanted = {}
    for idx, text in enumerate(items):
        key = _norm_ingredient(text)
        if key and key not in wanted:
            wanted[key] = idx
    out = [""] * len(items)
    in_block = False
    block_level = 1
    section = ""
    for el in soup.find_all(True):
        name = el.name
        if name in ("script", "style", "noscript"):
            continue
        if name in _HEADING_TAGS:
            text = _squash(el)
            level = int(name[1])
            if re.match(r"^ingredients?\b", text, re.I):
                in_block, block_level, section = True, level, ""
            elif in_block:
                if level <= block_level:
                    in_block = False
                else:
                    section = _clean_label(text) or section
            continue
        if not in_block:
            continue
        text = _squash(el)
        if not text or len(text) > 160:
            continue
        idx = wanted.get(_norm_ingredient(text))
        if idx is not None:
            out[idx] = section
    return out


def _recipe_title(recipe, html):
    """Recipe name from JSON-LD, falling back to og:title then <title>."""
    name = (recipe.get("name") or "").strip()
    if name:
        return name
    if BeautifulSoup is None or not html:
        return ""
    soup = BeautifulSoup(html, "html.parser")
    for attrs in ({"property": "og:title"}, {"name": "twitter:title"},
                  {"name": "title"}):
        meta = soup.find("meta", attrs=attrs)
        if meta and meta.get("content", "").strip():
            return meta["content"].strip()
    title = soup.find("title")
    return " ".join(title.get_text(" ", strip=True).split()) if title else ""


def _jsonld_from_html(html, url):
    """Extract a recipe from schema.org JSON-LD embedded in a page."""
    if BeautifulSoup is None or not html:
        return None
    soup = BeautifulSoup(html, "html.parser")

    recipe = None
    for script in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(script.string or script.get_text())
        except (TypeError, ValueError):
            continue
        recipe = _jsonld_recipe(data)
        if recipe:
            break
    if not recipe:
        return None

    instructions = recipe.get("recipeInstructions") or []
    steps = []
    if isinstance(instructions, str):
        steps = _split_instructions(instructions)
    elif isinstance(instructions, list):
        for it in instructions:
            if isinstance(it, str) and it.strip():
                steps.append(it.strip())
            elif isinstance(it, dict):
                if it.get("@type") == "ItemList":
                    for sub in it.get("itemListElement") or []:
                        if isinstance(sub, dict):
                            txt = sub.get("text") or sub.get("name") or ""
                            if isinstance(txt, dict):
                                txt = txt.get("text") or txt.get("name") or ""
                            if str(txt).strip():
                                steps.append(str(txt).strip())
                        elif isinstance(sub, str):
                            steps.append(sub.strip())
                else:
                    txt = it.get("text") or it.get("name") or ""
                    if isinstance(txt, dict):
                        txt = txt.get("text") or txt.get("name") or ""
                    if str(txt).strip():
                        steps.append(str(txt).strip())

    ingredients = recipe.get("recipeIngredient") or recipe.get("ingredients") or []
    if isinstance(ingredients, str):
        ingredients = [ingredients]
    elif isinstance(ingredients, dict):
        ingredients = [ingredients]
    if not steps or not ingredients:
        return None

    title = _recipe_title(recipe, html)
    if not title:
        return None
    clean_ingredients = []
    for x in ingredients:
        if isinstance(x, dict):
            x = (x.get("text") or x.get("name") or x.get("@value") or "").strip()
        x = str(x).strip()
        if x:
            clean_ingredients.append(x)
    sections = _ingredient_sections(html, clean_ingredients)

    yield_v = recipe.get("recipeYield")
    servings = None
    if isinstance(yield_v, list):
        yield_v = yield_v[0] if yield_v else None
    if yield_v:
        m = re.search(r"\b\d+\b", str(yield_v))
        if m:
            servings = int(m.group(0))

    return {
        "title": title,
        "ingredients": clean_ingredients,
        "sections": sections,
        "notes": _notes_from_html(html),
        "instructions": "\n".join(steps),
        "image": _first_image(recipe.get("image")),
        "og_image": og_image_from_html(html, url),
        "yields": servings,
        "prep": _parse_duration(recipe.get("prepTime")),
        "cook": _parse_duration(recipe.get("cookTime")),
        "category": recipe.get("recipeCategory") or "",
    }


def _microdata_value(el):
    """Value of a microdata element: content attr, nested meta, else text."""
    if el is None:
        return ""
    c = el.get("content")
    if c and str(c).strip():
        return str(c).strip()
    meta = el.find("meta", attrs={"content": True})
    if meta and meta.get("content", "").strip():
        return meta["content"].strip()
    return " ".join(el.get_text(" ", strip=True).split())


def _microdata_recipe(html, url):
    """Fallback: parse schema.org microdata (itemtype=*Recipe*)."""
    if BeautifulSoup is None or not html:
        return None
    soup = BeautifulSoup(html, "html.parser")
    root = None
    best = -1
    for el in soup.find_all(attrs={"itemtype": True}):
        if "recipe" in (el.get("itemtype") or "").lower():
            n = len(el.find_all(attrs={"itemprop": "recipeIngredient"}))
            if n > best:
                best, root = n, el
    if root is None:
        return None

    title = _microdata_value(root.find(attrs={"itemprop": "name"})) \
        or _recipe_title({}, html)
    if not title:
        return None

    ingredients = []
    seen = set()
    for el in root.find_all(attrs={"itemprop": "recipeIngredient"}):
        v = _microdata_value(el)
        if v and v not in seen:
            seen.add(v)
            ingredients.append(v)
    if not ingredients:
        return None

    steps = []
    for node in root.find_all(attrs={"itemprop": "recipeInstructions"}):
        if node.name == "li":
            txt = _microdata_value(node)
            if txt:
                steps.append(txt)
            continue
        lis = node.find_all("li")
        if lis:
            for li in lis:
                txt = " ".join(li.get_text(" ", strip=True).split())
                if txt:
                    steps.append(txt)
        else:
            txt = _microdata_value(node)
            if txt:
                steps.append(txt)

    category = _microdata_value(root.find(attrs={"itemprop": "recipeCategory"}))
    image = _microdata_value(root.find(attrs={"itemprop": "image"}))
    yield_v = _microdata_value(root.find(attrs={"itemprop": "recipeYield"}))
    servings = None
    m = re.search(r"\b\d+\b", yield_v) if yield_v else None
    if m:
        servings = int(m.group(0))

    return {
        "title": title,
        "ingredients": ingredients,
        "sections": _ingredient_sections(html, ingredients),
        "notes": _notes_from_html(html),
        "instructions": "\n".join(steps),
        "image": image or og_image_from_html(html, url),
        "og_image": og_image_from_html(html, url),
        "yields": servings,
        "prep": None,
        "cook": None,
        "category": category,
    }


def _scraper_to_dict(s, html=None, url=None):
    """Normalize a recipe-scrapers AbstractScraper into our dict."""
    items, sections = [], []
    try:
        groups = s.ingredient_groups()
    except Exception:
        groups = None
    for group in groups or []:
        purpose = _clean_label(str(getattr(group, "purpose", "") or ""))
        for ing in getattr(group, "ingredients", None) or []:
            text = str(ing).strip()
            if text:
                items.append(text)
                sections.append(purpose)
    if not items:
        items = [str(x).strip() for x in s.ingredients()]
        sections = ["" for _ in items]
    if not (s.title() and items):
        return None
    try:
        prep = int(s.prep_time() or 0) or None
    except Exception:
        prep = None
    try:
        cook = int(s.cook_time() or 0) or None
    except Exception:
        cook = None
    try:
        meta_cat = str(s.category() or "")
    except Exception:
        meta_cat = ""
    servings = None
    try:
        m = re.search(r"\b\d+\b", str(s.yields()))
        if m:
            servings = int(m.group(0))
    except Exception:
        pass
    try:
        image = (s.image() or "").strip()
    except Exception:
        image = ""
    og = og_image_from_html(html, url) if html else None
    return {
        "title": s.title().strip(),
        "ingredients": items,
        "sections": sections,
        "notes": _notes_from_html(html) if html else "",
        "instructions": "\n".join(_split_instructions(s.instructions())),
        "image": image,
        "og_image": og,
        "yields": servings,
        "prep": prep,
        "cook": cook,
        "category": meta_cat,
    }


def scrape_recipe(url):
    """Extract a recipe from a page.

    Returns a recipe dict, or None when the page loaded but contained no
    recipe data. Raises RuntimeError when the page itself couldn't be fetched.
    """
    html = final_url = None
    fetch_error = None
    try:
        html, final_url = fetch_page(url)
    except Exception as exc:
        fetch_error = exc
    base = final_url or url

    if html and _scrape_html is not None:
        try:
            rec = _scraper_to_dict(_scrape_html(html, org_url=base, wild_mode=True),
                                   html, base)
            if rec:
                return rec
        except Exception:
            pass
    if html:
        rec = _jsonld_from_html(html, base)
        if rec:
            return rec
        rec = _microdata_recipe(html, base)
        if rec:
            return rec

    # Last resort: let recipe-scrapers fetch it itself.
    if _scrape_me is not None:
        try:
            rec = _scraper_to_dict(_scrape_me(url))
            if rec:
                return rec
        except Exception:
            pass
    if fetch_error is not None:
        raise fetch_error
    return None


def guess_recipe_category(ingredients):
    """Pick a recipe category from ingredient names."""
    text = " ".join((i or "") for i in ingredients).lower()
    for condiment in ("fish sauce", "oyster sauce", "worcestershire sauce",
                      "fish stock"):
        text = text.replace(condiment, "")
    if _kw_match(text, ["chicken"]):
        return "Chicken"
    if _kw_match(text, _FISH_KW):
        return "Fish & seafood"
    if _kw_match(text, _MEAT_KW + _DELI_KW):
        return "Meat-based"
    if _kw_match(text, _RECIPE_BAKERY_KW):
        return "Breads & baking"
    if _kw_match(text, _DAIRY_KW):
        return "Vegetarian"
    return "Vegan"


_CATEGORY_EMOJI_RULES = [
    # (keywords, emoji) — checked in order; first hit wins.
    (["beef", "steak", "mince", "lamb", "pork", "meat", "sausage", "bacon",
      "ham", "kebab", "grill", "bbq", "burger"], "🥩"),
    (["chicken", "poultry", "duck", "turkey"], "🍗"),
    (["fish", "seafood", "salmon", "tuna", "prawn", "shrimp", "squid",
      "shellfish", "crab"], "🐟"),
    (["bread", "baking", "bakery", "muffin", "scone", "loaf", "bun",
      "biscuit", "pastry", "baguette", "toast"], "🍞"),
    (["pasta", "noodle", "lasagne", "spaghetti", "carbonara"], "🍝"),
    (["rice", "risotto", "paella", "asian", "stir"], "🍚"),
    (["curry", "indian", "thai", "tikka"], "🍛"),
    (["soup", "stew", "chowder", "broth"], "🍲"),
    (["salad", "greens", "veggie", "vegetable"], "🥗"),
    (["vegetarian", "pulse", "lentil", "bean", "falafel"], "🥬"),
    (["vegan"], "🌱"),
    (["pizza"], "🍕"),
    (["breakfast", "brunch", "egg", "omelette", "pancake", "waffle"], "🍳"),
    (["dessert", "pudding", "chocolate", "sweet", "cake", "cookie",
      "brownie", "crumble", "pie"], "🍮"),
    (["school"], "🎒"),
    (["lunch", "sandwich", "toastie", "wrap", "picnic"], "🥪"),
    (["snack", "nibble", "appetiser", "appetizer", "antipasto"], "🍿"),
    (["everyday", "family", "dinner", "weeknight", "midweek", "comfort"], "🍲"),
    (["pantry", "store", "cupboard"], "🛒"),
    (["dog", "cat", "pet"], "🐶"),
    (["milk", "cheese", "dairy", "yoghurt", "yogurt", "cream"], "🥛"),
    (["fruit", "berry", "apple", "banana", "smoothie"], "🍎"),
    (["drink", "beverage", "juice", "cocktail", "smoothies"], "🥤"),
    (["freezer", "frozen", "ice"], "❄️"),
    (["leftover", "batch", "meal prep"], "🥡"),
    (["midnight", "late"], "🌙"),
    (["side", "accompaniment", "protagonist", "garnish"], "🧆"),
    (["potato", "oven", "roast"], "🥔"),
    (["sweet", "candy", "treat"], "🍬"),
    (["ben"], "🙂"),
]


def guess_category_emoji(name):
    """Best-guess an emoji for a user-created category name (🏷️ fallback)."""
    text = " ".join((name or "").split()).lower()
    for kws, emoji in _CATEGORY_EMOJI_RULES:
        if _kw_match(text, kws):
            return emoji
    return "🏷️"


def _blend(c1, c2, f):
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return tuple(round(a[i] + (b[i] - a[i]) * f) for i in range(3))


def placeholder_image(category):
    """Generate a generic plate-and-cutlery image for recipe-less photos."""
    key = category if category in _PLACEHOLDER_PALETTES else "default"
    lo, hi = _PLACEHOLDER_PALETTES.get(key, ("#3a2a14", "#6b4a26"))
    name = f"ph-{re.sub(r'[^a-z0-9]+', '-', key.lower()).strip('-') or 'default'}.jpg"
    dest = UPLOAD_DIR / name
    if dest.exists():
        return name
    if PILImage is None:
        return None

    W = H = 900
    img = PILImage.new("RGB", (W, H))
    px = img.load()
    for y in range(H):
        col = _blend(lo, hi, y / H)
        for x in range(W):
            px[x, y] = col

    draw = PILImageDraw.Draw(img)
    cy = int(H * 0.56)
    # plate
    draw.ellipse(
        [int(W * 0.26), cy - int(H * 0.30), int(W * 0.74), cy + int(H * 0.30)],
        fill="#efe6d0")
    draw.ellipse(
        [int(W * 0.30), cy - int(H * 0.24), int(W * 0.70), cy + int(H * 0.24)],
        fill="#e6d9b8")
    draw.ellipse(
        [int(W * 0.38), cy - int(H * 0.16), int(W * 0.62), cy + int(H * 0.16)],
        fill="#f5eed9")
    # fork (left)
    fx = int(W * 0.335)
    draw.rounded_rectangle([fx - 5, cy - int(H * 0.20), fx + 5, cy + int(H * 0.22)],
                           radius=8, fill="#fbf6e6")
    for i in range(3):
        py = cy + int(H * 0.17) + i * 22
        draw.rounded_rectangle([fx - 24, py - 4, fx + 6, py + 4], radius=4, fill="#fbf6e6")
    # knife (right)
    kx = int(W * 0.655)
    draw.rounded_rectangle([kx - 6, cy - int(H * 0.20), kx + 6, cy],
                           radius=10, fill="#fbf6e6")
    draw.rounded_rectangle([kx - 5, cy, kx + 5, cy + int(H * 0.20)], radius=10,
                           fill="#cdbf9f")

    img.save(dest, "JPEG", quality=84, optimize=True)
    return name


def _abs_url(url, base):
    """Make a possibly protocol-relative / root-relative URL absolute."""
    url = (url or "").strip()
    if url.startswith("//"):
        return "https:" + url
    if base and url.startswith("/"):
        return urljoin(base, url)
    return url


def fetch_image_to_uploads(image_url, referer=None):
    if not image_url:
        return None
    if not image_url.lower().startswith(("http://", "https://")):
        return None
    headers = dict(IMPORT_HEADERS)
    headers["Accept"] = "image/avif,image/webp,image/apng,image/*,*/*;q=0.8"
    if referer:
        headers["Referer"] = referer
    resp = None
    if cffi_requests is not None:
        try:
            resp = cffi_requests.get(image_url, impersonate="chrome",
                                     headers=headers, timeout=IMPORT_TIMEOUT,
                                     allow_redirects=True)
            resp.raise_for_status()
        except Exception:
            resp = None
    if resp is None:
        if requests is None:
            return None
        try:
            resp = requests.get(image_url, headers=headers, timeout=IMPORT_TIMEOUT)
            resp.raise_for_status()
        except Exception:
            return None
    try:
        data = resp.content
        if not data or len(data) > IMPORT_IMAGE_MAX:
            return None
        ctype = (resp.headers.get("content-type") or "").split(";")[0].strip().lower()
        if PILImage is not None:
            try:
                img = PILImage.open(io.BytesIO(data))
                img = ImageOps.exif_transpose(img)
                img.thumbnail((1400, 1400))
                if img.mode not in ("RGB", "L"):
                    img = img.convert("RGB")
                name = f"{secrets.token_hex(8)}.jpg"
                img.save(UPLOAD_DIR / name, "JPEG", quality=86, optimize=True)
                return name
            except Exception:
                pass
        is_image = (ctype.startswith("image/")
                    or data.startswith(b"\xff\xd8\xff")
                    or data.startswith(b"\x89PNG")
                    or data.startswith(b"GIF8")
                    or data.startswith(b"RIFF"))
        if is_image:
            ext = _IMAGE_CTYPES.get(ctype, ".jpg")
            name = f"{secrets.token_hex(8)}{ext}"
            (UPLOAD_DIR / name).write_bytes(data)
            return name
        return None
    except Exception:
        return None


def fetch_og_image(url):
    """Grab the og:image fallback when the recipe has no photo."""
    try:
        html, final_url = fetch_page(url)
    except Exception:
        return None
    ref = _abs_url(og_image_from_html(html, final_url or url), final_url or url)
    return fetch_image_to_uploads(ref, referer=final_url or url)


def upsert_recipe(recipe_id=None):
    db = get_db()
    title = request.form.get("title", "").strip()
    category = request.form.get("category", "").strip()
    if not title:
        return None, "Title is required."
    if not category:
        return None, "Category is required."

    cat = db.execute(
        "SELECT id FROM categories WHERE name = ?", (category,)
    ).fetchone()
    if cat is None:
        cur = db.execute(
            "INSERT INTO categories (name, emoji) VALUES (?, ?)",
            (category, guess_category_emoji(category)),
        )
        cat_id = cur.lastrowid
    else:
        cat_id = cat["id"]

    def _int(field, default):
        try:
            return int(request.form.get(field) or default)
        except ValueError:
            return default

    fields = (
        title,
        cat_id,
        _int("servings", 2),
        request.form.get("difficulty", "Easy").strip() or "Easy",
        _int("prep_time", 10),
        _int("cook_time", 20),
        request.form.get("instructions", "").strip(),
        request.form.get("notes", "").strip(),
    )

    visibility_in = (request.form.get("visibility") or "").strip().lower()
    if visibility_in in ("public", "private"):
        visibility = visibility_in
    elif recipe_id is None:
        pref = default_visibility_setting()
        # "ask" saves privately; the recipe page then shows a Share/Private popup.
        visibility = "public" if pref == "shared" else "private"
    else:
        vis_row = db.execute(
            "SELECT visibility FROM recipes WHERE id = ?", (recipe_id,)
        ).fetchone()
        visibility = (vis_row["visibility"] if vis_row else "public") or "public"

    if recipe_id is None:
        owner_id = current_user()["id"] if current_user() is not None else None
        cur = db.execute(
            """INSERT INTO recipes
               (title, category_id, servings, difficulty, prep_time, cook_time,
                instructions, notes, owner_id, visibility)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            fields + (owner_id, visibility),
        )
        recipe_id = cur.lastrowid
    else:
        db.execute(
            """UPDATE recipes SET title=?, category_id=?, servings=?, difficulty=?,
               prep_time=?, cook_time=?, instructions=?, notes=?, visibility=?
               WHERE id=?""",
            fields + (visibility, recipe_id),
        )
    ing_rows = list(parse_ingredient_rows())
    if recipe_id is None or any(row[0] for row in ing_rows):
        db.execute("DELETE FROM ingredients WHERE recipe_id = ?", (recipe_id,))
        for name, q, u, opt, sec in ing_rows:
            db.execute(
                """INSERT INTO ingredients
                   (recipe_id, name, qty, unit, is_optional, section)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (recipe_id, name, q, u, opt, sec),
            )

    old_img = db.execute(
        "SELECT image FROM recipes WHERE id = ?", (recipe_id,)
    ).fetchone()["image"]
    imported = (request.form.get("image_imported") or "").strip()
    if imported and not re.fullmatch(
            r"(?:[0-9a-f]{16}|ph-[a-z0-9-]+)\.(?:jpg|jpeg|png|webp|gif|avif|heic|heif|bmp)",
            imported):
        imported = ""
    if imported and not (UPLOAD_DIR / imported).exists():
        imported = ""
    new_img = save_recipe_image(request.files.get("image"))
    if new_img:
        if imported and imported != new_img:
            remove_stored_image(imported)
        if old_img and old_img != new_img:
            remove_stored_image(old_img)
        db.execute("UPDATE recipes SET image = ? WHERE id = ?", (new_img, recipe_id))
    elif request.form.get("image_remove"):
        remove_stored_image(old_img)
        if imported and imported != old_img:
            remove_stored_image(imported)
        db.execute("UPDATE recipes SET image = '' WHERE id = ?", (recipe_id,))
    elif imported:
        if old_img and old_img != imported:
            remove_stored_image(old_img)
        db.execute("UPDATE recipes SET image = ? WHERE id = ?", (imported, recipe_id))

    db.commit()
    return recipe_id, None


@app.route("/uploads/<path:filename>")
def uploads(filename):
    db = get_db()
    refs = db.execute(
        "SELECT id, owner_id, visibility FROM recipes WHERE image = ?", (filename,)
    ).fetchall()
    if refs:
        allowed = False
        for r in refs:
            recipe = dict(r)
            if recipe["visibility"] == "public" or can_view_recipe(recipe):
                allowed = True
                break
        if not allowed:
            abort(404)
    return send_from_directory(UPLOAD_DIR, filename)


_PUBLIC_PATHS = {"/", "/login", "/logout", "/register", "/forgot-password",
                 "/manifest.webmanifest", "/sw.js", "/favicon.ico"}


@app.before_request
def _require_login():
    """Gate the app behind a login; the landing/login/register pages stay public."""
    path = request.path
    if (path.startswith("/static/") or path.startswith("/uploads/")
            or path.startswith("/reset-password/")
            or path.startswith("/auth/google")
            or path in ("/api/help", "/api/help/ask")):
        return None
    if path in _PUBLIC_PATHS:
        return None
    if is_authenticated():
        return None
    if not APP_PASSWORD:
        has_users = get_db().execute("SELECT COUNT(*) FROM users").fetchone()[0]
        if not has_users:
            session["auth"] = True
            session.permanent = True
            return None
    if path.startswith("/api/") or request.accept_mimetypes.best == "application/json":
        return jsonify({"ok": False, "error": "Please sign in."}), 401
    nxt = request.full_path.rstrip("?") if request.query_string else path
    return redirect(url_for("login", next=nxt))


@app.route("/login", methods=["GET", "POST"])
def login():
    nxt = request.values.get("next", "")
    safe = safe_next(nxt, "")
    if request.method == "GET" and is_authenticated():
        return redirect(safe or url_for("index"))
    error = None
    email = ""
    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""
        if email:
            row = get_db().execute(
                "SELECT * FROM users WHERE email = ? COLLATE NOCASE", (email,)
            ).fetchone()
            if (row is not None and row["password_hash"]
                    and check_password_hash(row["password_hash"], password)):
                if not row["is_active"]:
                    error = "This account has been disabled. Contact the admin."
                else:
                    _login_user(row["id"])
                    return redirect(safe_next(request.form.get("next"), nxt))
            else:
                time.sleep(0.35)
                error = "Incorrect email or password."
        elif APP_PASSWORD:
            # Existing shared-password login stays supported (household).
            if hmac.compare_digest(password, APP_PASSWORD):
                session.clear()
                session.permanent = True
                session["auth"] = True
                return redirect(safe_next(request.form.get("next"), nxt))
            time.sleep(1)
            error = "Wrong password — try again."
        else:
            error = "Enter your email and password."
    notice = None
    if request.args.get("reset"):
        notice = "Password updated — sign in with your new password."
    elif request.args.get("registered"):
        notice = "Account created — welcome!"
    gcode = request.args.get("google")
    if gcode == "unconfigured":
        error = error or "Google sign-in isn't configured yet."
    elif gcode == "cancelled":
        error = error or "Google sign-in was cancelled."
    elif gcode in ("state", "failed"):
        error = error or "Google sign-in could not be completed. Please try again."
    elif gcode == "disabled":
        error = error or "That Google account is disabled or already linked elsewhere."
    return render_template(
        "login.html", error=error, notice=notice, next=nxt, email=email,
        google_enabled=google_configured(), auth_enabled=bool(APP_PASSWORD),
        registration_open=registration_enabled(),
    )


@app.route("/register", methods=["GET", "POST"])
def register():
    nxt = request.values.get("next", "")
    safe = safe_next(nxt, "")
    if request.method == "GET" and is_authenticated():
        return redirect(safe or url_for("index"))
    error = None
    form = {"name": "", "email": ""}
    if request.method == "POST":
        form["name"] = (request.form.get("name") or "").strip()[:80]
        form["email"] = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""
        confirm = request.form.get("password2") or request.form.get("confirm") or ""
        if not registration_enabled():
            error = "Registration is currently closed. Please ask the admin for an account."
        elif not _validate_email(form["email"]):
            error = "Enter a valid email address."
        elif len(password) < 8:
            error = "Password must be at least 8 characters."
        elif password != confirm:
            error = "Those passwords don't match."
        else:
            db = get_db()
            dup = db.execute(
                "SELECT id FROM users WHERE email = ? COLLATE NOCASE", (form["email"],)
            ).fetchone()
            if dup is not None:
                error = "An account with that email already exists. Try signing in instead."
            else:
                role = "admin" if form["email"] in _env_admin_emails() else "user"
                try:
                    cur = db.execute(
                        "INSERT INTO users (email, name, password_hash, role)"
                        " VALUES (?, ?, ?, ?)",
                        (form["email"], form["name"],
                         generate_password_hash(password), role),
                    )
                    db.commit()
                except sqlite3.IntegrityError:
                    error = "An account with that email already exists."
                else:
                    _login_user(cur.lastrowid)
                    return redirect(safe or url_for("index"))
    return render_template(
        "register.html", error=error, form=form, next=nxt, closed=not registration_enabled(),
        google_enabled=google_configured(),
    )


@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    sent = False
    error = None
    email = ""
    no_mail = False
    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        if not _validate_email(email):
            error = "Enter a valid email address."
        else:
            sent = True
            db = get_db()
            row = db.execute(
                "SELECT * FROM users WHERE email = ? COLLATE NOCASE AND is_active = 1",
                (email,),
            ).fetchone()
            if row is not None:
                token = _create_password_reset(db, row["id"])
                link = _reset_link_for(token)
                body = (
                    f"Hi {row['name'] or 'there'},\n\n"
                    "Someone asked to reset the password for your Chefai account.\n"
                    f"Open this link within 1 hour to set a new password:\n\n{link}\n\n"
                    "If you didn't ask for this, you can safely ignore this email.\n"
                )
                if _send_email(row["email"], "Reset your Chefai password", body):
                    db.commit()
                else:
                    db.rollback()
                    no_mail = True
                    app.logger.info("Password reset link for %s: %s", row["email"], link)
            elif not mail_configured():
                no_mail = True
    return render_template(
        "forgot_password.html", sent=sent, error=error, email=email,
        no_mail=no_mail, mail_configured=mail_configured(),
    )


@app.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    db = get_db()
    row = db.execute(
        "SELECT pr.*, u.is_active FROM password_resets pr"
        " JOIN users u ON u.id = pr.user_id WHERE pr.token_hash = ?",
        (_hash_reset_token(token),),
    ).fetchone()
    valid = (
        row is not None and row["used_at"] is None and row["is_active"]
        and row["expires_at"] >= _fmt_dt(_utcnow())
    )
    if not valid:
        return render_template(
            "reset_password.html", valid=False,
            error="This reset link is invalid or has expired.",
        ), 400
    error = None
    if request.method == "POST":
        password = request.form.get("password") or ""
        confirm = request.form.get("password2") or request.form.get("confirm") or ""
        if len(password) < 8:
            error = "Password must be at least 8 characters."
        elif password != confirm:
            error = "Those passwords don't match."
        else:
            db.execute(
                "UPDATE users SET password_hash = ?, token_version = token_version + 1"
                " WHERE id = ?",
                (generate_password_hash(password), row["user_id"]),
            )
            db.execute(
                "UPDATE password_resets SET used_at = datetime('now') WHERE id = ?",
                (row["id"],),
            )
            db.execute("DELETE FROM password_resets WHERE user_id = ?", (row["user_id"],))
            db.commit()
            return redirect(url_for("login", reset=1))
    return render_template("reset_password.html", valid=True, error=error)


def _google_picture_url(profile):
    """Return a safe HTTPS Google profile-picture URL, or ''."""
    pic = str(profile.get("picture") or "").strip()
    if not pic or len(pic) > 1000:
        return ""
    try:
        parsed = urlparse(pic)
    except ValueError:
        return ""
    return pic if parsed.scheme == "https" and parsed.netloc else ""


def _google_exchange_and_profile(code, redirect_uri):
    """Swap OAuth code for an access token and fetch the Google profile."""
    if requests is None:
        raise RuntimeError("requests unavailable")
    token_resp = requests.post(
        _GOOGLE_TOKEN_URL,
        data={
            "code": code,
            "client_id": get_setting("google_client_id"),
            "client_secret": get_setting("google_client_secret"),
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        },
        timeout=10,
    )
    token_resp.raise_for_status()
    access = (token_resp.json() or {}).get("access_token")
    if not access:
        raise ValueError("No access token from Google")
    prof_resp = requests.get(
        _GOOGLE_USERINFO_URL,
        headers={"Authorization": f"Bearer {access}"},
        timeout=10,
    )
    prof_resp.raise_for_status()
    return prof_resp.json()


@app.route("/auth/google")
def google_login():
    if not google_configured():
        return redirect(url_for("login", google="unconfigured"))
    state = secrets.token_urlsafe(24)
    session["oauth_state"] = state
    session["oauth_next"] = safe_next(request.args.get("next"), url_for("index"))
    params = {
        "client_id": get_setting("google_client_id"),
        "redirect_uri": google_redirect_uri(),
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "access_type": "online",
        "prompt": "select_account",
    }
    return redirect(_GOOGLE_AUTH_URL + "?" + urlencode(params))


@app.route("/auth/google/callback")
def google_callback():
    expected = session.pop("oauth_state", None)
    nxt = session.pop("oauth_next", None) or url_for("index")
    if request.args.get("error"):
        return redirect(url_for("login", google="cancelled"))
    got = request.args.get("state")
    if not expected or not got or not hmac.compare_digest(str(expected), str(got)):
        return redirect(url_for("login", google="state"))
    if not google_configured():
        return redirect(url_for("login", google="unconfigured"))
    code = request.args.get("code") or ""
    if not code:
        return redirect(url_for("login", google="failed"))
    try:
        profile = _google_exchange_and_profile(code, google_redirect_uri())
    except Exception as exc:
        app.logger.warning("Google sign-in failed: %s", exc)
        return redirect(url_for("login", google="failed"))
    email = str(profile.get("email") or "").strip().lower()
    sub = str(profile.get("sub") or "").strip()
    verified = profile.get("email_verified")
    if isinstance(verified, str):
        verified = verified.strip().lower() == "true"
    if not sub or not _validate_email(email) or verified is False:
        return redirect(url_for("login", google="failed"))
    pic = _google_picture_url(profile)
    db = get_db()
    row = db.execute("SELECT * FROM users WHERE google_sub = ?", (sub,)).fetchone()
    uid = None
    if row is not None:
        if not row["is_active"]:
            return redirect(url_for("login", google="disabled"))
        uid = row["id"]
        # Keep the header avatar in step with the person's current Google
        # profile photo each time they sign in.
        if pic and pic != (row["avatar"] or ""):
            db.execute("UPDATE users SET avatar = ? WHERE id = ?", (pic, uid))
            db.commit()
    else:
        by_email = db.execute(
            "SELECT * FROM users WHERE email = ? COLLATE NOCASE", (email,)
        ).fetchone()
        if by_email is not None:
            if by_email["google_sub"] and by_email["google_sub"] != sub:
                return redirect(url_for("login", google="disabled"))
            if not by_email["is_active"]:
                return redirect(url_for("login", google="disabled"))
            db.execute(
                "UPDATE users SET google_sub = ?,"
                " avatar = CASE WHEN ? <> '' THEN ? ELSE avatar END,"
                " name = CASE WHEN name IS NULL OR name = '' THEN ? ELSE name END"
                " WHERE id = ?",
                (sub, pic, pic, profile.get("name") or "", by_email["id"]),
            )
            db.commit()
            uid = by_email["id"]
        else:
            role = "admin" if email in _env_admin_emails() else "user"
            cur = db.execute(
                "INSERT INTO users (email, name, password_hash, google_sub, avatar, role)"
                " VALUES (?, ?, '', ?, ?, ?)",
                (email, profile.get("name") or "", sub, pic, role),
            )
            db.commit()
            uid = cur.lastrowid
    _login_user(uid)
    return redirect(safe_next(nxt))


@app.route("/logout", methods=["GET", "POST"])
def logout():
    session.clear()
    return redirect(url_for("index"))


@app.route("/")
def index():
    if not is_authenticated():
        db = get_db()
        public_count = db.execute(
            "SELECT COUNT(*) AS n FROM recipes WHERE visibility = 'public'"
        ).fetchone()["n"]
        previews = [dict(r) for r in db.execute(
            "SELECT r.id, r.title, r.image, r.prep_time, r.cook_time, r.servings,"
            " c.name AS category_name, c.emoji AS category_emoji"
            " FROM recipes r LEFT JOIN categories c ON c.id = r.category_id"
            " WHERE r.visibility = 'public'"
            " ORDER BY (r.image IS NULL OR r.image = '') ASC, r.id DESC LIMIT 6"
        ).fetchall()]
        return render_template(
            "landing.html", public_count=public_count, previews=previews,
            google_enabled=google_configured(),
            registration_open=registration_enabled(),
        )
    return render_template("index.html", categories=fetch_categories())


@app.route("/api/recipes")
def api_recipes():
    db = get_db()
    q = (request.args.get("q") or "").strip()
    cat = request.args.get("cat") or ""
    sort = request.args.get("sort") or "name"
    clause, vis_params = recipe_visibility_sql("r")

    sql = f"""
        SELECT r.*, c.name AS category_name, c.emoji AS category_emoji,
               u.name AS owner_name,
               (SELECT COUNT(*) FROM ingredients i WHERE i.recipe_id = r.id) AS ingredient_count
        FROM recipes r
        LEFT JOIN categories c ON c.id = r.category_id
        LEFT JOIN users u ON u.id = r.owner_id
        WHERE ({clause})
    """
    params = list(vis_params)
    if cat:
        sql += " AND c.name = ?"
        params.append(cat)
    if q:
        sql += (
            " AND (r.title LIKE ? COLLATE NOCASE OR EXISTS ("
            "SELECT 1 FROM ingredients i2 WHERE i2.recipe_id = r.id "
            "AND i2.name LIKE ? COLLATE NOCASE))"
        )
        params += [f"%{q}%", f"%{q}%"]

    if sort in ("name", "category"):
        rows = db.execute(sql, params).fetchall()
        if sort == "category":
            rows = sorted(rows, key=lambda r: (
                recipe_sort_key(r["category_name"]),
                recipe_sort_key(r["title"]),
                str(r["title"] or "").casefold(),
            ))
        else:
            rows = sort_recipes_by_name(rows)
    else:
        order = {
            "newest": "r.created_at DESC, r.id DESC",
            "oldest": "r.created_at ASC, r.id ASC",
            "time": "(r.prep_time + r.cook_time) ASC",
        }.get(sort, "r.created_at DESC, r.id DESC")
        sql += f" ORDER BY {order}"
        rows = db.execute(sql, params).fetchall()
    out = []
    for row in rows:
        item = dict(row)
        item["visibility"] = item.get("visibility") or "public"
        item["can_edit"] = can_edit_recipe(item)
        out.append(item)
    return jsonify(out)


@app.route("/api/categories", methods=["GET", "POST"])
def api_categories():
    if request.method == "GET":
        return jsonify(fetch_categories())
    if not is_admin():
        return jsonify({"ok": False, "error": "Only an admin can manage shared categories."}), 403
    data = request.get_json(silent=True) or {}
    name = str(data.get("name") or "").strip()
    if not name:
        return jsonify({"ok": False, "error": "Name is required."}), 400
    db = get_db()
    dup = db.execute(
        "SELECT id FROM categories WHERE name = ? COLLATE NOCASE", (name,)
    ).fetchone()
    if dup:
        return jsonify({"ok": False, "error": "Category already exists."}), 409
    emoji = guess_category_emoji(name)
    cur = db.execute(
        "INSERT INTO categories (name, emoji) VALUES (?, ?)", (name, emoji)
    )
    db.commit()
    return jsonify({"ok": True, "id": cur.lastrowid, "name": name, "emoji": emoji})


@app.route("/api/categories/delete", methods=["POST"])
def api_category_delete():
    if not is_admin():
        return jsonify({"ok": False, "error": "Only an admin can manage shared categories."}), 403
    data = request.get_json(silent=True) or {}
    try:
        cid = int(data.get("id"))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "id is required."}), 400
    db = get_db()
    cat = db.execute(
        "SELECT id, name FROM categories WHERE id = ?", (cid,)
    ).fetchone()
    if not cat:
        return jsonify({"ok": False, "error": "Category not found."}), 404
    used = db.execute(
        "SELECT COUNT(*) AS n FROM recipes WHERE category_id = ?", (cid,)
    ).fetchone()["n"]
    if used:
        return jsonify(
            {"ok": False, "error": f"{cat['name']} has {used} recipe(s) — only empty categories can be removed."}
        ), 409
    db.execute("DELETE FROM categories WHERE id = ?", (cid,))
    db.commit()
    return jsonify({"ok": True})


@app.route("/api/categories/rename", methods=["POST"])
def api_category_rename():
    if not is_admin():
        return jsonify({"ok": False, "error": "Only an admin can manage shared categories."}), 403
    data = request.get_json(silent=True) or {}
    try:
        cid = int(data.get("id"))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "id is required."}), 400
    name = str(data.get("name") or "").strip()
    if not name:
        return jsonify({"ok": False, "error": "Name is required."}), 400
    db = get_db()
    cat = db.execute(
        "SELECT id FROM categories WHERE id = ?", (cid,)
    ).fetchone()
    if not cat:
        return jsonify({"ok": False, "error": "Category not found."}), 404
    dup = db.execute(
        "SELECT id FROM categories WHERE id != ? AND name = ? COLLATE NOCASE",
        (cid, name),
    ).fetchone()
    if dup:
        return jsonify(
            {"ok": False, "error": "Another category already has that name."}
        ), 409
    emoji = guess_category_emoji(name)
    db.execute(
        "UPDATE categories SET name = ?, emoji = ? WHERE id = ?",
        (name, emoji, cid),
    )
    db.commit()
    return jsonify({"ok": True, "id": cid, "name": name, "emoji": emoji})


@app.route("/recipe/<int:recipe_id>")
def recipe_detail(recipe_id):
    recipe = get_recipe(recipe_id)
    if recipe is None or not can_view_recipe(recipe):
        return render_template("404.html"), 404
    recipe["visibility"] = recipe.get("visibility") or "public"
    ask_share = (request.args.get("ask_share") == "1"
                 and recipe["visibility"] == "private"
                 and can_edit_recipe(recipe))
    owner_name = ""
    if recipe.get("owner_id"):
        row = get_db().execute(
            "SELECT name, email FROM users WHERE id = ?", (recipe["owner_id"],)
        ).fetchone()
        if row is not None:
            owner_name = row["name"] or row["email"].split("@")[0]
    return render_template(
        "detail.html", recipe=recipe, can_edit=can_edit_recipe(recipe),
        owner_name=owner_name, ask_share=ask_share,
    )


@app.route("/recipe/new", methods=["GET", "POST"])
def recipe_new():
    if request.method == "POST":
        recipe_id, err = upsert_recipe()
        if err:
            return render_template(
                "form.html", recipe=None, categories=fetch_categories(), error=err,
                default_visibility=default_visibility_setting(),
            ), 400
        if default_visibility_setting() == "ask":
            return redirect(url_for("recipe_detail", recipe_id=recipe_id, ask_share=1))
        return redirect(url_for("recipe_detail", recipe_id=recipe_id))
    return render_template(
        "form.html", recipe=None, categories=fetch_categories(),
        default_visibility=default_visibility_setting(),
    )


@app.route("/recipe/<int:recipe_id>/edit", methods=["GET", "POST"])
def recipe_edit(recipe_id):
    recipe = get_recipe(recipe_id)
    if recipe is None or not can_view_recipe(recipe):
        return render_template("404.html"), 404
    if not can_edit_recipe(recipe):
        abort(403)
    if request.method == "POST":
        rid, err = upsert_recipe(recipe_id)
        if err:
            return render_template(
                "form.html", recipe=recipe, categories=fetch_categories(), error=err
            ), 400
        return redirect(url_for("recipe_detail", recipe_id=rid))
    return render_template("form.html", recipe=recipe, categories=fetch_categories())


@app.route("/recipe/<int:recipe_id>/photo", methods=["POST"])
def recipe_set_photo(recipe_id):
    """Replace/remove a recipe's photo without touching the rest."""
    recipe = get_recipe(recipe_id)
    if recipe is None or not can_view_recipe(recipe):
        return jsonify({"ok": False, "error": "Recipe not found"}), 404
    if not can_edit_recipe(recipe):
        return jsonify({"ok": False, "error": "You can't edit this recipe."}), 403
    db = get_db()
    if request.files.get("image") and request.files["image"].filename:
        new_img = save_recipe_image(request.files["image"])
        if new_img:
            remove_stored_image(recipe.get("image"))
            db.execute("UPDATE recipes SET image = ? WHERE id = ?", (new_img, recipe_id))
            db.commit()
            return jsonify({"ok": True, "image": new_img})
        return jsonify({"ok": False, "error": "Unsupported image type"}), 400
    db.execute("UPDATE recipes SET image = '' WHERE id = ?", (recipe_id,))
    remove_stored_image(recipe.get("image"))
    db.commit()
    return jsonify({"ok": True, "image": ""})


@app.route("/recipe/<int:recipe_id>/delete", methods=["POST"])
def recipe_delete(recipe_id):
    row = get_recipe(recipe_id)
    if not row or not can_view_recipe(row):
        return render_template("404.html"), 404
    if not can_edit_recipe(row):
        abort(403)
    key = recipe_viewer_key()
    if key is not None:
        db = get_db()
        owner = data_owner_id()
        # Deleting only removes the recipe from *this* viewer's recipe box.
        # The recipe and its photo stay intact for everyone else who can see it.
        db.execute(
            "INSERT OR IGNORE INTO recipe_hides (recipe_id, viewer_key) VALUES (?, ?)",
            (recipe_id, key),
        )
        # The viewer's own meal-plan/shopping links become standalone items.
        db.execute(
            "UPDATE meals SET recipe_id = NULL WHERE recipe_id = ? AND user_id IS ?",
            (recipe_id, owner),
        )
        db.execute(
            "UPDATE shopping_items SET source_recipe_id = NULL"
            " WHERE source_recipe_id = ? AND user_id IS ?",
            (recipe_id, owner),
        )
        db.commit()
    return redirect(url_for("index"))


@app.route("/api/settings/default-visibility", methods=["POST"])
def api_default_visibility():
    data = request.get_json(silent=True) or request.form
    val = str(data.get("value") or data.get("default_visibility") or "").strip().lower()
    if val == "public":
        val = "shared"
    if val not in _DEFAULT_VISIBILITY_CHOICES:
        return jsonify({"ok": False, "error": "Choose private, shared or ask."}), 400
    user = current_user()
    if user is not None:
        db = get_db()
        db.execute(
            "UPDATE users SET default_visibility = ? WHERE id = ?", (val, user["id"])
        )
        db.commit()
    elif legacy_session_active():
        set_setting("legacy_default_visibility", val)
        get_db().commit()
    else:
        return jsonify({"ok": False, "error": "Please sign in."}), 401
    return jsonify({"ok": True, "default_visibility": val})


@app.route("/api/recipes/<int:recipe_id>/visibility", methods=["POST"])
def api_recipe_visibility(recipe_id):
    recipe = get_recipe(recipe_id)
    if recipe is None or not can_view_recipe(recipe):
        return jsonify({"ok": False, "error": "Recipe not found"}), 404
    if not can_edit_recipe(recipe):
        return jsonify({"ok": False, "error": "You can't change this recipe."}), 403
    data = request.get_json(silent=True) or request.form
    visibility = str(data.get("visibility") or "").strip().lower()
    if visibility not in ("public", "private"):
        return jsonify({"ok": False, "error": "Visibility must be public or private."}), 400
    db = get_db()
    db.execute("UPDATE recipes SET visibility = ? WHERE id = ?", (visibility, recipe_id))
    db.commit()
    return jsonify({"ok": True, "recipe_id": recipe_id, "visibility": visibility})


@app.route("/recipe/<int:recipe_id>/ingredients", methods=["POST"])
def add_recipe_to_shopping(recipe_id):
    """Add a recipe's ingredients to the shopping list.

    Each addition is stored as its own row so the list can show which recipe
    contributed what. Duplicate ingredients are merged and quantities summed
    when the list is displayed. An optional `ingredients` array in the body
    restricts the add to the selected names (the recipe detail page lets you
    tap individual ingredients first); omitted, it adds everything. Anything
    actually added also appears in the meal planner (linked to the recipe).
    """
    recipe = get_recipe(recipe_id)
    if recipe is None or not can_view_recipe(recipe):
        return jsonify({"ok": False, "error": "Recipe not found"}), 404
    data = request.get_json(silent=True) or request.form
    wanted = data.get("ingredients")
    if isinstance(wanted, str):
        wanted = [wanted]
    wanted = wanted if isinstance(wanted, list) else None
    total = len(recipe["ingredients"])
    added = 0
    db = get_db()
    owner = data_owner_id()
    meal = db.execute(
        "SELECT id, week, ingredients FROM meals WHERE recipe_id = ? AND user_id IS ?"
        " ORDER BY id LIMIT 1",
        (recipe_id, owner),
    ).fetchone()
    meal_week = meal["week"] if meal is not None else None
    matched_names = []
    for ing in recipe["ingredients"]:
        if wanted is not None and ing["name"] not in wanted:
            continue
        matched_names.append(ing["name"])
        db.execute(
            """INSERT INTO shopping_items
               (name, qty, unit, checked, category, source_recipe_id, week, user_id)
               VALUES (?, ?, ?, 0, ?, ?, ?, ?)""",
            (ing["name"], ing["qty"], ing["unit"], infer_category(ing["name"]),
             recipe_id, meal_week, owner),
        )
        added += 1
    meal_added = False
    if added:
        all_names = [ing["name"] for ing in recipe["ingredients"]]
        if wanted is None or set(matched_names) == set(all_names):
            selection = ""
        else:
            selection = _dump_meal_ingredients(matched_names)
        if meal is None:
            db.execute(
                "INSERT INTO meals (name, recipe_id, week, position, ingredients, user_id)"
                " VALUES (?, ?, NULL, ?, ?, ?)",
                (recipe["title"], recipe_id, _next_meal_position(db, None),
                 selection, owner),
            )
            meal_added = True
        else:
            db.execute(
                "UPDATE meals SET ingredients = ? WHERE id = ?",
                (selection, meal["id"]),
            )
    db.commit()
    return jsonify({"ok": True, "added": added, "total": total, "recipes": 1,
                    "meal_added": meal_added})


def _parse_meal_ingredients(raw):
    if not raw:
        return []
    if isinstance(raw, list):
        values = raw
    else:
        try:
            values = json.loads(raw)
        except (TypeError, ValueError):
            return []
    if not isinstance(values, list):
        return []
    out, seen = [], set()
    for value in values:
        name = str(value or "").strip()
        if name and name not in seen:
            seen.add(name)
            out.append(name)
    return out


def _dump_meal_ingredients(names):
    clean = _parse_meal_ingredients(names)
    return json.dumps(clean) if clean else ""


def _selection_from_payload(recipe, raw):
    """Normalise a chosen-ingredients payload against a recipe.

    Empty/all-ingredient selections mean "no filter" (stored as '').
    """
    if raw is None:
        return ""
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, list):
        return ""
    allowed = {ing["name"] for ing in (recipe["ingredients"] if recipe else [])}
    names = []
    seen = set()
    for value in raw:
        name = str(value or "").strip()
        if name in allowed and name not in seen:
            seen.add(name)
            names.append(name)
    if not names or set(names) == allowed:
        return ""
    return _dump_meal_ingredients(names)


def _meal_selection_for_recipe(db, recipe_id, recipe):
    """Return the ingredient names a planned meal wants, or None for all."""
    meal = db.execute(
        "SELECT ingredients FROM meals WHERE recipe_id = ? AND user_id IS ?"
        " ORDER BY id LIMIT 1",
        (recipe_id, data_owner_id()),
    ).fetchone()
    selected = _parse_meal_ingredients(meal["ingredients"] if meal else "")
    if not selected:
        return None
    all_names = {ing["name"] for ing in (recipe["ingredients"] if recipe else [])}
    wanted = [name for name in selected if name in all_names]
    if not wanted or set(wanted) == all_names:
        return None
    return wanted


def _refresh_meal_selections_after_shopping_change(db, recipe_ids):
    """Keep a meal's remembered chosen ingredients aligned with what remains.

    When shopping rows for a recipe are removed, any meal for that recipe
    should stop expecting the removed ingredients. If none remain, the
    selection resets to the default (all ingredients) — matching the
    "reset when removed from the shopping list" rule.
    """
    owner = data_owner_id()
    for rid in recipe_ids:
        if rid is None:
            continue
        meals = db.execute(
            "SELECT id, ingredients FROM meals WHERE recipe_id = ? AND user_id IS ?",
            (rid, owner),
        ).fetchall()
        if not meals:
            continue
        remaining = [
            r["name"] for r in db.execute(
                "SELECT DISTINCT name FROM shopping_items"
                " WHERE source_recipe_id = ? AND user_id IS ? ORDER BY name",
                (rid, owner),
            ).fetchall()
        ]
        # Remember exactly what is left so removed items aren't re-added; if
        # none remain, reset to the default (all ingredients).
        selection = _dump_meal_ingredients(remaining) if remaining else ""
        for m in meals:
            if m["ingredients"] != selection:
                db.execute(
                    "UPDATE meals SET ingredients = ? WHERE id = ?",
                    (selection, m["id"]),
                )


def _next_meal_position(db, week):
    row = db.execute(
        "SELECT COALESCE(MAX(position), -1) AS m FROM meals"
        " WHERE week IS ? AND user_id IS ?",
        (week, data_owner_id()),
    ).fetchone()
    return (row["m"] if row and row["m"] is not None else -1) + 1


def _renumber_meals(db, week):
    rows = db.execute(
        "SELECT id FROM meals WHERE week IS ? AND user_id IS ?"
        " ORDER BY position, id",
        (week, data_owner_id()),
    ).fetchall()
    for i, row in enumerate(rows):
        db.execute("UPDATE meals SET position = ? WHERE id = ?", (i, row["id"]))


def _sync_recipe_shopping_week(db, recipe_id, week):
    """Sync a planned recipe's chosen shopping items into its planner week.

    Honours the ingredient subset remembered on the linked meal: only those
    ingredients are moved into (or created in) the week; unselected rows for
    the same recipe are left in the unassigned group. With no remembered
    subset, all recipe ingredients sync as before. Unplanning (week=None)
    moves all of the recipe's rows back to the unassigned group.
    """
    owner = data_owner_id()
    existing = db.execute(
        "SELECT id, name FROM shopping_items"
        " WHERE source_recipe_id = ? AND user_id IS ?",
        (recipe_id, owner),
    ).fetchall()
    if week is None:
        if existing:
            db.execute(
                "UPDATE shopping_items SET week = NULL"
                " WHERE source_recipe_id = ? AND user_id IS ?",
                (recipe_id, owner),
            )
            return len(existing)
        return 0
    recipe = get_recipe(recipe_id)
    if recipe is None:
        if existing:
            db.execute(
                "UPDATE shopping_items SET week = ?"
                " WHERE source_recipe_id = ? AND user_id IS ?",
                (week, recipe_id, owner),
            )
            return len(existing)
        return 0
    selected = _meal_selection_for_recipe(db, recipe_id, recipe)
    target = [
        ing for ing in recipe["ingredients"]
        if selected is None or ing["name"] in selected
    ]
    target_names = {ing["name"] for ing in target}

    unselected_ids = [r["id"] for r in existing if r["name"] not in target_names]
    if unselected_ids:
        db.executemany(
            "UPDATE shopping_items SET week = NULL WHERE id = ?",
            [(i,) for i in unselected_ids],
        )
    existing_names = {r["name"] for r in existing}
    matched_ids = [r["id"] for r in existing if r["name"] in target_names]
    if matched_ids:
        db.executemany(
            "UPDATE shopping_items SET week = ? WHERE id = ?",
            [(week, i) for i in matched_ids],
        )
    added = 0
    for ing in target:
        if ing["name"] in existing_names:
            continue
        db.execute(
            """INSERT INTO shopping_items
               (name, qty, unit, checked, category, source_recipe_id, week, user_id)
               VALUES (?, ?, ?, 0, ?, ?, ?, ?)""",
            (ing["name"], ing["qty"], ing["unit"], infer_category(ing["name"]),
             recipe_id, week, owner),
        )
        existing_names.add(ing["name"])
        added += 1
    return len(matched_ids) + added


def _ids_from_request(data):
    """Return a list of item ids from a JSON/form payload."""
    if data.get("ids"):
        ids = data["ids"] if isinstance(data["ids"], list) else [data["ids"]]
    else:
        ids = [data["id"]]
    return [int(i) for i in ids if str(i).isdigit()]


@app.route("/api/import/analyze", methods=["POST"])
def import_analyze():
    """Scrape a recipe URL and return a fill-ready recipe payload."""
    data = request.get_json(silent=True) or request.form
    url = (data.get("url") or "").strip()
    if not url.lower().startswith(("http://", "https://")):
        return jsonify({"ok": False,
                        "error": "Enter a full recipe URL (starting with http:// or https://)."}), 400
    try:
        rec = scrape_recipe(url)
    except Exception as exc:
        reason = str(exc).strip()
        if reason:
            return jsonify({"ok": False,
                            "error": f"Couldn't load that page: {reason}."}), 422
        return jsonify({"ok": False,
                        "error": "Couldn't load that page."}), 422
    if not rec:
        return jsonify({"ok": False,
                        "error": "No recipe data found on that page."}), 422

    sections = rec.get("sections") or []
    ingredients = []
    for pos, raw in enumerate(rec["ingredients"][:60]):
        parsed = parse_ingredient_text(raw)
        if parsed:
            name, qty, unit = parsed
            if IMPORT_METRIC:
                qty, unit = to_metric(qty, unit)
            ingredients.append({"name": name, "qty": qty, "unit": unit,
                                "is_optional": False,
                                "section": sections[pos] if pos < len(sections) else ""})
    if not ingredients:
        return jsonify({"ok": False,
                        "error": "No usable ingredients found on that page."}), 422

    category = guess_recipe_category([i["name"] for i in ingredients])
    prep = rec.get("prep")
    cook = rec.get("cook")
    total = (prep or 0) + (cook or 0)
    difficulty = "Easy" if total <= 40 else ("Medium" if total <= 75 else "Hard")

    image = fetch_image_to_uploads(_abs_url(rec.get("image"), url), referer=url)
    if not image and rec.get("og_image"):
        image = fetch_image_to_uploads(_abs_url(rec["og_image"], url), referer=url)
    if not image:
        image = placeholder_image(category)

    return jsonify({"ok": True, "recipe": {
        "title": rec["title"],
        "category": category,
        "difficulty": difficulty,
        "servings": rec.get("yields") or 2,
        "prep_time": prep or 10,
        "cook_time": cook or 20,
        "instructions": rec.get("instructions") or "",
        "notes": rec.get("notes") or "",
        "ingredients": ingredients,
        "image": image,
    }})


@app.route("/api/shopping")
def api_shopping():
    db = get_db()
    rows = db.execute(
        """
        SELECT s.*, r.title AS from_recipe
        FROM shopping_items s
        LEFT JOIN recipes r ON r.id = s.source_recipe_id
        WHERE s.user_id IS ?
        ORDER BY s.checked ASC, s.created_at DESC, s.id DESC
        """,
        (data_owner_id(),),
    ).fetchall()
    return jsonify([dict(r) for r in rows])


@app.route("/api/shopping/toggle", methods=["POST"])
def shopping_toggle():
    data = request.get_json(silent=True) or request.form
    ids = _ids_from_request(data)
    db = get_db()
    owner = data_owner_id()
    if "checked" in data:
        state = 1 if data.get("checked") else 0
        db.executemany(
            "UPDATE shopping_items SET checked = ? WHERE id = ? AND user_id IS ?",
            [(state, i, owner) for i in ids],
        )
    else:
        db.executemany(
            "UPDATE shopping_items SET checked = 1 - checked"
            " WHERE id = ? AND user_id IS ?",
            [(i, owner) for i in ids],
        )
    db.commit()
    return jsonify({"ok": True, "toggled": len(ids)})


@app.route("/api/shopping/delete", methods=["POST"])
def shopping_delete():
    data = request.get_json(silent=True) or request.form
    ids = _ids_from_request(data)
    db = get_db()
    owner = data_owner_id()
    recipe_ids = set()
    if ids:
        placeholders = ",".join("?" * len(ids))
        for r in db.execute(
            f"SELECT DISTINCT source_recipe_id FROM shopping_items"
            f" WHERE id IN ({placeholders}) AND source_recipe_id IS NOT NULL"
            " AND user_id IS ?",
            ids + [owner],
        ):
            recipe_ids.add(r["source_recipe_id"])
    db.executemany(
        "DELETE FROM shopping_items WHERE id = ? AND user_id IS ?",
        [(i, owner) for i in ids],
    )
    _refresh_meal_selections_after_shopping_change(db, recipe_ids)
    db.commit()
    return jsonify({"ok": True, "deleted": len(ids)})


@app.route("/api/ocr/report", methods=["POST"])
def ocr_report():
    """Append a text-only OCR report (raw string + chips + page + target) to a
    JSONL file in the app dir. No image is ever uploaded here — this endpoint
    only ships the OCR *text* plus the price candidates, used to debug bad
    reads without the user having to copy text off the phone. (The separate
    /api/ocr/vision endpoint is the only one that uploads a shelf-tag crop,
    and only when VISION_API_KEY is configured.)"""
    data = request.get_json(silent=True) or request.form
    page = str(data.get("page") or "").strip()[:40]
    target = str(data.get("target") or "").strip()[:120]
    raw = str(data.get("raw") or "").strip()[:2000]
    chips = data.get("chips") or []
    if not isinstance(chips, list):
        chips = []
    chips = [float(c) if isinstance(c, (int, float)) else c for c in chips[:5]]
    if not raw and not chips:
        return jsonify({"ok": False, "error": "nothing to report"}), 400
    dir_path = BASE_DIR / "reports"
    dir_path.mkdir(exist_ok=True)
    line = {
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        "page": page,
        "target": target,
        "raw": raw[:2000],
        "chips": chips,
    }
    with open(dir_path / "ocr.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")
    return jsonify({"ok": True})


GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-flash-lite-latest").strip() or "gemini-flash-lite-latest"
# Model aliases can be temporarily overloaded (503) or retired; if the
# configured/default model fails, try these fast vision-capable fallbacks.
_GEMINI_FALLBACK_MODELS = (
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-3-flash-preview",
    "gemini-3.8-flash",
    "gemini-flash-latest",
)


def _gemini_models():
    out = []
    for model in (GEMINI_MODEL,) + _GEMINI_FALLBACK_MODELS:
        model = (model or "").strip()
        if model and model not in out:
            out.append(model)
    return out


def _parse_vision_payload(data):
    """Pull and validate a data-URL image (plus optional item hint) from a
    vision request body. Returns (mime, b64bytes, hint) or raises ValueError."""
    raw = str(data.get("image") or "").strip()
    if not raw.startswith("data:"):
        raise ValueError("image must be a data: URL")
    hint = str(data.get("hint") or "").strip()[:80]
    mime, _, b64 = raw.partition(",")
    mime = mime[len("data:"):].split(";")[0].strip() or "image/jpeg"
    import base64
    try:
        img = base64.b64decode(b64)
    except Exception as e:
        raise ValueError("bad base64: %s" % e)
    if not img:
        raise ValueError("empty image")
    return mime, b64, img, hint


def _gemini_vision_read(mime, b64, img, hint):  # noqa: E501
    """Send a shelf-tag photo to a Gemini vision model and return {"price",
    "unit", "raw", "confidence"}. Tries fallback models on overload/errors.
    Raises RuntimeError on upstream failure."""
    prompt = (
        "Read the supermarket shelf price tag in this photo. Return ONLY JSON "
        "with exactly these fields:\n"
        "- \"price\": the current selling price as a plain number (e.g. 3.99). "
        "If a promo shows multiple prices, use the price the customer pays today.\n"
        "- \"unit\": the per-unit basis if shown (\"each\", \"kg\", \"100g\", \"L\", \"pack\", etc.) "
        "or \"\" if unclear.\n"
        "- \"raw\": a verbatim copy of the tag text you can see.\n"
        "- \"confidence\": your confidence 0..1 that price is correct.\n"
        "If no readable price exists, return {\"price\": null}."
    )
    body = {
        "contents": [
            {
                "parts": [
                    {"text": prompt},
                    {"inline_data": {"mime_type": mime, "data": b64}},
                ]
            }
        ],
        "generationConfig": {
            "temperature": 0,
            "responseMimeType": "application/json",
        },
    }
    headers = {"Content-Type": "application/json"}
    last_err = "vision API unreachable"
    deadline = time.monotonic() + 14.0
    for model in _gemini_models():
        remaining = deadline - time.monotonic()
        if remaining <= 1.0:
            break
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model}:generateContent?key={VISION_API_KEY}"
        )
        try:
            r = requests.post(
                url, json=body, headers=headers,
                timeout=(min(4.0, remaining), min(8.0, remaining)),
            )
        except Exception as e:
            last_err = "vision API unreachable: %s" % e
            continue
        if r.status_code != 200:
            last_err = "vision API HTTP %s" % r.status_code
            # Bad key / forbidden won't improve on another model.
            if r.status_code in (400, 401, 403):
                break
            continue
        try:
            data = r.json()
            cands = (data.get("candidates") or [])
            if not cands:
                last_err = "vision API returned no candidates"
                continue
            text = (cands[0].get("content") or {}).get("parts") or []
            txt = "".join((p.get("text") or "") for p in text) or "{}"
            inner = txt.strip()
            if inner.startswith("```"):
                inner = re.sub(r"^```[a-zA-Z]*\s*", "", inner)
                inner = re.sub(r"\s*```$", "", inner)
            out = json.loads(inner)
            price = out.get("price")
            if price is None:
                return {
                    "price": None,
                    "unit": "",
                    "raw": str(out.get("raw") or "").strip(),
                    "confidence": 0.0,
                }
            try:
                price = float(price)
            except (TypeError, ValueError):
                last_err = "vision API: non-numeric price %r" % price
                continue
            return {
                "price": round(price, 2),
                "unit": str(out.get("unit") or "").strip()[:20],
                "raw": str(out.get("raw") or "").strip()[:300],
                "confidence": float(out.get("confidence") or 0.0),
            }
        except Exception as e:
            last_err = "vision API: bad response: %s" % e
            continue
    raise RuntimeError(last_err)


@app.route("/api/ocr/vision", methods=["POST"])
def ocr_vision():
    """AI price-tag read: the phone sends a crop; the server calls the Gemini
    vision model and returns a structured price. Falls back later on the phone
    to on-device Tesseract when no key is configured or on failure."""
    if not VISION_API_KEY:
        return jsonify({"ok": False, "error": "no VISION_API_KEY configured"}), 200
    data = request.get_json(silent=True) or {}
    try:
        mime, b64, img, hint = _parse_vision_payload(data)
    except ValueError as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    try:
        res = _gemini_vision_read(mime, b64, img, hint)
    except RuntimeError as e:
        return jsonify({"ok": False, "error": str(e)}), 502
    return jsonify({"ok": True, "result": res})


@app.route("/api/shopping/price", methods=["POST"])
def shopping_price():
    data = request.get_json(silent=True) or request.form
    ids = _ids_from_request(data)
    if "price" not in data:
        return jsonify({"ok": False, "error": "Missing price"}), 400
    amount = _to_price(data.get("price"))
    db = get_db()
    owner = data_owner_id()
    if not ids:
        return jsonify({"ok": True, "updated": 0})
    if amount is None:
        db.executemany(
            "UPDATE shopping_items SET price = ? WHERE id = ? AND user_id IS ?",
            [(None, i, owner) for i in ids],
        )
        db.commit()
        return jsonify({"ok": True, "updated": len(ids)})
    # `price` is the SINGLE cost of one item (same semantics as /api/shopping/add):
    # it is stored per item, and the row total shown on the list is price × qty,
    # so pricing a 2-packet row doubles the total automatically.
    per = round(float(amount), 6)
    # Setting a price means the item's been picked up at the shelf — tick it off
    # as well so the shopper doesn't have to check it again.
    db.executemany(
        "UPDATE shopping_items SET price = ?, checked = 1"
        " WHERE id = ? AND user_id IS ?",
        [(per, i, owner) for i in ids],
    )
    db.commit()
    return jsonify({"ok": True, "updated": len(ids)})


@app.route("/api/shopping/add", methods=["POST"])
def shopping_add():
    data = request.get_json(silent=True) or request.form
    name = (data.get("name") or "").strip()
    if not name:
        return jsonify({"ok": False, "error": "Empty item"}), 400
    try:
        qty = float((data.get("qty") or "") or 1)
    except ValueError:
        qty = 1
    unit = (data.get("unit") or "").strip()
    price = _to_price(data.get("price"))
    barcode = str(data.get("barcode") or "").strip() or None
    db = get_db()
    db.execute(
        """INSERT INTO shopping_items
           (name, qty, unit, checked, category, source_recipe_id, price, barcode, user_id)
           VALUES (?, ?, ?, 0, ?, NULL, ?, ?, ?)""",
        (name, qty, unit, infer_category(name), price, barcode, data_owner_id()),
    )
    db.commit()
    return jsonify({"ok": True})


@app.route("/api/shopping/clear-checked", methods=["POST"])
def shopping_clear_checked():
    db = get_db()
    owner = data_owner_id()
    rows = db.execute(
        "SELECT * FROM shopping_items WHERE checked = 1 AND user_id IS ?", (owner,)
    ).fetchall()
    recipe_ids = {
        r["source_recipe_id"] for r in rows if r["source_recipe_id"] is not None
    }
    _snapshot_history(db, rows, owner=owner)
    db.execute("DELETE FROM shopping_items WHERE checked = 1 AND user_id IS ?", (owner,))
    _refresh_meal_selections_after_shopping_change(db, recipe_ids)
    db.commit()
    return jsonify({"ok": True})


@app.route("/api/shopping/clear-all", methods=["POST"])
def shopping_clear_all():
    db = get_db()
    owner = data_owner_id()
    rows = db.execute(
        "SELECT * FROM shopping_items WHERE user_id IS ?", (owner,)
    ).fetchall()
    recipe_ids = {
        r["source_recipe_id"] for r in rows if r["source_recipe_id"] is not None
    }
    _snapshot_history(db, rows, owner=owner)
    db.execute("DELETE FROM shopping_items WHERE user_id IS ?", (owner,))
    _refresh_meal_selections_after_shopping_change(db, recipe_ids)
    db.commit()
    return jsonify({"ok": True})


@app.route("/scan")
def scan():
    return render_template("scan.html")


@app.route("/options")
def options():
    return render_template("options.html")


@app.route("/shopping")
def shopping():
    return render_template("shopping.html")


@app.route("/history")
def history():
    return render_template("history.html")


@app.route("/settings")
def settings():
    return render_template(
        "settings.html",
        themes=SHOP_THEME_PRESETS,
        currencies=SHOP_CURRENCIES,
        default_visibility=default_visibility_setting(),
        google_enabled=google_configured(),
    )


@app.route("/planner")
def planner():
    rows = get_db().execute(
        "SELECT m.id, m.name, m.recipe_id, m.week, m.position,"
        " r.title AS recipe_title"
        " FROM meals m LEFT JOIN recipes r ON r.id = m.recipe_id"
        " WHERE m.user_id IS ?"
        " ORDER BY CASE WHEN m.week IS NULL THEN 1 ELSE 0 END,"
        " m.week, m.position, m.id",
        (data_owner_id(),),
    ).fetchall()
    return render_template("planner.html", meals=[dict(r) for r in rows])


MEAL_WEEK_SELECT = (
    "SELECT m.id, m.name, m.recipe_id, m.week, m.position,"
    " r.title AS recipe_title"
    " FROM meals m LEFT JOIN recipes r ON r.id = m.recipe_id"
)


@app.route("/api/meals", methods=["GET", "POST"])
def api_meals():
    db = get_db()
    if request.method == "POST":
        data = request.get_json(silent=True) or request.form
        recipe_id = data.get("recipe_id")
        if recipe_id not in (None, ""):
            try:
                recipe_id = int(recipe_id)
            except (TypeError, ValueError):
                return jsonify({"ok": False, "error": "Invalid recipe."}), 400
            recipe = get_recipe(recipe_id)
            if recipe is None or not can_view_recipe(recipe):
                return jsonify({"ok": False, "error": "Recipe not found"}), 404
            existing = db.execute(
                "SELECT id FROM meals WHERE recipe_id = ? AND user_id IS ?"
                " ORDER BY id LIMIT 1",
                (recipe_id, data_owner_id()),
            ).fetchone()
            has_selection = "ingredients" in data
            selection = (_selection_from_payload(recipe, data.get("ingredients"))
                         if has_selection else "")
            if existing is not None:
                if has_selection:
                    db.execute(
                        "UPDATE meals SET ingredients = ? WHERE id = ?",
                        (selection, existing["id"]),
                    )
                    db.commit()
                return jsonify({"ok": True, "meal": api_meal(existing["id"]),
                                "already": True})
            cur = db.execute(
                "INSERT INTO meals (name, recipe_id, week, position, ingredients, user_id)"
                " VALUES (?, ?, NULL, ?, ?, ?)",
                (recipe["title"], recipe_id, _next_meal_position(db, None),
                 selection, data_owner_id()),
            )
            db.commit()
            return jsonify({"ok": True, "meal": api_meal(cur.lastrowid)})
        name = (data.get("name") or "").strip()
        if not name:
            return jsonify({"ok": False, "error": "Meal name is required."}), 400
        cur = db.execute(
            "INSERT INTO meals (name, recipe_id, week, position, user_id)"
            " VALUES (?, NULL, NULL, ?, ?)",
            (name, _next_meal_position(db, None), data_owner_id()),
        )
        db.commit()
        return jsonify({"ok": True, "meal": api_meal(cur.lastrowid)})
    rows = db.execute(
        MEAL_WEEK_SELECT
        + " WHERE m.user_id IS ?"
        " ORDER BY CASE WHEN m.week IS NULL THEN 1 ELSE 0 END,"
        " m.week, m.position, m.id",
        (data_owner_id(),),
    ).fetchall()
    return jsonify([dict(r) for r in rows])


def api_meal(meal_id):
    row = get_db().execute(
        MEAL_WEEK_SELECT + " WHERE m.id = ? AND m.user_id IS ?",
        (meal_id, data_owner_id()),
    ).fetchone()
    return dict(row) if row is not None else None


@app.route("/api/meals/<int:meal_id>/move", methods=["POST"])
def api_meal_move(meal_id):
    db = get_db()
    meal = db.execute(
        "SELECT id, recipe_id, week FROM meals WHERE id = ? AND user_id IS ?",
        (meal_id, data_owner_id()),
    ).fetchone()
    if meal is None:
        return jsonify({"ok": False, "error": "Meal not found"}), 404
    data = request.get_json(silent=True) or request.form
    raw_week = data.get("week")
    if raw_week in (None, "", 0, "0"):
        week = None
    else:
        try:
            week = int(raw_week)
        except (TypeError, ValueError):
            return jsonify({"ok": False, "error": "Invalid week."}), 400
        if week not in (1, 2, 3, 4):
            return jsonify({"ok": False, "error": "Week must be 1–4."}), 400

    target_ids = [
        r["id"] for r in db.execute(
            "SELECT id FROM meals WHERE week IS ? AND user_id IS ? AND id != ?"
            " ORDER BY position, id",
            (week, data_owner_id(), meal_id),
        )
    ]
    raw_pos = data.get("position")
    if raw_pos in (None, ""):
        idx = len(target_ids)
    else:
        try:
            idx = int(raw_pos)
        except (TypeError, ValueError):
            idx = len(target_ids)
        idx = max(0, min(idx, len(target_ids)))
    order = target_ids[:idx] + [meal_id] + target_ids[idx:]
    db.execute("UPDATE meals SET week = ? WHERE id = ?", (week, meal_id))
    for i, mid in enumerate(order):
        db.execute("UPDATE meals SET position = ? WHERE id = ?", (i, mid))
    if meal["week"] != week:
        _renumber_meals(db, meal["week"])

    shopping = 0
    if meal["recipe_id"] is not None:
        shopping = _sync_recipe_shopping_week(db, meal["recipe_id"], week)
    db.commit()
    return jsonify({"ok": True, "meal": api_meal(meal_id), "shopping": shopping})


@app.route("/api/meals/<int:meal_id>", methods=["DELETE"])
def api_meal_delete(meal_id):
    db = get_db()
    owner = data_owner_id()
    meal = db.execute(
        "SELECT id, recipe_id, week FROM meals WHERE id = ? AND user_id IS ?",
        (meal_id, owner),
    ).fetchone()
    if meal is None:
        return jsonify({"ok": False, "error": "Meal not found"}), 404
    db.execute("DELETE FROM meals WHERE id = ?", (meal_id,))
    _renumber_meals(db, meal["week"])
    if meal["recipe_id"] is not None:
        remaining = db.execute(
            "SELECT COUNT(*) AS n FROM meals WHERE recipe_id = ? AND user_id IS ?",
            (meal["recipe_id"], owner),
        ).fetchone()["n"]
        if not remaining:
            # Keep the shopping items, but move them back to the unassigned
            # group now that the recipe is no longer planned in a week.
            db.execute(
                "UPDATE shopping_items SET week = NULL"
                " WHERE source_recipe_id = ? AND user_id IS ?",
                (meal["recipe_id"], owner),
            )
    db.commit()
    return jsonify({"ok": True})


def _to_price(v):
    if v is None:
        return None
    try:
        p = float(str(v).replace("$", "").replace(",", "").strip())
    except (TypeError, ValueError):
        return None
    return round(p, 2) if p >= 0 else None


def _snapshot_history(db, rows, owner=None):
    """Save a cleared trip's priced items into shopping_history.

    Only products with a real (>0) price are recorded — items without a
    price (or priced at $0) are dropped, and a clear that deletes nothing
    priced creates no history row. The stored per-item price is the line
    total (price × qty), so the bar chart and the summed trip total match
    what the shopping page shows with sumPrice().
    """
    items = []
    total = 0.0
    for r in rows:
        price = r["price"]
        if price is None:
            continue
        line = round(price * (r["qty"] or 1), 2)
        if line <= 0:
            continue
        items.append(
            {
                "name": r["name"],
                "qty": r["qty"],
                "unit": r["unit"] or "",
                "category": r["category"] or "Other",
                "price": line,
            }
        )
        total += line
    if not items:
        return
    db.execute(
        "INSERT INTO shopping_history (total, items, user_id) VALUES (?, ?, ?)",
        (round(total, 2), json.dumps(items, ensure_ascii=False), owner),
    )


@app.route("/api/history")
def api_history():
    db = get_db()
    raw = db.execute(
        "SELECT id, created_at, total, items FROM shopping_history"
        " WHERE user_id IS ?"
        " ORDER BY created_at DESC, id DESC",
        (data_owner_id(),),
    ).fetchall()
    out = []
    for r in raw:
        try:
            items = json.loads(r["items"])
        except (TypeError, ValueError):
            items = []
        out.append(
            {
                "id": r["id"],
                "created_at": r["created_at"],
                "total": r["total"],
                "items": items,
            }
        )
    return jsonify(out)


@app.route("/api/history/clear", methods=["POST"])
def api_history_clear():
    db = get_db()
    db.execute("DELETE FROM shopping_history WHERE user_id IS ?", (data_owner_id(),))
    db.commit()
    return jsonify({"ok": True})


def _lookup_off(barcode):
    try:
        r = requests.get(
            f"https://world.openfoodfacts.org/api/v2/product/{barcode}.json",
            timeout=8,
            headers={
                "User-Agent": "Chefai/1.0"
            },
        )
        r.raise_for_status()
    except Exception:
        return None
    p = (r.json() or {}).get("product") or {}
    if not p:
        return None
    name = (p.get("product_name") or p.get("generic_name") or "").strip()
    if not name:
        return None
    return {
        "name": name,
        "brand": ((p.get("brands") or "").split(",")[0]).strip(),
        "image": p.get("image_front_small_url") or p.get("image_url") or "",
    }


@app.route("/api/scan/<barcode>")
def api_scan(barcode):
    db = get_db()
    row = db.execute("SELECT * FROM products WHERE barcode = ?", (barcode,)).fetchone()
    if row:
        return jsonify(
            {
                "ok": True,
                "cached": True,
                "barcode": barcode,
                "name": row["name"],
                "brand": row["brand"] or "",
                "image": row["image"] or "",
                "last_price": row["last_price"],
            }
        )
    info = _lookup_off(barcode)
    if info:
        db.execute(
            "INSERT OR IGNORE INTO products (barcode, name, brand, image) VALUES (?, ?, ?, ?)",
            (barcode, info["name"], info["brand"], info["image"]),
        )
        db.commit()
        return jsonify({"ok": True, "cached": False, "barcode": barcode,
                        "last_price": None, **info})
    return jsonify({"ok": False, "error": "Product not found", "barcode": barcode})


@app.route("/api/scan/remember", methods=["POST"])
def scan_remember():
    data = request.get_json(silent=True) or request.form
    barcode = str(data.get("barcode") or "").strip()
    price = _to_price(data.get("price"))
    if not barcode or price is None:
        return jsonify({"ok": False, "error": "barcode and a positive price are required"}), 400
    db = get_db()
    cur = db.execute("UPDATE products SET last_price = ? WHERE barcode = ?", (price, barcode))
    if cur.rowcount == 0:
        db.execute(
            "INSERT OR IGNORE INTO products (barcode, name, last_price) VALUES (?, ?, ?)",
            (barcode, (data.get("name") or "").strip() or f"Item {barcode}", price),
        )
    db.commit()
    return jsonify({"ok": True, "last_price": price})


@app.route("/manifest.webmanifest")
def manifest():
    return app.response_class(
        render_template("manifest.json"),
        mimetype="application/manifest+json",
    )


@app.route("/share", methods=["GET", "POST"])
def share_target():
    """Web Share Target for the installed PWA ("Share from a site → Chefai's
    Shopping"). The OS hands us the shared title/text/url — the URL is what
    matters, so find it (some platforms only fill in `text`) and jump to the
    add-recipe page with it pre-loaded so the import row scrapes it.
    """
    params = request.form if request.method == "POST" else request.args
    url = (params.get("url") or "").strip()

    def _clean(u):
        u = u.strip()
        if not u:
            return None
        if "://" not in u:
            u = "https://" + u
        p = urlparse(u)
        if p.scheme in ("http", "https") and p.netloc:
            return p.geturl()
        return None

    if not url:
        m = re.search(r"https?://[^\s<>]+", params.get("text") or "")
        if m:
            url = m.group(0).rstrip(".,;:!?)\"'")
    url = _clean(url)
    if not url:
        return redirect(url_for("recipe_new"))
    return redirect(url_for("recipe_new", url=url))


@app.route("/sw.js")
def service_worker():
    return app.response_class(
        render_template("sw.js"),
        mimetype="application/javascript",
    )


def _help_ai_answer(question, page_path):
    """Optional OpenAI-compatible help assistant. Returns text or None.

    Sends ONLY the user's question, the current page label and the curated
    app-use guide — never recipes, shopping items, email or account details.
    """
    key = get_setting("help_api_key")
    if not key or requests is None:
        return None
    base = (get_setting("help_api_base") or "https://api.openai.com/v1").rstrip("/")
    model = get_setting("help_model") or "gpt-4o-mini"
    system = (
        "You are Chefai's in-app help assistant. You ONLY explain how to use "
        "Chefai's screens and features, using the help guide below.\n"
        "- Do not answer unrelated requests, cooking questions, nutrition or "
        "general knowledge. If asked anything outside app help, reply only: "
        "\"I can only help with how to use Chefai.\"\n"
        "- You cannot see, read or change the user's recipes, shopping list, "
        "meal plan, history, account or any personal data; never claim you can.\n"
        "- Never ask for passwords or personal information.\n"
        "- Keep answers short, friendly and practical; use short bullets when "
        "listing steps.\n\n"
        "APP HELP GUIDE:\n" + guide_context_text()
    )
    user_msg = f"Current page: {page_label(page_path)}\nQuestion: {question}"
    try:
        resp = requests.post(
            f"{base}/chat/completions",
            headers={"Authorization": f"Bearer {key}",
                     "Content-Type": "application/json"},
            json={
                "model": model,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user_msg},
                ],
                "max_tokens": 350,
                "temperature": 0.2,
            },
            timeout=20,
        )
        resp.raise_for_status()
        data = resp.json() or {}
        content = ((data.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
        content = str(content).strip()
        if content:
            return content[:4000]
        app.logger.warning("Help assistant returned an empty response")
    except Exception as exc:
        app.logger.warning("Help assistant request failed: %s", exc)
    return None


@app.route("/api/help")
def api_help():
    page = str(request.args.get("page") or "/")[:200]
    return jsonify({
        "ok": True,
        "suggestions": help_suggestions(page),
        "topics": [t["title"] for t in HELP_TOPICS],
        "ai_enabled": bool(get_setting("help_api_key")),
    })


@app.route("/api/help/ask", methods=["POST"])
def api_help_ask():
    data = request.get_json(silent=True) or request.form
    question = str(data.get("question") or "").strip()[:600]
    page = str(data.get("page") or "/")[:200]
    if not question:
        return jsonify({"ok": False, "error": "Type a question about using Chefai."}), 400

    # Gentle per-session limit so an optional AI key can't be hammered.
    now = int(time.time())
    calls = [t for t in (session.get("help_calls") or [])
             if isinstance(t, (int, float)) and now - t < 300]
    if len(calls) >= 30:
        return jsonify({"ok": False,
                        "error": "That's a lot of questions — take a quick break and try again in a few minutes."}), 429
    calls.append(now)
    session["help_calls"] = calls

    ai_answer = None
    try:
        ai_answer = _help_ai_answer(question, page)
    except Exception as exc:
        app.logger.warning("Help assistant error: %s", exc)
    if ai_answer:
        return jsonify({"ok": True, "answer": ai_answer, "source": "ai"})

    topic, score = search_help(question, page)
    if topic is not None and score >= 2:
        return jsonify({"ok": True, "answer": topic["body"], "source": "guide",
                        "topic": topic["title"]})
    titles = "\n".join(f"• {t['title']}" for t in HELP_TOPICS)
    return jsonify({
        "ok": True,
        "source": "guide",
        "answer": ("I can only help with how to use Chefai. Try asking something "
                   "like “How do I add a recipe?” or “How does the meal planner "
                   "work?”.\n\nTopics I can explain:\n" + titles),
    })


def _admin_api_guard():
    if not is_admin():
        return jsonify({"ok": False, "error": "Admin access required."}), 403
    return None


@app.route("/admin")
def admin_page():
    if not is_admin():
        return render_template("404.html"), 404
    return render_template("admin.html")


@app.route("/admin/recipes")
def admin_recipes_page():
    if not is_admin():
        return render_template("404.html"), 404
    return render_template("admin_recipes.html")


@app.route("/api/admin/recipes")
def api_admin_recipes():
    guard = _admin_api_guard()
    if guard:
        return guard
    db = get_db()
    key = recipe_viewer_key()
    where, params = "", []
    if key is not None:
        where = (
            " WHERE NOT EXISTS (SELECT 1 FROM recipe_hides rh"
            " WHERE rh.recipe_id = r.id AND rh.viewer_key = ?)"
        )
        params.append(key)
    rows = [dict(r) for r in db.execute(
        "SELECT r.id, r.title, r.visibility, r.owner_id, r.created_at,"
        " u.email AS owner_email, u.name AS owner_name,"
        " c.name AS category_name, c.emoji AS category_emoji,"
        " (SELECT COUNT(*) FROM ingredients i WHERE i.recipe_id = r.id)"
        " AS ingredient_count"
        " FROM recipes r LEFT JOIN users u ON u.id = r.owner_id"
        " LEFT JOIN categories c ON c.id = r.category_id"
        + where +
        " ORDER BY r.created_at DESC, r.id DESC",
        params,
    ).fetchall()]
    stats = {
        "recipes": len(rows),
        "shared": sum(1 for r in rows if r["visibility"] != "private"),
        "private": sum(1 for r in rows if r["visibility"] == "private"),
    }
    return jsonify({"ok": True, "recipes": rows, "stats": stats})


@app.route("/api/admin/overview")
def api_admin_overview():
    guard = _admin_api_guard()
    if guard:
        return guard
    db = get_db()
    stats = {
        "users": db.execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"],
        "active_users": db.execute(
            "SELECT COUNT(*) AS n FROM users WHERE is_active = 1"
        ).fetchone()["n"],
        "admins": db.execute(
            "SELECT COUNT(*) AS n FROM users WHERE role = 'admin'"
        ).fetchone()["n"],
        "recipes": db.execute("SELECT COUNT(*) AS n FROM recipes").fetchone()["n"],
        "private_recipes": db.execute(
            "SELECT COUNT(*) AS n FROM recipes WHERE visibility = 'private'"
        ).fetchone()["n"],
        "open_reports": db.execute(
            "SELECT COUNT(*) AS n FROM content_reports WHERE status = 'open'"
        ).fetchone()["n"],
    }
    users = [dict(r) for r in db.execute(
        "SELECT u.id, u.email, u.name, u.role, u.is_active, u.google_sub IS NOT NULL"
        " AS google_linked, u.created_at, u.last_login_at,"
        " (SELECT COUNT(*) FROM recipes r WHERE r.owner_id = u.id) AS recipe_count"
        " FROM users u ORDER BY u.created_at DESC, u.id DESC"
    ).fetchall()]
    recent = [dict(r) for r in db.execute(
        "SELECT r.id, r.title, r.visibility, r.owner_id, r.created_at,"
        " u.email AS owner_email, c.name AS category_name"
        " FROM recipes r LEFT JOIN users u ON u.id = r.owner_id"
        " LEFT JOIN categories c ON c.id = r.category_id"
        " ORDER BY r.created_at DESC, r.id DESC LIMIT 40"
    ).fetchall()]
    reports = [dict(r) for r in db.execute(
        "SELECT cr.*, u.email AS reporter_email, r.title AS recipe_title"
        " FROM content_reports cr"
        " LEFT JOIN users u ON u.id = cr.user_id"
        " LEFT JOIN recipes r ON r.id = cr.recipe_id"
        " ORDER BY CASE WHEN cr.status = 'open' THEN 0 ELSE 1 END,"
        " cr.created_at DESC, cr.id DESC LIMIT 100"
    ).fetchall()]
    settings = {
        "public_url": get_setting("public_url"),
        "google_client_id": get_setting("google_client_id"),
        "google_client_secret_set": bool(get_setting("google_client_secret")),
        "smtp_host": get_setting("smtp_host"),
        "smtp_port": get_setting("smtp_port"),
        "smtp_user": get_setting("smtp_user"),
        "smtp_password_set": bool(get_setting("smtp_password")),
        "smtp_from": get_setting("smtp_from"),
        "resend_api_key_set": bool(get_setting("resend_api_key")),
        "allow_registration": registration_enabled(),
        "help_api_key_set": bool(get_setting("help_api_key")),
        "help_api_base": get_setting("help_api_base"),
        "help_model": get_setting("help_model"),
        "donate_url": get_setting("donate_url"),
    }
    return jsonify({"stats": stats, "users": users, "recent_recipes": recent,
                    "reports": reports, "settings": settings,
                    "google_enabled": google_configured(),
                    "mail_configured": mail_configured(),
                    "help_ai_enabled": bool(get_setting("help_api_key"))})


@app.route("/api/admin/settings", methods=["POST"])
def api_admin_settings():
    guard = _admin_api_guard()
    if guard:
        return guard
    data = request.get_json(silent=True) or request.form
    keys = ("public_url", "google_client_id", "google_client_secret",
            "smtp_host", "smtp_port", "smtp_user", "smtp_password",
            "smtp_from", "resend_api_key", "help_api_key", "help_api_base",
            "help_model", "donate_url")
    for key in keys:
        if key not in data:
            continue
        val = str(data.get(key) or "").strip()
        if key in ("google_client_secret", "smtp_password", "resend_api_key",
                   "help_api_key") and val == "":
            # Blank secret means leave unchanged; a clear flag removes it.
            if data.get(f"clear_{key}"):
                set_setting(key, "")
            continue
        set_setting(key, val[:500])
    if "allow_registration" in data:
        val = data.get("allow_registration")
        on = str(val).strip().lower() in ("1", "true", "yes", "on") if not isinstance(val, bool) else val
        set_setting("allow_registration", "1" if on else "0")
    get_db().commit()
    return jsonify({"ok": True, "google_enabled": google_configured(),
                    "mail_configured": mail_configured(),
                    "help_ai_enabled": bool(get_setting("help_api_key"))})


@app.route("/api/admin/users/<int:user_id>/action", methods=["POST"])
def api_admin_user_action(user_id):
    guard = _admin_api_guard()
    if guard:
        return guard
    db = get_db()
    user = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if user is None:
        return jsonify({"ok": False, "error": "User not found."}), 404
    data = request.get_json(silent=True) or request.form
    action = str(data.get("action") or "").strip().lower()
    me = current_user()
    if action == "activate":
        db.execute("UPDATE users SET is_active = 1 WHERE id = ?", (user_id,))
    elif action == "deactivate":
        if me and me["id"] == user_id:
            return jsonify({"ok": False, "error": "You can't deactivate yourself."}), 400
        db.execute("UPDATE users SET is_active = 0, token_version = token_version + 1"
                   " WHERE id = ?", (user_id,))
    elif action == "make_admin":
        db.execute("UPDATE users SET role = 'admin' WHERE id = ?", (user_id,))
    elif action == "remove_admin":
        if me and me["id"] == user_id:
            return jsonify({"ok": False, "error": "You can't remove your own admin role."}), 400
        db.execute("UPDATE users SET role = 'user' WHERE id = ?", (user_id,))
    elif action == "delete":
        if me and me["id"] == user_id:
            return jsonify({"ok": False, "error": "You can't delete yourself."}), 400
        # Recipes stay in the global collection without an owner; personal data goes.
        db.execute("UPDATE recipes SET owner_id = NULL WHERE owner_id = ?", (user_id,))
        db.execute("DELETE FROM shopping_items WHERE user_id = ?", (user_id,))
        db.execute("DELETE FROM meals WHERE user_id = ?", (user_id,))
        db.execute("DELETE FROM shopping_history WHERE user_id = ?", (user_id,))
        db.execute("DELETE FROM content_reports WHERE user_id = ?", (user_id,))
        db.execute("DELETE FROM password_resets WHERE user_id = ?", (user_id,))
        db.execute("DELETE FROM recipe_hides WHERE viewer_key = ?", (f"user:{user_id}",))
        db.execute("DELETE FROM users WHERE id = ?", (user_id,))
    elif action == "reset_link":
        token = _create_password_reset(db, user_id)
        link = _reset_link_for(token)
        db.commit()
        return jsonify({"ok": True, "link": link})
    else:
        return jsonify({"ok": False, "error": "Unknown action."}), 400
    db.commit()
    return jsonify({"ok": True})


@app.route("/api/admin/reports/<int:report_id>/resolve", methods=["POST"])
def api_admin_report_resolve(report_id):
    guard = _admin_api_guard()
    if guard:
        return guard
    db = get_db()
    db.execute(
        "UPDATE content_reports SET status = 'resolved', resolved_at = datetime('now')"
        " WHERE id = ?", (report_id,)
    )
    db.commit()
    return jsonify({"ok": True})


@app.route("/api/admin/reports/<int:report_id>/delete", methods=["POST"])
def api_admin_report_delete(report_id):
    guard = _admin_api_guard()
    if guard:
        return guard
    db = get_db()
    db.execute("DELETE FROM content_reports WHERE id = ?", (report_id,))
    db.commit()
    return jsonify({"ok": True})


@app.route("/api/report", methods=["POST"])
def api_report():
    data = request.get_json(silent=True) or request.form
    message = str(data.get("message") or "").strip()[:2000]
    recipe_id = data.get("recipe_id")
    try:
        recipe_id = int(recipe_id) if recipe_id not in (None, "") else None
    except (TypeError, ValueError):
        recipe_id = None
    if not message:
        return jsonify({"ok": False, "error": "Tell us what the issue is."}), 400
    user = current_user()
    db = get_db()
    db.execute(
        "INSERT INTO content_reports (user_id, recipe_id, message) VALUES (?, ?, ?)",
        (user["id"] if user else None, recipe_id, message),
    )
    db.commit()
    return jsonify({"ok": True})


@app.after_request
def no_cache(response):
    if request.path.startswith("/uploads/"):
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    elif request.path.startswith("/static/") or request.path == "/manifest.webmanifest":
        response.headers["Cache-Control"] = "no-cache, max-age=0"
    elif request.path != "/sw.js":
        response.headers["Cache-Control"] = "no-cache, max-age=0"
    return response


_QUANTITY_FRACTIONS = (
    (1, 8), (1, 4), (1, 3), (3, 8), (1, 2), (5, 8), (2, 3), (3, 4), (7, 8),
)
_FRACTION_TOLERANCE = 0.02


def fmt_quantity(value):
    """Cook-friendly amount: 2, 1/2, 1 3/4, 2/3 — decimals only when unavoidable."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return value
    if not v or v < 0:
        return value
    whole = int(v)
    frac = v - whole
    if frac < _FRACTION_TOLERANCE:
        return str(whole)
    if frac > 1 - _FRACTION_TOLERANCE:
        return str(whole + 1)
    for num, den in _QUANTITY_FRACTIONS:
        if abs(frac - num / den) <= _FRACTION_TOLERANCE:
            if whole:
                return f"{whole} {num}/{den}"
            return f"{num}/{den}"
    return ("%.2f" % v).rstrip("0").rstrip(".")


@app.template_filter("qty")
def fmt_qty(value):
    """Jinja filter: see fmt_quantity()."""
    return fmt_quantity(value)


@app.context_processor
def inject_globals():
    user = current_user()
    return {"app_version": "1.17.13", "categories": fetch_categories(),
            "donate_url": donate_link(),
            "auth_enabled": bool(APP_PASSWORD),
            "current_user": user,
            "account": account_payload(user),
            "is_admin": is_admin(),
            "legacy_session": legacy_session_active(),
            "today": date.today().strftime("%d %b %Y")}


init_db()

if __name__ == "__main__":
    print(f"* Recipes server running:  http://0.0.0.0:{PORT}")
    app.run(host="0.0.0.0", port=PORT, debug=False)