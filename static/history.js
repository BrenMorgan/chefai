/* ================= History: cleared-trip price chart =================
   Loaded on /history alongside app.js, so this must stay a pure IIFE with
   zero column-0 declarations (see test_js_global_name_collisions).
   One compact sparkline per product: the price trend across trips stays
   readable however many trips accumulate (a bar-per-purchase layout with
   captions overlapped after just a couple of trips). Dots are green when a
   price was cheaper than the last trip, orange when dearer, grey for first.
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

  function sparkline(row) {
    const NS = 'http://www.w3.org/2000/svg';
    const W = 120, H = 40, PAD = 4;
    const n = row.bars.length;
    const maxPrice = row.maxPrice || 1;
    const svg = document.createElementNS(NS, 'svg');
    svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
    svg.setAttribute('preserveAspectRatio', 'none');
    svg.classList.add('hist-spark');
    const pts = row.bars.map((b, i) => ({
      x: n > 1 ? PAD + (i * (W - PAD * 2)) / (n - 1) : W / 2,
      y: H - PAD - (b.price / maxPrice) * (H - PAD * 2),
      ...b,
    }));
    if (n > 1) {
      const line = document.createElementNS(NS, 'polyline');
      line.setAttribute('points',
        pts.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' '));
      line.classList.add('hist-spark-line');
      svg.appendChild(line);
    }
    pts.forEach((p) => {
      const c = document.createElementNS(NS, 'circle');
      c.setAttribute('cx', p.x.toFixed(1));
      c.setAttribute('cy', p.y.toFixed(1));
      c.setAttribute('r', 3);
      c.classList.add(...p.cls.split(' '));
      c.title = `${p.name} · ${localDate(p.date)} · ${money(p.price)}`;
      svg.appendChild(c);
    });
    return svg;
  }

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

    chart.hidden = false;
    prodsEl.innerHTML = '';
    let drew = false;
    perProduct.forEach((purchases, key) => {
      const ordered = purchases.slice()
        .sort((a, b) => a.created_at.localeCompare(b.created_at));
      let maxPrice = 0;
      const bars = ordered.map((p, i) => {
        const prev = i > 0 ? ordered[i - 1].price : null;
        let cls = 'hist-dot plain';
        if (prev !== null) cls = p.price < prev ? 'hist-dot down' : 'hist-dot up';
        maxPrice = Math.max(maxPrice, p.price);
        return { name: p.name, price: p.price, date: p.created_at, cls };
      });
      if (!bars.length) return;
      drew = true;
      const block = document.createElement('div');
      block.className = 'hist-prod';
      const label = document.createElement('div');
      label.className = 'hist-prod-label';
      label.textContent = bars[0].name;
      label.title = bars[0].name;
      block.appendChild(label);
      block.appendChild(sparkline({ bars, maxPrice }));
      const last = bars[bars.length - 1];
      const prevPrice = bars.length > 1 ? bars[bars.length - 2].price : null;
      const right = document.createElement('div');
      right.className = 'hist-prod-right';
      const price = document.createElement('div');
      price.className = 'hist-prod-price';
      price.textContent = money(last.price);
      right.appendChild(price);
      if (prevPrice !== null && prevPrice !== last.price) {
        const delta = document.createElement('div');
        delta.className = 'hist-delta ' + (last.price < prevPrice ? 'down' : 'up');
        delta.textContent = (last.price < prevPrice ? '▼ ' : '▲ ')
          + money(Math.abs(last.price - prevPrice));
        right.appendChild(delta);
      }
      block.appendChild(right);
      prodsEl.appendChild(block);
    });
    return drew;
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