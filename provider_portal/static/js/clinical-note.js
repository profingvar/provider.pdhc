// Clinical Note (T-0015): live character counter, and no double submit.
(function () {
  document.querySelectorAll('textarea[data-note-counter]').forEach(function (area) {
    var out = document.getElementById(area.dataset.noteCounter);
    var max = area.getAttribute('maxlength');
    // Counts Unicode characters, as the server does, not UTF-16 units.
    function update() { out.textContent = Array.from(area.value).length + ' / ' + max; }
    area.addEventListener('input', update);
    update();
  });
  document.querySelectorAll('form[data-submit-once]').forEach(function (form) {
    form.addEventListener('submit', function () {
      form.querySelectorAll('button[type="submit"]').forEach(function (b) { b.disabled = true; });
    });
  });
  // The text of a refused note exists on the page only: reloading must not
  // send the report again, and leaving asks first.
  document.querySelectorAll('form[data-keep-text]').forEach(function (form) {
    var sending = false;
    window.history.replaceState(null, '', form.dataset.keepText);
    form.addEventListener('submit', function () { sending = true; });
    window.addEventListener('beforeunload', function (event) {
      var typed = Array.from(form.querySelectorAll('textarea'))
        .some(function (area) { return area.value.trim(); });
      if (typed && !sending) { event.preventDefault(); event.returnValue = ''; }
    });
  });
  // A page restored with the Back button must be usable again.
  window.addEventListener('pageshow', function () {
    document.querySelectorAll('form[data-submit-once] button[type="submit"]')
      .forEach(function (b) { b.disabled = false; });
  });
})();
