/**
 * csrf.js — minimal CSRF helpers (classic script, no dependencies).
 *
 * The server sets a readable `csrftoken` cookie (signed double-submit).
 * Mutating requests must echo it back in the X-CSRFToken header.
 * Use csrfFetch(url, opts) anywhere a fetch might change server state.
 */
(function () {
  'use strict';

  var SAFE = ['GET', 'HEAD', 'OPTIONS'];

  function getCookie(name) {
    var match = document.cookie.match(new RegExp('(?:^|;\\s*)' + name + '=([^;]*)'));
    return match ? decodeURIComponent(match[1]) : '';
  }

  function csrfToken() {
    return getCookie('csrftoken');
  }

  function csrfFetch(url, options) {
    var opts = Object.assign({ credentials: 'same-origin' }, options || {});
    var method = (opts.method || 'GET').toUpperCase();

    if (SAFE.indexOf(method) === -1) {
      var headers = new Headers(opts.headers || {});
      headers.set('X-CSRFToken', csrfToken());
      opts.headers = headers;
    }
    return fetch(url, opts);
  }

  window.csrfToken = csrfToken;
  window.csrfFetch = csrfFetch;
})();
