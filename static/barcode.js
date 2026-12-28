/* Client-side barcode scanning that works on phones.

   The built-in BarcodeDetector API is missing from Chrome/Brave on Android
   (and desktop Linux), so the scan page and the shopping tick-off sheet use
   this small wrapper instead. ZXing is self-hosted and loaded lazily the
   first time the camera starts; frames are decoded on-device. */
(function () {
  'use strict';

  var ZXING_URL = '/static/vendor/zxing.min.js';
  var loading = null;
  var reader = null;
  var canvas = null;
  var ctx = null;

  function loadZXing() {
    if (window.ZXing && window.ZXing.MultiFormatReader) return Promise.resolve(window.ZXing);
    if (loading) return loading;
    loading = new Promise(function (resolve, reject) {
      var s = document.createElement('script');
      s.src = ZXING_URL;
      s.async = true;
      s.onload = function () {
        if (window.ZXing && window.ZXing.MultiFormatReader) {
          resolve(window.ZXing);
        } else {
          loading = null;
          reject(new Error('ZXing did not load'));
        }
      };
      s.onerror = function () {
        loading = null;
        reject(new Error('ZXing failed to load'));
      };
      document.head.appendChild(s);
    });
    return loading;
  }

  function makeReader(zx) {
    var F = zx.BarcodeFormat;
    var hints = new Map();
    hints.set(zx.DecodeHintType.POSSIBLE_FORMATS, [
      F.EAN_13, F.EAN_8, F.UPC_A, F.UPC_E, F.CODE_128, F.CODE_39,
    ]);
    // TRY_HARDER also lets ZXing try a 90-degree rotation for barcodes held
    // sideways in the camera preview.
    hints.set(zx.DecodeHintType.TRY_HARDER, true);
    var r = new zx.MultiFormatReader();
    r.setHints(hints);
    return r;
  }

  function decodeVideo(video) {
    if (!reader || !video) return [];
    var vw = video.videoWidth, vh = video.videoHeight;
    if (!vw || !vh) return [];
    // Cap the long edge so each frame is quick to decode on a phone while
    // still keeping enough pixels across a 1D barcode.
    var scale = Math.min(1, 960 / Math.max(vw, vh));
    var w = Math.max(1, Math.round(vw * scale));
    var h = Math.max(1, Math.round(vh * scale));
    if (!canvas) {
      canvas = document.createElement('canvas');
      ctx = canvas.getContext('2d', { willReadFrequently: true });
    }
    if (canvas.width !== w || canvas.height !== h) {
      canvas.width = w;
      canvas.height = h;
    }
    ctx.drawImage(video, 0, 0, w, h);
    var source = new window.ZXing.HTMLCanvasElementLuminanceSource(canvas);
    var bitmap = new window.ZXing.BinaryBitmap(new window.ZXing.HybridBinarizer(source));
    try {
      var res = reader.decodeWithState(bitmap);
      if (res && res.getText && res.getText()) {
        return [{ rawValue: res.getText(), format: String(res.getBarcodeFormat ? res.getBarcodeFormat() : '') }];
      }
    } catch (e) {
      // NotFoundException is the normal "no barcode in this frame" case.
    }
    return [];
  }

  var api = {
    /** Load the decoder (once) and resolve when scanning is ready. */
    prepare: function () {
      if (reader) return Promise.resolve(api);
      return loadZXing().then(function (zx) {
        if (!reader) reader = makeReader(zx);
        return api;
      });
    },
    /** Decode one video frame. Resolves to [] when nothing is readable. */
    detect: function (video) {
      try {
        return Promise.resolve(decodeVideo(video));
      } catch (e) {
        return Promise.resolve([]);
      }
    },
    ready: function () { return !!reader; },
  };

  window.ChefaiBarcode = api;
})();
