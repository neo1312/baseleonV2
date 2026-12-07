/**
 * POS network monitor.
 * Detects reachability of the (LAN) Django server and when it comes back.
 * Exposes a small global: window.POSNet.
 *
 * States: 'online' | 'offline' | 'reconnecting'
 */
(function () {
  'use strict';

  var HEALTH_URL = '/pos/health/';
  var OPEN_MS = 5000;      // poll cadence while healthy
  var DOWN_MS = 2000;      // poll cadence while offline / reconnecting
  var TIMEOUT_MS = 4000;   // per-request abort timeout

  var state = (navigator.onLine === false) ? 'offline' : 'online';
  var timer = null;
  var inFlight = false;
  var stateCbs = [];
  var reconnectCbs = [];

  function emitState(prev) {
    for (var i = 0; i < stateCbs.length; i++) {
      try { stateCbs[i](state, prev); } catch (e) {}
    }
  }

  function emitReconnect() {
    for (var i = 0; i < reconnectCbs.length; i++) {
      try { reconnectCbs[i](); } catch (e) {}
    }
  }

  function setState(next) {
    if (next === state) return;
    var prev = state;
    state = next;
    emitState(prev);
    // Any transition back into 'online' is a recovery: let listeners resync.
    if (state === 'online') emitReconnect();
  }

  function schedule() {
    if (timer) clearTimeout(timer);
    timer = setTimeout(check, state === 'online' ? OPEN_MS : DOWN_MS);
  }

  function check() {
    if (inFlight) { schedule(); return; }

    if (navigator.onLine === false) {
      if (state !== 'offline') setState('offline');
      schedule();
      return;
    }

    inFlight = true;
    var controller = ('AbortController' in window) ? new AbortController() : null;
    var to = setTimeout(function () {
      if (controller) { try { controller.abort(); } catch (e) {} }
    }, TIMEOUT_MS);

    fetch(HEALTH_URL, {
      method: 'GET',
      cache: 'no-store',
      signal: controller ? controller.signal : undefined,
    })
      .then(function (r) {
        if (!r.ok) throw new Error('HTTP ' + r.status);
        return r.json();
      })
      .then(function (data) {
        clearTimeout(to);
        inFlight = false;
        if (data && data.ok) {
          setState('online');
        } else if (state === 'online') {
          // Server answered but reports unhealthy (e.g. DB down).
          setState('reconnecting');
        }
        schedule();
      })
      .catch(function () {
        clearTimeout(to);
        inFlight = false;
        if (state === 'online') setState('reconnecting');
        else if (state !== 'offline') setState('offline');
        schedule();
      });
  }

  function onWindowOnline() { check(); }
  function onWindowOffline() {
    if (state !== 'offline') setState('offline');
    schedule();
  }

  window.POSNet = {
    init: function (opts) {
      opts = opts || {};
      if (typeof opts.onState === 'function') stateCbs.push(opts.onState);
      if (typeof opts.onReconnect === 'function') reconnectCbs.push(opts.onReconnect);
      // Emit the current state immediately so the UI paints on load.
      emitState(state);
      window.addEventListener('online', onWindowOnline);
      window.addEventListener('offline', onWindowOffline);
      check();
      return state;
    },
    getState: function () { return state; },
    isOnline: function () { return state === 'online'; },
    check: check,
  };
})();
