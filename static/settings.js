(function () {
  const KEY = 'shop_settings';
  const DEF = { units: 'metric', theme: 'orange', currency: 'NZD' };
  const groups = document.querySelectorAll('[data-setting]');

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

  // Sharing controls: switch a recipe between public (shared) and private.
  document.querySelectorAll('.share-seg').forEach((seg) => {
    const recipeId = seg.dataset.recipe;
    seg.querySelectorAll('.vis-btn').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const visibility = btn.dataset.value;
        const current = seg.querySelector('.vis-btn.on');
        if (current && current.dataset.value === visibility) return;
        seg.querySelectorAll('.vis-btn').forEach((b) => b.classList.remove('on'));
        btn.classList.add('on');
        try {
          const res = await fetch(`/api/recipes/${recipeId}/visibility`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ visibility }),
          });
          const data = await res.json().catch(() => ({}));
          if (!res.ok || !data.ok) throw new Error(data.error || 'Could not update sharing');
          if (typeof toast === 'function') toast(visibility === 'public' ? 'Recipe shared to the global cookbook' : 'Recipe is now private');
        } catch (err) {
          if (current) { seg.querySelectorAll('.vis-btn').forEach((b) => b.classList.remove('on')); current.classList.add('on'); }
          if (typeof toast === 'function') toast(String(err.message || err));
        }
      });
    });
  });

  const reportForm = document.getElementById('report-form');
  if (reportForm) {
    reportForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      const box = document.getElementById('report-message');
      const message = (box.value || '').trim();
      if (!message) return;
      try {
        const res = await fetch('/api/report', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ message }),
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok || !data.ok) throw new Error(data.error || 'Could not send report');
        box.value = '';
        if (typeof toast === 'function') toast('Thanks — report sent to the admin');
      } catch (err) {
        if (typeof toast === 'function') toast(String(err.message || err));
      }
    });
  }
})();
