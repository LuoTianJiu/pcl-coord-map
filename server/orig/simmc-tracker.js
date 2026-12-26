/* Injected into the mirrored squaremap frontend: draws tracked players from /ws. */
(function () {
  'use strict';

  var CSS = [
    '.latest-label{background:rgba(20,24,28,.88)!important;color:#fff!important;border:none!important;box-shadow:0 1px 4px rgba(0,0,0,.4)!important;border-radius:6px!important;padding:2px 7px!important;font-size:12px!important;font-weight:600!important;white-space:nowrap!important;}',
    '.latest-label::before{display:none!important;}',
    '.map-popup .leaflet-popup-content-wrapper,.map-popup .leaflet-popup-tip{background:rgba(20,24,28,.94)!important;color:#eef1f4!important;}',
    '.map-popup .leaflet-popup-content{margin:10px 12px!important;}',
    '.map-popup .leaflet-popup-close-button{color:#cfd6dd!important;}',
    '.player-popup-inner{font-size:13px;line-height:1.5;white-space:nowrap;font-family:system-ui,-apple-system,"Segoe UI",sans-serif;}'
  ].join('\n');

  function injectCss() {
    if (document.getElementById('simmc-tracker-style')) return;
    var style = document.createElement('style');
    style.id = 'simmc-tracker-style';
    style.textContent = CSS;
    document.head.appendChild(style);
  }
  injectCss();

  var WS_URL = (location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host + '/ws';
  var SCALE = 8;
  var map = null;
  var L = null;
  var group = null;
  var users = new Map();
  var allowPlayers = false;
  var started = false;
  var lastMsgAt = 0;
  var wsGen = 0;
  var fallbackBusy = false;

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  function hashColor(s) {
    var h = 2166136261;
    for (var i = 0; i < s.length; i++) {
      h ^= s.charCodeAt(i);
      h = Math.imul(h, 16777619);
    }
    var hue = Math.abs(h) % 360;
    return 'hsl(' + hue + ',68%,58%)';
  }

  function toLatLng(x, z) {
    return L.latLng(-z / SCALE, x / SCALE);
  }

  function ensureUser(userId) {
    if (users.has(userId)) return users.get(userId);
    var color = hashColor(userId);
    var halo = L.circleMarker(toLatLng(0, 0), {
      radius: 11, color: color, weight: 1, opacity: 0.55, fill: false, interactive: false
    });
    var marker = L.circleMarker(toLatLng(0, 0), {
      radius: 6.5, color: '#ffffff', weight: 2, fillColor: color, fillOpacity: 1
    });
    var tooltip = L.tooltip({ permanent: true, direction: 'top', offset: [0, -8], className: 'latest-label' });
    marker.bindTooltip(tooltip);
    var entry = { marker: marker, halo: halo, tooltip: tooltip, popupBound: false, latest: null };
    users.set(userId, entry);
    return entry;
  }

  function popupHtml(item) {
    var y = (item.y === null || item.y === undefined) ? '-' : esc(item.y);
    return '<div class="player-popup-inner"><b>' + esc(item.user_id) + '</b><br>X ' +
      esc(item.x) + ' · Y ' + y + ' · Z ' + esc(item.z) + '</div>';
  }

  function applyUpdate(item) {
    if (!map || !L || !group || !item || !item.user_id) return;
    var userId = String(item.user_id);
    var entry = ensureUser(userId);
    entry.latest = item;
    var ll = toLatLng(item.x, item.z);
    if (!group.hasLayer(entry.marker)) {
      group.addLayer(entry.halo);
      group.addLayer(entry.marker);
    }
    entry.marker.setLatLng(ll);
    entry.halo.setLatLng(ll);
    entry.tooltip.setLatLng(ll);
    entry.tooltip.setContent(esc(userId));
    var html = popupHtml(item);
    if (!entry.popupBound) {
      entry.marker.bindPopup(html, { className: 'map-popup', maxWidth: 280, offset: [0, -4], closeButton: true, autoPan: true });
      entry.popupBound = true;
    } else {
      entry.marker.setPopupContent(html);
    }
  }

  function removeUser(userId) {
    var entry = users.get(userId);
    if (!entry) return;
    if (group) {
      group.removeLayer(entry.marker);
      group.removeLayer(entry.halo);
    }
    users.delete(userId);
  }

  function clearUsers() {
    users.forEach(function (entry, key) {
      if (group) {
        group.removeLayer(entry.marker);
        group.removeLayer(entry.halo);
      }
      users.delete(key);
    });
  }

  function handleMessage(msg) {
    if (!msg) return;
    if (msg.type === 'snapshot') {
      var seen = {};
      var list = msg.latest || msg.users || [];
      list.forEach(function (u) {
        if (u && u.user_id) {
          seen[String(u.user_id)] = true;
          applyUpdate(u);
        }
      });
      users.forEach(function (v, k) {
        if (!seen[k]) removeUser(k);
      });
    } else if (msg.type === 'update' && msg.user) {
      applyUpdate(msg.user);
    } else if (msg.type === 'remove-user' && msg.user_id) {
      removeUser(String(msg.user_id));
    } else if (msg.type === 'clear-all') {
      clearUsers();
    }
  }

  var ws = null;
  var retry = 0;
  var reconnectTimer = null;

  function scheduleReconnect() {
    if (!allowPlayers) return;
    if (reconnectTimer) return;
    retry = Math.min(retry + 1, 6);
    var delay = Math.min(1000 * Math.pow(2, retry), 15000);
    reconnectTimer = setTimeout(function () {
      reconnectTimer = null;
      connect();
    }, delay);
  }

  function connect() {
    if (!allowPlayers) return;
    if (reconnectTimer) { clearTimeout(reconnectTimer); reconnectTimer = null; }
    if (ws) {
      var old = ws;
      ws = null;
      old.onopen = old.onmessage = old.onclose = old.onerror = null;
      try { old.close(); } catch (e) {}
    }
    var socket;
    try {
      socket = new WebSocket(WS_URL);
    } catch (e) {
      scheduleReconnect();
      return;
    }
    ws = socket;
    lastMsgAt = Date.now();
    var connectTimer = setTimeout(function () {
      if (ws === socket && socket.readyState === 0) {
        ws = null;
        socket.onopen = socket.onmessage = socket.onclose = socket.onerror = null;
        try { socket.close(); } catch (e) {}
        scheduleReconnect();
      }
    }, 8000);
    socket.onopen = function () {
      if (ws !== socket) return;
      clearTimeout(connectTimer);
      retry = 0;
      lastMsgAt = Date.now();
    };
    socket.onmessage = function (ev) {
      if (ws !== socket) return;
      lastMsgAt = Date.now();
      var msg;
      try { msg = JSON.parse(ev.data); } catch (e) { return; }
      handleMessage(msg);
    };
    socket.onclose = function (ev) {
      if (ws !== socket) return;
      clearTimeout(connectTimer);
      ws = null;
      if (ev && ev.code === 4403) {
        // role check may have raced a fresh promotion; re-check quietly then retry
        if (reconnectTimer) clearTimeout(reconnectTimer);
        var recheck = function () {
          checkAllowed().then(function (res) {
            if (res && res.ok && res.allowed) connect();
            else if (res && res.ok && !res.allowed) { /* permission revoked: stay disconnected */ }
            else if (!reconnectTimer) {
              reconnectTimer = setTimeout(function () { reconnectTimer = null; recheck(); }, 3000);
            }
          });
        };
        reconnectTimer = setTimeout(function () { reconnectTimer = null; recheck(); }, 2500);
        return;
      }
      scheduleReconnect();
    };
    socket.onerror = function () {
      if (ws !== socket) return;
      try { socket.close(); } catch (e) {}
    };
  }

  function reconcilePlayers(list) {
    var seen = {};
    (list || []).forEach(function (p) {
      if (!p || !p.name) return;
      var name = String(p.name);
      seen[name] = true;
      applyUpdate({ user_id: name, x: p.x, y: p.y, z: p.z });
    });
    users.forEach(function (v, k) {
      if (!seen[k]) removeUser(k);
    });
  }

  function syncViaRest() {
    if (!allowPlayers || fallbackBusy) return;
    fallbackBusy = true;
    var controller = (typeof AbortController !== 'undefined') ? new AbortController() : null;
    var timer = controller ? setTimeout(function () { controller.abort(); }, 6000) : null;
    var opts = { cache: 'no-store', credentials: 'same-origin' };
    if (controller) opts.signal = controller.signal;
    fetch('/tiles/players.json', opts)
      .then(function (r) {
        if (timer) clearTimeout(timer);
        return r.ok ? r.json() : null;
      })
      .then(function (data) {
        if (data && Array.isArray(data.players) && users && allowPlayers) reconcilePlayers(data.players);
      })
      .catch(function () { if (timer) clearTimeout(timer); })
      .then(function () { fallbackBusy = false; });
  }

  function watchdogTick() {
    if (!allowPlayers) return;
    var stale = ws && ws.readyState === 1 && (Date.now() - lastMsgAt > 40000);
    if (stale) {
      // Half-open socket: server pings every 20s, so silence means the stream is dead.
      var old = ws;
      ws = null;
      old.onopen = old.onmessage = old.onclose = old.onerror = null;
      try { old.close(); } catch (e) {}
      connect();
      return;
    }
    if ((!ws || ws.readyState === 3) && !reconnectTimer) scheduleReconnect();
  }

  function checkAllowed() {
    var controller = (typeof AbortController !== 'undefined') ? new AbortController() : null;
    var timer = controller ? setTimeout(function () { controller.abort(); }, 7000) : null;
    var opts = { cache: 'no-store', credentials: 'same-origin' };
    if (controller) opts.signal = controller.signal;
    return fetch('/auth-api/me', opts)
      .then(function (r) {
        if (timer) clearTimeout(timer);
        if (r.status === 401) return { ok: true, allowed: false, user: null };
        if (!r.ok) throw new Error('HTTP ' + r.status);
        return r.json().then(function (j) {
          var u = j && j.user;
          window.__simmcRole = u ? u.role : null;
          return { ok: true, allowed: !!(u && !u.disabled && u.can_view_coords), user: u || null };
        });
      })
      .catch(function () {
        if (timer) clearTimeout(timer);
        return { ok: false, allowed: false, user: null };
      });
  }

  function start(allowed) {
    if (started) return;
    started = true;
    allowPlayers = !!allowed;
    group = L.layerGroup().addTo(map);
    if (!allowPlayers) return;
    connect();
    syncViaRest();
    setInterval(watchdogTick, 5000);
    setInterval(function () {
      if (!document.hidden) syncViaRest();
    }, 10000);
    document.addEventListener('visibilitychange', function () {
      if (document.hidden) return;
      if (!ws || ws.readyState === 2 || ws.readyState === 3) connect();
      syncViaRest();
    });
    window.addEventListener('online', function () {
      if (!ws || ws.readyState === 2 || ws.readyState === 3) connect();
      syncViaRest();
    });
    window.addEventListener('pageshow', function () {
      if (!ws || ws.readyState === 2 || ws.readyState === 3) connect();
      syncViaRest();
    });
  }

  function waitAuth() {
    checkAllowed().then(function (res) {
      if (!res || !res.ok) {
        setTimeout(waitAuth, 2000);
        return;
      }
      start(res.allowed);
    });
  }

  function boot() {
    if (!window.__kmap || !window.L) {
      setTimeout(boot, 150);
      return;
    }
    map = window.__kmap;
    L = window.L;
    fetch('/tiles/minecraft_overworld/settings.json', { cache: 'no-cache' })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (s) {
        if (s && s.zoom && typeof s.zoom.max === 'number') SCALE = Math.pow(2, s.zoom.max);
      })
      .catch(function () {})
      .then(waitAuth);
  }

  window.__simmcTracker = {
    get users() { return users; },
    get map() { return map; },
    toLatLng: toLatLng
  };

  boot();
})();
