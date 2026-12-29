"""Curated in-app help guide for Chefai.

Only describes how the app works — no recipe, shopping or personal data is
stored here or sent to the AI helper. Keep answers short and UI-focused.
"""

import re

HELP_TOPICS = [
    {
        "id": "getting-around",
        "title": "Getting around Chefai",
        "keywords": ["menu", "navigate", "navigation", "where", "find", "screens",
                     "top right", "hamburger", "home", "log out", "logout"],
        "pages": ["/"],
        "body": (
            "Open the ☰ menu in the top-right corner to move around Chefai:\n"
            "• Recipes — your recipe box, search, categories and sorting.\n"
            "• Shopping — your shopping list.\n"
            "• Scan — scan barcodes and shelf-price tags.\n"
            "• History — past shopping trips and price trends.\n"
            "• Meal Plan — plan meals into Week 1–4.\n"
            "• Supermarket — set aisle order for each store.\n"
            "• Settings — units, theme, currency, sharing and account.\n"
            "• Help & how-to — ask me anything about using the app.\n"
            "Admins also see Admin. Log out is at the bottom of the menu."
        ),
    },
    {
        "id": "recipes-add",
        "title": "Adding a recipe",
        "keywords": ["add recipe", "new recipe", "import", "url", "paste", "link",
                     "create recipe", "photo", "upload", "ingredients", "sections",
                     "plus add", "add a recipe"],
        "pages": ["/", "/recipe/new"],
        "body": (
            "From Recipes, tap “+ Add” (or “+ Add” in the menu). To fill the form "
            "from a website, paste the recipe URL in the import bar and press "
            "“Enter URL”. Check the title, category, servings, times, ingredients, "
            "method and notes, add or replace a photo, then choose who can see it "
            "and tap “Add recipe”. Ingredients can be split into sections with "
            "“+ Add section”; tap “+ Add ingredient” for more rows."
        ),
    },
    {
        "id": "recipes-find",
        "title": "Searching, categories and sorting",
        "keywords": ["search", "filter", "category", "categories", "sort", "alphabetical",
                     "newest", "quickest", "find recipe", "manage categories"],
        "pages": ["/", "/recipe/new"],
        "body": (
            "On the Recipes page, use the search box to match a recipe title or an "
            "ingredient. Tap a category chip to filter; tap it again to clear. The "
            "Sort menu offers A–Z, Newest, Oldest, Quickest and Category. Shared "
            "categories can only be added, renamed or removed by an admin."
        ),
    },
    {
        "id": "recipe-page",
        "title": "Using a recipe page",
        "keywords": ["recipe page", "cook", "ingredients", "select ingredients", "add all",
                     "shopping list", "print", "edit recipe", "delete recipe", "meal plan",
                     "report", "servings", "method", "notes"],
        "pages": ["/recipe/"],
        "body": (
            "On a recipe page you can tap ingredients to include or exclude them, "
            "then tap “Add all to shopping list” — only highlighted ingredients are "
            "added. “📅 Add to meal plan” puts the recipe in your planner. “🖨 Print” "
            "prints a clean version. Owners (and admins) see Share/Make private, "
            "Edit and Delete. Deleting only removes the recipe from your own recipe "
            "box — other people who can see it keep their copy. Other people's "
            "recipes have “🚩 Report issue” instead."
        ),
    },
    {
        "id": "sharing-privacy",
        "title": "Private vs public recipes",
        "keywords": ["private", "public", "share", "sharing", "visibility", "global",
                     "cookbook", "hide", "who can see", "privacy"],
        "pages": ["/", "/recipe/", "/settings"],
        "body": (
            "Public recipes appear in the shared cookbook for everyone signed in "
            "(and preview on the landing page). Private recipes are visible only to "
            "their owner and admins. New recipes are shared to the global cookbook "
            "by default; you can switch an individual recipe to private on the "
            "recipe form or with the button on the recipe page, and change your "
            "default in Settings → Sharing & privacy. Your shopping list, meal "
            "plan, history and settings are always personal to your account."
        ),
    },
    {
        "id": "shopping-basics",
        "title": "Shopping list basics",
        "keywords": ["shopping list", "add item", "shopping", "check off", "tick",
                     "clear checked", "clear all", "delete item", "milk", "quantity",
                     "duplicate", "merged"],
        "pages": ["/shopping"],
        "body": (
            "On Shopping, type an item name, quantity and unit, then tap Add. Tick "
            "items off as you shop; checked items stay until you tap “Clear checked” "
            "or “Clear all”. “📷 Scan items” opens the barcode/price scanner. The "
            "same item from several recipes is merged on screen and quantities are "
            "added together; tap an item to see which recipes it came from."
        ),
    },
    {
        "id": "shopping-views",
        "title": "Shopping list views, stores and totals",
        "keywords": ["by type", "by week", "by recipe", "plain list", "view", "store",
                     "supermarket", "aisle", "total", "trolley", "float", "group"],
        "pages": ["/shopping"],
        "body": (
            "Use the four view buttons to group the list By type, By week (when "
            "meals are planned into a week), By recipe, or Plain list. If you have "
            "stores set up, a Store bar appears so you can see the list in that "
            "supermarket's aisle order. The floating trolley total shows priced "
            "items; drag it if it gets in the way."
        ),
    },
    {
        "id": "scan-prices",
        "title": "Scanning barcodes and prices",
        "keywords": ["scan", "barcode", "camera", "price", "shelf", "tag", "ocr",
                     "trolley", "loose", "produce", "no barcode", "read price"],
        "pages": ["/scan", "/shopping"],
        "body": (
            "Open Scan and tap “📷 Start camera”. Point it at a shelf-price tag to "
            "read the price, or at a barcode to name the item. Everything runs on "
            "your device — no photo is saved or uploaded. You can also type a "
            "barcode and tap Look up, or add loose produce without a barcode. Set "
            "the item's price and quantity, then tap “🛒 Add to trolley” (or use "
            "it to tick off a matching shopping item). If a price is misread, tap "
            "“Report a bad price read”."
        ),
    },
    {
        "id": "price-history",
        "title": "Price history",
        "keywords": ["history", "price history", "past trips", "cheaper", "dearer",
                     "trend", "chart", "clear history", "compare", "containers"],
        "pages": ["/history"],
        "body": (
            "Clearing the shopping list saves the trip's priced items in History. "
            "The chart shows price per product over time: green is cheaper than "
            "last time, orange is dearer. Prices are compared per container size "
            "(for example per 3 L), so buying two doesn't look more expensive, and "
            "only same-size trips are compared. Tap a row for the per-trip "
            "breakdown. Use the range buttons (1 mo, 3 mo, 6 mo, 1 yr, All), print, "
            "or clear history."
        ),
    },
    {
        "id": "supermarket-order",
        "title": "Supermarket aisle order",
        "keywords": ["supermarket", "aisle", "store", "layout", "order", "reorder",
                     "add supermarket", "options"],
        "pages": ["/options"],
        "body": (
            "In Supermarket, add each store you shop at. Reorder stores with the "
            "arrows to match the order you visit them, and use the arrows inside a "
            "store to set the order its aisles appear. The Shopping page's Store "
            "bar then groups items in that store's aisle order."
        ),
    },
    {
        "id": "meal-planner",
        "title": "Meal planner",
        "keywords": ["meal plan", "planner", "week", "unplanned", "drag", "drop",
                     "move meal", "custom meal", "add meal", "sync", "shopping week"],
        "pages": ["/planner", "/recipe/"],
        "body": (
            "On Meal Plan, type a meal name to add a custom meal, or use “📅 Add to "
            "meal plan” on a recipe. Drag meals by their handle (on a phone press "
            "and hold the handle) between Unplanned and Week 1–4. When a "
            "recipe-linked meal is placed in a week, its chosen ingredients are "
            "added/moved to that week in Shopping. Unplanning or deleting the meal "
            "keeps the shopping items — it just removes the week assignment."
        ),
    },
    {
        "id": "accounts",
        "title": "Accounts, sign-in and passwords",
        "keywords": ["account", "sign in", "login", "log in", "register", "sign up",
                     "google", "password", "forgot password", "reset", "shared",
                     "household", "logout", "log out", "email"],
        "pages": ["/settings"],
        "body": (
            "You can create an account with email and password, sign in with "
            "Google when the admin has configured it, or use the collapsible "
            "“Shared household password” on the sign-in page. Forgot your "
            "password? Use “Forgot password?” on the sign-in page to get a reset "
            "link (or ask the admin to generate one). Your account's recipes, "
            "shopping list, planner and history are private to you. Log out is at "
            "the bottom of the ☰ menu."
        ),
    },
    {
        "id": "settings",
        "title": "Settings and reports",
        "keywords": ["settings", "units", "metric", "imperial", "theme", "colour",
                     "color", "currency", "report", "issue", "problem", "device"],
        "pages": ["/settings"],
        "body": (
            "Settings → measurement units, theme colour and currency apply to this "
            "device only (purple is the default theme, with orange, blue, green and "
            "rose also available). Settings → Sharing & privacy lists your recipes "
            "with Public/Private switches. You can also send a problem report to "
            "the admin from Settings (or from a recipe you can't edit)."
        ),
    },
    {
        "id": "admin-dashboard",
        "title": "Admin dashboard",
        "keywords": ["admin", "dashboard", "manage users", "make admin", "disable user",
                     "reset link", "reports", "site settings", "registration",
                     "google credentials", "smtp", "resend", "help assistant"],
        "pages": ["/admin"],
        "body": (
            "Admins open Admin from the ☰ menu. There you can see stats, enable or "
            "disable users, make or remove admins, generate a 1-hour password reset "
            "link, delete users, resolve or delete reports, switch recipes between "
            "public and private, hide recipes from your own view, and change site settings (public "
            "URL, registration, Google sign-in, reset email, help assistant). The "
            "shared household password signs in as an admin."
        ),
    },
    {
        "id": "install-pwa",
        "title": "Installing on your phone",
        "keywords": ["install", "home screen", "app", "pwa", "android", "iphone",
                     "offline", "shortcut", "update", "version"],
        "pages": ["/"],
        "body": (
            "Chefai is an installable web app. In Chrome on Android open the "
            "browser menu and choose “Add to Home screen” / “Install app”. It then "
            "opens full-screen like a native app. Use the same address every time "
            "so your sign-in and device settings carry over. The small V badge in "
            "the header shows the current app version."
        ),
    },
]

PAGE_SUGGESTIONS = [
    ("/recipe/new", ["How do I import a recipe from a URL?",
                     "What does Private vs Public mean?",
                     "How do I add ingredient sections?"]),
    ("/recipe/", ["How do I add only some ingredients to my list?",
                  "How do I make a recipe private or public?",
                  "How do I add a recipe to the meal plan?"]),
    ("/shopping", ["How do the shopping list views work?",
                   "How do I tick items off and clear them?",
                   "How do prices and the trolley total work?"]),
    ("/planner", ["How do I plan a meal into a week?",
                  "How do drag handles work on a phone?",
                  "Do planned meals add to the shopping list?"]),
    ("/scan", ["How do I scan a shelf price?",
               "Is a photo uploaded when I scan?",
               "How do I add loose produce?"]),
    ("/history", ["How is price history calculated?",
                  "What do green and orange mean?",
                  "How do I clear history?"]),
    ("/options", ["How do I add a supermarket?",
                  "How do I set aisle order?",
                  "Where does the store bar appear?"]),
    ("/settings", ["How do I make a recipe private?",
                   "What do the device settings change?",
                   "How do I report a problem?"]),
    ("/admin", ["How do I make someone an admin?",
                "How do I generate a password reset link?",
                "Where do I set up Google sign-in or reset email?"]),
    ("/", ["How do I add or import a recipe?",
           "How do I search or sort recipes?",
           "What does Private vs Public mean?"]),
]

DEFAULT_SUGGESTIONS = [
    "How do I add recipe?",
    "How do I share or keep a recipe private?",
    "How does the meal planner work?",
    "How do I use the shopping list?",
    "How do I reset my password?",
]

# Extra phrasing aliases for the built-in matcher. Only map words that are
# genuinely ambiguous or synonyms of a help topic's own keywords.
_SEARCH_ALIASES = {
    "planner": "meal plan",
    "shopping": "shopping list",
    "import": "url add recipe",
    "password": "accounts reset",
    "login": "accounts sign in",
    "logout": "accounts log out",
    "admin": "admin dashboard",
    "aisle": "supermarket",
    "store": "supermarket",
    "install": "install pwa",
    "week": "meal planner",
    "drag": "meal planner",
}

_STOPWORDS = {
    "the", "a", "an", "is", "are", "do", "does", "how", "i", "my", "to", "in",
    "on", "of", "for", "and", "or", "can", "what", "where", "when", "why", "it",
    "this", "that", "with", "you", "your", "be", "am", "me", "we", "about",
}


def help_suggestions(page_path):
    page_path = page_path or "/"
    for prefix, items in PAGE_SUGGESTIONS:
        if prefix != "/" and page_path.startswith(prefix):
            return list(items)
    if page_path == "/" or page_path == "":
        return list(DEFAULT_SUGGESTIONS)
    return list(DEFAULT_SUGGESTIONS)


def _tokens(text):
    return [t for t in re.findall(r"[a-z0-9]+", (text or "").lower())
            if t not in _STOPWORDS and len(t) > 1]


def _same_word(a, b):
    """Loose singular/plural matching without a stemmer (price ~ prices)."""
    if a == b:
        return True
    return len(a) >= 4 and len(b) >= 4 and a[:4] == b[:4]


def _overlap(words, other_words):
    n = 0
    for w in words:
        if any(_same_word(w, o) for o in other_words):
            n += 1
    return n


def search_help(question, page_path=""):
    """Return (topic, score) for the best matching curated help topic."""
    raw = (question or "").lower().strip()
    if not raw:
        return None, 0
    # Expand a few common synonyms for keyword matching only.
    expanded = raw
    for word, alias in _SEARCH_ALIASES.items():
        if re.search(rf"\b{re.escape(word)}\b", raw):
            expanded += " " + alias
    q_words = set(_tokens(raw))
    exp_words = set(_tokens(expanded))
    best_topic, best_score = None, 0
    for topic in HELP_TOPICS:
        score = 0
        for kw in topic["keywords"]:
            kw_l = kw.lower()
            if " " in kw_l:
                if kw_l in raw:
                    score += 5
                elif kw_l in expanded:
                    score += 4
            elif re.search(rf"\b{re.escape(kw_l)}\b", raw):
                score += 3
            elif re.search(rf"\b{re.escape(kw_l)}\b", expanded):
                score += 2
        title_words = set(_tokens(topic["title"]))
        score += 2 * _overlap(q_words, title_words)
        body_words = set(_tokens(topic["body"]))
        score += min(3, _overlap(exp_words, body_words))
        for prefix in topic.get("pages", []):
            if prefix != "/" and (page_path or "").startswith(prefix):
                score += 1
        if score > best_score:
            best_topic, best_score = topic, score
    return best_topic, best_score


def guide_context_text():
    """Compact guide text for the optional AI helper (no user data)."""
    parts = []
    for t in HELP_TOPICS:
        parts.append(f"## {t['title']}\n{t['body']}")
    return "\n\n".join(parts)


def page_label(page_path):
    page_path = page_path or "/"
    mapping = [
        ("/recipe/new", "Add recipe"),
        ("/recipe/", "Recipe page"),
        ("/shopping", "Shopping list"),
        ("/planner", "Meal planner"),
        ("/scan", "Scan"),
        ("/history", "Price history"),
        ("/options", "Supermarket"),
        ("/settings", "Settings"),
        ("/admin", "Admin dashboard"),
    ]
    for prefix, label in mapping:
        if page_path.startswith(prefix):
            return label
    return "Recipes"
