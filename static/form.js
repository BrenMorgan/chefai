/* Ingredient editor + URL import for the add/edit recipe form */
(function () {
  const editor = document.getElementById('ing-editor');
  if (!editor) return;

  const form = document.getElementById('recipe-form');

  function esc(v) {
    return String(v == null ? '' : v).replace(/&/g, '&amp;').replace(/"/g, '&quot;');
  }

  function rowMarkup(ing) {
    const wrap = document.createElement('div');
    wrap.className = 'ing-row';
    wrap.innerHTML = `
      <input type="text" class="ing-name" placeholder="Ingredient name" value="${esc(ing.name)}">
      <input type="number" step="any" min="0" class="ing-qty" placeholder="Qty" value="${esc(ing.qty)}">
      <input type="text" class="ing-unit" placeholder="Unit" value="${esc(ing.unit)}">
      <label class="opt-label" title="Optional ingredient">
        <input type="checkbox" class="ing-opt" ${ing.optional ? 'checked' : ''}>
      </label>`;
    const rm = document.createElement('button');
    rm.type = 'button';
    rm.className = 'remove-btn';
    rm.title = 'Remove';
    rm.textContent = '✕';
    rm.addEventListener('click', () => wrap.remove());
    wrap.appendChild(rm);
    return wrap;
  }

  function sectionMarkup(name) {
    const wrap = document.createElement('div');
    wrap.className = 'ing-sec';
    wrap.innerHTML = `
      <input type="text" class="ing-sec-name" placeholder="Section name (e.g. Sauce, Icing)"
             value="${esc(name)}">
      <span class="ing-sec-tag" title="Ingredients below belong to this section">section</span>`;
    const rm = document.createElement('button');
    rm.type = 'button';
    rm.className = 'remove-btn';
    rm.title = 'Remove section (its ingredients stay)';
    rm.textContent = '✕';
    rm.addEventListener('click', () => wrap.remove());
    wrap.appendChild(rm);
    return wrap;
  }

  function addRow(ing) {
    editor.appendChild(rowMarkup(ing || { name: '', qty: '', unit: '', optional: false }));
  }

  function addSection(name, withRow) {
    const sec = sectionMarkup(name || '');
    editor.appendChild(sec);
    if (withRow) addRow();
    const input = sec.querySelector('.ing-sec-name');
    if (!name) input.focus();
    return sec;
  }

  function setIngredients(list) {
    editor.innerHTML = '';
    if (!list.length) {
      addRow();
      addRow();
      return;
    }
    let current = null;
    list.forEach((i) => {
      const section = (i.section || '').trim();
      if (section && section !== current) {
        addSection(section, false);
        current = section;
      }
      addRow({
        name: i.name,
        qty: i.qty != null ? String(i.qty) : '',
        unit: i.unit || '',
        optional: !!i.is_optional,
      });
    });
  }

  document.getElementById('add-ing-row').addEventListener('click', () => addRow());
  const addSecBtn = document.getElementById('add-ing-section');
  if (addSecBtn) {
    addSecBtn.addEventListener('click', () => addSection('', true));
  }

  const initial = (window.existingIngredients || []).map((i) => ({
    name: i.name || '',
    qty: i.qty != null ? String(i.qty) : '',
    unit: i.unit || '',
    optional: !!(i.is_optional),
    section: i.section || '',
  }));
  setIngredients(initial);

  form.addEventListener('submit', () => {
    const h = (name, value) => {
      const i = document.createElement('input');
      i.type = 'hidden';
      i.name = name;
      i.value = value;
      editor.appendChild(i);
    };
    let section = '';
    Array.from(editor.children).forEach((node) => {
      if (node.classList.contains('ing-sec')) {
        section = node.querySelector('.ing-sec-name').value.trim();
        return;
      }
      if (!node.classList.contains('ing-row')) return;
      h('ingredient_name', node.querySelector('.ing-name').value.trim());
      h('ingredient_qty', node.querySelector('.ing-qty').value);
      h('ingredient_unit', node.querySelector('.ing-unit').value.trim());
      h('ingredient_optional', node.querySelector('.ing-opt').checked ? '1' : '');
      h('ingredient_section', section);
    });
  });

  /* Local photo preview from a picked file */
  const imgInput = document.getElementById('image');
  if (imgInput) {
    imgInput.addEventListener('change', () => {
      const preview = document.getElementById('img-preview');
      const removeBox = document.querySelector('.img-remove');
      const file = imgInput.files && imgInput.files[0];
      if (!file) return;
      const reader = new FileReader();
      reader.onload = (e) => {
        preview.src = e.target.result;
        preview.classList.remove('hide');
        if (removeBox) {
          const cb = removeBox.querySelector('input');
          cb.disabled = true;      // picking a new photo replaces the old one
          removeBox.classList.add('dim');
        }
      };
      reader.readAsDataURL(file);
    });
  }

  /* URL import: scrape + fill the form */
  const btn = document.getElementById('import-btn');
  const urlInput = document.getElementById('import-url');
  const status = document.getElementById('import-status');
  if (btn && urlInput) {
    async function runImport() {
      const url = urlInput.value.trim();
      if (!url) return;
      btn.disabled = true;
      status.textContent = 'Fetching recipe…';
      status.className = 'import-status';
      try {
        const resp = await fetch('/api/import/analyze', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ url }),
        });
        const data = await resp.json();
        if (!data.ok) throw new Error(data.error || 'Import failed');
        const r = data.recipe;
        document.getElementById('title').value = r.title || '';
        document.getElementById('category').value = r.category || '';
        document.getElementById('difficulty').value = r.difficulty || 'Easy';
        document.getElementById('servings').value = r.servings != null ? r.servings : 2;
        document.getElementById('prep_time').value = r.prep_time != null ? r.prep_time : 10;
        document.getElementById('cook_time').value = r.cook_time != null ? r.cook_time : 20;
        document.getElementById('instructions').value = r.instructions || '';
        document.getElementById('notes').value = r.notes || '';
        setIngredients(r.ingredients || []);
        if (r.image) {
          document.getElementById('image_imported').value = r.image;
          const preview = document.getElementById('img-preview');
          preview.src = '/uploads/' + r.image;
          preview.classList.remove('hide');
        }
        status.textContent = 'Recipe imported — review the details, then save.';
        status.className = 'import-status ok';
      } catch (err) {
        status.textContent = err.message || 'Could not import that recipe.';
        status.className = 'import-status err';
      } finally {
        btn.disabled = false;
      }
    }
    urlInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        runImport();
      }
    });
    btn.addEventListener('click', runImport);

    /* Web Share Target: opening /new?url=… (from the "Share" sheet) skips the
       paste step and imports the shared link straight away. */
    const sharedUrl = new URLSearchParams(location.search).get('url');
    if (sharedUrl) {
      urlInput.value = sharedUrl;
      runImport();
    }
  }
})();