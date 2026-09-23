/* ================= History: cleared-trip price chart =================
   Loaded on /history alongside app.js, so this must stay a pure IIFE with
   zero column-0 declarations (see test_js_global_name_collisions).
   One bar per product purchase: light orange when the price went UP vs the
   previous trip's price for that product, green when DOWN or the same.
*/
(function () {
  'use strict';
  const chart = document.getElementById('hist-chart');
  const prodsEl = document.getElementById('hist-prods');
  const sessionsEl = document.getElementById('hist-sessions');
  const emptyEl = document.getElementById('hist-empty');
  if (!prodsEl || !sessionsEl) return;

  const money = (v) =>
    new Intl.NumberFormat('en-NZ', { style: 'currency', currency: 'NZD' }).format(v || 0);
  const norm = (s) => String(s).trim().toLowerCase().replace(/\s+/g, ' ');
  const localDate = (ts) => {
    if (!ts) return '';
    const d = new Date(String(ts).replace(' ', 'T') + 'Z');
    if (isNaN(d)) return ts;
    return d.toLocaleDateString([], { day: 'numeric', month: 'short', year: 'numeric' });
  };

  function buildChart(sessions) {
    const perProduct = new Map();
    const allTrips = sessions.slice().reverse(); // oldest -> newest
    allTrips.forEach((s) => {
      (s.items || []).forEach((it) => {
        const key = norm(it.name);
        if (!perProduct.has(key)) perProduct.set(key, []);
        perProduct.get(key).push({ ...it, created_at: s.created_at, session: s.id });
      });
    });

    let maxPrice = 0;
    const rows = [];
    perProduct.forEach((purchases, key) => {
      const ordered = purchases.sort((a, b) => a.created_at.localeCompare(b.created_at));
      ordered.forEach((p, i) => {
        const prev = i > 0 ? ordered[i - 1].price : null;
        let cls = 'hist-bar plain';
        if (prev !== null) cls = p.price < prev ? 'hist-bar down' : 'hist-bar up';
        maxPrice = Math.max(maxPrice, p.price);
        rows.push({ key, name: purchases[0].name, price: p.price, date: p.created_at, cls });
      });
    });

    if (!rows.length) return false;

    // One row per product so each product's price trend sits together.
    const byName = new Map();
    rows.forEach((r) => {
      if (!byName.has(r.key)) byName.set(r.key, []);
      byName.get(r.key).push(r);
    });
    chart.hidden = false;
    prodsEl.innerHTML = '';
    byName.forEach((bars, key) => {
      const name = bars[0].name;
      const block = document.createElement('div');
      block.className = 'hist-prod';
      const label = document.createElement('div');
      label.className = 'hist-prod-label';
      label.textContent = name;
      block.appendChild(label);
      const track = document.createElement('div');
      track.className = 'hist-track';
      bars.forEach((r) => {
        const bar = document.createElement('div');
        bar.className = r.cls;
        const pct = maxPrice > 0 ? Math.max(4, Math.round((r.price / maxPrice) * 100)) : 4;
        bar.style.height = pct + '%';
        bar.title = `${name} · ${localDate(r.date)} · ${money(r.price)}`;
        track.appendChild(bar);
        const cap = document.createElement('span');
        cap.className = 'hist-cap';
        cap.textContent = money(r.price);
        bar.appendChild(cap);
        const dt = document.createElement('span');
        dt.className = 'hist-date';
        dt.textContent = localDate(r.date);
        bar.appendChild(dt);
      });
      block.appendChild(track);
      prodsEl.appendChild(block);
    });
    return true;
  }

  function buildSessions(sessions) {
    sessionsEl.innerHTML = '';
    sessions.forEach((s) => {
      const li = document.createElement('li');
      li.className = 'hist-session';
      const head = document.createElement('div');
      head.className = 'hist-sess-head';
      const dt = document.createElement('span');
      dt.className = 'hist-sess-date';
      dt.textContent = localDate(s.created_at);
      head.appendChild(dt);
      const total = document.createElement('span');
      total.className = 'hist-sess-total';
      total.textContent = money(s.total);
      head.appendChild(total);
      li.appendChild(head);
      (s.items || []).forEach((it) => {
        const row = document.createElement('div');
        row.className = 'hist-item';
        const nm = document.createElement('span');
        nm.className = 'hist-item-name';
        nm.textContent = `${it.name}${it.qty != null ? ` ×${it.qty}` : ''}${it.unit ? ' ' + it.unit : ''}`;
        row.appendChild(nm);
        const pc = document.createElement('span');
        pc.className = 'hist-item-price';
        pc.textContent = money(it.price);
        row.appendChild(pc);
        li.appendChild(row);
      });
      sessionsEl.appendChild(li);
    });
    sessionsEl.hidden = false;
  }

  fetch('/api/history')
    .then((r) => r.json())
    .then((sessions) => {
      const drew = buildChart(sessions);
      if (sessions.length) buildSessions(sessions);
      if (!drew) {
        chart.hidden = true;
        emptyEl.hidden = false;
      }
    })
    .catch(() => {
      chart.hidden = true;
      sessionsEl.hidden = true;
      emptyEl.textContent = 'Could not reach the server.';
      emptyEl.hidden = false;
    });
})();