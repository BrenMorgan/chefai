/* Shared helpers */
(function () {
  // New service worker activated (a newer app version is live) — reload once
  // so backgrounded/restored PWA sessions don't run a stale bundle.
  if ('serviceWorker' in navigator) {
    navigator.serviceWorker.addEventListener('message', (e) => {
      const v = e.data && e.data.type === 'CHEFAI_SW' && e.data.version;
      if (!v) return;
      const key = 'chefai_sw_' + v;
      if (localStorage.getItem(key) === '1') return;
      localStorage.setItem(key, '1');
      location.reload();
    });
  }
})();

function el(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text != null) n.textContent = text;
  return n;
}

let toastTimer = null;
function toast(msg) {
  let t = document.getElementById('toast');
  if (!t) {
    t = el('div', 'toast');
    t.id = 'toast';
    document.body.appendChild(t);
  }
  t.textContent = msg;
  requestAnimationFrame(() => t.classList.add('show'));
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove('show'), 2400);
}

function post(url, data) {
  const opts = data
    ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }
    : { method: 'POST' };
  return fetch(url, opts).then((r) => r.json());
}

/* Per-device settings (localStorage): measurement system, theme colour, currency.
   Defaults match the "as shipped" behaviour: metric, orange, NZD. */
const SHOP_SETTINGS_KEY = 'shop_settings';
const SHOP_SETTINGS_DEFAULT = { units: 'metric', theme: 'orange', currency: 'NZD' };
function loadSettings() {
  try {
    const s = JSON.parse(localStorage.getItem(SHOP_SETTINGS_KEY));
    if (s && typeof s === 'object') return Object.assign({}, SHOP_SETTINGS_DEFAULT, s);
  } catch (e) { /* ignore corrupt settings */ }
  return Object.assign({}, SHOP_SETTINGS_DEFAULT);
}
const SHOP_THEMES = {
  orange: ['#e9643a', '233, 100, 58', '#e9a263', '233, 162, 99', '#2a221a'],
  blue: ['#3a8de9', '58, 141, 233', '#7fb5f2', '127, 181, 242', '#1a2431'],
  green: ['#4caf6a', '76, 175, 106', '#85cf9c', '133, 207, 156', '#14231a'],
  purple: ['#9b6ae9', '155, 106, 233', '#bd9df2', '189, 157, 242', '#231a2e'],
  rose: ['#e95a8d', '233, 90, 141', '#f29ac0', '242, 154, 192', '#2e1a24'],
};
function applyShopTheme(theme) {
  const t = SHOP_THEMES[theme] || SHOP_THEMES.orange;
  const r = document.documentElement;
  r.style.setProperty('--accent', t[0]);
  r.style.setProperty('--accent-rgb', t[1]);
  r.style.setProperty('--accent-tint', t[2]);
  r.style.setProperty('--accent-tint-rgb', t[3]);
  r.style.setProperty('--bg-tint', t[4]);
}

function shopRound(v) {
  return Math.round(v * 100) / 100;
}
/* Cook-friendly amounts: 2, 1/2, 1 3/4, 2/3 — decimals only when unavoidable
   (mirrors fmt_quantity() in app.py, so the list and the recipe page agree). */
const SHOP_FRACTIONS = [[1, 8], [1, 4], [1, 3], [3, 8], [1, 2], [5, 8], [2, 3], [3, 4], [7, 8]];
const FRACTION_TOLERANCE = 0.02;

function fmtFraction(v) {
  const n = shopRound(v);
  if (!isFinite(n) || n <= 0) return String(n);
  const whole = Math.floor(n);
  const frac = n - whole;
  if (frac < FRACTION_TOLERANCE) return String(whole);
  if (frac > 1 - FRACTION_TOLERANCE) return String(whole + 1);
  for (const [num, den] of SHOP_FRACTIONS) {
    if (Math.abs(frac - num / den) <= FRACTION_TOLERANCE) {
      return whole ? `${whole} ${num}/${den}` : `${num}/${den}`;
    }
  }
  return String(n);
}
function fmtNumber(v) {
  return fmtFraction(v);
}

/* Read an amount back out of display text: "1 3/4", "3/4", "1.75", "2". */
function parseQtyText(text) {
  const t = String(text == null ? '' : text).trim().replace(',', '.');
  let m = t.match(/^(-?\d+(?:\.\d+)?)\s+(\d+)\/(\d+)$/);
  if (m) {
    const sign = m[1].trim().startsWith('-') ? -1 : 1;
    return sign * (Math.abs(parseFloat(m[1])) + parseInt(m[2], 10) / parseInt(m[3], 10));
  }
  m = t.match(/^(\d+)\/(\d+)$/);
  if (m) return parseInt(m[1], 10) / parseInt(m[2], 10);
  m = t.match(/^-?\d+(?:\.\d+)?$/);
  if (m) return parseFloat(t);
  return null;
}
function _bucketFlOz(f) {
  if (f >= 32) return { q: shopRound(f / 32), u: 'qt' };
  if (f >= 16) return { q: shopRound(f / 16), u: 'pt' };
  return { q: shopRound(f), u: 'fl oz' };
}
const SHOP_UNIT_NAMES = {
  g: 'gram', gram: 'gram', grams: 'gram',
  kg: 'kilogram', kilogram: 'kilogram', kilograms: 'kilogram',
  ml: 'millilitre', millilitre: 'millilitre', millilitres: 'millilitre', milliliter: 'millilitre',
  l: 'litre', litre: 'litre', litres: 'litre', liter: 'litre',
  oz: 'ounce', ounce: 'ounce', ounces: 'ounce',
  lb: 'pound', pound: 'pound', pounds: 'pound', lbs: 'pound',
  'fl oz': 'fl oz', floz: 'fl oz',
  pt: 'pint', pint: 'pint', pints: 'pint',
  qt: 'quart', quart: 'quart', quarts: 'quart',
  cup: 'cup', cups: 'cup', c: 'cup',
  tbsp: 'tbsp', tablespoon: 'tbsp', tablespoons: 'tbsp',
  tsp: 'tsp', teaspoon: 'tsp', teaspoons: 'tsp',
};
// Spoons and cups are left exactly as written: "2 tbsp" / "1 cup" read the same
// to a cook in either measuring system, so there is nothing to convert.
const SHOP_KEEP_UNITS = new Set(['cup', 'tbsp', 'tsp']);
function shopConvertQty(value, unit) {
  const u = SHOP_UNIT_NAMES[String(unit || '').toLowerCase()] || String(unit || '').toLowerCase().replace(/s$/, '');
  if (SHOP_KEEP_UNITS.has(u)) return { q: value, u: String(unit || '') };
  if (!u || value == null || !isFinite(value)) return { q: value, u: String(unit || '') };
  const imp = loadSettings().units !== 'metric';
  if (imp) {
    switch (u) {
      case 'gram':
        if (value >= 453.59237) return { q: shopRound(value / 453.59237), u: 'lb' };
        return { q: shopRound(value / 28.349523), u: 'oz' };
      case 'kilogram':
        return { q: shopRound(value * 2.2046226), u: 'lb' };
      case 'millilitre':
        return _bucketFlOz(value / 29.57353);
      case 'litre':
        return _bucketFlOz(value * 33.8140227);
      default:
        return { q: shopRound(value), u: String(unit || '') };
    }
  }
  switch (u) {
    case 'ounce': {
      const g = value * 28.349523;
      return g >= 1000 ? { q: shopRound(g / 1000), u: 'kg' } : { q: shopRound(g), u: 'g' };
    }
    case 'pound': {
      const g = value * 453.59237;
      return g >= 1000 ? { q: shopRound(g / 1000), u: 'kg' } : { q: shopRound(g), u: 'g' };
    }
    case 'fl oz': {
      const ml = value * 29.57353;
      return ml >= 1000 ? { q: shopRound(ml / 1000), u: 'l' } : { q: shopRound(ml), u: 'ml' };
    }
    case 'pint': {
      const ml = value * 473.176;
      return ml >= 1000 ? { q: shopRound(ml / 1000), u: 'l' } : { q: shopRound(ml), u: 'ml' };
    }
    case 'quart':
      return { q: shopRound(value * 0.9463529), u: 'l' };
    case 'cup': case 'cups': case 'c': {
      const ml = value * 236.588;
      return ml >= 1000 ? { q: shopRound(ml / 1000), u: 'l' } : { q: shopRound(ml), u: 'ml' };
    }
    default:
      return { q: shopRound(value), u: String(unit || '') };
  }
}
function shopQtyStr(q, u) {
  const c = shopConvertQty(q, u);
  return `${fmtNumber(c.q)}${c.u ? ' ' + c.u : ''}`;
}

/* Trim supermarket-name noise down to the core product description, used for
   list display on the shopping page and the /history chart (recipes keep the
   full text). e.g. "middle bacon rashers, cut in thin strips crossways" -> "bacon"
        "1/4 cup) sour cream" -> "sour cream"   "chopped fresh dill" -> "dill" */
function shorten(name) {
  let s = String(name || '').trim();
  if (!s) return s;
  // leading measurement debris, e.g. "1/4 cup)" / "1 1/2 tbsp"
  s = s.replace(/^\s*(?:[\d.]+\s+)?[\d./]+\s*(?:cup|cups|tbsp|tsp|g|kg|ml|l|oz|lb)s?\.?\s*\)?/i, '');
  s = s.replace(/^\s*\(/, '');
  // trailing/prep phrases after a comma
  s = s.replace(/,\s*(?:cut in thin strips crossways|(?:finely\s+)?(?:chopped|crushed|diced|minced|grated|sliced|shredded|halved|peeled|mashed))/gi, '');
  // leading prep adjectives
  s = s.replace(/^\s*(?:finely\s+)?(?:chopped|crushed|diced|minced|grated|sliced|shredded|fresh)\s+/i, '');
  s = s.replace(/^fresh\s+/i, '');
  // packaging / portion form words
  s = s.replace(/\b(?:rasher|rashers|fillets|fillet|cloves?|slices?|strips?|pieces?|sticks?|halves|thick)\b/gi, ' ');
  // common over-specific descriptors
  s = s.replace(/\b(?:middle|streaky|rindless|shortcut)\s+bacon\b/gi, 'bacon');
  s = s.replace(/\bbrown\s+onion\b/gi, 'onion');
  s = s.replace(/\bsalt-reduced\s+/i, '');
  s = s.replace(/\s{2,}/g, ' ').replace(/\s+([),.])\s*/g, '$1 ').trim();
  s = s.replace(/^[,)\s]+|[,)\s]+$/g, '');
  return s;
}

/* In-app modal prompt/confirm — replaces window.prompt()/confirm(), which
   show the browser's native dialog labelled with the server hostname. */
let modalRoot = null;
function closeModal() {
  if (modalRoot) { modalRoot.remove(); modalRoot = null; }
}
function showModal(body, actions) {
  closeModal();
  const root = el('div', 'modal');
  const card = el('div', 'modal-card');
  card.appendChild(el('div', 'modal-title', 'Chefai'));
  const bodyEl = el('div', 'modal-body');
  bodyEl.appendChild(body);
  card.appendChild(bodyEl);
  const bar = el('div', 'modal-actions');
  actions.forEach(({ label, cls, onClick }) => {
    const btn = el('button', 'btn ' + (cls || 'btn-ghost'), label);
    btn.addEventListener('click', () => { closeModal(); onClick(); });
    bar.appendChild(btn);
  });
  card.appendChild(bar);
  root.appendChild(card);
  root.addEventListener('mousedown', (e) => { if (e.target === root) closeModal(); });
  document.body.appendChild(root);
  modalRoot = root;
  return root;
}
function modalPrompt(message, placeholder, onDone, opts) {
  opts = opts || {};
  const input = document.createElement('input');
  input.type = 'text';
  input.id = 'modal-input';
  input.placeholder = placeholder || '';
  if (opts.value) input.value = opts.value;
  showModal(el('p', 'modal-msg', message), [
    { label: 'Cancel', cls: 'btn-ghost', onClick: () => onDone(null) },
    { label: opts.okLabel || 'Add', cls: 'btn-primary', onClick: () => onDone(input.value.trim()) },
  ]);
  const submit = () => { const v = input.value.trim(); closeModal(); onDone(v); };
  input.addEventListener('keydown', (e) => { if (e.key === 'Enter') submit(); });
  const body = modalRoot.querySelector('.modal-body');
  body.prepend(input);
  input.focus();
  input.select();
}
function modalConfirm(message, onDone) {
  showModal(el('p', 'modal-msg', message), [
    { label: 'Cancel', cls: 'btn-ghost', onClick: () => onDone(false) },
    { label: 'Remove', cls: 'btn-danger', onClick: () => onDone(true) },
  ]);
}

const CUR_FORMATTERS = {
  NZD: new Intl.NumberFormat('en-NZ', { style: 'currency', currency: 'NZD' }),
};
function money(v) {
  const code = (loadSettings().currency || 'NZD').toUpperCase();
  let f = CUR_FORMATTERS[code];
  if (!f) {
    try {
      f = new Intl.NumberFormat('en-NZ', { style: 'currency', currency: code });
    } catch (e) {
      f = CUR_FORMATTERS.NZD;
    }
    CUR_FORMATTERS[code] = f;
  }
  return f.format(v);
}

function sumPrice(parts) {
  let total = 0, any = false;
  (parts || []).forEach((p) => {
    if (p.price != null) { total += p.price * (p.qty || 1); any = true; }
  });
  return any ? Math.round(total * 100) / 100 : null;
}

/* ================= Supermarket layouts (per-device, localStorage) =================
   A "store" is just an ordering of the SAME category names — different
   supermarkets organise aisles differently as you walk through. The active
   store determines the group order on the shopping list. Stored per device
   under `shop_stores`, edited on the /options page.
*/
const SHOP_STORES_KEY = 'shop_stores';
const DEFAULT_STORE_ORDER = ['Produce', 'Eggs & bread', 'Meat & Poultry', 'Dairy',
                             'Seafood', 'Deli & Chilled', 'Frozen', 'Canned',
                             'Dry goods', 'Pantry', 'Drinks', 'Household', 'Laundry',
                             'Other'];

function loadStores() {
  try {
    const raw = localStorage.getItem(SHOP_STORES_KEY);
    const data = raw ? JSON.parse(raw) : null;
    if (data && Array.isArray(data.stores) && data.stores.length &&
        typeof data.active === 'string') {
      if (!data.stores.some((s) => s.id === data.active)) {
        data.active = data.stores[0].id;
      }
      data.stores.forEach((s) => {
        if (!Array.isArray(s.order)) s.order = [];
        DEFAULT_STORE_ORDER.forEach((c) => { if (!s.order.includes(c)) s.order.push(c); });
      });
      return data;
    }
  } catch (_) { /* fall through to defaults */ }
  const def = {
    active: 'default',
    stores: [{ id: 'default', name: 'My usual', order: DEFAULT_STORE_ORDER.slice() }],
  };
  return def;
}

function saveStores(data) {
  try { localStorage.setItem(SHOP_STORES_KEY, JSON.stringify(data)); }
  catch (_) { /* storage full / private mode — ignore */ }
}

function activeStore(data) {
  const d = data || loadStores();
  return d.stores.find((s) => s.id === d.active) || d.stores[0] || null;
}

function activeStoreOrder(data) {
  const s = activeStore(data);
  const order = s && Array.isArray(s.order) && s.order.length ? s.order : DEFAULT_STORE_ORDER;
  return order.slice();
}

/* Add a recipe's ingredients to the shopping list. `ings` (optional) restricts
   the add to the chosen ingredient names — the detail page lets you tap them. */
function addRecipeToShopping(id, title, ings) {
  const btn = document.querySelector(`[data-recipe="${id}"]`);
  if (btn && btn.disabled) return;
  if (btn) btn.disabled = true;
  const body = ings && ings.length ? { ingredients: ings } : {};
  post(`/recipe/${id}/ingredients`, body)
    .then((res) => {
      const n = res && typeof res.added === 'number' ? res.added : null;
      toast(n !== null
        ? `Added ${n} ingredient${n === 1 ? '' : 's'} to the shopping list`
        : `Added ingredients from “${title || 'recipe'}”`);
    })
    .catch(() => toast('Failed to add. Is the server online?'))
    .finally(() => { if (btn) btn.disabled = false; });
}

/* ================= Recipe list (index) ================= */
if (document.getElementById('recipes')) {
  const state = { q: '', cat: '', sort: localStorage.getItem('recipesSort') || 'name' };
  const cardsEl = document.getElementById('recipes');
  const countEl = document.getElementById('count');
  const catEl = document.getElementById('category');
  const searchEl = document.getElementById('search');
  const sortEl = document.getElementById('sort');
  sortEl.value = state.sort;
  const cats = window.INIT_CATEGORIES || [];

  function renderCatOptions() {
    catEl.innerHTML = '';
    const all = el('option', null, '🍽️ Recipes');
    all.value = '';
    catEl.appendChild(all);
    cats.forEach((c) => {
      const emoji = catEmoji(c.name, c.emoji);
      const opt = el('option', null, `${emoji} ${c.name}`);
      opt.value = c.name;
      catEl.appendChild(opt);
    });
    // If the selected category disappeared, fall back to all recipes.
    if (state.cat && !cats.some((c) => c.name === state.cat)) state.cat = '';
    catEl.value = state.cat;
  }

  function refreshCategories() {
    return fetch('/api/categories')
      .then((r) => r.json())
      .then((list) => {
        cats.length = 0;
        (list || []).forEach((c) => cats.push(c));
        renderCatOptions();
        return cats;
      });
  }

  function highlightCat(name) {
    const rows = document.querySelectorAll('.catacc-manage-row');
    for (const row of rows) {
      const nm = row.querySelector('.catacc-manage-name');
      if (nm && nm.textContent === name) {
        row.classList.add('highlight');
        row.scrollIntoView({ block: 'nearest' });
        setTimeout(() => row.classList.remove('highlight'), 2200);
        return;
      }
    }
  }

  let deb;
  searchEl.addEventListener('input', () => {
    clearTimeout(deb);
    deb = setTimeout(() => { state.q = searchEl.value.trim(); load(); }, 180);
  });
  sortEl.addEventListener('change', () => {
    state.sort = sortEl.value;
    localStorage.setItem('recipesSort', state.sort);
    load();
  });
  catEl.addEventListener('change', () => {
    state.cat = catEl.value;
    load();
  });

  const timeFmt = (p, c) => {
    const t = (p || 0) + (c || 0);
    return t
      ? t >= 60 ? `${Math.floor(t / 60)}h ${t % 60 ? t % 60 + 'm' : ''}` : `${t}m`
      : '—';
  };

  const CAT_EMOJI_BY_NAME = {
    ben: '🙂',
    bread: '🍞',
    'breads & baking': '🍞',
    'school snacks': '🎒',
    pantry: '🛒',
    'pudding chocolate': '🍮',
    'midnight snacks': '🌙',
    'everyday meals': '🍲',
  };

  function catEmoji(name, dbEmoji) {
    if (dbEmoji) return dbEmoji;
    return CAT_EMOJI_BY_NAME[String(name || '').toLowerCase()] || '🏷️';
  }

  function catGroup(rows) {
    const groups = new Map();
    rows.forEach((r) => {
      const key = r.category_name || 'Other';
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(r);
    });
    const frag = document.createDocumentFragment();

    // Toolbar: add a category + manage (remove only empty ones).
    const toolbar = el('div', 'catacc-toolbar');
    const addBtn = el('button', 'btn btn-ghost btn-sm', '＋ Add category');
    const manageBtn = el('button', 'btn btn-ghost btn-sm',
      `Manage categories${cats.length ? ` (${cats.length})` : ''}`);
    addBtn.addEventListener('click', () => {
      addBtn.disabled = true;
      modalPrompt('Add a new category', 'e.g. Curries', (name) => {
        addBtn.disabled = false;
        if (!name) return;
        post('/api/categories', { name })
          .then((res) => {
            if (!res.ok) { toast(res.error || 'Could not add category'); return; }
            toast(`Added “${name}”`);
            state._catManage = true;
            return refreshCategories().then(() => {
              load();
              setTimeout(() => highlightCat(name), 50);
            });
          })
          .catch(() => { toast('Failed to reach the server.'); });
      });
    });
    manageBtn.addEventListener('click', () => {
      state._catManage = !state._catManage;
      const panel = document.getElementById('catacc-manage');
      if (panel) panel.hidden = !state._catManage;
      manageBtn.classList.toggle('on', state._catManage);
    });
    toolbar.appendChild(addBtn);
    toolbar.appendChild(manageBtn);
    frag.appendChild(toolbar);

    // Manage panel: every category with its recipe count; remove only allowed
    // on empty categories.
    const panel = el('div', 'catacc-manage');
    panel.id = 'catacc-manage';
    panel.hidden = !state._catManage;
    cats.forEach((c) => {
      if (!c.id) return;
      const empty = (c.recipe_count || 0) === 0;
      const row = el('div', 'catacc-manage-row' + (empty ? '' : ' locked'));
      row.appendChild(el('span', 'catacc-manage-emoji', catEmoji(c.name, c.emoji)));
      row.appendChild(el('span', 'catacc-manage-name', c.name));
      row.appendChild(el('span', 'catacc-manage-count',
        c.recipe_count === 1 ? '1 recipe' : `${c.recipe_count} recipes`));
      const ren = el('button', 'btn btn-ghost btn-sm catacc-manage-del', '✎ Rename');
      ren.title = 'Rename category';
      ren.addEventListener('click', () => {
        modalPrompt('Rename category', c.name, (newName) => {
          if (!newName) { toast('Name cannot be empty'); return; }
          if (newName === c.name) { toast('Name unchanged'); return; }
          post('/api/categories/rename', { id: c.id, name: newName })
            .then((res) => {
              if (!res.ok) { toast(res.error || 'Could not rename category'); return; }
              if (state.cat === c.name) state.cat = newName;
              state._catManage = true;
              toast(`Renamed to “${newName}”`);
              return refreshCategories().then(() => {
                load();
                setTimeout(() => highlightCat(newName), 50);
              });
            })
            .catch(() => toast('Failed to reach the server.'));
        }, { value: c.name, okLabel: 'Rename' });
      });
      const del = el('button', 'btn btn-ghost btn-sm catacc-manage-del',
        empty ? 'Remove' : '—');
      if (empty) {
        del.addEventListener('click', () => {
          modalConfirm(`Remove “${c.name}”? This category has no recipes.`, (yes) => {
            if (!yes) return;
            post('/api/categories/delete', { id: c.id })
              .then((res) => {
                if (!res.ok) { toast(res.error || 'Could not remove category'); return; }
                if (state.cat === c.name) state.cat = '';
                state._catManage = true;
                toast(`Removed “${c.name}”`);
                return refreshCategories().then(() => load());
              })
              .catch(() => toast('Failed to reach the server.'));
          });
        });
      } else {
        del.title = 'Only empty categories can be removed';
      }
      row.appendChild(ren);
      row.appendChild(del);
      panel.appendChild(row);
    });
    frag.appendChild(panel);

    groups.forEach((list, name) => {
      const box = el('details', 'catacc');
      box.open = state._catOpen === name;
      const sum = el('summary', 'catacc-head');
      const emoji = catEmoji(name, list[0].category_emoji);
      sum.appendChild(el('span', 'catacc-emoji', emoji));
      sum.appendChild(el('span', 'catacc-name', name));
      sum.appendChild(el('span', 'catacc-count', String(list.length)));
      box.addEventListener('toggle', () => {
        state._catOpen = box.open ? name : '';
      });
      const body = el('div', 'catacc-body');
      list.forEach((r) => {
        const row = el('div', 'catacc-row');
        const add = el('button', 'badge catacc-add', '🛒');
        add.dataset.recipe = String(r.id);
        add.title = 'Add ingredients to shopping list';
        add.addEventListener('click', (e) => {
          e.preventDefault();
          e.stopPropagation();
          addRecipeToShopping(r.id, r.title);
        });
        const link = el('a', 'catacc-link', r.title);
        link.href = `/recipe/${r.id}`;
        row.appendChild(add);
        row.appendChild(link);
        body.appendChild(row);
      });
      box.appendChild(sum);
      box.appendChild(body);
      frag.appendChild(box);
    });
    return frag;
  }

  function card(r) {
    const a = el('a', 'card rcard');
    a.href = `/recipe/${r.id}`;
    if (r.image) {
      const box = el('div', 'rcard-img');
      const im = document.createElement('img');
      im.src = `/uploads/${r.image}`;
      im.alt = r.title;
      im.loading = 'lazy';
      box.appendChild(im);
      a.appendChild(box);
    }
    const badge = el('button', 'badge', '🛒');
    badge.title = 'Add ingredients to shopping list';
    badge.addEventListener('click', (e) => {
      e.preventDefault();
      e.stopPropagation();
      addRecipeToShopping(r.id, r.title);
    });
    const title = el('h2', null, r.title);
    if (r.visibility === 'private') {
      const lock = el('span', 'chip vis-chip vis-private', '🔒 Private');
      title.appendChild(document.createTextNode(' '));
      title.appendChild(lock);
    }
    const cat = el('div', 'meta');
    cat.appendChild(el('span', 'chip chip-tag', `${catEmoji(r.category_name, r.category_emoji)} ${r.category_name}`));
    const metaRow = el('div', 'meta');
    metaRow.appendChild(el('span', null, `🛍 ${r.ingredient_count} ingredients`));
    metaRow.appendChild(el('span', null, `⏱ ${timeFmt(r.prep_time, r.cook_time)}`));
    a.appendChild(badge);
    a.appendChild(title);
    a.appendChild(cat);
    a.appendChild(metaRow);
    return a;
  }

  const AZ_LETTERS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'.split('');
  const MONTH_SHORT = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
                       'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  let azEl = null, azBubble = null, azBubbleTimer = null, azDragId = null;
  let azTargets = new Map();
  let azCurKey = '';

  function recipeLetter(title) {
    // Mirror the server's recipe_sort_key: fold accents, then take the first a-z.
    const folded = String(title || '').normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
    const m = folded.match(/[a-z]/);
    return m ? m[0].toUpperCase() : '#';
  }

  function recipeTimeParts(r) {
    const m = String(r.created_at || '').match(/^(\d{4})-(\d{2})/);
    if (!m) return { year: '', month: 0 };
    return { year: m[1], month: parseInt(m[2], 10) };
  }

  function scrollToAz(key, smooth) {
    const target = azTargets.get(key);
    if (!target) return false;
    const bar = document.querySelector('.topbar');
    const offset = (bar ? bar.getBoundingClientRect().height : 0) + 10;
    const y = target.getBoundingClientRect().top + window.scrollY - offset;
    window.scrollTo({ top: Math.max(0, y), behavior: smooth ? 'smooth' : 'auto' });
    return true;
  }

  function showAzBubble(text, x, y) {
    if (!azBubble) {
      azBubble = el('div', 'az-bubble');
      azBubble.setAttribute('aria-hidden', 'true');
      document.body.appendChild(azBubble);
    }
    clearTimeout(azBubbleTimer);
    azBubble.textContent = text;
    azBubble.classList.toggle('small', String(text).length > 2);
    const w = azBubble.offsetWidth || 54;
    // Float the enlarged label just above the finger (left of the sidebar).
    const left = Math.max(8, Math.min(x - w - 14, window.innerWidth - w - 8));
    const top = Math.max(8, y - 54 - 46);
    azBubble.style.left = left + 'px';
    azBubble.style.top = top + 'px';
    azBubble.classList.add('show');
  }

  function hideAzBubbleLater() {
    clearTimeout(azBubbleTimer);
    azBubbleTimer = setTimeout(() => {
      if (azBubble) azBubble.classList.remove('show');
    }, 350);
  }

  function setAzActive(key) {
    if (azCurKey === key) return;
    azCurKey = key;
    if (azEl) {
      azEl.querySelectorAll('.az-letter').forEach((b) => {
        b.classList.toggle('on', b.dataset.key === key);
      });
    }
  }

  function ensureAzIndex() {
    if (azEl) return azEl;
    azEl = el('nav', 'az-index');
    azEl.setAttribute('aria-label', 'Jump through the recipe list');
    document.body.appendChild(azEl);

    function buttonAt(y) {
      const btns = Array.from(azEl.querySelectorAll('.az-letter')).filter((b) => !b.hidden);
      if (!btns.length) return null;
      for (const b of btns) {
        if (y <= b.getBoundingClientRect().bottom) return b;
      }
      return btns[btns.length - 1];
    }

    function scrub(e) {
      const btn = buttonAt(e.clientY);
      if (!btn) return;
      const key = btn.dataset.key;
      setAzActive(key);
      showAzBubble(btn.dataset.bubble || btn.textContent, e.clientX, e.clientY);
      if (azTargets.has(key)) scrollToAz(key, false);
    }

    azEl.addEventListener('pointerdown', (e) => {
      if (e.button != null && e.button !== 0) return;
      e.preventDefault();
      azDragId = e.pointerId;
      try { azEl.setPointerCapture(e.pointerId); } catch (err) {}
      azEl.classList.add('dragging');
      scrub(e);
    });
    azEl.addEventListener('pointermove', (e) => {
      if (azDragId !== e.pointerId) return;
      e.preventDefault();
      scrub(e);
    });
    function endDrag(e) {
      if (azDragId !== e.pointerId) return;
      azDragId = null;
      azEl.classList.remove('dragging');
      try { azEl.releasePointerCapture(e.pointerId); } catch (err) {}
      hideAzBubbleLater();
    }
    azEl.addEventListener('pointerup', endDrag);
    azEl.addEventListener('pointercancel', endDrag);
    return azEl;
  }

  function renderAzIndex(items) {
    if (!items || !items.length) {
      if (azEl) azEl.hidden = true;
      if (azBubble) azBubble.classList.remove('show');
      azTargets = new Map();
      azCurKey = '';
      document.body.classList.remove('az-active', 'az-wide');
      return;
    }
    ensureAzIndex();
    azEl.innerHTML = '';
    azTargets = new Map();
    if (!items.some((it) => it.key === azCurKey)) azCurKey = '';
    let wide = false;
    items.forEach((item) => {
      if (item.target) azTargets.set(item.key, item.target);
      const label = String(item.label || '');
      if (label.length > 1) wide = true;
      const b = el('button', 'az-letter', label);
      b.type = 'button';
      b.dataset.key = item.key;
      b.dataset.bubble = item.bubble || label;
      const has = !!item.target;
      b.classList.toggle('has', has);
      b.classList.toggle('off', !has);
      if (item.key === azCurKey) b.classList.add('on');
      b.setAttribute('aria-label', has ? `Jump to ${item.bubble || label}` : `${label} — no recipes`);
      b.setAttribute('aria-disabled', has ? 'false' : 'true');
      b.addEventListener('click', (e) => {
        if (e.detail !== 0) return;  // keyboard only; pointer handled on pointerdown
        if (!has) return;
        setAzActive(item.key);
        scrollToAz(item.key, true);
        const r = b.getBoundingClientRect();
        showAzBubble(b.dataset.bubble || label, r.left, r.top + r.height / 2);
        hideAzBubbleLater();
      });
      azEl.appendChild(b);
    });
    azEl.classList.toggle('wide', wide);
    azEl.hidden = false;
    document.body.classList.add('az-active');
    document.body.classList.toggle('az-wide', wide);
  }

  function load() {
    const params = new URLSearchParams();
    if (state.q) params.set('q', state.q);
    if (state.cat) params.set('cat', state.cat);
    params.set('sort', state.sort);
    cardsEl.innerHTML = '';
    cardsEl.appendChild(el('div', 'loader', 'Loading…'));
    fetch(`/api/recipes?${params}`)
      .then((r) => r.json())
      .then((rows) => {
        cardsEl.innerHTML = '';
        countEl.textContent = rows.length === 1 ? '1 recipe' : `${rows.length} recipes`;
        if (!rows.length) {
          renderAzIndex(null);
          cardsEl.appendChild(el('div', 'card empty', state.q || state.cat
            ? `No recipes match ${state.q ? '“' + state.q + '”' : state.cat}.`
            : 'No recipes yet — add your first!'));
          return;
        }
        const frag = document.createDocumentFragment();
        const indexItems = [];
        const indexSeen = new Set();
        if (state.sort === 'category') {
          frag.appendChild(catGroup(rows));
        } else {
          const timeSort = state.sort === 'newest' || state.sort === 'oldest';
          const letterSort = state.sort === 'name' || state.sort === 'time';
          let multiYear = false;
          if (timeSort) {
            const years = new Set();
            rows.forEach((r) => {
              const p = recipeTimeParts(r);
              if (p.year) years.add(p.year);
            });
            multiYear = years.size > 1;
          }
          const letterTargets = new Map();
          rows.forEach((r) => {
            const c = card(r);
            if (letterSort) {
              const L = recipeLetter(r.title);
              if (!letterTargets.has(L)) letterTargets.set(L, c);
            } else if (timeSort) {
              const p = recipeTimeParts(r);
              let key, label, bubble;
              if (!p.year || !(p.month >= 1 && p.month <= 12)) {
                key = 'unknown'; label = '—'; bubble = 'Date unknown';
              } else if (multiYear) {
                key = p.year; label = p.year; bubble = p.year;
              } else {
                key = p.year + '-' + String(p.month).padStart(2, '0');
                label = MONTH_SHORT[p.month - 1];
                bubble = label + ' ' + p.year;
              }
              if (!indexSeen.has(key)) {
                indexSeen.add(key);
                indexItems.push({ key, label, bubble, target: c });
              }
            }
            frag.appendChild(c);
          });
          if (letterSort) {
            AZ_LETTERS.forEach((L) => indexItems.push({
              key: L, label: L, bubble: L, target: letterTargets.get(L) || null,
            }));
            if (letterTargets.has('#')) {
              indexItems.push({ key: '#', label: '#', bubble: '#', target: letterTargets.get('#') });
            }
          }
        }
        cardsEl.appendChild(frag);
        const showIndex = state.sort === 'name' || state.sort === 'time' || indexItems.length > 1;
        renderAzIndex(showIndex ? indexItems : null);
      })
      .catch(() => {
        renderAzIndex(null);
        cardsEl.innerHTML = '';
        cardsEl.appendChild(el('div', 'card empty', 'Could not reach the server.'));
      });
  }

  renderCatOptions();
  refreshCategories().catch(() => renderCatOptions());
  load();
}

/* ================= Shopping list ================= */
if (document.getElementById('shop-list')) {
  const listEl = document.getElementById('shop-list');
  const countEl = document.getElementById('item-count');
  let view = 'category';
  let viewChosen = false;

  function syncViewButtons() {
    document.querySelectorAll('.seg-btn').forEach((b) => b.classList.toggle('on', b.dataset.view === view));
  }

  const CAT_EMOJI = {
    'Produce': '🧅', 'Eggs & bread': '🌾', 'Meat & Poultry': '🥩', 'Dairy': '🥛',
    'Seafood': '🐟', 'Deli & Chilled': '🥓', 'Frozen': '❄️', 'Canned': '🥫',
    'Dry goods': '🍚', 'Pantry': '🛒', 'Drinks': '🥤', 'Household': '🧴',
    'Laundry': '🧺', 'Other': '🧂',
  };

  const norm = (s) => String(s).trim().toLowerCase().replace(/\s+/g, ' ');

  /* Merge rows that refer to the same ingredient and add their amounts. */
  function merge(items, mode) {
    const groups = new Map();
    for (const it of items) {
      const group =
        mode === 'category' ? (CAT_EMOJI[it.category] ? it.category : 'Other')
        : mode === 'week' ? (it.week >= 1 && it.week <= 4 ? `Week ${it.week}` : 'Anytime')
        : mode === 'recipe' ? (it.from_recipe || 'Other / manual')
        : 'All';
      const key = `${group}|${norm(it.name)}`;
      if (!groups.has(key)) {
        groups.set(key, {
          name: it.name,
          display: (shorten(it.name) || it.name).replace(/^./, (c) => c.toUpperCase()),
          group,
          parts: [], ids: [], seen: new Set(),
          someChecked: false, allChecked: true,
        });
      }
      const g = groups.get(key);
      g.parts.push(it);
      g.ids.push(it.id);
      g.seen.add(it.from_recipe || null);
      g.someChecked = g.someChecked || !!it.checked;
      g.allChecked = g.allChecked && !!it.checked;
    }
    for (const g of groups.values()) {
      // Bucket by canonical unit so "cup"/"cups" and "grams"/"g" add up instead
      // of showing as separate amounts; keep the first spelling for display.
      const byUnit = new Map();
      for (const p of g.parts) {
        const raw = String(p.unit || '');
        const canon = SHOP_UNIT_NAMES[raw.toLowerCase()] || raw.toLowerCase();
        const cur = byUnit.get(canon) || { unit: raw, qty: 0 };
        cur.qty += p.qty;
        if (!cur.unit) cur.unit = raw;
        byUnit.set(canon, cur);
      }
      g.amounts = [...byUnit.entries()]
        .sort((a, b) => (a[0] || 'zz').localeCompare(b[0] || 'zz'))
        .map(([canon, b]) => shopQtyStr(b.qty, canon === 'cup' && Math.abs(b.qty) > 1 ? 'cups' : b.unit));
      g.total = g.amounts.join(' + ');
      if (g.ids.length > 1 && new Set(g.parts.map((p) => p.source_recipe_id)).size === 1) {
        g.repeated = true;
      }
    }
    return [...groups.values()];
  }

  function groupRows(rows) {
    const WEEK_ORDER = ['Week 1', 'Week 2', 'Week 3', 'Week 4', 'Anytime'];
    let order;
    if (view === 'week') {
      order = WEEK_ORDER.filter((c) => rows.some((r) => r.group === c));
    } else if (view === 'recipe') {
      order = [];
    } else {
      order = activeStoreOrder().filter((c) => rows.some((r) => r.group === c));
    }
    const rest = rows.map((r) => r.group).filter((g) => !order.includes(g));
    order.push(...rest.filter((g, i) => rest.indexOf(g) === i));
    return order
      .map((cat) => ({
        cat,
        emoji: view === 'recipe'
          ? (rows.find((r) => r.group === cat && CAT_EMOJI[r.category])?.category
              ? CAT_EMOJI[rows.find((r) => r.group === cat)?.category] || '🍽️'
              : '🍽️')
          : view === 'week'
            ? (cat.startsWith('Week ') ? '📅' : '🛒')
            : (CAT_EMOJI[cat] || '🍽️'),
        rows: rows.filter((r) => r.group === cat),
      }))
      .filter((g) => g.rows.length);
  }

  function rowItem(g) {
    const li = el('li', 'mrow');
    if (g.allChecked) li.classList.add('checked');
    const cb = el('input', null);
    cb.type = 'checkbox';
    cb.checked = g.allChecked;
    cb.indeterminate = g.someChecked && !g.allChecked;
    cb.addEventListener('change', () => {
      const nowChecked = cb.checked;
      li.classList.toggle('checked', nowChecked);
      post('/api/shopping/toggle', { ids: g.ids })
        .then(load)
        .catch(() => { cb.checked = !nowChecked; li.classList.toggle('checked', !nowChecked); toast('Offline — change not saved'); });
    });
    cb.addEventListener('click', (e) => e.stopPropagation());

    const qty = el('span', 'qty', g.total);
    const nm = el('span', 'nm', g.display);
    if (g.ids.length > 1) {
      const t = el('span', 'merge-tag');
      t.textContent = `${g.ids.length}×${g.repeated ? '' : ' merged'}`;
      nm.appendChild(t);
    }

    const rowPrice = sumPrice(g.parts);
    if (rowPrice !== null) {
      const pr = el('span', 'price editable', money(rowPrice));
      pr.title = 'Estimated trolley value — tap to edit price';
      pr.addEventListener('click', (e) => { e.stopPropagation(); openPriceSheet(g); });
      nm.appendChild(pr);
    }

    const priceBtn = el('button', 'inv-btn pricebtn', '$');
    priceBtn.title = 'Set a price manually';
    priceBtn.addEventListener('click', (e) => { e.stopPropagation(); openPriceSheet(g); });

    const scanBn = el('button', 'inv-btn scanrow', g.allChecked ? '↻' : '📷');
    scanBn.title = g.allChecked ? 'Rescan (undo and scan again)' : 'Scan to tick off';
    scanBn.addEventListener('click', (e) => {
      e.stopPropagation();
      if (g.allChecked) post('/api/shopping/toggle', { ids: g.ids, checked: false }).catch(() => {});
      openScan(g);
    });

    const expand = el('button', 'expand', '⌄');
    expand.title = 'Show breakdown';
    const detail = el('div', 'breakdown');
    g.parts.forEach((p) => {
      const row = el('div', 'brow', `${shopQtyStr(p.qty, p.unit)}  ${p.name}  ·  ${p.from_recipe || 'manual'}`);
      if (p.checked) row.classList.add('brow-done');
      detail.appendChild(row);
    });
    li.addEventListener('click', (e) => {
      if (e.target.closest('.del, .expand, .scanrow, input, .menubtn, .row-menu')) return;
      cb.click();
    });

    const del = el('button', 'del', '✕');
    del.title = 'Remove';
    del.addEventListener('click', (e) => {
      e.stopPropagation();
      li.style.opacity = '.4';
      post('/api/shopping/delete', { ids: g.ids })
        .then(load)
        .catch(() => { li.style.opacity = '1'; toast('Failed to remove'); });
    });

    expand.addEventListener('click', (e) => {
      e.stopPropagation();
      li.classList.toggle('open');
    });

    const menuBn = el('button', 'inv-btn menubtn', '⋮');
    menuBn.title = 'Item actions';
    const menu = el('div', 'row-menu');
    menu.hidden = true;
    menuBn.addEventListener('click', (e) => {
      e.stopPropagation();
      menu.hidden = !menu.hidden;
    });
    menu.addEventListener('click', () => { menu.hidden = true; }, true);

    if (rowPrice === null) menu.appendChild(priceBtn);
    menu.appendChild(expand);
    menu.appendChild(del);

    li.appendChild(cb);
    li.appendChild(qty);
    li.appendChild(nm);
    li.appendChild(scanBn);
    li.appendChild(menuBn);
    li.appendChild(menu);
    li.appendChild(detail);
    return li;
  }

  function renderStoreBar() {
    const bar = document.getElementById('store-bar');
    const chipsEl = document.getElementById('store-bar-chips');
    if (!bar || !chipsEl) return;
    const data = loadStores();
    if (data.stores.length < 2) { bar.hidden = true; return; }
    bar.hidden = false;
    chipsEl.innerHTML = '';
    data.stores.forEach((s) => {
      const chip = el('button', 'chip' + (s.id === data.active ? ' on' : ''), `${CAT_EMOJI[s.order[0] || ''] || '🛒'} ${s.name}`);
      chip.type = 'button';
      chip.addEventListener('click', () => {
        data.active = s.id;
        saveStores(data);
        renderStoreBar();
        load();
      });
      chipsEl.appendChild(chip);
    });
    const opt = el('button', 'chip store-opt', '⚙ Supermarket');
    opt.type = 'button';
    opt.addEventListener('click', () => { window.location.href = '/options'; });
    chipsEl.appendChild(opt);
  }

  function load() {
    fetch('/api/shopping')
      .then((r) => r.json())
      .then((items) => {
        if (!viewChosen && items.some((i) => i.week >= 1 && i.week <= 4)) {
          view = 'week';
          syncViewButtons();
        }
        const groups = merge(items, view);
        const pending = new Set();
        items.forEach((i) => { if (!i.checked) pending.add(norm(i.name)); });
        countEl.textContent = groups.length ? `${pending.size} to get · ${groups.length} item${groups.length === 1 ? '' : 's merged'}` : '';

        const total = sumPrice(items);
        const totalEl = document.getElementById('list-total');
        if (totalEl && total !== null) {
          totalEl.hidden = false;
          totalEl.textContent = `≈ ${money(total)} in trolley`;
        }
        const floatEl = document.getElementById('float-total');
        const floatAmt = document.getElementById('float-amount');
        if (floatEl && floatAmt) {
          if (total !== null) {
            floatEl.hidden = false;
            floatAmt.textContent = money(total);
          } else {
            floatEl.hidden = true;
          }
        }

        listEl.innerHTML = '';
        if (!items.length) {
          const e = el('li', 'empty', 'Shopping list is empty. Open a recipe and hit “Add all to shopping list”.');
          e.colSpan = 4;
          listEl.appendChild(e);
          return;
        }
        const frag = document.createDocumentFragment();
        groupRows(groups).forEach((g) => {
          const head = el('li', 'group-head');
          head.appendChild(el('span', null, `${g.emoji} ${g.cat}`));
          head.appendChild(el('small', null, `${g.rows.length}`));
          frag.appendChild(head);
          g.rows.forEach((r) => frag.appendChild(rowItem(r)));
        });
        listEl.appendChild(frag);
      })
      .catch(() => {
        listEl.innerHTML = '';
        listEl.appendChild(el('li', 'empty', 'Could not reach the server.'));
      });
  }

  document.querySelectorAll('.seg-btn').forEach((b) => {
    b.addEventListener('click', () => {
      view = b.dataset.view;
      viewChosen = true;
      syncViewButtons();
      load();
    });
  });

  renderStoreBar();
  load();

  document.getElementById('add-item-form').addEventListener('submit', (e) => {
    e.preventDefault();
    const name = document.getElementById('new-name');
    const qty = document.getElementById('new-qty');
    const unit = document.getElementById('new-unit');
    post('/api/shopping/add', { name: name.value.trim(), qty: qty.value, unit: unit.value.trim() })
      .then(() => { name.value = ''; qty.value = ''; unit.value = ''; name.focus(); load(); })
      .catch(() => toast('Failed to add item'));
  });

  document.getElementById('clear-checked').addEventListener('click', () => {
    post('/api/shopping/clear-checked').then(load).catch(() => toast('Failed'));
  });
  document.getElementById('clear-all').addEventListener('click', () => {
    if (!confirm('Clear the whole shopping list?')) return;
    post('/api/shopping/clear-all').then(load).catch(() => toast('Failed'));
  });

  /* ================= Draggable float total ================= */
  (function () {
    const F = document.getElementById('float-total');
    if (!F) return;
    let sx = 0, sy = 0, ox = 0, oy = 0, moved = false, dragging = false;
    F.addEventListener('pointerdown', (e) => {
      dragging = true; moved = false;
      sx = e.clientX; sy = e.clientY;
      const r = F.getBoundingClientRect();
      ox = r.left; oy = r.top;
      F.setPointerCapture(e.pointerId);
      F.classList.add('dragging');
    });
    F.addEventListener('pointermove', (e) => {
      if (!dragging) return;
      const dx = e.clientX - sx, dy = e.clientY - sy;
      if (!moved && Math.abs(dx) + Math.abs(dy) > 4) moved = true;
      if (!moved) return;
      const w = F.offsetWidth, h = F.offsetHeight;
      const x = Math.min(Math.max(ox + dx, 4), innerWidth - w - 4);
      const y = Math.min(Math.max(oy + dy, 4), innerHeight - h - 4);
      F.style.left = x + 'px';
      F.style.top = y + 'px';
      F.style.right = 'auto';
      F.style.bottom = 'auto';
    });
    const endDrag = () => {
      if (!dragging) return;
      dragging = false;
      F.classList.remove('dragging');
      if (moved) {
        try {
          localStorage.setItem('shop_float_total', JSON.stringify({ left: F.style.left, top: F.style.top }));
        } catch (err) { /* ignore storage errors */ }
      }
    };
    F.addEventListener('pointerup', endDrag);
    F.addEventListener('pointercancel', endDrag);
    try {
      const p = JSON.parse(localStorage.getItem('shop_float_total') || 'null');
      if (p && p.left && p.top) {
        F.style.left = p.left;
        F.style.top = p.top;
        F.style.right = 'auto';
        F.style.bottom = 'auto';
      }
    } catch (err) { /* ignore storage errors */ }
  })();

  /* ================= Scan-to-tick-off ================= */

  const scanSheet = document.getElementById('scan-sheet');
  if (scanSheet) {
    const scanV = document.getElementById('scan-video'),
          scanMsg = document.getElementById('scan-msg'),
          scanTitle = document.getElementById('scan-title'),
          scanSub = document.getElementById('scan-sub'),
          scanResult = document.getElementById('scan-result'),
          scanProdImg = document.getElementById('scan-prod-img'),
          scanProdName = document.getElementById('scan-prod-name'),
          scanProdCode = document.getElementById('scan-prod-code'),
          scanMatch = document.getElementById('scan-match'),
          scanDone = document.getElementById('scan-done'),
          scanAgain = document.getElementById('scan-again'),
          scanCancel = document.getElementById('scan-cancel'),
          scanClose = document.getElementById('scan-close'),
          scanCode = document.getElementById('scan-code'),
          scanCodeGo = document.getElementById('scan-code-go');

    const scanPriceWrap = document.getElementById('scan-price'),
          scanPriceMsg = document.getElementById('scan-price-msg'),
          scanPriceChips = document.getElementById('scan-price-chips');

    const STOPWORDS = new Set(['a', 'an', 'the', 'and', 'or', 'for', 'with', 'plus', 'no', 'new', 'of']);
    const toks = (s) => String(s || '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').split(' ')
      .filter((t) => t.length > 1 && !STOPWORDS.has(t));
    const nameMatches = (itemName, prodName) => {
      const a = toks(itemName), b = toks(prodName);
      if (!a.length || !b.length) return false;
      return a.some((t) => b.includes(t));
    };

    let scanStream = null, scanDet = null, scanRaf = 0, scanBusy = false, scanFrame = 0, scanLast = null;
    let scanTarget = null;

    const scanSetMsg = (m) => { scanMsg.textContent = m; };
    const scanStopCam = () => {
      if (scanRaf) { cancelAnimationFrame(scanRaf); scanRaf = 0; }
      if (scanStream) { scanStream.getTracks().forEach((t) => t.stop()); scanStream = null; }
      scanV.srcObject = null;
    };
    const scanReset = () => {
      scanResult.hidden = true;
      scanProdImg.hidden = true;
      scanLast = null;
      scanCode.value = '';
    };

    /* shelf-tag price OCR on the tick-off camera */
    let scanWorker = null, scanOcrBusy = false, scanOcrTimer = 0;
    let scanPriceBest = null, scanPriceSaved = false;
    let scanOcrRawText = '', scanOcrRawChips = [];
    /* Report a bad tick-sheet price read — sends only the raw OCR text
       (never a photo) to the server's reports/ file for debugging. */
    const scanReportBadRead = async () => {
      if (!scanOcrRawText && !scanOcrRawChips.length) {
        if (scanSetPriceMsg) scanSetPriceMsg('Nothing OCRed yet — hold the tag steady first.');
        return;
      }
      try {
        await post('/api/ocr/report', {
          page: 'tick',
          target: (scanTarget && scanTarget.name) || '',
          raw: String(scanOcrRawText).slice(0, 2000),
          chips: scanOcrRawChips.slice(0, 5),
        });
        if (scanSetPriceMsg) scanSetPriceMsg('Reported — thanks 👍 (text only)');
      } catch (e) {
        if (scanSetPriceMsg) scanSetPriceMsg('Could not send report');
      }
    };
    const scanReportBtn = document.getElementById('scan-report');
    if (scanReportBtn) scanReportBtn.addEventListener('click', scanReportBadRead);
    const scanSetPriceMsg = (m) => { if (scanPriceMsg) scanPriceMsg.textContent = m; };

    function scanLoadTesseract() {
      return new Promise((resolve, reject) => {
        if (window.Tesseract) { resolve(window.Tesseract); return; }
        const s = document.createElement('script');
        s.src = '/static/vendor/tesseract.min.js';
        s.onload = () => resolve(window.Tesseract);
        s.onerror = () => reject(new Error('tesseract failed to load'));
        document.head.appendChild(s);
      });
    }

    async function scanEnsureWorker() {
      if (scanWorker) return scanWorker;
      scanSetPriceMsg('Loading price reader…');
      try {
        const T = await scanLoadTesseract();
        scanWorker = await T.createWorker('eng', 1, {
          workerPath: '/static/vendor/worker.min.js',
          corePath: '/static/vendor/',
          langPath: '/static/vendor/tessdata',
          gzip: true,
        });
        scanSetPriceMsg('Price reader ready');
        toast('Price reader ready');
      } catch (e) {
        scanWorker = null;
        scanSetPriceMsg('Price reader unavailable');
        toast('Price reader unavailable — use $ to type it');
      }
      return scanWorker;
    }

    function scanGrab() {
      const vw = scanV.videoWidth, vh = scanV.videoHeight;
      if (!vw || !vh) return null;
      const cw = Math.round(vw * 0.86), ch = Math.round(vh * 0.62);
      const sx = Math.round((vw - cw) / 2), sy = Math.round(vh * 0.17);
      const scale = Math.min(1.8, 1400 / cw);
      const w = Math.round(cw * scale), h = Math.round(ch * scale);
      const cv = document.createElement('canvas');
      cv.width = w; cv.height = h;
      const ctx = cv.getContext('2d', { willReadFrequently: true });
      ctx.drawImage(scanV, sx, sy, cw, ch, 0, 0, w, h);
      const img = ctx.getImageData(0, 0, w, h);
      const px = img.data;
      for (let i = 0; i < px.length; i += 4) {
        const l = 0.299 * px[i] + 0.587 * px[i + 1] + 0.114 * px[i + 2];
        const v = l > 130 ? 255 : 0;
        px[i] = px[i + 1] = px[i + 2] = v;
      }
      return cv.toDataURL('image/png');
    }

    function scanGrabColorUrl() {
      const vw = scanV.videoWidth, vh = scanV.videoHeight;
      if (!vw || !vh) return null;
      const cw = Math.round(vw * 0.86), ch = Math.round(vh * 0.62);
      const sx = Math.round((vw - cw) / 2), sy = Math.round(vh * 0.17);
      const scale = Math.min(1.8, 1400 / cw);
      const w = Math.round(cw * scale), h = Math.round(ch * scale);
      const cv = document.createElement('canvas');
      cv.width = w; cv.height = h;
      const ctx = cv.getContext('2d', { willReadFrequently: true });
      ctx.drawImage(scanV, sx, sy, cw, ch, 0, 0, w, h);
      return cv.toDataURL('image/jpeg', 0.9);
    }

    async function scanAiCandidates() {
      const url = scanGrabColorUrl();
      if (!url) return null;
      try {
        const r = await fetch('/api/ocr/vision', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ image: url, hint: (scanTarget && scanTarget.name) || '' }),
        });
        const d = await r.json();
        if (!d || !d.ok || !d.result || d.result.price == null) return null;
        return [{ value: d.result.price, raw: d.result.raw || '' }];
      } catch (e) {
        return null;
      }
    }

    function scanPriceCandidates(text) {
      const norm = String(text || '')
        .replace(/(?<=\d)\s*[|Il]\s*(?=\d)/g, '.')
        .replace(/(\d),(\d{2})(?!\d)/g, '$1.$2');
      const unitAfter = (s) => /^\s*(%|\/|per\b|kg\b|g\b|ml\b|l\b|ea\b|each\b|unit\b|pk\b|pack\b|for\b|off\b|save\b|was\b|now\b)/i.test(s);
      const out = [];
      const re = /\$\s?(\d{1,4}(?:\.\d{1,2})?)|(\d{1,4}\.\d{2})/g;
      let m;
      while ((m = re.exec(norm))) {
        const raw = m[0];
        const v = parseFloat(raw.replace('$', '').trim());
        if (!isFinite(v) || v < 0.05 || v > 999) continue;
        if (unitAfter(norm.slice(m.index + raw.length))) continue;
        const rounded = Math.round(v * 100) / 100;
        if (out.indexOf(rounded) === -1) out.push(rounded);
      }
      const split = norm.match(/\$\s?(\d{1,3})\s+(\d{2})(?!\d)/);
      if (split) {
        const v = parseInt(split[1], 10) + parseInt(split[2], 10) / 100;
        if (out.indexOf(v) === -1) out.unshift(v);
      }
      return out.slice(0, 3);
    }

    function scanRenderPriceChips(vals) {
      scanPriceBest = vals[0];
      scanPriceChips.innerHTML = '';
      scanPriceWrap.hidden = false;
      vals.forEach((v) => {
        const b = document.createElement('button');
        b.type = 'button';
        b.className = 'chip';
        b.textContent = money(v);
        b.addEventListener('click', async () => {
          const t = scanTarget;
          if (!t) return;
          try {
            await post('/api/shopping/price', { ids: t.ids, price: v });
            Array.from(scanPriceChips.children).forEach((c) => c.classList.remove('on'));
            b.classList.add('on');
            scanPriceSaved = true;
            scanSetPriceMsg('Price saved ✓');
            toast('Price ' + money(v) + ' saved');
          } catch (e) { scanSetPriceMsg('Could not save price'); }
        });
        scanPriceChips.appendChild(b);
      });
    }

    async function scanPriceCycle() {
      scanOcrTimer = 0;
      if (scanSheet.hidden) return;
      if (!scanOcrBusy && scanTarget && scanV.srcObject && scanV.videoWidth) {
        scanOcrBusy = true;
        try {
          const ai = await scanAiCandidates();
          if (ai && ai.length && !scanSheet.hidden) {
            scanOcrRawText = ai[0].raw || '';
            scanRenderPriceChips(ai.map((c) => c.value));
            scanSetPriceMsg('AI read the tag — tap a price to save it to this item');
            return;
          }
          const w = await scanEnsureWorker();
          if (w && !scanSheet.hidden) {
            const url = scanGrab();
            if (url) {
              const { data } = await w.recognize(url, {}, { text: true, blocks: true });
              scanOcrRawText = (data && data.text) || '';
              const vals = scanPriceCandidates(scanOcrRawText);
              if (vals.length) {
                scanRenderPriceChips(vals);
                scanSetPriceMsg('Tap a price to save it to this item');
              } else {
                scanSetPriceMsg('Hold the shelf tag steady…');
              }
            }
          }
        } catch (e) {
          scanSetPriceMsg('Price reader error');
        } finally {
          scanOcrBusy = false;
        }
      }
      if (!scanSheet.hidden) scanOcrTimer = setTimeout(scanPriceCycle, 3000);
    }

    function scanStartPrice() {
      scanPriceBest = null;
      scanPriceSaved = false;
      scanPriceWrap.hidden = true;
      scanPriceChips.innerHTML = '';
      scanSetPriceMsg('Loading price reader… (first time takes a few seconds)');
      toast('Loading price reader…');
      if (!scanOcrTimer) scanOcrTimer = setTimeout(scanPriceCycle, 2500);
    }
    function scanStopPrice() {
      if (scanOcrTimer) { clearTimeout(scanOcrTimer); scanOcrTimer = 0; }
      scanOcrBusy = false;
      scanPriceWrap.hidden = true;
      scanPriceChips.innerHTML = '';
      scanSetPriceMsg('');
    }

    async function startScanCam() {
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        scanSetMsg('No camera here — type the barcode below.');
        return;
      }
      try {
        if (!scanStream) scanStream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' }, audio: false });
      } catch (e) {
        scanSetMsg('Camera unavailable — needs HTTPS.');
        return;
      }
      scanV.srcObject = scanStream;
      await scanV.play().catch(() => {});
      if ('BarcodeDetector' in window) {
        try {
          scanDet = new BarcodeDetector({ formats: ['ean_13', 'ean_8', 'upc_a', 'code_128', 'code_39', 'upc_e'] });
        } catch (e) { scanDet = null; }
      }
      scanSetMsg(`Scanning for ${scanTarget.name}…`);
      scanRaf = requestAnimationFrame(scanLoop);
    }

    async function scanLoop() {
      scanRaf = 0;
      if (scanSheet.hidden) return;
      if (scanBusy || !scanResult.hidden || !scanDet || ++scanFrame % 3 !== 0) { scanRaf = requestAnimationFrame(scanLoop); return; }
      try {
        const codes = await scanDet.detect(scanV);
        if (scanSheet.hidden || scanBusy || !scanResult.hidden) return;
        for (const b of codes) {
          const c = String(b.rawValue).trim();
          if (/^[0-9]{8,14}$/.test(c) && c !== scanLast) { scanLast = c; scanLookup(c); break; }
        }
      } catch (e) { /* transient frame error */ }
      scanRaf = requestAnimationFrame(scanLoop);
    }

    async function scanLookup(code) {
      scanBusy = true;
      scanSetMsg('Checking barcode…');
      try {
        const r = await fetch(`/api/scan/${encodeURIComponent(code)}`);
        const d = await r.json();
        const known = !!(d && d.ok && d.name);
        scanProdName.textContent = known ? d.name : 'Product not on file';
        scanProdCode.textContent = code;
        if (d && d.image) { scanProdImg.src = d.image; scanProdImg.hidden = false; }
        else scanProdImg.hidden = true;
        if (known && nameMatches(scanTarget.name, d.name)) {
          scanMatch.textContent = '✓ looks like ' + scanTarget.name;
          scanMatch.className = 'scan-tag ok';
        } else if (known) {
          scanMatch.textContent = '⚠ different product — double-check';
          scanMatch.className = 'scan-tag warn';
        } else {
          scanMatch.textContent = '⚠ not in product DB';
          scanMatch.className = 'scan-tag warn';
        }
        scanResult.hidden = false;
        try { navigator.vibrate && navigator.vibrate(60); } catch (e) {}
      } catch (e) {
        scanSetMsg('Could not check that barcode — try again.');
      } finally {
        scanBusy = false;
      }
    }

    function openScan(g) {
      scanTarget = { ids: g.ids, name: g.display };
      scanTitle.textContent = 'Scan to tick off';
      scanSub.textContent = g.display;
      scanReset();
      scanSheet.hidden = false;
      scanStartPrice();
      startScanCam();
    }

    function closeScan() {
      scanStopPrice();
      scanStopCam();
      scanTarget = null;
      scanSheet.hidden = true;
      load();
    }

    scanDone.addEventListener('click', async () => {
      const t = scanTarget;
      if (!t) return;
      if (scanPriceBest != null && !scanPriceSaved) {
        try { await post('/api/shopping/price', { ids: t.ids, price: scanPriceBest }); } catch (e) { /* ignore */ }
      }
      try {
        await post('/api/shopping/toggle', { ids: t.ids, checked: true });
        toast(`Got ${t.name} ✓`);
        try { navigator.vibrate && navigator.vibrate(120); } catch (e) {}
      } catch (e) {
        toast('Could not save.');
        return;
      }
      closeScan();
      load();
    });

    scanAgain.addEventListener('click', () => { scanReset(); scanSetMsg(`Scanning for ${scanTarget.name}…`); });
    scanCancel.addEventListener('click', closeScan);
    scanClose.addEventListener('click', closeScan);
    scanSheet.addEventListener('click', (e) => { if (e.target === scanSheet) closeScan(); });

    scanCodeGo.addEventListener('click', () => {
      const c = scanCode.value.trim();
      if (/^[0-9]{8,14}$/.test(c)) scanLookup(c);
      else scanSetMsg('A barcode is 8–14 digits.');
    });
    scanCode.addEventListener('keydown', (e) => { if (e.key === 'Enter') scanCodeGo.click(); });
  }

  /* ================= Manual price ================= */

  const priceSheet = document.getElementById('price-sheet');
  let priceTarget = null;
  let priceQty = 1;

  function updatePriceTot() {
    const tot = document.getElementById('price-total');
    const input = document.getElementById('price-input');
    if (!tot) return;
    const v = parseFloat((input.value || '').replace(/[$,\s]/g, ''));
    if (!isFinite(v) || v < 0) { tot.textContent = ''; return; }
    tot.textContent = `Total ≈ ${money(v * priceQty)}  (${priceQty} × ${money(v)})`;
  }

  function openPriceSheet(g) {
    priceTarget = { ids: g.ids, name: g.display };
    priceQty = (g.parts || []).reduce((s, p) => s + (p.qty || 1), 0);
    document.getElementById('price-title').textContent = 'Single cost';
    document.getElementById('price-sub').textContent =
      `${g.display}  ·  ×${priceQty}${g.total ? '  ·  ' + g.total : ''}`;
    const priceInput = document.getElementById('price-input');
    const total = sumPrice(g.parts);
    const per = total !== null && priceQty > 0 ? total / priceQty : null;
    priceInput.value = per != null && per > 0 ? (Math.round(per * 100) / 100).toString() : '';
    priceInput.placeholder = 'Cost of one item, e.g. 4.00';
    priceSheet.hidden = false;
    priceInput.focus();
    updatePriceTot();
  }

  function closePriceSheet() {
    priceSheet.hidden = true;
    priceTarget = null;
  }

  if (priceSheet) {
    const priceInput = document.getElementById('price-input');
    const priceSave = document.getElementById('price-save');
    document.getElementById('price-save').addEventListener('click', async () => {
      const t = priceTarget;
      if (!t) return;
      const raw = priceInput.value.trim();
      let val = null;
      if (raw) {
        const p = parseFloat(raw.replace(/[$,\s]/g, ''));
        if (!isFinite(p) || p < 0) { toast('Enter a price like 2.50'); return; }
        val = Math.round(p * 100) / 100;
      }
      try {
        await post('/api/shopping/price', { ids: t.ids, price: val });
      } catch (e) { toast('Could not save price.'); return; }
      closePriceSheet();
      load();
    });
    document.getElementById('price-clear').addEventListener('click', async () => {
      const t = priceTarget;
      if (!t) return;
      try {
        await post('/api/shopping/price', { ids: t.ids, price: null });
      } catch (e) { toast('Could not clear price.'); return; }
      closePriceSheet();
      load();
    });
    document.getElementById('price-cancel').addEventListener('click', closePriceSheet);
    document.getElementById('price-x').addEventListener('click', closePriceSheet);
    priceSheet.addEventListener('click', (e) => { if (e.target === priceSheet) closePriceSheet(); });
    priceInput.addEventListener('input', updatePriceTot);
    priceInput.addEventListener('keydown', (e) => { if (e.key === 'Enter') priceSave.click(); });
  }

  load();
}

/* ================= Recipe detail: add selected ingredients ================= */
const addRecipeBtn = document.getElementById('add-recipe');
if (addRecipeBtn) {
  const ingItems = Array.from(document.querySelectorAll('.ing[data-ing]'));
  const addLabel = document.getElementById('add-recipe-label');

  function updateAddLabel() {
    if (!addLabel) return;
    const n = ingItems.filter((li) => li.classList.contains('sel')).length;
    addLabel.textContent = n === 0
      ? 'Nothing selected — tap ingredients'
      : n === ingItems.length
        ? 'Add all to shopping list'
        : `Add ${n} of ${ingItems.length} to shopping list`;
  }

  function toggleIng(li) {
    li.classList.toggle('sel');
    updateAddLabel();
  }

  ingItems.forEach((li) => li.addEventListener('click', (e) => {
    e.stopPropagation();
    toggleIng(li);
  }));
  updateAddLabel();

  addRecipeBtn.addEventListener('click', () => {
    const sel = ingItems
      .filter((li) => li.classList.contains('sel'))
      .map((li) => li.dataset.ing);
    if (!sel.length) {
      toast('Tap ingredients to include at least one.');
      return;
    }
    addRecipeToShopping(addRecipeBtn.dataset.recipe, addRecipeBtn.dataset.title, sel);
  });
}

/* Recipe detail: add this recipe to the meal planner (linked to the recipe). */
const addPlanBtn = document.getElementById('add-to-plan');
if (addPlanBtn) {
  addPlanBtn.addEventListener('click', () => {
    if (addPlanBtn.disabled) return;
    addPlanBtn.disabled = true;
    const payload = { recipe_id: Number(addPlanBtn.dataset.recipe) };
    const selected = Array.from(document.querySelectorAll('.ing[data-ing].sel'))
      .map((li) => li.dataset.ing);
    if (selected.length) payload.ingredients = selected;
    post('/api/meals', payload)
      .then((res) => {
        if (!res || !res.ok) {
          toast((res && res.error) || 'Could not add to meal plan');
          return;
        }
        toast(res.already ? 'Already in your meal plan' : 'Added to your meal plan');
      })
      .catch(() => toast('Failed to add to meal plan. Is the server online?'))
      .finally(() => { addPlanBtn.disabled = false; });
  });
}

/* Recipe detail: show ingredient amounts in the chosen measurement system. */
if (loadSettings().units !== 'metric') {
  const AMT_UNIT_RE = /(fl oz|ml|l|kg|g|oz|lb|pt|qt|cups?|tbsp|tsp)$/i;
  document.querySelectorAll('.ingredients .amt').forEach((s) => {
    const txt = (s.textContent || '').trim();
    const um = txt.match(AMT_UNIT_RE);
    if (!um) return;
    const unit = um[1].toLowerCase();
    let qtyText = txt.slice(0, um.index).trim();
    if (qtyText.endsWith('-')) qtyText = qtyText.slice(0, -1).trim();   // "250 - 300 g" style
    const q = parseQtyText(qtyText);
    if (q == null || !isFinite(q)) return;
    const c = shopConvertQty(q, unit);
    if (!c.u || (c.u === unit && c.q === q)) return;
    s.textContent = `${fmtNumber(c.q)} ${c.u}`;
  });
}

/* ================= Back link (mobile) ================= */
document.querySelectorAll('[data-nav]').forEach((b) => {
  b.addEventListener('click', (e) => {
    e.preventDefault();
    history.length > 1 ? history.back() : (location.href = '/');
  });
});

/* ================= Print ================= */
document.querySelectorAll('[data-print]').forEach((b) => {
  b.addEventListener('click', () => window.print());
});