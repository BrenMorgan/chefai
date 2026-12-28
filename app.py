import hmac
import io
import json
import os
import re
import secrets
import sqlite3
import time
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urljoin, urlparse

from flask import (Flask, g, jsonify, redirect, render_template, request,
                   send_from_directory, session, url_for)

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
    ("orange", "#e9643a"),
    ("blue", "#3a8de9"),
    ("green", "#4caf6a"),
    ("purple", "#9b6ae9"),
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


def init_db():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    db.executescript(
        """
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
            created_at TEXT DEFAULT (datetime('now')),
            FOREIGN KEY (category_id) REFERENCES categories(id) ON DELETE SET NULL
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
            items TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS meals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            recipe_id INTEGER,
            week INTEGER,
            position INTEGER DEFAULT 0,
            ingredients TEXT DEFAULT '',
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

    # Migration: add photo column to recipes on existing databases.
    rcols = [r[1] for r in db.execute("PRAGMA table_info(recipes)").fetchall()]
    if "image" not in rcols:
        db.execute("ALTER TABLE recipes ADD COLUMN image TEXT DEFAULT ''")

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


def load_recipes():
    """Return recipes with category, ingredient count and total time."""
    db = get_db()
    rows = db.execute(
        """
        SELECT r.*, c.name AS category_name, c.emoji AS category_emoji,
               (SELECT COUNT(*) FROM ingredients i WHERE i.recipe_id = r.id) AS ingredient_count
        FROM recipes r
        LEFT JOIN categories c ON c.id = r.category_id
        ORDER BY r.title COLLATE NOCASE
        """
    ).fetchall()
    return [dict(r) for r in rows]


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
    rows = db.execute(
        "SELECT c.*,"
        " (SELECT COUNT(*) FROM recipes r WHERE r.category_id = c.id) AS recipe_count"
        " FROM categories c ORDER BY c.name COLLATE NOCASE"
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

    if recipe_id is None:
        cur = db.execute(
            """INSERT INTO recipes
               (title, category_id, servings, difficulty, prep_time, cook_time,
                instructions, notes)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            fields,
        )
        recipe_id = cur.lastrowid
    else:
        db.execute(
            """UPDATE recipes SET title=?, category_id=?, servings=?, difficulty=?,
               prep_time=?, cook_time=?, instructions=?, notes=? WHERE id=?""",
            fields + (recipe_id,),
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
    return send_from_directory(UPLOAD_DIR, filename)


_PUBLIC_PATHS = {"/login", "/logout", "/manifest.webmanifest", "/sw.js",
                 "/favicon.ico"}


@app.before_request
def _require_login():
    """Gate everything behind the shared password (when one is configured)."""
    if not APP_PASSWORD:
        return None
    path = request.path
    if path.startswith("/static/") or path in _PUBLIC_PATHS:
        return None
    if session.get("auth"):
        return None
    if path.startswith("/api/") or request.accept_mimetypes.best == "application/json":
        return jsonify({"ok": False, "error": "Please sign in."}), 401
    return redirect(url_for("login", next=path))


@app.route("/login", methods=["GET", "POST"])
def login():
    if not APP_PASSWORD:
        return redirect(url_for("index"))
    nxt = request.values.get("next", "")
    if not (nxt.startswith("/") and not nxt.startswith("//")):
        nxt = url_for("index")
    error = None
    if request.method == "POST":
        if hmac.compare_digest(request.form.get("password", ""), APP_PASSWORD):
            session.permanent = True
            session["auth"] = True
            return redirect(nxt)
        time.sleep(1)
        error = "Wrong password — try again."
    return render_template("login.html", error=error, next=nxt)


@app.route("/logout", methods=["GET", "POST"])
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/")
def index():
    return render_template("index.html", categories=fetch_categories())


@app.route("/api/recipes")
def api_recipes():
    db = get_db()
    q = (request.args.get("q") or "").strip()
    cat = request.args.get("cat") or ""
    sort = request.args.get("sort") or "name"

    sql = """
        SELECT r.*, c.name AS category_name, c.emoji AS category_emoji,
               (SELECT COUNT(*) FROM ingredients i WHERE i.recipe_id = r.id) AS ingredient_count
        FROM recipes r
        LEFT JOIN categories c ON c.id = r.category_id
        WHERE 1=1
    """
    params = []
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

    order = {
        "name": "r.title COLLATE NOCASE ASC",
        "newest": "r.created_at DESC, r.id DESC",
        "oldest": "r.created_at ASC, r.id ASC",
        "time": "(r.prep_time + r.cook_time) ASC",
        "category": "c.name COLLATE NOCASE ASC, r.title COLLATE NOCASE ASC",
    }.get(sort, "r.title COLLATE NOCASE ASC")
    sql += f" ORDER BY {order}"
    rows = db.execute(sql, params).fetchall()
    return jsonify([dict(r) for r in rows])


@app.route("/api/categories", methods=["GET", "POST"])
def api_categories():
    if request.method == "GET":
        return jsonify(fetch_categories())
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
    if recipe is None:
        return render_template("404.html"), 404
    return render_template("detail.html", recipe=recipe)


@app.route("/recipe/new", methods=["GET", "POST"])
def recipe_new():
    if request.method == "POST":
        recipe_id, err = upsert_recipe()
        if err:
            return render_template(
                "form.html", recipe=None, categories=fetch_categories(), error=err
            ), 400
        return redirect(url_for("recipe_detail", recipe_id=recipe_id))
    return render_template("form.html", recipe=None, categories=fetch_categories())


@app.route("/recipe/<int:recipe_id>/edit", methods=["GET", "POST"])
def recipe_edit(recipe_id):
    recipe = get_recipe(recipe_id)
    if recipe is None:
        return render_template("404.html"), 404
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
    if recipe is None:
        return jsonify({"ok": False, "error": "Recipe not found"}), 404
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
    row = get_recipe(recipe_id) or {}
    if not row:
        return render_template("404.html"), 404
    db = get_db()
    db.execute("DELETE FROM recipes WHERE id = ?", (recipe_id,))
    db.commit()
    if row.get("image"):
        remove_stored_image(row["image"])
    return redirect(url_for("index"))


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
    if recipe is None:
        return jsonify({"ok": False, "error": "Recipe not found"}), 404
    data = request.get_json(silent=True) or request.form
    wanted = data.get("ingredients")
    if isinstance(wanted, str):
        wanted = [wanted]
    wanted = wanted if isinstance(wanted, list) else None
    total = len(recipe["ingredients"])
    added = 0
    db = get_db()
    meal = db.execute(
        "SELECT id, week, ingredients FROM meals WHERE recipe_id = ? ORDER BY id LIMIT 1",
        (recipe_id,),
    ).fetchone()
    meal_week = meal["week"] if meal is not None else None
    matched_names = []
    for ing in recipe["ingredients"]:
        if wanted is not None and ing["name"] not in wanted:
            continue
        matched_names.append(ing["name"])
        db.execute(
            """INSERT INTO shopping_items
               (name, qty, unit, checked, category, source_recipe_id, week)
               VALUES (?, ?, ?, 0, ?, ?, ?)""",
            (ing["name"], ing["qty"], ing["unit"], infer_category(ing["name"]),
             recipe_id, meal_week),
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
                "INSERT INTO meals (name, recipe_id, week, position, ingredients)"
                " VALUES (?, ?, NULL, ?, ?)",
                (recipe["title"], recipe_id, _next_meal_position(db, None), selection),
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
        "SELECT ingredients FROM meals WHERE recipe_id = ? ORDER BY id LIMIT 1",
        (recipe_id,),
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
    for rid in recipe_ids:
        if rid is None:
            continue
        meals = db.execute(
            "SELECT id, ingredients FROM meals WHERE recipe_id = ?", (rid,)
        ).fetchall()
        if not meals:
            continue
        remaining = [
            r["name"] for r in db.execute(
                "SELECT DISTINCT name FROM shopping_items WHERE source_recipe_id = ?"
                " ORDER BY name", (rid,)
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
        "SELECT COALESCE(MAX(position), -1) AS m FROM meals WHERE week IS ?", (week,)
    ).fetchone()
    return (row["m"] if row and row["m"] is not None else -1) + 1


def _renumber_meals(db, week):
    rows = db.execute(
        "SELECT id FROM meals WHERE week IS ? ORDER BY position, id", (week,)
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
    existing = db.execute(
        "SELECT id, name FROM shopping_items WHERE source_recipe_id = ?",
        (recipe_id,),
    ).fetchall()
    if week is None:
        if existing:
            db.execute(
                "UPDATE shopping_items SET week = NULL WHERE source_recipe_id = ?",
                (recipe_id,),
            )
            return len(existing)
        return 0
    recipe = get_recipe(recipe_id)
    if recipe is None:
        if existing:
            db.execute(
                "UPDATE shopping_items SET week = ? WHERE source_recipe_id = ?",
                (week, recipe_id),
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
               (name, qty, unit, checked, category, source_recipe_id, week)
               VALUES (?, ?, ?, 0, ?, ?, ?)""",
            (ing["name"], ing["qty"], ing["unit"], infer_category(ing["name"]),
             recipe_id, week),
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
        ORDER BY s.checked ASC, s.created_at DESC, s.id DESC
        """
    ).fetchall()
    return jsonify([dict(r) for r in rows])


@app.route("/api/shopping/toggle", methods=["POST"])
def shopping_toggle():
    data = request.get_json(silent=True) or request.form
    ids = _ids_from_request(data)
    db = get_db()
    if "checked" in data:
        state = 1 if data.get("checked") else 0
        db.executemany(
            "UPDATE shopping_items SET checked = ? WHERE id = ?",
            [(state, i) for i in ids],
        )
    else:
        db.executemany(
            "UPDATE shopping_items SET checked = 1 - checked WHERE id = ?",
            [(i,) for i in ids],
        )
    db.commit()
    return jsonify({"ok": True, "toggled": len(ids)})


@app.route("/api/shopping/delete", methods=["POST"])
def shopping_delete():
    data = request.get_json(silent=True) or request.form
    ids = _ids_from_request(data)
    db = get_db()
    recipe_ids = set()
    if ids:
        placeholders = ",".join("?" * len(ids))
        for r in db.execute(
            f"SELECT DISTINCT source_recipe_id FROM shopping_items"
            f" WHERE id IN ({placeholders}) AND source_recipe_id IS NOT NULL",
            ids,
        ):
            recipe_ids.add(r["source_recipe_id"])
    db.executemany("DELETE FROM shopping_items WHERE id = ?", [(i,) for i in ids])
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


GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.6-flash")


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
    """Send a shelf-tag photo to Gemini Flash and return {"price", "unit",
    "raw", "confidence"}. Raises RuntimeError on upstream failure."""
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent?key={VISION_API_KEY}"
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
    try:
        if cffi_requests is not None:
            r = cffi_requests.post(url, json=body, headers=headers, timeout=25)
        else:
            r = requests.post(url, json=body, headers=headers, timeout=25)
        r.raise_for_status()
    except Exception as e:
        raise RuntimeError("vision API unreachable: %s" % e)
    data = r.json()
    cands = (data.get("candidates") or [])
    if not cands:
        raise RuntimeError("vision API returned no candidates")
    text = (cands[0].get("content") or {}).get("parts") or []
    txt = "".join((p.get("text") or "") for p in text) or "{}"
    try:
        inner = txt.strip()
        if inner.startswith("```"):
            inner = re.sub(r"^```[a-zA-Z]*\s*", "", inner)
            inner = re.sub(r"\s*```$", "", inner)
        out = json.loads(inner)
    except Exception as e:
        raise RuntimeError("vision API: bad JSON: %s" % e)
    price = out.get("price")
    if price is None:
        return {"price": None, "unit": "", "raw": str(out.get("raw") or "").strip(), "confidence": 0.0}
    try:
        price = float(price)
    except (TypeError, ValueError):
        raise RuntimeError("vision API: non-numeric price %r" % price)
    return {
        "price": round(price, 2),
        "unit": str(out.get("unit") or "").strip()[:20],
        "raw": str(out.get("raw") or "").strip()[:300],
        "confidence": float(out.get("confidence") or 0.0),
    }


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
    if not ids:
        return jsonify({"ok": True, "updated": 0})
    if amount is None:
        db.executemany(
            "UPDATE shopping_items SET price = ? WHERE id = ?",
            [(None, i) for i in ids],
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
        "UPDATE shopping_items SET price = ?, checked = 1 WHERE id = ?",
        [(per, i) for i in ids],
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
           (name, qty, unit, checked, category, source_recipe_id, price, barcode)
           VALUES (?, ?, ?, 0, ?, NULL, ?, ?)""",
        (name, qty, unit, infer_category(name), price, barcode),
    )
    db.commit()
    return jsonify({"ok": True})


@app.route("/api/shopping/clear-checked", methods=["POST"])
def shopping_clear_checked():
    db = get_db()
    rows = db.execute(
        "SELECT * FROM shopping_items WHERE checked = 1"
    ).fetchall()
    recipe_ids = {
        r["source_recipe_id"] for r in rows if r["source_recipe_id"] is not None
    }
    _snapshot_history(db, rows)
    db.execute("DELETE FROM shopping_items WHERE checked = 1")
    _refresh_meal_selections_after_shopping_change(db, recipe_ids)
    db.commit()
    return jsonify({"ok": True})


@app.route("/api/shopping/clear-all", methods=["POST"])
def shopping_clear_all():
    db = get_db()
    rows = db.execute("SELECT * FROM shopping_items").fetchall()
    recipe_ids = {
        r["source_recipe_id"] for r in rows if r["source_recipe_id"] is not None
    }
    _snapshot_history(db, rows)
    db.execute("DELETE FROM shopping_items")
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
    )


@app.route("/planner")
def planner():
    rows = get_db().execute(
        "SELECT m.id, m.name, m.recipe_id, m.week, m.position,"
        " r.title AS recipe_title"
        " FROM meals m LEFT JOIN recipes r ON r.id = m.recipe_id"
        " ORDER BY CASE WHEN m.week IS NULL THEN 1 ELSE 0 END,"
        " m.week, m.position, m.id"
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
            if recipe is None:
                return jsonify({"ok": False, "error": "Recipe not found"}), 404
            existing = db.execute(
                "SELECT id FROM meals WHERE recipe_id = ? ORDER BY id LIMIT 1",
                (recipe_id,),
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
                "INSERT INTO meals (name, recipe_id, week, position, ingredients)"
                " VALUES (?, ?, NULL, ?, ?)",
                (recipe["title"], recipe_id, _next_meal_position(db, None),
                 selection),
            )
            db.commit()
            return jsonify({"ok": True, "meal": api_meal(cur.lastrowid)})
        name = (data.get("name") or "").strip()
        if not name:
            return jsonify({"ok": False, "error": "Meal name is required."}), 400
        cur = db.execute(
            "INSERT INTO meals (name, recipe_id, week, position)"
            " VALUES (?, NULL, NULL, ?)",
            (name, _next_meal_position(db, None)),
        )
        db.commit()
        return jsonify({"ok": True, "meal": api_meal(cur.lastrowid)})
    rows = db.execute(
        MEAL_WEEK_SELECT
        + " ORDER BY CASE WHEN m.week IS NULL THEN 1 ELSE 0 END,"
        " m.week, m.position, m.id"
    ).fetchall()
    return jsonify([dict(r) for r in rows])


def api_meal(meal_id):
    row = get_db().execute(
        MEAL_WEEK_SELECT + " WHERE m.id = ?", (meal_id,)
    ).fetchone()
    return dict(row) if row is not None else None


@app.route("/api/meals/<int:meal_id>/move", methods=["POST"])
def api_meal_move(meal_id):
    db = get_db()
    meal = db.execute(
        "SELECT id, recipe_id, week FROM meals WHERE id = ?", (meal_id,)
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
            "SELECT id FROM meals WHERE week IS ? AND id != ?"
            " ORDER BY position, id",
            (week, meal_id),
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
    meal = db.execute(
        "SELECT id, recipe_id, week FROM meals WHERE id = ?", (meal_id,)
    ).fetchone()
    if meal is None:
        return jsonify({"ok": False, "error": "Meal not found"}), 404
    db.execute("DELETE FROM meals WHERE id = ?", (meal_id,))
    _renumber_meals(db, meal["week"])
    if meal["recipe_id"] is not None:
        remaining = db.execute(
            "SELECT COUNT(*) AS n FROM meals WHERE recipe_id = ?",
            (meal["recipe_id"],),
        ).fetchone()["n"]
        if not remaining:
            # Keep the shopping items, but move them back to the unassigned
            # group now that the recipe is no longer planned in a week.
            db.execute(
                "UPDATE shopping_items SET week = NULL WHERE source_recipe_id = ?",
                (meal["recipe_id"],),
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


def _snapshot_history(db, rows):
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
        "INSERT INTO shopping_history (total, items) VALUES (?, ?)",
        (round(total, 2), json.dumps(items, ensure_ascii=False)),
    )


@app.route("/api/history")
def api_history():
    db = get_db()
    raw = db.execute(
        "SELECT id, created_at, total, items FROM shopping_history"
        " ORDER BY created_at DESC, id DESC"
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
    db.execute("DELETE FROM shopping_history")
    db.commit()
    return jsonify({"ok": True})


def _lookup_off(barcode):
    try:
        r = requests.get(
            f"https://world.openfoodfacts.org/api/v2/product/{barcode}.json",
            timeout=8,
            headers={
                "User-Agent": "Chefai/1.0 (https://github.com/BrenMorgan/chefai)"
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
    return {"app_version": "1.13.60", "categories": fetch_categories(),
            "auth_enabled": bool(APP_PASSWORD),
            "today": date.today().strftime("%d %b %Y")}


init_db()

if __name__ == "__main__":
    print(f"* Recipes server running:  http://0.0.0.0:{PORT}")
    app.run(host="0.0.0.0", port=PORT, debug=False)