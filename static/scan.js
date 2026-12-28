/* Scan & price-OCR for the trolley flow. Barcodes via the shared
   ChefaiBarcode helper (self-hosted ZXing fallback, works on phones);
   price text on-device via Tesseract.js WASM. When the server has a
   VISION_API_KEY configured, price reads go through the server's /api/ocr/vision
   (Gemini) first and fall back to Tesseract — so a shelf-tag crop is uploaded
   only in that AI mode. Otherwise nothing leaves the phone. */

const scanNzd = new Intl.NumberFormat('en-NZ', { style: 'currency', currency: 'NZD' });
const scanMoney = (v) => scanNzd.format(v);

const $ = (id) => document.getElementById(id);
const video = $('camera'), frame = $('frame'), statusEl = $('scan-status');
const startBtn = $('start-scan'), ocrStatus = $('ocr-status');
const prodCard = $('prod-card'), prodImg = $('prod-img'), prodName = $('prod-name'),
      prodBrand = $('prod-brand'), prodCode = $('prod-code');
const priceInput = $('p-price'), qtyInput = $('p-qty'), chipsEl = $('price-chips');
const readPriceBtn = $('read-price'), trolleyAdd = $('trolley-add');
const pNameWrap = document.getElementById('p-name-wrap'), pName = document.getElementById('p-name');
const ocrDbg = document.getElementById('ocr-dbg');

let stream = null, detector = null, worker = null, lastCode = null;
let current = { code: null, name: '', brand: '', image: '', added: 0 };
let ocrBusy = false, lookedUpAt = 0;
let lastRawOcrText = '', lastRawOcrChips = [];

function reportBadOcr(page, target, raw, chips) {
  const body = { page, target, raw: String(raw || '').slice(0, 500), chips: (chips || []).slice(0, 5) };
  return fetch('/api/ocr/report', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  }).catch(() => null);
}

function unobtrusiveReportBtn(container) {
  const b = document.createElement('button');
  b.type = 'button';
  b.className = 'link-btn';
  b.textContent = '📤 report';
  b.title = 'Send raw OCR text + parsed prices to Ben (text only — no photo ever leaves this phone)';
  b.addEventListener('click', async () => {
    const raw = lastRawOcrText, chips = lastRawOcrChips;
    if (!raw && !chips.length) { toast('Nothing OCRed yet…'); return; }
    const body = { page: 'scan', target: current.name, raw, chips };
    try { await reportBadOcr('scan', body.target, raw, chips); toast('Reported — thanks 👍'); }
    catch (e) { toast('Could not report'); }
  });
  if (container) container.appendChild(b);
  return b;
}
let rawOcrText = '', ocrRawChips = [];
let lastOcrRawText = '', lastOcrCands = [];

function setStatus(msg) { statusEl.textContent = msg; }
function toast(msg) {
  let t = document.getElementById('toast');
  if (!t) { t = document.createElement('div'); t.className = 'toast'; t.id = 'toast'; document.body.appendChild(t); }
  t.textContent = msg; requestAnimationFrame(() => t.classList.add('show'));
  setTimeout(() => t.classList.remove('show'), 2200);
}
function buzz(ms) { try { navigator.vibrate && navigator.vibrate(ms); } catch (e) {} }

/* ---------------- camera + barcode detection ---------------- */

async function startCamera() {
  if (stream) return;
  startBtn.disabled = true;
  setStatus('Opening camera…');
  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    startBtn.disabled = false;
    setStatus('This browser cannot access the camera — open the page in Chrome or Brave over HTTPS.');
    return;
  }
  try {
    stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' }, audio: false });
  } catch (e) {
    startBtn.disabled = false;
    const name = e && e.name;
    if (name === 'NotAllowedError') setStatus('Camera permission blocked — allow camera access for this site in your browser, then try again.');
    else if (name === 'NotFoundError') setStatus('No camera found on this device.');
    else setStatus('Camera unavailable — needs HTTPS and camera permission.');
    return;
  }
  video.srcObject = stream;
  await video.play().catch(() => {});
  startBtn.textContent = '📷 Camera on';
  setStatus('Scanning… point at a shelf-price tag or a barcode.');
  readPriceBtn.disabled = false;
  ensureWorker();
  schedulePrice();
  tick();
  if (window.ChefaiBarcode) {
    window.ChefaiBarcode.prepare().then((scanner) => {
      detector = scanner;
    }).catch(() => {
      detector = null;
      setStatus('Barcode scanner failed to load — price tags are still auto-read.');
    });
  } else {
    detector = null;
    setStatus('Barcode scanner unavailable — price tags are still auto-read.');
  }
}

let priceTimer = 0, ocrStartTs = 0, ocrCycles = 0;
function schedulePrice() {
  if (!video.srcObject || (document.hidden && 'hidden' in document)) return;
  clearTimeout(priceTimer);
  priceTimer = setTimeout(() => {
    priceTimer = 0;
    if (!video.srcObject) return;
    if (ocrBusy && ocrStartTs && performance.now() - ocrStartTs > 20000) {
      if (ocrDbg) ocrDbg.textContent = 'OCR hung (' + Math.round(performance.now() - ocrStartTs) + 'ms) — rebuilding engine…';
      try { if (worker && worker.terminate) worker.terminate(); } catch (e) { /* ignore */ }
      worker = null;
      ocrBusy = false;
      ensureWorker();
    }
    readPrice(true);
    schedulePrice();
  }, 2500);
}

let lastDetectAt = 0, detectBusy = false;
function tick() {
  if (!video.srcObject) return;
  if (detector && !detectBusy && Date.now() - lastDetectAt >= 180) {
    lastDetectAt = Date.now();
    detectLoop();
  }
  requestAnimationFrame(tick);
}

async function detectLoop() {
  if (detectBusy || ocrBusy || !prodCard.hidden || !detector) return;
  detectBusy = true;
  try {
    const barcodes = await detector.detect(video);
    if (ocrBusy || !prodCard.hidden) return;
    for (const b of (barcodes || [])) {
      const code = String(b.rawValue).trim();
      if (/^[0-9]{8,14}$/.test(code) && code !== lastCode) {
        lastCode = code;
        lookupBarcode(code);
        return;
      }
    }
  } catch (e) {
    /* transient frame error — ignore */
  } finally {
    detectBusy = false;
  }
}

async function lookupBarcode(code) {
  setStatus(`Looking up ${code}…`);
  buzz(40);
  try {
    const r = await fetch(`/api/scan/${encodeURIComponent(code)}`);
    const d = await r.json();
    if (!d.ok) throw new Error(d.error);
    showProduct(d);
  } catch (e) {
    setStatus('Not found in the product database.');
    showProduct({ barcode: code, name: '', brand: '', image: '', last_price: null, cached: false });
  }
}

function applyNameInput() {
  const show = !(current.name || current.code);
  if (pNameWrap) pNameWrap.hidden = !show;
  if (!show && pName) pName.value = '';
}

function showProduct(d) {
  lastCode = d.barcode;
  current.code = d.barcode || null;
  current.name = d.name || '';
  current.brand = d.brand || '';
  current.image = d.image || '';
  prodCard.hidden = false;
  prodName.textContent = d.name || `Item ${d.barcode}`;
  prodBrand.textContent = d.brand || '';
  prodCode.textContent = d.barcode + (d.cached ? ' · known' : ' · new');
  if (d.image) { prodImg.src = d.image; prodImg.hidden = false; }
  else prodImg.hidden = true;
  priceInput.value = d.last_price != null ? d.last_price.toFixed(2) : '';
  chipsEl.hidden = true; chipsEl.innerHTML = '';
  qtyInput.value = 1;
  applyNameInput();
  priceInput.focus();
  setStatus('Confirm or read the price, then add to trolley.');
}

/* ---------------- price OCR ---------------- */

function grabFrame() {
  const sw = video.videoWidth, sh = video.videoHeight;
  if (!sw || !sh) return null;
  const cw = Math.round(sw * 0.9), ch = Math.round(sh * 0.66);
  const sx = Math.round((sw - cw) / 2), sy = Math.round(sh * 0.17);
  const scale = Math.min(1.8, 1400 / cw);
  const w = Math.round(cw * scale), h = Math.round(ch * scale);
  frame.width = w; frame.height = h;
  const ctx = frame.getContext('2d', { willReadFrequently: true });
  ctx.drawImage(video, sx, sy, cw, ch, 0, 0, w, h);
  const img = ctx.getImageData(0, 0, w, h);
  const px = img.data;
  for (let i = 0; i < px.length; i += 4) {
    const l = 0.299 * px[i] + 0.587 * px[i + 1] + 0.114 * px[i + 2];
    const v = l > 130 ? 255 : 0;
    px[i] = px[i + 1] = px[i + 2] = v;
  }
  return { ctx, img };
}

function grabColorFrameUrl() {
  const sw = video.videoWidth, sh = video.videoHeight;
  if (!sw || !sh) return null;
  const cw = Math.round(sw * 0.9), ch = Math.round(sh * 0.66);
  const sx = Math.round((sw - cw) / 2), sy = Math.round(sh * 0.17);
  const scale = Math.min(1.8, 1400 / cw);
  const w = Math.round(cw * scale), h = Math.round(ch * scale);
  const cv = document.createElement('canvas');
  cv.width = w; cv.height = h;
  const ctx = cv.getContext('2d', { willReadFrequently: true });
  ctx.drawImage(video, sx, sy, cw, ch, 0, 0, w, h);
  return cv.toDataURL('image/jpeg', 0.9);
}

let aiCooldownUntil = 0;
async function aiPriceCandidates() {
  if (Date.now() < aiCooldownUntil) return null;
  const url = grabColorFrameUrl();
  if (!url) return null;
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), 8000);
  try {
    const r = await fetch('/api/ocr/vision', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ image: url, hint: (current && current.name) || '' }),
      signal: ctl.signal,
    });
    if (!r.ok) { aiCooldownUntil = Date.now() + 60000; return null; }
    const d = await r.json();
    if (!d || !d.ok) { aiCooldownUntil = Date.now() + 60000; return null; }
    if (!d.result || d.result.price == null) return null;
    const conf = Math.max(0, Math.min(10, (d.result.confidence || 0) * 10));
    return [{ value: d.result.price, strength: 100, conf, raw: d.result.raw || '' }];
  } catch (e) {
    aiCooldownUntil = Date.now() + 60000;
    return null;
  } finally {
    clearTimeout(timer);
  }
}

function finishPrice(auto, cands) {
  renderChips(cands);
  if (!prodCard.hidden && priceInput.value.trim() !== '') {
    setStatus('Tap a chip to change the price.');
    return;
  }
  const c0conf = (cands[0] && cands[0].conf) || 0;
  if (c0conf < 4.5) {
    reportBadOcr('scan', (current && current.name) || '', lastRawOcrText, lastRawOcrChips);
    setStatus('Low-confidence price read (' + c0conf + '/10) — tap a chip to confirm, rather than trust a shaky 0/3 read.');
    return;
  }
  const c0c = cands[0].conf || 0;
  if (c0c < 4.5) {
    setStatus('Low-confidence price read (' + c0c.toFixed(1) + '/10) — tap the right chip to set it, so a 0/3 lookalike can\'t slip in.');
    return;
  }
  priceInput.value = cands[0].value.toFixed(2);
  if (prodCard.hidden) {
    current.code = null;
    current.name = '';
    current.brand = '';
    current.image = '';
    prodCard.hidden = false;
    prodName.textContent = 'At-shelf item';
    prodBrand.textContent = '';
    prodCode.textContent = 'No barcode — name it below';
    prodImg.hidden = true;
    qtyInput.value = 1;
    applyNameInput();
    setStatus('Price read — name the item, then Add to trolley.');
  } else {
    setStatus('Price read — tap a chip or choose Add to trolley.');
  }
}

async function ensureWorker() {
  if (worker) { return worker; }
  ocrStatus.textContent = 'Loading OCR engine… (one-time download)';
  if (ocrDbg) ocrDbg.textContent = 'OCR: loading engine…';
  const T = window.Tesseract;
  if (!T) { ocrStatus.textContent = 'OCR engine not loaded.'; if (ocrDbg) ocrDbg.textContent = 'OCR: tesseract.js missing'; return null; }
  const t0 = performance.now();
  try {
    worker = await T.createWorker('eng', 1, {
      workerPath: '/static/vendor/worker.min.js',
      corePath: '/static/vendor/',
      langPath: '/static/vendor/tessdata',
      gzip: true,
    });
    ocrStatus.textContent = 'OCR ready (' + Math.round(performance.now() - t0) + 'ms)';
    if (ocrDbg) ocrDbg.textContent = 'OCR: engine ready (' + Math.round(performance.now() - t0) + 'ms)';
  } catch (e) {
    worker = null;
    ocrStatus.textContent = 'OCR engine failed to load — price reading unavailable.';
    if (ocrDbg) ocrDbg.textContent = 'OCR: load error ' + (e && e.message || e);
  }
  return worker;
}

async function readPrice(auto) {
  if (ocrBusy) return;
  if (!video.srcObject) { setStatus('Start the camera first.'); return; }
  if (auto && !prodCard.hidden && priceInput.value.trim() !== '') {
    setStatus('Tap a chip to change the price.');
    return;
  }
  ocrBusy = true;
  ocrStartTs = performance.now();
  try {
    if (!auto) readPriceBtn.textContent = 'Reading tag…';
    setStatus('Reading the price tag…');

    const aiCands = await aiPriceCandidates();
    if (aiCands && aiCands.length) {
      lastRawOcrText = (aiCands[0].raw || '').replace(/\s+/g, ' ').trim();
      lastRawOcrChips = aiCands.map((c) => c.value);
      const dt = Math.round(performance.now() - ocrStartTs);
      if (ocrDbg) ocrDbg.textContent = 'AI #' + (++ocrCycles) + ' ' + dt + 'ms "' + lastRawOcrText.slice(0, 40) + '" → ' + aiCands.length + ' price(s)';
      finishPrice(auto, aiCands);
      return;
    }

    const w = await ensureWorker();
    if (!w) { setStatus('OCR unavailable.'); return; }
    const got = grabFrame();
    if (!got) return;
    const { data } = await w.recognize(frame.toDataURL('image/png'), {}, { text: true, blocks: true });
    const dt = Math.round(performance.now() - ocrStartTs);
      const short = (data.text || '').replace(/\s+/g, ' ').trim();
      lastRawOcrText = short;
      lastRawOcrChips = [];
      const cands = pickCandidates(data);
      lastRawOcrChips = cands.map((c) => c.value);
    if (ocrDbg) ocrDbg.textContent = 'OCR #' + (++ocrCycles) + ' ' + dt + 'ms "' + (short.slice(0, 40) || (data && data.blocks ? '∅ no text' : '∅ no blocks')) + '" → ' + cands.length + ' price(s)';
    if (!cands.length) {
      chipsEl.hidden = true;
      if (prodCard.hidden) {
        setStatus(auto ? 'Hold the shelf tag steady in frame…' : 'Could not read the price — enter it manually (it is remembered next time).');
      }
      return;
    }
    finishPrice(auto, cands);
  } catch (e) {
    if (ocrDbg) ocrDbg.textContent = 'OCR error: ' + (e && e.message || e);
  } finally {
    ocrBusy = false;
    ocrStartTs = 0;
    if (!auto) readPriceBtn.textContent = '📄 Read tag price';
  }
}

function renderChips(cands) {
  chipsEl.innerHTML = '';
  chipsEl.hidden = false;
  cands.forEach((c) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'chip';
    b.textContent = scanMoney(c.value);
    b.addEventListener('click', () => { priceInput.value = c.value.toFixed(2); });
    chipsEl.appendChild(b);
  });
}

function pickCandidates(data) {
  const rows = [];
  const lines = [];
  const blocks = (data && data.blocks) || [];
  for (const b of blocks) {
    for (const p of b.paragraphs || []) {
      for (const l of p.lines || []) {
        if (l && l.text) lines.push(l);
      }
    }
  }
  if (!lines.length && data && data.text) lines.push({ text: data.text });
  const unitAfter = (s) => /^\s*(%|\/|per\b|kg\b|g\b|ml\b|l\b|ea\b|each\b|unit\b|pk\b|pack\b|for\b|off\b|save\b|was\b|now\b)/i.test(s);
  const re = /\$\s?(\d{1,4}(?:\.\d{1,2})?)|(\d{1,4}\.\d{2})/g;
  for (const line of lines) {
    const t = (line.text || '').trim()
      .replace(/(?<=\d)\s*[|Il]\s*(?=\d)/g, '.')
      .replace(/(\d),(\d{2})(?!\d)/g, '$1.$2');
    const height = (line.bbox && (line.bbox.height || line.bbox.y1 - line.bbox.y0)) || 40;
    const conf = (line.confidence || 0) / 10;
    let m;
    re.lastIndex = 0;
    while ((m = re.exec(t))) {
      const raw = m[0];
      const val = parseFloat(raw.replace('$', '').trim());
      if (!isFinite(val) || val < 0.05 || val > 999) continue;
      let strength = height + (raw.includes('$') ? 40 : 0) + conf;
      if (unitAfter(t.slice(m.index + raw.length))) strength -= 80;
      rows.push({ value: Math.round(val * 100) / 100, strength, conf });
    }
    const split = t.match(/\$\s?(\d{1,3})\s+(\d{2})(?!\d)/);
    if (split) rows.push({ value: parseInt(split[1], 10) + parseInt(split[2], 10) / 100, strength: height + 45 + conf, conf });
  }
  const seen = new Map();
  rows.forEach((r) => {
    const k = r.value.toFixed(2);
    if (!seen.has(k) || seen.get(k).strength < r.strength) seen.set(k, r);
  });
  return [...seen.values()]
    .sort((a, b) => b.strength - a.strength)
    .slice(0, 3);
}

/* ---------------- trolley add ---------------- */

async function addToTrolley(name, price, qty, barcode) {
  const payload = { name, qty, price: price != null ? price : undefined, barcode: barcode || undefined };
  const r = await fetch('/api/shopping/add', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  const d = await r.json();
  if (!d.ok) throw new Error(d.error || 'add failed');
  if (barcode && price != null) {
    try {
      await fetch('/api/scan/remember', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ barcode, price, name }),
      });
    } catch (e) { /* price memory is best-effort */ }
  }
  return d;
}

trolleyAdd.addEventListener('click', async () => {
  const p = parseFloat((priceInput.value || '').replace(/[^0-9.]/g, ''));
  const price = isFinite(p) && p >= 0 ? Math.round(p * 100) / 100 : null;
  const name = current.name || (pName ? pName.value.trim() : '') || (current.code ? `Item ${current.code}` : '');
  if (!name && price == null) { setStatus('Type a name or a price first.'); return; }
  if (!price) setStatus('Tip: point at the shelf tag to read the price.');
  const qty = Math.max(1, parseInt(qtyInput.value, 10) || 1);
  try {
    await addToTrolley(name || 'Shelf item', price, qty, current.code);
    current.added += 1;
    toast(`+${qty} ${name || 'Shelf item'} in trolley`);
    buzz(160);
    prodCard.hidden = true;
    lastCode = null;
    priceInput.value = ''; chipsEl.hidden = true; chipsEl.innerHTML = '';
    if (pName) pName.value = '';
    current.code = null; current.name = '';
    applyNameInput();
    setStatus('Scanning… point at the next price tag or barcode.');
  } catch (e) {
    setStatus('Could not add — is the server reachable?');
  }
});

readPriceBtn.addEventListener('click', () => readPrice(false));
  const ocrReportBtn = document.getElementById('ocr-report');
  if (ocrReportBtn) ocrReportBtn.addEventListener('click', () => {
    reportBadOcr('scan', (current && current.name) || '', lastRawOcrText, lastRawOcrChips)
      .then(() => toast('Reported — thanks 👍'))
      .catch(() => toast('Could not send report'));
  });

/* ---------------- manual / loose items ---------------- */

$('manual-lookup').addEventListener('click', () => {
  const code = $('manual-code').value.trim();
  if (/^[0-9]{8,14}$/.test(code)) lookupBarcode(code);
  else setStatus('A barcode is 8–14 digits.');
});

$('loose-add').addEventListener('click', async () => {
  const name = $('loose-name').value.trim();
  const p = parseFloat(($('loose-price').value || '').replace(/[^0-9.]/g, ''));
  const price = isFinite(p) && p >= 0 ? Math.round(p * 100) / 100 : null;
  if (!name) { setStatus('Name the item.'); return; }
  try {
    await addToTrolley(name, price, 1, null);
    toast(`+1 ${name} in trolley`);
    buzz(160);
    $('loose-name').value = ''; $('loose-price').value = '';
  } catch (e) { setStatus('Could not add.'); }
});

startBtn.addEventListener('click', startCamera);

/* Camera APIs require a secure context; show a useful hint instead of
   blaming barcode support (native barcode detection is absent on phones). */
if (!window.isSecureContext) setStatus('Camera needs an HTTPS connection.');
else if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) setStatus('This browser cannot access the camera — open the page in Chrome or Brave.');