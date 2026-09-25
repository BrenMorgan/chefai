/* Meal planner: add recipes (linked) or custom meals, delete rows */
(function () {
  const input = document.getElementById('meal-name');
  const addBtn = document.getElementById('meal-add-btn');
  const list = document.getElementById('meal-list');
  if (!input || !addBtn || !list) return;

  function ensureEmpty() {
    if (list.querySelectorAll('.meal-row').length !== 0) return;
    let msg = document.getElementById('meal-empty');
    if (!msg) {
      msg = el('li', 'meal-empty', 'No meals planned yet — add your own meals above.');
      msg.id = 'meal-empty';
    }
    list.appendChild(msg);
  }

  function buildRow(meal) {
    const li = el('li', 'meal-row');
    li.dataset.mealId = meal.id;
    const del = el('button', 'btn btn-ghost btn-sm meal-del', '🗑');
    del.type = 'button';
    del.title = 'Remove';
    if (meal.recipe_id) {
      const a = el('a', 'meal-name', meal.name || meal.recipe_title || 'Meal');
      a.href = '/recipe/' + meal.recipe_id;
      a.dataset.link = '';
      li.appendChild(a);
      li.appendChild(el('small', 'meal-tag', '📖'));
    } else {
      li.appendChild(el('span', 'meal-name custom', meal.name || 'Meal'));
    }
    li.appendChild(del);
    return li;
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
        const gone = document.getElementById('meal-empty');
        if (gone) gone.remove();
        list.appendChild(buildRow(res.meal));
        input.value = '';
        toast('Meal added to your plan.');
      })
      .catch((e) => toast(e.message || 'Could not add meal'))
      .finally(() => { addBtn.disabled = false; });
  }

  function removeMeal(id, row) {
    if (!id) return;
    modalConfirm('Remove this meal from your plan? The recipe is kept — only the plan entry is deleted.', (yes) => {
      if (!yes) return;
      fetch('/api/meals/' + id, { method: 'DELETE' })
        .then((r) => r.json())
        .then((res) => {
          if (!res.ok) { toast(res.error || 'Could not remove meal'); return; }
          row.remove();
          toast('Meal removed from your plan.');
          if (list.querySelectorAll('.meal-row').length === 0) {
            ensureEmpty();
          }
        })
        .catch(() => toast('Could not remove meal. Is the server online?'));
    });
  }

  list.addEventListener('click', (e) => {
    const del = e.target.closest('.meal-del');
    const row = e.target.closest('.meal-row');
    if (!del || !row) return;
    removeMeal(parseInt(row.dataset.mealId, 10), row);
  });

  addBtn.addEventListener('click', addMeal);
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      addMeal();
    }
  });
})();