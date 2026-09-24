/* ================= History: cleared-trip price chart =================
   Loaded on /history alongside app.js, so this must stay a pure IIFE with
   zero column-0 declarations (see test_js_global_name_collisions).
   One compact sparkline per product; tapping/clicking a row expands that
   product's per-trip breakdown (date + price) inline. Dots are green when
   a price was cheaper than the last trip, orange when dearer, grey = first.
   Chips at the top filter the window (All / 1 mo / 3 mo / 6 mo / 1 yr).
*/
(function () {
  'use strict';
  const chart = document.getElementById('hist-chart');
  const prodsEl = document.getElementById('hist-prods');
  const emptyEl = document.getElementById('hist-empty');
  const rangesEl = document.getElementById('hist-ranges');
  if (!prodsEl) return;

  const money = (v) =>
    new Intl.NumberFormat('en-NZ', { style: 'currency', currency: 'NZD' }).format(v || 0);
  const norm = (s) => String(s).trim().toLowerCase().replace(/\s+/g, ' ');
  const localDate = (ts) => {
    if (!ts) return '';
    const d = new Date(String(ts).replace(' ', 'T') + 'Z');
    if (isNaN(d)) return ts;
    return d.toLocaleDateString([], { day: 'numeric', month: 'short', year: 'numeric' });
  };

  // `shorten` (supermarket-name noise → core product description) is defined
  // in app.js (loaded first on every page), so it's shared with the shopping
  // list. Here it's only used for grouping keys and the row label.
  const shortenKey = (name) => norm(shorten(name));
  let allSessions = [];
  let rangeMonths = 1; // default to the last month so a full history isn't overwhelming on load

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
      y: H - PAD - (b.value / maxPrice) * (H - PAD * 2),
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
      c.title = `${p.name} · ${localDate(p.date)} · ${money(p.value)}${p.lbl}`;
      svg.appendChild(c);
    });
    return svg;
  }

  function buildChart(sessions) {
    const perProduct = new Map();
    const allTrips = sessions.slice().reverse(); // oldest -> newest
    allTrips.forEach((s) => {
      (s.items || []).forEach((it) => {
        // Group by product AND container size ("3ltr" etc.) so trips are only
        // compared like-for-like — a 1×3ltr at $5.70 never sits next to a
        // 1×1ltr at $2 in the same row, and 2×3ltr at $8 becomes $4 per 3ltr.
        const key = shortenKey(it.name) + '||' + norm(it.unit || '');
        if (!perProduct.has(key)) perProduct.set(key, []);
        perProduct.get(key).push({ ...it, created_at: s.created_at });
      });
    });

    chart.hidden = false;
    prodsEl.innerHTML = '';
    let drew = false;
    perProduct.forEach((purchases) => {
      const ordered = purchases.slice()
        .sort((a, b) => a.created_at.localeCompare(b.created_at));
      if (!ordered.length) return;
      let maxPrice = 0;
      const values = ordered.map((p) =>
        p.price / Math.max(p.qty || 1, 1));
      const bars = ordered.map((p, i) => {
        const value = values[i];
        const prev = i > 0 ? values[i - 1] : null;
        const lbl = p.unit ? '/' + p.unit : '/unit';
        let cls = 'hist-dot plain';
        if (prev !== null) cls = value < prev ? 'hist-dot down' : 'hist-dot up';
        maxPrice = Math.max(maxPrice, value);
        return { name: p.name, price: p.price, value, lbl, date: p.created_at,
                 qty: p.qty, unit: p.unit, cls };
      });
      drew = true;

      const row = document.createElement('details');
      row.className = 'hist-prod';
      const head = document.createElement('summary');
      head.className = 'hist-prod-head';
      const label = document.createElement('span');
      label.className = 'hist-prod-label';
      label.textContent = shorten(bars[0].name);
      label.title = bars[0].name;
      head.appendChild(label);
      head.appendChild(sparkline({ bars, maxPrice }));
      const right = document.createElement('span');
      right.className = 'hist-prod-right';
      const last = bars[bars.length - 1];
      const price = document.createElement('span');
      price.className = 'hist-prod-price';
      price.textContent = money(last.value) + (last.unit ? ' /' + last.unit : '');
      price.title = 'Latest price per ' + (last.unit || 'item');
      right.appendChild(price);
      const prevValue = bars.length > 1 ? bars[bars.length - 2].value : null;
      if (prevValue !== null && prevValue !== last.value) {
        const delta = document.createElement('span');
        delta.className = 'hist-delta '
          + (last.value < prevValue ? 'down' : 'up');
        delta.textContent = (last.value < prevValue ? '▼ ' : '▲ ')
          + money(Math.abs(last.value - prevValue));
        right.appendChild(delta);
      }
      head.appendChild(right);
      const caret = document.createElement('span');
      caret.className = 'hist-caret';
      caret.textContent = '▾';
      caret.setAttribute('aria-hidden', 'true');
      head.appendChild(caret);
      row.appendChild(head);

      const det = document.createElement('ul');
      det.className = 'hist-det';
      if (bars.length > 1) {
        const first = bars[0];
        const last = bars[bars.length - 1];
        const diff = last.value - first.value;
        const basis = ' per ' + (last.unit || 'item');
        const tr = document.createElement('li');
        tr.className = 'hist-trend ' + (diff < 0 ? 'down' : diff > 0 ? 'up' : 'flat');
        const dt = document.createElement('span');
        dt.className = 'hist-trend-text';
        dt.textContent = diff < 0 ? '▼ down ' + money(Math.abs(diff)) + basis + ' since first bought (' + localDate(first.date) + ')'
          : diff > 0 ? '▲ up ' + money(Math.abs(diff)) + basis + ' since first bought (' + localDate(first.date) + ')'
          : 'No change since first bought (' + localDate(first.date) + ')';
        tr.appendChild(dt);
        det.appendChild(tr);
      }
      bars.forEach((b) => {
        const li = document.createElement('li');
        const qtyTxt = `${b.qty != null ? ' ×' + b.qty : ''}${b.unit ? ' ' + b.unit : ''}`;
        if (qtyTxt.trim()) {
          const qe = document.createElement('span');
          qe.className = 'hist-det-qty';
          qe.textContent = qtyTxt.trim();
          li.appendChild(qe);
        }
        const dt = document.createElement('span');
        dt.className = 'hist-det-date';
        dt.textContent = localDate(b.date);
        li.appendChild(dt);
        const pc = document.createElement('span');
        pc.className = 'hist-det-price '
          + (b.cls === 'hist-dot plain' ? 'plain' : b.cls.split(' ')[1]);
        pc.textContent = money(b.price);
        if (b.value !== b.price) {
          const pu = document.createElement('span');
          pu.className = 'hist-det-unit';
          pu.textContent = money(b.value) + (b.lbl || '/' + (b.unit || 'unit'));
          li.appendChild(pu);
        }
        li.appendChild(pc);
        det.appendChild(li);
      });
      row.appendChild(det);
      prodsEl.appendChild(row);
    });
    return drew;
  }

  function render() {
    const cutoff = rangeMonths == null ? null
      : new Date(Date.now() - rangeMonths * 30.44 * 24 * 60 * 60 * 1000).toISOString();
    const sessions = cutoff ? allSessions.filter((s) =>
      String(s.created_at).replace(' ', 'T').replace(/Z?$/, 'Z') >= cutoff)
      : allSessions.slice();
    const drew = buildChart(sessions);
    if (drew) {
      chart.hidden = false;
      emptyEl.hidden = true;
      return;
    }
    chart.hidden = true;
    emptyEl.hidden = false;
    if (!allSessions.length) {
      emptyEl.textContent = 'No history yet — clear the shopping list and priced items will show up here.';
    } else if (!sessions.length) {
      emptyEl.textContent = 'No priced trips in the selected period.';
    } else {
      emptyEl.textContent = 'No priced items found.';
    }
  }

  if (rangesEl) {
    rangesEl.addEventListener('click', (e) => {
      const btn = e.target.closest('button[data-months]');
      if (!btn) return;
      rangeMonths = btn.dataset.months === '' ? null : Number(btn.dataset.months);
      rangesEl.querySelectorAll('button[data-months]').forEach((b) =>
        b.classList.toggle('on', b === btn));
      render();
    });
  }

  const clearBtn = document.getElementById('hist-clear');
  if (clearBtn) {
    clearBtn.addEventListener('click', () => {
      if (!modalConfirm) return;
      modalConfirm(
        'Delete ALL price history? Every recorded trip and price is permanently removed — this cannot be undone.',
        (yes) => {
          if (!yes) return;
          fetch('/api/history/clear', { method: 'POST' })
            .then((r) => r.json())
            .then(() => {
              allSessions = [];
              render();
              toast('Price history cleared.');
            })
            .catch(() => toast('Could not clear history — check connection.'));
        }
      );
    });
  }

  fetch('/api/history')
    .then((r) => r.json())
    .then((sessions) => {
      allSessions = sessions || [];
      render();
    })
    .catch(() => {
      chart.hidden = true;
      emptyEl.textContent = 'Could not reach the server.';
      emptyEl.hidden = false;
    });
})();