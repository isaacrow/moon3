/*
 * Going between the public catalogue and Moon's own screens (two separate pages) moves as the catalogue does between a
 * book and its author. The page just left stays on the screen until this one is drawn (at most 1.5 s), then it blurs
 * away, this one rises, and Moon's logo glides from its old place to its new one. The styles: src/styles/travel.css and
 * src/opac/opac.css. A browser without this simply opens the page.
 */
(function () {
  if (!('onpagereveal' in window) || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  var entry = performance.getEntriesByType('navigation')[0];
  // Read by the catalogue's opening animation, which would show the logo a second time.
  window.moonArriving = document.referrer.indexOf(location.origin + '/') === 0 && !!entry && entry.type !== 'reload';

  var LOGO = '(moon-logo)', EASE = 'cubic-bezier(0.2, 0.8, 0.2, 1)';
  function logo() {
    if (document.querySelector('[data-screen-loading]')) return null;
    var all = document.querySelectorAll('[data-moon-logo]');
    for (var i = 0; i < all.length; i++) if (all[i].getBoundingClientRect().width > 0) return all[i];
    return null;
  }
  // Leaving: the covers and photos have no place on the next page, and a book shown twice has one name twice, which
  // stops the movement altogether. They go with the page, and get their names back if the reader comes Back to it.
  var unnamed = [];
  addEventListener('pageswap', function (e) {
    if (!e.viewTransition) return;
    document.querySelectorAll('[style*="view-transition-name"]').forEach(function (el) {
      if (el.hasAttribute('data-moon-logo')) return;
      unnamed.push([el, el.style.viewTransitionName]); el.style.viewTransitionName = 'none';
    });
  });
  addEventListener('pageshow', function () {
    unnamed.forEach(function (u) { u[0].style.viewTransitionName = u[1]; }); unnamed = [];
  });
  addEventListener('pagereveal', function (e) {
    var t = e.viewTransition;
    if (!t) { window.moonArriving = false; return; }
    var there = logo();
    if (there && getComputedStyle(there).viewTransitionName !== 'none') return;   // drawn already (Back): the browser glides it
    var mine = [];
    // Left in place, they would steer the logo in the next movement too.
    t.finished.catch(function () {}).then(function () { mine.forEach(function (a) { a.cancel(); }); });
    t.ready.then(function () {
      var parts = document.getAnimations().filter(function (a) { return a.effect && /^::view-transition/.test(a.effect.pseudoElement || ''); });
      parts.forEach(function (a) { a.pause(); });
      var until = performance.now() + 1500;
      (function look() {
        var to = logo();
        if (!to && performance.now() < until) { setTimeout(look, 20); return; }
        if (to && parts.some(function (a) { return a.effect.pseudoElement === '::view-transition-old' + LOGO; })) {
          var r = to.getBoundingClientRect(), root = document.documentElement;
          parts = parts.filter(function (a) { if (a.effect.pseudoElement.indexOf(LOGO) < 0) return true; a.cancel(); return false; });
          var how = { duration: 500, easing: EASE, fill: 'both' };
          mine.push(root.animate([{}, { transform: 'translate(' + r.left + 'px,' + r.top + 'px)', width: r.width + 'px', height: r.height + 'px' }], Object.assign({ pseudoElement: '::view-transition-group' + LOGO }, how)));
          mine.push(root.animate([{ opacity: 1 }, { opacity: 1, offset: 0.6 }, { opacity: 0 }], { duration: 500, fill: 'both', pseudoElement: '::view-transition-old' + LOGO }));
          to.animate([{ opacity: 0 }, { opacity: 0, offset: 0.55 }, { opacity: 1 }], { duration: 500 });
        }
        parts.forEach(function (a) { a.play(); });
      })();
    }).catch(function () {});
  });
})();
