/* ================= Options: supermarket layouts =================
   Edits the per-device `shop_stores` localStorage blob that app.js
   reads on the shopping list. Each store is just an ordering of the
   standard category names. Functions use an `opt` prefix so they never
   collide with app.js globals (app.js loads on this page too).
*/
(function () {
  'use strict';
  const root = document.getElementById('store-list');
  const addBtn = document.getElementById('add-store');
  if (!root) return;

  const CAT_EMOJI = {
    'Produce': '🧅', 'Eggs & bread': '🌾', 'Meat & Poultry': '🥩', 'Dairy': '🥛',
    'Seafood': '🐟', 'Deli & Chilled': '🥓', 'Frozen': '❄️', 'Canned': '🥫',
    'Dry goods': '🍚', 'Pantry': '🛒', 'Drinks': '🥤', 'Household': '🧴',
    'Laundry': '🧺', 'Other': '🧂',
  };
  const DEFAULT_ORDER = ['Produce', 'Eggs & bread', 'Meat & Poultry', 'Dairy',
                         'Seafood', 'Deli & Chilled', 'Frozen', 'Canned',
                         'Dry goods', 'Pantry', 'Drinks', 'Household', 'Laundry',
                         'Other'];

  const KEY = 'shop_stores';

  function optLoad() {
    try {
      const raw = localStorage.getItem(KEY);
      const d = raw ? JSON.parse(raw) : null;
      if (d && Array.isArray(d.stores) && d.stores.length && typeof d.active === 'string') {
        if (!d.stores.some((s) => s.id === d.active)) d.active = d.stores[0].id;
        d.stores.forEach((s) => {
          if (!Array.isArray(s.order)) s.order = [];
          DEFAULT_ORDER.forEach((c) => { if (!s.order.includes(c)) s.order.push(c); });
        });
        return d;
      }
    } catch (_) {}
    return { active: 'default', stores: [{ id: 'default', name: 'My usual', order: DEFAULT_ORDER.slice() }] };
  }

  function optSave(d) {
    try { localStorage.setItem(KEY, JSON.stringify(d)); }
    catch (_) {}
  }

  function optCatName(cat) {
    return `${CAT_EMOJI[cat] || '🏷️'} ${cat}`;
  }

  /* One store card: drag handle, editable name, move-up/down buttons,
     per-category ▲/▼ aisle arrows, set-active toggle, delete. */
  function optCard(d, store, idx) {
    const card = el('div', 'store-card' + (store.id === d.active ? ' on' : ''));
    card.dataset.id = store.id;

    const head = el('div', 'store-head');
    const grip = el('span', 'store-grip', '⋮⋮');
    grip.title = 'Drag to reorder stores';
    const name = el('input', 'store-name');
    name.type = 'text';
    name.value = store.name;
    name.maxLength = 30;
    // Renders a StoreSwitcher label as the active one on the shopping list
    name.addEventListener('change', () => {
      store.name = name.value.trim() || 'Unnamed store';
      optSave(d);
      optRender(d);
    });

    const use = el('button', 'btn btn-sm' + (store.id === d.active ? ' btn-primary' : ' btn-ghost'), '✓ Use');
    use.title = 'Make this the active store (top of the shopping list)';
    use.addEventListener('click', () => {
      d.active = store.id;
      optSave(d);
      optRender(d);
    });

    const del = el('button', 'btn btn-sm btn-danger', '✕');
    del.title = 'Remove this store';
    del.addEventListener('click', () => {
      if (d.stores.length <= 1) { toast('Need at least one store'); return; }
      const msg = `Remove “${store.name}”?`;
      if (!confirm(msg)) return;
      d.stores = d.stores.filter((s) => s.id !== store.id);
      if (d.active === store.id) d.active = d.stores[0].id;
      optSave(d);
      optRender(d);
    });

    head.appendChild(grip);
    head.appendChild(name);
    head.appendChild(use);
    head.appendChild(del);
    card.appendChild(head);

    const top = el('button', 'store-move store-row-btn', '▲');
    top.addEventListener('click', () => { optShiftStore(d, idx, -1); });
    const bottom = el('button', 'store-move store-row-btn', '▼');
    bottom.addEventListener('click', () => { optShiftStore(d, idx, 1); });

    const aisles = el('div', 'store-aisles');
    (store.order || DEFAULT_ORDER).forEach((cat) => {
      const row = el('div', 'aisle-row');
      const up = el('button', 'store-row-btn', '▲');
      up.addEventListener('click', () => optShiftCat(d, store, cat, -1));
      const dn = el('button', 'store-row-btn', '▼');
      dn.addEventListener('click', () => optShiftCat(d, store, cat, 1));
      const lbl = el('span', 'aisle-name', optCatName(cat));
      row.appendChild(up); row.appendChild(dn); row.appendChild(lbl);
      aisles.appendChild(row);
    });
    card.appendChild(aisles);

    return card;
  }

  function optShiftStore(d, idx, dir) {
    const j = idx + dir;
    if (j < 0 || j >= d.stores.length) return;
    const tmp = d.stores[idx];
    d.stores[idx] = d.stores[j];
    d.stores[j] = tmp;
    optSave(d);
    optRender(d);
  }

  function optShiftCat(d, store, cat, dir) {
    const arr = store.order || DEFAULT_ORDER.slice();
    const i = arr.indexOf(cat);
    const j = i + dir;
    if (i < 0 || j < 0 || j >= arr.length) return;
    const tmp = arr[i];
    arr[i] = arr[j];
    arr[j] = tmp;
    store.order = arr;
    optSave(d);
    optRender(d);
  }

  function optRender(d) {
    root.innerHTML = '';
    d.stores.forEach((s, i) => root.appendChild(optCard(d, s, i)));
    optWireDrag(d, root);
  }

/* Pointer-based drag to reorder store cards (touch-friendly; the
   touch-action:none must be permanent, not added mid-gesture). */
  function optWireDrag(d, container) {
    let drag = null;

    container.querySelectorAll('.store-card').forEach((card) => {
      const grip = card.querySelector('.store-grip');
      grip.addEventListener('pointerdown', (e) => {
        if (drag) return;
        drag = { card, pid: e.pointerId, startY: e.clientY, startTop: card.offsetTop, moved: false };
        card.classList.add('dragging');
        grip.setPointerCapture(e.pointerId);
        e.preventDefault();
      });
    });

    container.addEventListener('pointermove', (e) => {
      if (!drag) return;
      const dy = e.clientY - drag.startY;
      if (!drag.moved && Math.abs(dy) > 4) {
        drag.moved = true;
        drag.card.style.transform = `translateY(${dy}px)`;
      } else if (drag.moved) {
        drag.card.style.transform = `translateY(${dy}px)`;
        optDragPlace(container, drag.card, e.clientY);
      }
    });

    function end(e) {
      if (!drag || e.pointerId !== drag.pid) return;
      const card = drag.card;
      card.classList.remove('dragging');
      card.style.transform = '';
      const order = [...container.querySelectorAll('.store-card')].map((c) => c.dataset.id);
      const byId = new Map(d.stores.map((s) => [s.id, s]));
      d.stores = order.map((id) => byId.get(id)).filter(Boolean);
      optSave(d);
      drag = null;
      optRender(d);
    }
    container.addEventListener('pointerup', end);
    container.addEventListener('pointercancel', end);

    function optDragPlace(parent, card, y) {
      const others = [...parent.querySelectorAll('.store-card')].filter((c) => c !== card);
      for (const c of others) {
        const r = c.getBoundingClientRect();
        if (y < r.top + r.height / 2) {
          if (parent.insertBefore(card, c) === c) { /* moved */ }
          return;
        }
      }
      parent.appendChild(card);
    }
  }

  /* Initial render */
  let data = optLoad();
  optRender(data);

  addBtn.addEventListener('click', () => {
    const name = 'Supermarket ' + (data.stores.length + 1);
    data.stores.push({ id: 'store-' + Date.now(), name, order: DEFAULT_ORDER.slice() });
    optSave(data);
    optRender(data);
  });
})();