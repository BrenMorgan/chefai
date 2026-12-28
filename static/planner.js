/* Meal planner: unplanned pool + 4 week blocks, drag meals between blocks */
(function () {
  const input = document.getElementById('meal-name');
  const addBtn = document.getElementById('meal-add-btn');
  const plannerGrid = document.getElementById('planner-grid');
  if (!input || !addBtn || !plannerGrid) return;

  let meals = [];
  let drag = null;

  function weekOf(meal) {
    const w = Number(meal && meal.week);
    return w >= 1 && w <= 4 ? w : null;
  }

  function blockFor(week) {
    return document.querySelector(`[data-week-drop="${week === null ? '' : week}"]`);
  }

  function cleanRow(row) {
    row.classList.remove('dragging');
    return row;
  }

  function buildRow(meal) {
    const li = el('li', 'meal-row');
    li.dataset.mealId = meal.id;

    const handle = el('button', 'meal-handle', '⠿');
    handle.type = 'button';
    handle.title = 'Drag to a week block';
    handle.setAttribute('aria-label', 'Drag ' + (meal.name || 'meal') + ' to a week');
    handle.addEventListener('pointerdown', (e) => startDrag(e, handle));
    li.appendChild(handle);

    if (meal.recipe_id) {
      const a = el('a', 'meal-name', meal.name || meal.recipe_title || 'Meal');
      a.href = '/recipe/' + meal.recipe_id;
      a.dataset.link = '';
      li.appendChild(a);
      li.appendChild(el('small', 'meal-tag', '📖'));
    } else {
      li.appendChild(el('span', 'meal-name custom', meal.name || 'Meal'));
    }

    const del = el('button', 'btn btn-ghost btn-sm meal-del', '🗑');
    del.type = 'button';
    del.title = 'Remove';
    del.addEventListener('click', () => removeMeal(meal.id));
    li.appendChild(del);
    return li;
  }

  function render() {
    document.querySelectorAll('[data-week-drop]').forEach((block) => {
      const raw = block.dataset.weekDrop;
      const week = raw === '' ? null : Number(raw);
      const list = block.querySelector('[data-week-list]');
      if (!list) return;
      const items = meals.filter((m) => weekOf(m) === week);
      list.innerHTML = '';
      items.forEach((meal) => list.appendChild(buildRow(meal)));
      block.classList.toggle('is-empty', items.length === 0);
      const count = block.querySelector('.week-count');
      if (count) count.textContent = items.length ? String(items.length) : '';
    });
  }

  function load() {
    fetch('/api/meals')
      .then((r) => r.json())
      .then((rows) => {
        meals = Array.isArray(rows) ? rows : [];
        render();
      })
      .catch(() => toast('Could not load your meal plan. Is the server online?'));
  }

  function addMeal() {
    const name = input.value.trim();
    if (!name) {
      toast('Type a meal to add.');
      return;
    }
    addBtn.disabled = true;
    post('/api/meals', { name })
      .then((res) => {
        if (!res.ok) throw new Error(res.error || 'Could not add meal');
        input.value = '';
        toast('Meal added to your plan.');
        load();
      })
      .catch((e) => toast(e.message || 'Could not add meal'))
      .finally(() => { addBtn.disabled = false; });
  }

  function removeMeal(id) {
    if (!id) return;
    modalConfirm('Remove this meal from your plan? The recipe is kept — only the plan entry is deleted.', (yes) => {
      if (!yes) return;
      fetch('/api/meals/' + id, { method: 'DELETE' })
        .then((r) => r.json())
        .then((res) => {
          if (!res.ok) { toast(res.error || 'Could not remove meal'); return; }
          toast('Meal removed from your plan.');
          load();
        })
        .catch(() => toast('Could not remove meal. Is the server online?'));
    });
  }

  /* ---- Pointer-based drag (mouse + touch) from a meal's handle ---- */
  function startDrag(e, handle) {
    if (e.pointerType === 'mouse' && e.button !== 0) return;
    e.preventDefault();
    const row = handle.closest('.meal-row');
    if (!row || drag) return;
    const rect = row.getBoundingClientRect();
    const ghost = cleanRow(row.cloneNode(true));
    ghost.classList.add('meal-drag-ghost');
    ghost.style.width = rect.width + 'px';
    ghost.style.left = rect.left + 'px';
    ghost.style.top = rect.top + 'px';
    document.body.appendChild(ghost);

    drag = {
      id: parseInt(row.dataset.mealId, 10),
      row,
      ghost,
      offsetX: e.clientX - rect.left,
      offsetY: e.clientY - rect.top,
      moved: false,
      targetBlock: null,
      targetWeek: undefined,
      targetIndex: 0,
    };
    row.classList.add('dragging');
    document.body.classList.add('dragging-meal');
    document.addEventListener('pointermove', onDragMove);
    document.addEventListener('pointerup', onDragEnd);
    document.addEventListener('pointercancel', onDragCancel);
  }

  function clearDropHover() {
    document.querySelectorAll('.week-block.drop-hover').forEach((b) => b.classList.remove('drop-hover'));
  }

  function onDragMove(e) {
    if (!drag) return;
    e.preventDefault();
    drag.moved = true;
    drag.ghost.style.left = (e.clientX - drag.offsetX) + 'px';
    drag.ghost.style.top = (e.clientY - drag.offsetY) + 'px';

    const under = document.elementFromPoint(e.clientX, e.clientY);
    const block = under ? under.closest('[data-week-drop]') : null;
    clearDropHover();
    drag.targetBlock = block || null;
    if (!block) {
      drag.targetWeek = undefined;
      return;
    }
    block.classList.add('drop-hover');
    const raw = block.dataset.weekDrop;
    drag.targetWeek = raw === '' ? null : Number(raw);
    const list = block.querySelector('[data-week-list]');
    const rows = list
      ? Array.from(list.querySelectorAll('.meal-row')).filter((r) => r !== drag.row)
      : [];
    let idx = rows.length;
    for (let i = 0; i < rows.length; i++) {
      const r = rows[i].getBoundingClientRect();
      if (e.clientY < r.top + (r.height / 2)) { idx = i; break; }
    }
    drag.targetIndex = idx;
  }

  function cleanupDrag() {
    if (!drag) return;
    if (drag.ghost && drag.ghost.parentNode) drag.ghost.parentNode.removeChild(drag.ghost);
    if (drag.row) drag.row.classList.remove('dragging');
    document.body.classList.remove('dragging-meal');
    clearDropHover();
    document.removeEventListener('pointermove', onDragMove);
    document.removeEventListener('pointerup', onDragEnd);
    document.removeEventListener('pointercancel', onDragCancel);
  }

  function onDragCancel() {
    cleanupDrag();
    drag = null;
  }

  function onDragEnd() {
    if (!drag) return;
    const d = drag;
    cleanupDrag();
    drag = null;
    if (!d.moved || !d.targetBlock || d.targetWeek === undefined) return;

    post('/api/meals/' + d.id + '/move', { week: d.targetWeek, position: d.targetIndex })
      .then((res) => {
        if (!res || !res.ok) {
          toast((res && res.error) || 'Could not move meal');
          load();
          return;
        }
        const label = d.targetWeek === null ? 'Unplanned' : ('Week ' + d.targetWeek);
        const linked = res.meal && res.meal.recipe_id && d.targetWeek !== null;
        toast(linked
          ? `Moved to ${label} — ingredients added to the shopping list`
          : `Moved to ${label}`);
        load();
      })
      .catch(() => {
        toast('Failed to move meal. Is the server online?');
        load();
      });
  }

  addBtn.addEventListener('click', addMeal);
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      addMeal();
    }
  });

  load();
})();
