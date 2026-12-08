(function () {
  'use strict';
  const one = function (selector) { return document.querySelector(selector); };
  const all = function (selector) { return Array.from(document.querySelectorAll(selector)); };
  function updateScope(scope) {
    const rows = Array.from(scope.querySelectorAll('[data-searchable]'));
    const scopeId = '#' + scope.id;
    const inputs = all('[data-search-input]').filter(function (input) { return input.getAttribute('data-search-input') === scopeId; });
    const active = one('[data-filter-scope="' + scopeId + '"][aria-pressed="true"]');
    const status = active ? active.getAttribute('data-filter-value') : 'all';
    const query = inputs.map(function (input) { return input.value.toLowerCase().trim(); }).filter(Boolean).join(' ');
    let visible = 0;
    rows.forEach(function (row) {
      const text = (row.getAttribute('data-search-text') || row.textContent).toLowerCase();
      const matchesText = !query || query.split(/\s+/).every(function (word) { return text.includes(word); });
      const matchesStatus = status === 'all' || row.getAttribute('data-status') === status;
      row.hidden = !(matchesText && matchesStatus);
      if (!row.hidden) visible += 1;
    });
    all('[data-result-count]').filter(function (item) { return item.getAttribute('data-result-count') === scopeId; }).forEach(function (item) { item.textContent = String(visible); });
    all('[data-empty-scope]').filter(function (item) { return item.getAttribute('data-empty-scope') === scopeId; }).forEach(function (item) { item.hidden = visible !== 0; });
  }
  all('[data-search-input]').forEach(function (input) {
    input.addEventListener('input', function () { const scope = one(input.getAttribute('data-search-input')); if (scope) updateScope(scope); });
  });
  all('[data-filter-scope]').forEach(function (button) {
    button.addEventListener('click', function () {
      const selector = button.getAttribute('data-filter-scope');
      all('[data-filter-scope]').filter(function (item) { return item.getAttribute('data-filter-scope') === selector; }).forEach(function (item) { item.setAttribute('aria-pressed', String(item === button)); });
      const scope = one(selector); if (scope) updateScope(scope);
    });
  });
  const menu = one('[data-mobile-menu]');
  if (menu) menu.addEventListener('click', function () {
    const opened = document.documentElement.classList.toggle('nav-open');
    menu.setAttribute('aria-expanded', String(opened));
  });
  const shade = one('[data-nav-shade]');
  if (shade) shade.addEventListener('click', function () {
    document.documentElement.classList.remove('nav-open');
    if (menu) menu.setAttribute('aria-expanded', 'false');
  });
  const notification = one('[data-notification-toggle]');
  const noticePanel = one('#notification-panel');
  if (notification && noticePanel) notification.addEventListener('click', function () {
    noticePanel.hidden = !noticePanel.hidden;
    notification.setAttribute('aria-expanded', String(!noticePanel.hidden));
  });
  document.addEventListener('keydown', function (event) {
    if (event.key === 'Escape') {
      document.documentElement.classList.remove('nav-open');
      if (menu) menu.setAttribute('aria-expanded', 'false');
      if (noticePanel) noticePanel.hidden = true;
      if (notification) notification.setAttribute('aria-expanded', 'false');
    }
  });
})();
