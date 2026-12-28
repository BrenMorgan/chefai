(function () {
  const $ = (sel) => document.querySelector(sel);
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

  async function load() {
    let data;
    try {
      data = await api('/api/admin/overview');
    } catch (err) {
      flash(String(err.message || err), 'error');
      return;
    }
    renderStats(data.stats);
    renderUsers(data.users);
    renderReports(data.reports);
    renderRecipes(data.recent_recipes);
    fillSettings(data.settings);
    const base = (data.settings.public_url || location.origin).replace(/\/$/, '');
    const redir = document.getElementById('admin-google-redirect');
    if (redir) redir.textContent = `${base}/auth/google/callback`;
  }

  function renderStats(s) {
    const el = document.getElementById('admin-stats');
    if (!el) return;
    const items = [
      ['Users', s.users],
      ['Active', s.active_users],
      ['Admins', s.admins],
      ['Recipes', s.recipes],
      ['Private', s.private_recipes],
      ['Open reports', s.open_reports],
    ];
    el.innerHTML = items.map(([label, val]) =>
      `<div class="card admin-stat"><strong>${esc(val)}</strong><small>${esc(label)}</small></div>`
    ).join('');
  }

  function renderUsers(users) {
    const body = document.querySelector('#admin-users tbody');
    if (!body) return;
    if (!users.length) {
      body.innerHTML = '<tr><td colspan="6" class="ing-hint">No registered users yet. The shared household login is still available.</td></tr>';
      return;
    }
    body.innerHTML = users.map((u) => {
      const active = !!u.is_active;
      const isAdmin = u.role === 'admin';
      const name = u.name ? `${u.name} <small>(${esc(u.email)})</small>` : esc(u.email);
      return `<tr data-user="${u.id}">
        <td>${name}${u.google_linked ? ' <span class="chip chip-tag">Google</span>' : ''}</td>
        <td>${isAdmin ? '<span class="chip chip-tag">Admin</span>' : 'User'}</td>
        <td>${active ? '<span class="status-ok">Active</span>' : '<span class="status-off">Disabled</span>'}</td>
        <td>${esc(u.recipe_count)}</td>
        <td><small>${esc(u.last_login_at || 'never')}</small></td>
        <td class="admin-actions">
          ${active
            ? `<button class="btn btn-ghost btn-xs" data-act="deactivate">Disable</button>`
            : `<button class="btn btn-ghost btn-xs" data-act="activate">Enable</button>`}
          ${isAdmin
            ? `<button class="btn btn-ghost btn-xs" data-act="remove_admin">Remove admin</button>`
            : `<button class="btn btn-ghost btn-xs" data-act="make_admin">Make admin</button>`}
          <button class="btn btn-ghost btn-xs" data-act="reset_link">Reset link</button>
          <button class="btn btn-danger btn-xs" data-act="delete">Delete</button>
        </td>
      </tr>`;
    }).join('');
  }

  function renderReports(reports) {
    const box = document.getElementById('admin-reports');
    if (!box) return;
    if (!reports.length) {
      box.innerHTML = '<p class="ing-hint">No reports.</p>';
      return;
    }
    box.innerHTML = reports.map((r) => `
      <div class="admin-report ${r.status === 'resolved' ? 'resolved' : ''}" data-report="${r.id}">
        <div class="admin-report-head">
          <strong>${r.recipe_title ? esc(r.recipe_title) : 'App / general'}</strong>
          <small>${esc(r.reporter_email || 'shared login')} · ${esc(r.created_at)}
            · ${r.status === 'resolved' ? 'resolved' : 'open'}</small>
        </div>
        <p>${esc(r.message)}</p>
        <div class="admin-actions">
          ${r.recipe_id ? `<a class="btn btn-ghost btn-xs" href="/recipe/${r.recipe_id}" target="_blank">View recipe</a>` : ''}
          ${r.status !== 'resolved' ? '<button class="btn btn-ghost btn-xs" data-ract="resolve">Mark resolved</button>' : ''}
          <button class="btn btn-danger btn-xs" data-ract="delete">Delete</button>
        </div>
      </div>`).join('');
  }

  function renderRecipes(rows) {
    const body = document.querySelector('#admin-recipes tbody');
    if (!body) return;
    if (!rows.length) {
      body.innerHTML = '<tr><td colspan="5" class="ing-hint">No recipes.</td></tr>';
      return;
    }
    body.innerHTML = rows.map((r) => `
      <tr data-recipe="${r.id}">
        <td><a href="/recipe/${r.id}" target="_blank">${esc(r.title)}</a>
          ${r.category_name ? `<small>· ${esc(r.category_name)}</small>` : ''}</td>
        <td>${esc(r.owner_email || 'household / global')}</td>
        <td>${r.visibility === 'private'
          ? '<span class="chip vis-chip vis-private">🔒 Private</span>'
          : '<span class="chip vis-chip vis-public">🌍 Public</span>'}</td>
        <td><small>${esc(r.created_at)}</small></td>
        <td class="admin-actions">
          <button class="btn btn-ghost btn-xs" data-ract="toggle_vis"
            data-next="${r.visibility === 'private' ? 'public' : 'private'}">
            ${r.visibility === 'private' ? 'Make public' : 'Make private'}</button>
          <a class="btn btn-ghost btn-xs" href="/recipe/${r.id}/edit" target="_blank">Edit</a>
          <button class="btn btn-danger btn-xs" data-ract="delete_recipe">Delete</button>
        </td>
      </tr>`).join('');
  }

  function fillSettings(s) {
    const set = (id, val) => { const el = document.getElementById(id); if (el) el.value = val == null ? '' : val; };
    set('s-public_url', s.public_url);
    set('s-google_client_id', s.google_client_id);
    set('s-smtp_host', s.smtp_host);
    set('s-smtp_port', s.smtp_port);
    set('s-smtp_user', s.smtp_user);
    set('s-smtp_from', s.smtp_from);
    set('s-help_api_base', s.help_api_base);
    set('s-help_model', s.help_model);
    const reg = document.getElementById('s-allow_registration');
    if (reg) reg.value = s.allow_registration ? '1' : '0';
    const state = (id, on) => { const el = document.getElementById(id); if (el) el.textContent = on ? '(saved)' : '(not set)'; };
    state('s-google_secret_state', s.google_client_secret_set);
    state('s-resend_state', s.resend_api_key_set);
    state('s-smtp_state', s.smtp_password_set);
    state('s-help_api_state', s.help_api_key_set);
  }

  document.addEventListener('click', async (e) => {
    const btn = e.target.closest('button[data-act], button[data-ract]');
    if (!btn) return;
    e.preventDefault();

    if (btn.dataset.act) {
      const row = btn.closest('[data-user]');
      if (!row) return;
      const action = btn.dataset.act;
      if (action === 'delete' && !confirm('Delete this user? Their recipes stay in the shared cookbook; their shopping list, planner and history are removed.')) return;
      try {
        const data = await api(`/api/admin/users/${row.dataset.user}/action`, {
          method: 'POST', body: JSON.stringify({ action }),
        });
        if (action === 'reset_link') {
          flash(`Password reset link (valid 1 hour): ${data.link}`);
          try { await navigator.clipboard.writeText(data.link); } catch (e) {}
        } else {
          flash('Updated.');
          load();
        }
      } catch (err) { flash(String(err.message || err), 'error'); }
      return;
    }

    if (btn.dataset.ract) {
      const report = btn.closest('[data-report]');
      const recipeRow = btn.closest('[data-recipe]');
      const act = btn.dataset.ract;
      try {
        if (report) {
          if (act === 'resolve') {
            await api(`/api/admin/reports/${report.dataset.report}/resolve`, { method: 'POST' });
          } else if (act === 'delete') {
            if (!confirm('Delete this report?')) return;
            await api(`/api/admin/reports/${report.dataset.report}/delete`, { method: 'POST' });
          }
          flash('Updated.'); load();
        } else if (recipeRow) {
          const id = recipeRow.dataset.recipe;
          if (act === 'toggle_vis') {
            await api(`/api/recipes/${id}/visibility`, {
              method: 'POST', body: JSON.stringify({ visibility: btn.dataset.next }),
            });
          } else if (act === 'delete_recipe') {
            if (!confirm('Delete this recipe? This cannot be undone.')) return;
            const res = await fetch(`/recipe/${id}/delete`, { method: 'POST', redirect: 'manual' });
            if (res.type !== 'opaqueredirect' && !res.ok) throw new Error('Could not delete recipe');
          }
          flash('Updated.'); load();
        }
      } catch (err) { flash(String(err.message || err), 'error'); }
    }
  });

  const settingsForm = document.getElementById('admin-settings-form');
  if (settingsForm) {
    settingsForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      const val = (id) => { const el = document.getElementById(id); return el ? el.value.trim() : ''; };
      const body = {
        public_url: val('s-public_url'),
        allow_registration: val('s-allow_registration') === '1',
        google_client_id: val('s-google_client_id'),
        google_client_secret: val('s-google_client_secret'),
        resend_api_key: val('s-resend_api_key'),
        smtp_from: val('s-smtp_from'),
        smtp_host: val('s-smtp_host'),
        smtp_port: val('s-smtp_port'),
        smtp_user: val('s-smtp_user'),
        smtp_password: val('s-smtp_password'),
        help_api_key: val('s-help_api_key'),
        help_api_base: val('s-help_api_base'),
        help_model: val('s-help_model'),
      };
      try {
        await api('/api/admin/settings', { method: 'POST', body: JSON.stringify(body) });
        ['s-google_client_secret', 's-resend_api_key', 's-smtp_password', 's-help_api_key'].forEach((id) => {
          const el = document.getElementById(id); if (el) el.value = '';
        });
        flash('Settings saved.');
        load();
      } catch (err) { flash(String(err.message || err), 'error'); }
    });
  }

  const refresh = document.getElementById('admin-refresh');
  if (refresh) refresh.addEventListener('click', load);
  load();
})();
