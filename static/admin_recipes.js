(function () {
  let allRows = [];
  let query = '';

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    }[c]));
  }
  function flash(msg, kind) {
    const box = document.getElementById('admin-flash');
    if (!box) return;
    box.hidden = false;
    box.textContent = msg;
    box.className = kind === 'error' ? 'alert' : 'notice';
    clearTimeout(flash._t);
    flash._t = setTimeout(() => { box.hidden = true; }, 8000);
  }
  async function api(url, opts) {
    const res = await fetch(url, Object.assign({
      headers: { 'Content-Type': 'application/json' },
    }, opts || {}));
    const data = await res.json().catch(() => ({}));
    if (!res.ok || data.ok === false) throw new Error(data.error || `Request failed (${res.status})`);
    return data;
  }

  function renderStats(s) {
    const el = document.getElementById('admin-recipe-stats');
    if (!el) return;
    const items = [
      ['Recipes', s.recipes],
      ['Shared', s.shared],
      ['Private', s.private],
    ];
    el.innerHTML = items.map(([label, val]) =>
      `<div class="card admin-stat"><strong>${esc(val)}</strong><small>${esc(label)}</small></div>`
    ).join('');
  }

  function visibleRows() {
    const q = query.trim().toLowerCase();
    if (!q) return allRows;
    return allRows.filter((r) => {
      const hay = [r.title, r.owner_email, r.owner_name, r.category_name]
        .filter(Boolean).join(' ').toLowerCase();
      return hay.includes(q);
    });
  }

  function renderTable() {
    const body = document.querySelector('#admin-recipes-all tbody');
    if (!body) return;
    const rows = visibleRows();
    if (!allRows.length) {
      body.innerHTML = '<tr><td colspan="5" class="ing-hint">No recipes yet.</td></tr>';
      return;
    }
    if (!rows.length) {
      body.innerHTML = '<tr><td colspan="5" class="ing-hint">No recipes match that search.</td></tr>';
      return;
    }
    body.innerHTML = rows.map((r) => {
      const privateRecipe = r.visibility === 'private';
      const owner = r.owner_email
        ? (r.owner_name ? `${esc(r.owner_name)} <small>(${esc(r.owner_email)})</small>` : esc(r.owner_email))
        : 'household / global';
      return `<tr data-recipe="${r.id}">
        <td><a href="/recipe/${r.id}" target="_blank">${esc(r.title)}</a>
          ${r.category_name ? `<small>· ${esc(r.category_name)}</small>` : ''}</td>
        <td>${owner}</td>
        <td>${privateRecipe
          ? '<span class="chip vis-chip vis-private">🔒 Private</span>'
          : '<span class="chip vis-chip vis-public">🌍 Shared</span>'}</td>
        <td><small>${esc(r.created_at)}</small></td>
        <td class="admin-actions">
          <button class="btn btn-ghost btn-xs" data-ract="toggle_vis"
            data-next="${privateRecipe ? 'public' : 'private'}">
            ${privateRecipe ? 'Share' : 'Make private'}</button>
          <a class="btn btn-ghost btn-xs" href="/recipe/${r.id}/edit" target="_blank">Edit</a>
          <button class="btn btn-danger btn-xs" data-ract="delete_recipe">Delete</button>
        </td>
      </tr>`;
    }).join('');
  }

  async function load() {
    let data;
    try {
      data = await api('/api/admin/recipes');
    } catch (err) {
      flash(String(err.message || err), 'error');
      return;
    }
    allRows = data.recipes || [];
    renderStats(data.stats || {});
    renderTable();
  }

  const search = document.getElementById('admin-recipe-search');
  if (search) {
    search.addEventListener('input', () => {
      query = search.value || '';
      renderTable();
    });
  }

  document.addEventListener('click', async (e) => {
    const btn = e.target.closest('button[data-ract]');
    if (!btn) return;
    e.preventDefault();
    const row = btn.closest('[data-recipe]');
    if (!row) return;
    const id = row.dataset.recipe;
    const act = btn.dataset.ract;
    try {
      if (act === 'toggle_vis') {
        await api(`/api/recipes/${id}/visibility`, {
          method: 'POST', body: JSON.stringify({ visibility: btn.dataset.next }),
        });
        flash('Sharing updated.');
        load();
      } else if (act === 'delete_recipe') {
        if (!confirm('Remove this recipe from your view? Other users who can see it will keep their copy.')) return;
        const res = await fetch(`/recipe/${id}/delete`, { method: 'POST', redirect: 'manual' });
        if (res.type !== 'opaqueredirect' && !res.ok) throw new Error('Could not delete recipe');
        flash('Recipe removed from your view.');
        load();
      }
    } catch (err) { flash(String(err.message || err), 'error'); }
  });

  const refresh = document.getElementById('admin-recipes-refresh');
  if (refresh) refresh.addEventListener('click', load);
  load();
})();
