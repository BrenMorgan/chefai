(function () {
  const KEY = 'shop_settings';
  const DEF = { units: 'metric', theme: 'orange', currency: 'NZD' };
  const groups = document.querySelectorAll('[data-setting]');
  if (!groups.length) return;

  function load() {
    try {
      const s = JSON.parse(localStorage.getItem(KEY));
      return (s && typeof s === 'object') ? Object.assign({}, DEF, s) : Object.assign({}, DEF);
    } catch (e) { return Object.assign({}, DEF); }
  }
  function save(s) { localStorage.setItem(KEY, JSON.stringify(s)); }
  function markActive(g, current) {
    g.querySelectorAll('*[data-value]').forEach((b) => {
      b.classList.toggle('on', String(b.dataset.value) === String(current));
    });
  }

  groups.forEach((g) => {
    const name = g.getAttribute('data-setting');
    markActive(g, load()[name]);
    g.querySelectorAll('*[data-value]').forEach((b) => {
      b.addEventListener('click', function () {
        const s = load();
        s[name] = b.dataset.value;
        save(s);
        markActive(g, s[name]);
        if (name === 'theme' && typeof applyShopTheme === 'function') {
          applyShopTheme(s.theme);
        }
        location.reload();
      });
    });
  });
})();