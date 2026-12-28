/* Chefai in-app help: a small, on-demand "how do I use this?" assistant.
   It only explains app features; it never reads or changes recipes, lists or accounts. */
(function () {
  'use strict';

  var page = location.pathname || '/';
  var built = false;
  var root, backdrop, panel, messagesEl, inputEl, sendBtn, sugEl, closeBtn;
  var busy = false;
  var loadedSuggestions = false;

  var FALLBACK_SUGGESTIONS = [
    'How do I add or import a recipe?',
    'How do I share or keep a recipe private?',
    'How does the meal planner work?',
    'How do I use the shopping list?',
  ];

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }

  function addMessage(text, who) {
    var row = el('div', 'help-msg help-' + who);
    var bubble = el('div', 'help-bubble');
    // Preserve line breaks; keep everything as text (no HTML injection).
    var parts = String(text || '').split('\n');
    parts.forEach(function (line, i) {
      if (i) bubble.appendChild(document.createElement('br'));
      bubble.appendChild(document.createTextNode(line));
    });
    row.appendChild(bubble);
    messagesEl.appendChild(row);
    messagesEl.scrollTop = messagesEl.scrollHeight;
  }

  function setBusy(on) {
    busy = on;
    if (sendBtn) {
      sendBtn.disabled = on;
      sendBtn.textContent = on ? '…' : 'Ask';
    }
  }

  function build() {
    if (built) return;
    built = true;

    root = el('div', 'help-root');
    root.id = 'help-root';
    root.hidden = true;

    backdrop = el('div', 'help-backdrop');
    backdrop.setAttribute('data-help-close', '1');

    panel = el('section', 'help-panel');
    panel.setAttribute('role', 'dialog');
    panel.setAttribute('aria-modal', 'true');
    panel.setAttribute('aria-label', 'Chefai help');

    var head = el('div', 'help-head');
    var titleWrap = el('div', 'help-title-wrap');
    titleWrap.appendChild(el('strong', 'help-title', 'Help & how-to'));
    titleWrap.appendChild(el('small', 'help-sub', 'App help only — can’t see your recipes or lists.'));
    var headBtns = el('div', 'help-head-btns');
    var newBtn = el('button', 'help-icon-btn', '↺');
    newBtn.type = 'button';
    newBtn.title = 'Start over';
    newBtn.setAttribute('aria-label', 'Start over');
    newBtn.addEventListener('click', startOver);
    closeBtn = el('button', 'help-icon-btn', '✕');
    closeBtn.type = 'button';
    closeBtn.title = 'Close';
    closeBtn.setAttribute('aria-label', 'Close help');
    closeBtn.addEventListener('click', closeHelp);
    headBtns.appendChild(newBtn);
    headBtns.appendChild(closeBtn);
    head.appendChild(titleWrap);
    head.appendChild(headBtns);

    var body = el('div', 'help-body');
    messagesEl = el('div', 'help-messages');
    messagesEl.setAttribute('aria-live', 'polite');
    body.appendChild(messagesEl);

    sugEl = el('div', 'help-suggestions');
    sugEl.setAttribute('aria-label', 'Suggested questions');
    body.appendChild(sugEl);

    var form = el('form', 'help-form');
    inputEl = el('input', 'help-input');
    inputEl.type = 'text';
    inputEl.maxLength = 600;
    inputEl.placeholder = 'Ask how to use Chefai…';
    inputEl.setAttribute('autocomplete', 'off');
    inputEl.setAttribute('enterkeyhint', 'send');
    inputEl.setAttribute('aria-label', 'Your question about using Chefai');
    sendBtn = el('button', 'btn btn-primary help-send', 'Ask');
    sendBtn.type = 'submit';
    form.appendChild(inputEl);
    form.appendChild(sendBtn);
    body.appendChild(form);

    panel.appendChild(head);
    panel.appendChild(body);
    root.appendChild(backdrop);
    root.appendChild(panel);
    document.body.appendChild(root);

    form.addEventListener('submit', function (e) {
      e.preventDefault();
      ask(inputEl.value);
    });
    backdrop.addEventListener('click', closeHelp);
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && root && !root.hidden) closeHelp();
    });

    // Header "?" button (inserted before the ☰ menu button) + menu entry.
    var menuBtn = document.getElementById('topmenu-btn');
    if (menuBtn && menuBtn.parentNode) {
      var helpBtn = el('button', 'topmenubtn help-topbtn', '?');
      helpBtn.type = 'button';
      helpBtn.title = 'Help & how-to';
      helpBtn.setAttribute('aria-label', 'Help & how-to');
      helpBtn.addEventListener('click', function (e) { e.stopPropagation(); openHelp(); });
      menuBtn.parentNode.insertBefore(helpBtn, menuBtn);
      // Keep the two buttons as one right-aligned pair.
      menuBtn.classList.add('has-help');
    }
    var menu = document.getElementById('topmenu');
    if (menu) {
      var item = el('a', 'help-menu-item', '❓ Help & how-to');
      item.href = '#help';
      item.addEventListener('click', function (e) {
        e.preventDefault();
        menu.hidden = true;
        openHelp();
      });
      var logout = menu.querySelector('a[href$="/logout"]');
      if (logout) menu.insertBefore(item, logout);
      else menu.appendChild(item);
    }
  }

  function renderSuggestions(list) {
    if (!sugEl) return;
    sugEl.textContent = '';
    (list && list.length ? list : FALLBACK_SUGGESTIONS).slice(0, 4).forEach(function (q) {
      var b = el('button', 'help-chip', q);
      b.type = 'button';
      b.addEventListener('click', function () { ask(q); });
      sugEl.appendChild(b);
    });
  }

  function startOver() {
    messagesEl.textContent = '';
    addMessage('Hi! I can explain how Chefai works — recipes, your shopping list, the meal planner, scanning, sharing, accounts and settings. What would you like to know?', 'bot');
    renderSuggestions(FALLBACK_SUGGESTIONS);
    if (inputEl) inputEl.focus();
  }

  function ask(question) {
    question = String(question || '').trim();
    if (!question || busy) return;
    addMessage(question, 'user');
    inputEl.value = '';
    inputEl.blur();
    setBusy(true);

    fetch('/api/help/ask', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question: question, page: page }),
    }).then(function (r) {
      return r.json().then(function (d) { return { ok: r.ok, data: d }; });
    }).then(function (res) {
      var d = res.data || {};
      if (!res.ok || d.ok === false) {
        addMessage(d.error || 'Sorry — I couldn’t answer that just now. Please try again.', 'bot');
      } else {
        addMessage(d.answer || 'Sorry — I don’t have an answer for that yet.', 'bot');
      }
    }).catch(function () {
      addMessage('I can’t reach the help service right now. Please check your connection and try again.', 'bot');
    }).then(function () {
      setBusy(false);
      inputEl.focus();
    });
  }

  function loadSuggestions() {
    if (loadedSuggestions) return;
    loadedSuggestions = true;
    fetch('/api/help?page=' + encodeURIComponent(page)).then(function (r) {
      return r.json();
    }).then(function (d) {
      if (d && d.suggestions) renderSuggestions(d.suggestions);
    }).catch(function () {});
  }

  function openHelp() {
    build();
    root.hidden = false;
    document.documentElement.classList.add('help-open');
    if (!messagesEl.childNodes.length) startOver();
    loadSuggestions();
    setTimeout(function () { if (inputEl) inputEl.focus(); }, 120);
  }

  function closeHelp() {
    if (!root) return;
    root.hidden = true;
    document.documentElement.classList.remove('help-open');
  }

  // Allow other scripts/pages to open help programmatically.
  window.ChefaiHelp = { open: openHelp, close: closeHelp };

  function init() { build(); }
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
