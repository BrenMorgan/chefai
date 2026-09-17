/* Scan & price-OCR for the trolley flow. Everything runs on-device:
   barcodes via BarcodeDetector, price text via Tesseract.js WASM.
   No image or price-tag photo ever leaves the phone. */

const scanNzd = new Intl.NumberFormat('en-NZ', { style: 'currency', currency: 'NZD' });
const scanMoney = (v) => scanNzd.format(v);

const $ = (id) => document.getElementById(id);
const video = $('camera'), frame = $('frame'), statusEl = $('scan-status');
const startBtn = $('start-scan'), ocrStatus = $('ocr-status');
const prodCard = $('prod-card'), prodImg = $('prod-img'), prodName = $('prod-name'),
      prodBrand = $('prod-brand'), prodCode = $('prod-code');
const priceInput = $('p-price'), qtyInput = $('p-qty'), chipsEl = $('price-chips');
const readPriceBtn = $('read-price'), trolleyAdd = $('trolley-add');

let stream = null, detector = null, worker = null, lastCode = null;
let current = { code: null, name: '', brand: '', image: '', added: 0 };
let ocrBusy = false, lookedUpAt = 0;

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
  try {
    stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' } });
  } catch (e) {
    setStatus('Camera unavailable — needs HTTPS. Check you are on the https://…ts.net address.');
    return;
  }
  video.srcObject = stream;
  await video.play().catch(() => {});
  setStatus('Scanning… hold a barcode in the frame.');
  if ('BarcodeDetector' in window) {
    try { detector = new BarcodeDetector({ formats: ['ean_13', 'ean_8', 'upc_a', 'code_128', 'code_39', 'upc_e'] }); }
    catch (e) { detector = null; setStatus('Barcode library failed — type the code below.'); }
  } else {
    setStatus('This browser cannot scan barcodes — type the code below.');
  }
  readPriceBtn.disabled = false;
  tick();
}

function tick() {
  if (!video.srcObject) return;
  if (detector && !prodCard.hidden) ; /* paused while confirming an item */
  if (detector) detectLoop();
  requestAnimationFrame(tick);
}

let frameNo = 0;
async function detectLoop() {
  if (ocrBusy || !prodCard.hidden || ++frameNo % 3 !== 0) return;
  try {
    const barcodes = await detector.detect(video);
    if (ocrBusy || !prodCard.hidden) return;
    for (const b of barcodes) {
      const code = String(b.rawValue).trim();
      if (/^[0-9]{8,14}$/.test(code) && code !== lastCode) {
        lastCode = code;
        lookupBarcode(code);
        return;
      }
    }
  } catch (e) { /* transient frame error — ignore */ }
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

function showProduct(d) {
  lastCode = d.barcode;
  current.code = d.barcode;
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
  priceInput.focus();
  setStatus('Confirm or read the price, then add to trolley.');
}

/* ---------------- price OCR ---------------- */

function grabFrame() {
  const W = 1000;
  const scale = Math.min(1, W / video.videoWidth);
  const w = Math.round(video.videoWidth * scale), h = Math.round(video.videoHeight * scale);
  frame.width = w; frame.height = h;
  const ctx = frame.getContext('2d', { willReadFrequently: true });
  ctx.drawImage(video, 0, 0, w, h);
  const img = ctx.getImageData(0, 0, w, h);
  const px = img.data;
  for (let i = 0; i < px.length; i += 4) {
    const l = 0.299 * px[i] + 0.587 * px[i + 1] + 0.114 * px[i + 2];
    const v = l > 130 ? 255 : 0;
    px[i] = px[i + 1] = px[i + 2] = v;
  }
  return { ctx, img };
}

async function ensureWorker() {
  if (worker) return worker;
  ocrStatus.textContent = 'Loading OCR engine… (one-time download)';
  const T = window.Tesseract;
  if (!T) { ocrStatus.textContent = 'OCR engine not loaded.'; return null; }
  worker = await T.createWorker('eng', 1, {
    workerPath: '/static/vendor/worker.min.js',
    corePath: '/static/vendor/',
    langPath: '/static/vendor/tessdata',
    gzip: true,
  });
  ocrStatus.textContent = 'OCR ready';
  return worker;
}

async function readPrice() {
  if (ocrBusy) return;
  if (!video.srcObject) { setStatus('Start the camera first.'); return; }
  const w = await ensureWorker();
  if (!w) { setStatus('OCR unavailable.'); return; }
  ocrBusy = true;
  readPriceBtn.textContent = 'Reading tag…';
  setStatus('Keep the price on the tag in frame.');
  grabFrame();
  const { data } = await w.recognize(frame.toDataURL('image/png'), {}, { text: true, blocks: true });
  ocrBusy = false;
  readPriceBtn.textContent = '📄 Read tag price';
  const cands = pickCandidates(data);
  if (!cands.length) {
    chipsEl.hidden = true;
    setStatus('Could not read the price — enter it manually (it is remembered next time).');
    return;
  }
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
  setStatus('Tap the right price if you see several.');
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
  const re = /\$\s?\d{1,3}(?:[.,]\d{1,2})?|\b\d{1,3}[.,]\d{2}\b/g;
  for (const line of lines) {
    const t = (line.text || '').trim().replace(/(?<=\d)\s*[|Il]\s*(?=\d)/g, '.');
    let m;
    while ((m = re.exec(t))) {
      const raw = m[0];
      const val = parseFloat(raw.replace(/\$/g, '').replace(/,/g, ''));
      const height = (line.bbox && (line.bbox.height || line.bbox.y1 - line.bbox.y0)) || 40;
      const dollars = raw.includes('$') ? 0.5 : 0;
      rows.push({ value: val, strength: height + dollars * 100 + (line.confidence || 0) / 10 });
    }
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
  if (!current.name && price == null) { setStatus('Type a name or a price first.'); return; }
  if (!price) setStatus('Tip: scan the shelf tag to read the price.');
  const qty = Math.max(1, parseInt(qtyInput.value, 10) || 1);
  try {
    await addToTrolley(current.name || `Item ${current.barcode}`, price, qty, current.barcode);
    current.added += 1;
    toast(`+${qty} ${current.name || current.barcode} in trolley`);
    buzz(160);
    prodCard.hidden = true;
    lastCode = null;
    priceInput.value = ''; chipsEl.hidden = true; chipsEl.innerHTML = '';
    setStatus('Scanning… hold the next barcode in the frame.');
  } catch (e) {
    setStatus('Could not add — is the server reachable?');
  }
});

readPriceBtn.addEventListener('click', readPrice);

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
if (!('BarcodeDetector' in window)) setStatus('Camera/scan needs HTTPS. Use the https://…ts.net address.');

/* make sure the video area is a valid secure-context check early */
if (!window.isSecureContext) setStatus('Not a secure context — camera will be blocked. Open via https://…ts.net');