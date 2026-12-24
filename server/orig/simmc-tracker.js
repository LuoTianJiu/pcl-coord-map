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
    retry = Math.min(retry + 1, 6);
    clearTimeout(reconnectTimer);
    reconnectTimer = setTimeout(connect, Math.min(1000 * Math.pow(2, retry), 15000));
  }

  function connect() {
    try {
      ws = new WebSocket(WS_URL);
    } catch (e) {
      scheduleReconnect();
      return;
    }
    ws.onopen = function () { retry = 0; };
    ws.onmessage = function (ev) {
      var msg;
      try { msg = JSON.parse(ev.data); } catch (e) { return; }
      handleMessage(msg);
    };
    ws.onclose = function (ev) {
      if (ev && ev.code === 4403) {
        // role check may have raced a fresh promotion; re-check quietly then retry
        clearTimeout(reconnectTimer);
        reconnectTimer = setTimeout(function () {
          checkAllowed().then(function (ok) { if (ok) connect(); });
        }, 2500);
        return;
      }
      scheduleReconnect();
    };
    ws.onerror = function () { try { ws.close(); } catch (e) {} };
  }

  function checkAllowed() {
    return fetch('/auth-api/me', { cache: 'no-store', credentials: 'same-origin' })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (j) {
        var u = j && j.user;
        window.__simmcRole = u ? u.role : null;
        var approved = !!(u && (u.role === 'admin' || u.qq_status === 'approved'));
        return !!(approved && (u.role === 'member' || u.role === 'admin'));
      })
      .catch(function () { return false; });
  }

  function start(allowPlayers) {
    group = L.layerGroup().addTo(map);
    if (allowPlayers) connect();
  }

  function boot() {
    if (!window.__kmap || !window.L) {
      setTimeout(boot, 150);
      return;
    }
    map = window.__kmap;
    L = window.L;
    var scaleReady = fetch('/tiles/minecraft_overworld/settings.json', { cache: 'no-cache' })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (s) {
        if (s && s.zoom && typeof s.zoom.max === 'number') SCALE = Math.pow(2, s.zoom.max);
      })
      .catch(function () {});
    var meReady = checkAllowed();
    Promise.all([scaleReady, meReady]).then(function (res) { start(res[1]); });
  }

  window.__simmcTracker = {
    get users() { return users; },
    get map() { return map; },
    toLatLng: toLatLng
  };

  boot();
})();
