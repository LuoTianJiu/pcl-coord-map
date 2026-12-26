/* Strategic board + login/role UI injected into the mirrored squaremap page. */
(function () {
  'use strict';

  var ROLE_LABEL = { guest: '游客', member: '成员', admin: '管理员' };
  var KIND_LABEL = { arrow: '箭头', line: '路线', freehand: '自由绘制', rect: '矩形', text: '文字', emoji: '表情', parcel: '地块' };
  var KIND_ICON = { arrow: '➤', line: '〰', freehand: '✏️', rect: '▭', text: 'T', emoji: '🙂', parcel: '▦' };
  var COLORS = ['#e53935', '#fb8c00', '#fdd835', '#43a047', '#00acc1', '#1e88e5', '#8e24aa', '#ffffff', '#111111'];
  var EMOJIS = ['🚩', '⚔️', '🛡️', '🏹', '🔥', '💀', '⭐', '👑', '🏰', '⚠️', '🎯', '🐎', '💰', '⛺', '🚢', '🚀'];

  var map = null;
  var L = null;
  var me = null;
  var boardGroup = null;
  var previewLayers = [];
  var drawings = [];
  var signature = '';
  var pollTimer = null;
  var drawingsFetching = false;
  var drawingsFetchQueued = false;
  var syncFailures = 0;
  var guestPolling = false;
  var tool = null;
  var draft = [];
  var strokeActive = false;
  var currentColor = '#e53935';
  var currentWidth = 4;
  var currentEmoji = '🚩';
  var emojiSize = 32;
  var snapEnabled = false;
  var parcelMode = 'territory';
  var parcelData = null;
  var parcelPromise = null;
  var hoverGroup = null;
  var hoverInfo = null;
  var fontSize = 20;
  var pointerAction = null;
  var lineGuide = null;
  var textEditor = null;
  var els = {};

  var CSS = [
    '#simmc-board-ui,#simmc-board-ui *{box-sizing:border-box}',
    '.sb-chip{position:fixed;top:12px;right:12px;z-index:1200;display:flex;align-items:center;gap:8px;background:rgba(18,22,28,.92);color:#eef2f6;border:1px solid rgba(255,255,255,.14);border-radius:10px;padding:6px 8px 6px 10px;font:12.5px/1.3 system-ui,-apple-system,"Segoe UI",sans-serif;box-shadow:0 6px 22px rgba(0,0,0,.45)}',
    '.sb-chip .sb-user{font-weight:700;max-width:140px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}',
    '.sb-chip .sb-role{font-size:11px;padding:1px 7px;border-radius:999px;background:rgba(255,255,255,.1);color:#cbd5e1;white-space:nowrap}',
    '.sb-chip button{appearance:none;border:1px solid rgba(255,255,255,.16);background:rgba(255,255,255,.06);color:#dfe7ef;font:inherit;font-size:11.5px;padding:4px 8px;border-radius:7px;cursor:pointer}',
    '.sb-chip button:hover{background:rgba(255,255,255,.13)}',
    '.sb-chip .sb-admin-btn{border-color:rgba(217,179,108,.4);color:#f0cf95}',
    '.sb-panel{position:fixed;top:54px;right:12px;width:268px;z-index:1190;background:rgba(18,22,28,.94);border:1px solid rgba(255,255,255,.14);border-radius:12px;color:#e9eef4;font:12.5px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif;box-shadow:0 12px 40px rgba(0,0,0,.5);overflow:hidden}',
    '.sb-panel.collapsed{width:auto}',
    '.sb-panel.collapsed .sb-body{display:none}',
    '.sb-head{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:9px 11px;background:rgba(255,255,255,.045);cursor:pointer;user-select:none;font-weight:700;letter-spacing:.03em}',
    '.sb-head .sb-arrow{color:#9fb0c2;font-size:11px;font-weight:400}',
    '.sb-head .sb-sync{margin-left:auto;font-size:10.5px;font-weight:500;color:#ffb74d;white-space:nowrap}',
    '.sb-body{padding:10px 11px 12px;max-height:calc(100vh - 170px);overflow:auto}',
    '.sb-tools{display:grid;grid-template-columns:repeat(4,1fr);gap:5px;margin-bottom:9px}',
    '.sb-tools button{appearance:none;border:1px solid rgba(255,255,255,.14);background:rgba(255,255,255,.05);color:#dce5ee;border-radius:8px;padding:7px 2px;font:inherit;font-size:11.5px;cursor:pointer;white-space:nowrap}',
    '.sb-tools button:hover{background:rgba(255,255,255,.11)}',
    '.sb-tools button.active{background:#d9b36c;border-color:#d9b36c;color:#24180a;font-weight:700}',
    '.sb-row{display:flex;align-items:center;gap:7px;margin-bottom:8px}',
    '.sb-snap-row{display:flex;align-items:center;gap:6px;font-size:11.5px;color:#cbd5e1;margin:2px 0 7px;cursor:pointer;user-select:none}',
    '.sb-snap-row input{accent-color:#d9b36c}',
    '.sb-parcel-row{display:flex;align-items:center;gap:7px;margin-bottom:8px}',
    '.sb-select{flex:1;height:26px;background:rgba(255,255,255,.06);border:1px solid rgba(255,255,255,.14);border-radius:6px;color:#e8edf3;font:inherit;font-size:11.5px;padding:0 6px}',
    '.sb-hover-info{font-size:11px;color:#9fb4c9;min-height:16px;margin-bottom:6px;line-height:1.45;word-break:break-all}',
    '.sb-label{font-size:11px;color:#9aa7b7;flex:none;width:34px}',
    '.sb-colors{display:flex;gap:5px;flex-wrap:wrap;align-items:center}',
    '.sb-swatch{width:18px;height:18px;border-radius:5px;border:2px solid transparent;cursor:pointer;padding:0;box-shadow:0 0 0 1px rgba(255,255,255,.15)}',
    '.sb-swatch.active{border-color:#fff}',
    '.sb-color-input{width:24px;height:22px;padding:0;border:1px solid rgba(255,255,255,.2);background:transparent;border-radius:5px;cursor:pointer}',
    '.sb-range{flex:1;accent-color:#d9b36c}',
    '.sb-range-val{width:18px;text-align:right;color:#cbd5e1;font-size:11.5px}',
    '.sb-emojis{display:flex;flex-wrap:wrap;gap:4px;margin-bottom:8px}',
    '.sb-emojis button{width:27px;height:27px;font-size:16px;line-height:1;background:rgba(255,255,255,.06);border:1px solid rgba(255,255,255,.12);border-radius:6px;cursor:pointer;padding:0}',
    '.sb-emojis button.active{border-color:#d9b36c;background:rgba(217,179,108,.24)}',
    '.sb-hint{font-size:11.5px;color:#d2bd93;background:rgba(217,179,108,.08);border:1px solid rgba(217,179,108,.22);border-radius:8px;padding:6px 8px;margin-bottom:8px;line-height:1.5}',
    '.sb-actions{display:flex;gap:6px;margin-bottom:8px}',
    '.sb-actions button{flex:1;appearance:none;border:1px solid rgba(255,255,255,.14);background:rgba(255,255,255,.06);color:#e6edf4;border-radius:7px;padding:6px;font:inherit;font-size:11.5px;cursor:pointer}',
    '.sb-actions button.primary{background:#d9b36c;color:#24180a;border-color:#d9b36c;font-weight:700}',
    '.sb-list{border-top:1px solid rgba(255,255,255,.1);padding-top:8px;margin-top:4px;max-height:190px;overflow:auto}',
    '.sb-list-title{font-size:11px;color:#9aa7b7;margin-bottom:4px;display:flex;justify-content:space-between}',
    '.sb-item{display:flex;align-items:center;gap:6px;padding:5px 4px;border-radius:6px;cursor:pointer}',
    '.sb-item:hover{background:rgba(255,255,255,.06)}',
    '.sb-item .sb-kind{width:18px;text-align:center;flex:none}',
    '.sb-item .sb-meta{flex:1;min-width:0}',
    '.sb-item .sb-title{font-size:11.5px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}',
    '.sb-item .sb-sub{font-size:10.5px;color:#8f9bab}',
    '.sb-item .sb-del{background:transparent;border:0;color:#ff8b84;cursor:pointer;font-size:11px;padding:3px 5px;border-radius:5px;flex:none}',
    '.sb-item .sb-del:hover{background:rgba(255,123,114,.16)}',
    '.sb-note{font-size:11.5px;color:#a8b8c8;line-height:1.65}',
    '.sb-empty{font-size:11.5px;color:#778596;text-align:center;padding:10px 0}',
    '.sb-toast{position:fixed;left:50%;bottom:96px;transform:translateX(-50%);z-index:1300;background:rgba(20,24,30,.96);color:#fff;padding:8px 14px;border-radius:9px;border:1px solid rgba(255,255,255,.15);font:13px/1.4 system-ui,sans-serif;box-shadow:0 8px 26px rgba(0,0,0,.5);opacity:0;pointer-events:none;transition:opacity .2s;max-width:90vw;text-align:center}',
    '.sb-toast.show{opacity:1}',
    '.sb-modal{position:fixed;inset:0;z-index:1400;background:rgba(5,8,12,.68);display:none;align-items:center;justify-content:center;padding:16px}',
    '.sb-modal.show{display:flex}',
    '.sb-dialog{width:min(780px,100%);max-height:86vh;background:#151b23;border:1px solid rgba(255,255,255,.15);border-radius:14px;color:#e8edf3;display:flex;flex-direction:column;overflow:hidden;font:12.5px/1.45 system-ui,sans-serif;box-shadow:0 24px 70px rgba(0,0,0,.55)}',
    '.sb-dialog-head{display:flex;justify-content:space-between;align-items:center;padding:12px 14px;border-bottom:1px solid rgba(255,255,255,.1);font-weight:700}',
    '.sb-dialog-head button{appearance:none;border:1px solid rgba(255,255,255,.16);background:rgba(255,255,255,.06);color:#e8edf3;border-radius:7px;padding:4px 9px;cursor:pointer;font:inherit}',
    '.sb-dialog-body{padding:12px 14px;overflow:auto}',
    '.sb-modal-tabs{display:flex;gap:6px;margin-bottom:10px}',
    '.sb-modal-tabs button{appearance:none;border:1px solid rgba(255,255,255,.14);background:rgba(255,255,255,.05);color:#cbd5e1;border-radius:7px;padding:5px 11px;font:inherit;font-size:12px;cursor:pointer}',
    '.sb-modal-tabs button.active{background:#d9b36c;border-color:#d9b36c;color:#24180a;font-weight:700}',
    '.sb-table{width:100%;border-collapse:collapse;font-size:12px}',
    '.sb-table th,.sb-table td{padding:7px 8px;border-bottom:1px solid rgba(255,255,255,.08);text-align:left;vertical-align:middle}',
    '.sb-table th{color:#9aa7b7;font-weight:600}',
    '.sb-table button{appearance:none;border:1px solid rgba(217,179,108,.4);background:rgba(217,179,108,.12);color:#f0cf95;border-radius:6px;padding:3px 7px;font:inherit;font-size:11px;cursor:pointer}',
    '.sb-table button:hover{background:rgba(217,179,108,.24)}',
    '.sb-table .sb-muted{color:#8f9bab}',
    '.sb-role-badge{display:inline-block;padding:1px 7px;border-radius:999px;font-size:11px;background:rgba(255,255,255,.1)}',
    '.sb-emoji-icon{background:none!important;border:none!important}',
    '.sb-arrow-icon{background:none!important;border:none!important}',
    '.leaflet-container.sb-cursor-crosshair{cursor:crosshair!important}',
    '.leaflet-container.sb-cursor-text{cursor:text!important}',
    '.sb-text-input{position:fixed;z-index:1350;min-width:140px;max-width:70vw;background:rgba(15,19,25,.88);border:1px solid rgba(255,255,255,.4);border-radius:6px;padding:2px 6px;outline:none;font-weight:700;font-family:system-ui,-apple-system,"Segoe UI",sans-serif;box-shadow:0 4px 18px rgba(0,0,0,.5);transform:translate(-2px,-50%)}',
    '.sb-text-icon{background:none!important;border:none!important}',
    '.sb-text-icon span{display:block;white-space:pre;font-weight:700;line-height:1.25;font-family:system-ui,-apple-system,"Segoe UI",sans-serif;text-shadow:0 1px 2px rgba(0,0,0,.9),0 0 4px rgba(0,0,0,.75)}',
    '.sb-log-action-create{color:#8ee0ab}',
    '.sb-log-action-delete{color:#ff9a93}',
    '.sb-admin-note{font-size:11.5px;color:#a8b8c8;background:rgba(255,255,255,.04);border:1px solid rgba(255,255,255,.08);border-radius:8px;padding:7px 9px;margin-bottom:9px;line-height:1.55}',
    '.sb-form{padding:2px 0}',
    '.sb-form strong{display:block;margin-bottom:8px}',
    '.sb-edit-head{display:flex;align-items:center;gap:10px;margin-bottom:10px}',
    '.sb-form-row{margin-bottom:8px}',
    '.sb-form-row label{display:block;font-size:11px;color:#9aa7b7;margin-bottom:4px}',
    '.sb-form input[type=text],.sb-form input[type=password],.sb-form select{width:100%;height:32px;background:rgba(255,255,255,.06);border:1px solid rgba(255,255,255,.14);border-radius:7px;color:#e8edf3;padding:0 8px;font:inherit;font-size:12px}',
    '.sb-form label.sb-check{display:flex;align-items:center;gap:7px;margin:8px 0;font-size:12px;color:#dce5ee;cursor:pointer}',
    '.sb-row-btns{display:flex;gap:8px;margin-top:12px;flex-wrap:wrap}',
    '.sb-btn{padding:6px 11px;border-radius:7px;border:1px solid rgba(255,255,255,.15);background:rgba(255,255,255,.06);color:#e8edf3;font:inherit;font-size:12px;cursor:pointer}',
    '.sb-btn.primary{background:#d9b36c;border-color:#d9b36c;color:#24180a;font-weight:700}',
    '.sb-btn.danger{color:#ff9a93;border-color:rgba(255,123,114,.4)}',
    '.sb-btn:disabled{opacity:.45;cursor:not-allowed}',
    '.sb-badge-on{color:#8ee0ab}',
    '.sb-badge-off{color:#8f9bab}',
    '.sb-owner-tag{color:#f0cf95;font-size:10.5px}',
    '.sb-muted-tag{color:#8f9bab;font-size:10.5px}',
    '@media (max-width:720px){.sb-chip{top:8px;right:8px;padding:5px 7px;gap:6px}.sb-chip .sb-user{max-width:86px}.sb-panel{top:46px;right:8px;width:238px}.sb-body{max-height:calc(100vh - 190px)}}'
  ].join('\n');

  function injectCss() {
    if (document.getElementById('simmc-board-style')) return;
    var style = document.createElement('style');
    style.id = 'simmc-board-style';
    style.textContent = CSS;
    document.head.appendChild(style);
  }

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    return node;
  }

  function fmtTime(ms) {
    if (!ms) return '';
    var d = new Date(ms);
    var pad = function (n) { return n < 10 ? '0' + n : '' + n; };
    return (d.getMonth() + 1) + '-' + pad(d.getDate()) + ' ' + pad(d.getHours()) + ':' + pad(d.getMinutes());
  }

  var toastTimer = null;
  function toast(text) {
    var box = els.toast;
    if (!box) return;
    box.textContent = text;
    box.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { box.classList.remove('show'); }, 2400);
  }

  function api(path, method, body, timeoutMs) {
    var controller = (typeof AbortController !== 'undefined') ? new AbortController() : null;
    var timer = controller ? setTimeout(function () { controller.abort(); }, timeoutMs || 8000) : null;
    var opts = { method: method || 'GET', credentials: 'same-origin', cache: 'no-store', headers: { 'Accept': 'application/json' } };
    if (controller) opts.signal = controller.signal;
    if (body !== undefined) {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(body);
    }
    return fetch(path, opts).then(function (res) {
      if (timer) clearTimeout(timer);
      return res.json().catch(function () { return { ok: false, error: '服务器返回异常（' + res.status + '）' }; }).then(function (data) {
        data._status = res.status;
        if (res.status === 401) {
          location.replace('/login?next=' + encodeURIComponent(location.pathname + location.search));
        }
        return data;
      });
    }).catch(function () {
      if (timer) clearTimeout(timer);
      return { ok: false, error: '请求超时，稍后自动重试', _timeout: true };
    });
  }

  function isMember() {
    return !!(me && me.can_draw && !me.disabled);
  }

  function isManager() {
    return !!(me && me.can_manage && !me.disabled);
  }

  // ------------------------------------------------------------- preview / drawing
  function ensurePane() {
    if (!map.getPane('simmcBoardPane')) {
      var pane = map.createPane('simmcBoardPane');
      pane.style.zIndex = '455';
      pane.style.pointerEvents = 'none';
    }
  }

  function latLngs(points) {
    return points.map(function (p) { return [Number(p[0]), Number(p[1])]; });
  }

  function addPreview(layer) {
    layer.addTo(map);
    previewLayers.push(layer);
    return layer;
  }

  function clearPreview() {
    previewLayers.forEach(function (l) { if (map.hasLayer(l)) map.removeLayer(l); });
    previewLayers = [];
  }

  function removeLineGuide() {
    if (lineGuide) {
      if (map && map.hasLayer(lineGuide)) map.removeLayer(lineGuide);
      lineGuide = null;
    }
  }

  function rotateArrowElement(el, deg) {
    if (!el) return;
    var svg = el.querySelector('svg');
    if (svg) svg.style.transform = 'rotate(' + deg.toFixed(1) + 'deg)';
  }

  function clearPointerAction() {
    if (!pointerAction) return;
    var pa = pointerAction;
    pointerAction = null;
    try { map.getContainer().releasePointerCapture(pa.pointerId); } catch (e) {}
    if (pa.head && map.hasLayer(pa.head)) map.removeLayer(pa.head);
    map.dragging.enable();
  }

  function closeTextEditor(save) {
    if (textEditor && textEditor.finish) textEditor.finish(!!save);
  }

  function clearDraft() {
    clearPointerAction();
    removeLineGuide();
    closeTextEditor(false);
    draft = [];
    strokeActive = false;
    clearPreview();
    map.dragging.enable();
    updateHint();
  }

  function arrowSvg(color, angleDeg) {
    return '<svg width="18" height="18" viewBox="0 0 18 18" style="display:block;transform:rotate(' + angleDeg.toFixed(1) + 'deg);transform-origin:50% 50%;filter:drop-shadow(0 1px 2px rgba(0,0,0,.45))">' +
      '<path d="M17 9 L1 1.5 L5 9 L1 16.5 Z" fill="' + color + '"/></svg>';
  }

  function arrowAngle(p1, p2) {
    var dx = p2[1] - p1[1];
    var dy = -(p2[0] - p1[0]);
    return Math.atan2(dy, dx) * 180 / Math.PI;
  }

  function decodeRuns(b64, length) {
    var out = new Uint16Array(length);
    if (!b64) return out;
    var bin = atob(b64);
    var pos = 0;
    for (var r = 0; r + 3 < bin.length; r += 4) {
      var value = bin.charCodeAt(r) | (bin.charCodeAt(r + 1) << 8);
      var count = bin.charCodeAt(r + 2) | (bin.charCodeAt(r + 3) << 8);
      if (pos + count > length) count = length - pos;
      if (count > 0) { out.fill(value, pos, pos + count); pos += count; }
    }
    return out;
  }

  function loadParcelData() {
    if (parcelData) return Promise.resolve(parcelData);
    if (parcelPromise) return parcelPromise;
    parcelPromise = fetch('/tiles/minecraft_overworld/warzone.json', { cache: 'no-cache', credentials: 'same-origin' })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (doc) {
        if (!doc || !doc.grid) return null;
        var W = Number(doc.grid.width) || 0;
        var H = Number(doc.grid.height) || 0;
        if (!W || !H) return null;
        parcelData = {
          width: W, height: H,
          originX: Number(doc.grid.originX) || 0,
          originZ: Number(doc.grid.originZ) || 0,
          territory: decodeRuns(doc.grid.territory, W * H),
          control: decodeRuns(doc.grid.control, W * H),
          territories: doc.territories || [],
          cities: doc.cities || [],
          nations: doc.nations || [],
          cellCache: new Map()
        };
        if (drawings.length) renderDrawings();
        return parcelData;
      })
      .catch(function () { return null; });
    return parcelPromise;
  }

  function charInfoAt(latlng) {
    if (!parcelData) return null;
    var wx = latlng.lng * 8;
    var wz = -latlng.lat * 8;
    var col = Math.floor(wx / 16) - parcelData.originX;
    var row = Math.floor(wz / 16) - parcelData.originZ;
    if (col < 0 || row < 0 || col >= parcelData.width || row >= parcelData.height) return null;
    var cx = col + parcelData.originX;
    var cz = row + parcelData.originZ;
    var idx = row * parcelData.width + col;
    var tv = parcelData.territory[idx] || 0;
    var cv = parcelData.control[idx] || 0;
    var territory = tv > 0 ? parcelData.territories[tv - 1] : null;
    var city = cv > 0 ? parcelData.cities[cv - 1] : null;
    var ownerCity = null;
    var nation = null;
    if (territory && typeof territory.owner === 'number') {
      ownerCity = parcelData.cities[territory.owner] || parcelData.cities[territory.owner - 1] || null;
      if (ownerCity && typeof ownerCity.nation === 'number') {
        nation = parcelData.nations[ownerCity.nation] || parcelData.nations[ownerCity.nation - 1] || null;
      }
    }
    return { cx: cx, cz: cz, col: col, row: row, territoryIndex: tv, territory: territory, city: city, ownerCity: ownerCity, nation: nation };
  }

  function chunkCenter(info) {
    return L.latLng(-(info.cz * 2 + 1), info.cx * 2 + 1);
  }

  function chunkBounds(cx, cz) {
    var west = cx * 2, east = (cx + 1) * 2;
    var north = -(cz * 2), south = -((cz + 1) * 2);
    return L.latLngBounds([south, west], [north, east]);
  }

  function snapLatLng(latlng) {
    if (!snapEnabled || !parcelData) return latlng;
    var info = charInfoAt(latlng);
    return info ? chunkCenter(info) : latlng;
  }

  function parcelCells(tv) {
    if (!parcelData || !tv) return null;
    if (parcelData.cellCache.has(tv)) return parcelData.cellCache.get(tv);
    var W = parcelData.width, H = parcelData.height, grid = parcelData.territory;
    var ox = parcelData.originX, oz = parcelData.originZ;
    var runs = [];
    var minx = 1e9, maxx = -1e9, minz = 1e9, maxz = -1e9;
    var cells = 0;
    for (var row = 0; row < H; row++) {
      var base = row * W;
      var col = 0;
      while (col < W) {
        if (grid[base + col] === tv) {
          var start = col;
          while (col < W && grid[base + col] === tv) col++;
          var cx1 = start + ox, cx2 = (col - 1) + ox, cz = row + oz;
          runs.push([cx1, cx2, cz]);
          cells += col - start;
          if (cx1 < minx) minx = cx1;
          if (cx2 > maxx) maxx = cx2;
          if (cz < minz) minz = cz;
          if (cz > maxz) maxz = cz;
        } else {
          col++;
        }
      }
    }
    var res = runs.length ? { runs: runs, cells: cells, bounds: [minx, minz, maxx, maxz] } : null;
    parcelData.cellCache.set(tv, res);
    return res;
  }

  function updateHover(latlng) {
    if (!hoverGroup) return;
    hoverGroup.clearLayers();
    if (!tool || !isMember() || !parcelData) {
      if (els.hoverInfo) els.hoverInfo.textContent = '';
      return;
    }
    var info = charInfoAt(latlng);
    if (!info) {
      if (els.hoverInfo) els.hoverInfo.textContent = '地图范围外';
      return;
    }
    hoverGroup.addLayer(L.rectangle(chunkBounds(info.cx, info.cz), {
      pane: 'simmcBoardPane', color: '#ffffff', weight: 1.5, opacity: 0.8,
      fill: false, dashArray: '4 4', interactive: false
    }));
    if (els.hoverInfo) {
      var parts = [];
      if (info.territory) parts.push('领土 ' + info.territory.name);
      else parts.push('无领土');
      if (info.nation) parts.push(info.nation.name);
      if (info.ownerCity) parts.push(info.ownerCity.name);
      if (info.city) parts.push('核心 ' + info.city.name);
      parts.push('区块 ' + info.cx + ',' + info.cz);
      els.hoverInfo.textContent = parts.join(' · ');
    }
  }

  function renderDrawings() {
    if (!boardGroup) return;
    boardGroup.clearLayers();
    drawings.forEach(function (d) {
      var g = d.geometry || {};
      if (d.kind === 'parcel') {
        var rings = [];
        var bounds = null;
        if (parcelData && g.mode === 'territory' && g.territory_index) {
          var pc = parcelCells(g.territory_index);
          if (pc && pc.runs.length) {
            pc.runs.forEach(function (run) {
              var cx1 = run[0], cx2 = run[1], cz = run[2];
              var w = cx1 * 2, e = (cx2 + 1) * 2, n = -(cz * 2), so = -((cz + 1) * 2);
              rings.push([[so, w], [so, e], [n, e], [n, w]]);
            });
            var b = pc.bounds;
            bounds = [[-(b[3] + 1) * 2, b[0] * 2], [-b[1] * 2, (b[2] + 1) * 2]];
          }
        }
        if (!rings.length && g.cell && g.cell.length === 2) {
          var cx = Number(g.cell[0]) || 0, cz = Number(g.cell[1]) || 0;
          var w2 = cx * 2, e2 = (cx + 1) * 2, n2 = -(cz * 2), s2 = -((cz + 1) * 2);
          rings.push([[s2, w2], [s2, e2], [n2, e2], [n2, w2]]);
          bounds = [[s2, w2], [n2, e2]];
        }
        if (rings.length) {
          boardGroup.addLayer(L.polygon(rings, {
            pane: 'simmcBoardPane', stroke: false,
            fillColor: d.color || '#e53935', fillOpacity: 0.32, interactive: false
          }));
          d._focus = bounds;
        }
        return;
      }
      if (d.kind === 'rect') {
        var rpts = latLngs(g.points || []);
        if (rpts.length >= 2) {
          var bnd = L.latLngBounds(rpts[0], rpts[1]);
          boardGroup.addLayer(L.rectangle(bnd, {
            pane: 'simmcBoardPane', color: d.color || '#e53935',
            weight: Math.max(1, Math.min(16, Number(d.width) || 4)), opacity: 0.9,
            fillColor: d.color || '#e53935', fillOpacity: 0.16, interactive: false
          }));
          d._focus = bnd;
        }
        return;
      }
      if (d.kind === 'text') {
        var tpt = g.point || [0, 0];
        var tsize = Math.max(10, Math.min(96, Number(g.font_size) || 20));
        var tcolor = d.color || '#ffffff';
        if (!/^#[0-9a-fA-F]{6}$/.test(tcolor)) tcolor = '#ffffff';
        var html = '<span style="color:' + tcolor + ';font-size:' + tsize + 'px">' + esc(g.text || '').replace(/\n/g, '<br>') + '</span>';
        boardGroup.addLayer(L.marker([tpt[0], tpt[1]], {
          pane: 'simmcBoardPane', interactive: false,
          icon: L.divIcon({ className: 'sb-text-icon', html: html, iconSize: null, iconAnchor: [0, tsize * 0.6] })
        }));
        d._focus = [tpt[0], tpt[1]];
        return;
      }
      if (d.kind === 'emoji') {
        var pt = g.point || [0, 0];
        var size = Math.max(12, Math.min(96, Number(d.size) || 32));
        var marker = L.marker([pt[0], pt[1]], {
          pane: 'simmcBoardPane',
          interactive: false,
          icon: L.divIcon({
            className: 'sb-emoji-icon',
            html: '<span style="font-size:' + size + 'px;line-height:1;display:block">' + esc(d.emoji || '🚩') + '</span>',
            iconSize: [size, size],
            iconAnchor: [size / 2, size / 2]
          })
        });
        boardGroup.addLayer(marker);
        d._focus = [pt[0], pt[1]];
        return;
      }
      var pts = latLngs(g.points || []);
      if (pts.length < 2) return;
      var line = L.polyline(pts, {
        pane: 'simmcBoardPane',
        color: d.color || '#e53935',
        weight: Math.max(1, Math.min(16, Number(d.width) || 4)),
        opacity: 0.92,
        lineCap: 'round',
        lineJoin: 'round',
        interactive: false
      });
      boardGroup.addLayer(line);
      if (d.kind === 'arrow') {
        var end = pts[pts.length - 1];
        var prev = pts[pts.length - 2];
        var head = L.marker(end, {
          pane: 'simmcBoardPane',
          interactive: false,
          icon: L.divIcon({
            className: 'sb-arrow-icon',
            html: arrowSvg(d.color || '#e53935', arrowAngle(prev, end)),
            iconSize: [18, 18],
            iconAnchor: [9, 9]
          })
        });
        boardGroup.addLayer(head);
      }
      d._focus = pts;
    });
  }

  function renderList() {
    if (!els.list) return;
    els.list.textContent = '';
    var title = el('div', 'sb-list-title');
    title.appendChild(el('span', null, '绘制记录'));
    title.appendChild(el('span', null, drawings.length + ' 条'));
    els.list.appendChild(title);
    if (!drawings.length) {
      els.list.appendChild(el('div', 'sb-empty', isMember() ? '还没有绘制内容，选择上方工具开始绘制' : '暂无绘制内容'));
      return;
    }
    var canSeeDelete = isMember();
    drawings.slice().reverse().forEach(function (d) {
      var item = el('div', 'sb-item');
      item.appendChild(el('span', 'sb-kind', d.kind === 'emoji' ? (d.emoji || '🙂') : (KIND_ICON[d.kind] || '•')));
      var meta = el('div', 'sb-meta');
      var kindText = d.kind === 'parcel'
        ? ('地块' + (d.geometry && d.geometry.territory_name ? ' ' + d.geometry.territory_name : (d.geometry && d.geometry.cell ? ' ' + d.geometry.cell.join(',') : '')))
        : (KIND_LABEL[d.kind] || d.kind);
      meta.appendChild(el('div', 'sb-title', d.username + ' · ' + kindText));
      meta.appendChild(el('div', 'sb-sub', fmtTime(d.created_ms)));
      item.appendChild(meta);
      if (canSeeDelete && (me.can_manage || d.user_id === me.id)) {
        var del = el('button', 'sb-del', '删除');
        del.type = 'button';
        del.addEventListener('click', function (ev) {
          ev.stopPropagation();
          api('/auth-api/drawings/' + d.id, 'DELETE').then(function (res) {
            if (!res.ok) { toast(res.error || '删除失败'); return; }
            toast('已删除');
            fetchDrawings(true);
          }).catch(function () { toast('网络错误'); });
        });
        item.appendChild(del);
      }
      item.addEventListener('click', function () {
        if (!d._focus) return;
        if (typeof d._focus[0] === 'number') {
          map.setView([d._focus[0], d._focus[1]], Math.max(map.getZoom(), 3));
        } else if (d._focus instanceof L.LatLngBounds) {
          map.fitBounds(d._focus, { padding: [80, 80], maxZoom: 4 });
        } else if (Array.isArray(d._focus) && d._focus.length) {
          if (d._focus.length === 1) map.setView(d._focus[0], Math.max(map.getZoom(), 3));
          else map.fitBounds(L.latLngBounds(d._focus), { padding: [80, 80], maxZoom: 4 });
        }
      });
      els.list.appendChild(item);
    });
  }

  function updateSyncBadge() {
    if (!els.sync) return;
    els.sync.textContent = syncFailures >= 2 ? '同步异常，重试中' : '';
  }

  function fetchDrawings(force) {
    if (!isMember()) return Promise.resolve();
    if (drawingsFetching) {
      if (force) drawingsFetchQueued = true;
      return Promise.resolve();
    }
    drawingsFetching = true;
    var done = function () {
      drawingsFetching = false;
      if (drawingsFetchQueued) {
        drawingsFetchQueued = false;
        fetchDrawings(true);
      }
    };
    return api('/auth-api/drawings', 'GET', undefined, 7000).then(function (data) {
      if (!data.ok) {
        syncFailures += 1;
        updateSyncBadge();
        return;
      }
      syncFailures = 0;
      updateSyncBadge();
      var next = data.drawings || [];
      var sig = JSON.stringify(next);
      if (!force && sig === signature) return;
      signature = sig;
      drawings = next;
      renderDrawings();
      renderList();
    }).catch(function () {
      syncFailures += 1;
      updateSyncBadge();
    }).then(done);
  }

  function submitDrawing(payload) {
    return api('/auth-api/drawings', 'POST', payload).then(function (res) {
      if (!res.ok) {
        toast(res.error || '保存失败');
        return false;
      }
      toast('已记录到战略板');
      fetchDrawings(true);
      return true;
    }).catch(function () {
      toast('网络错误，保存失败');
      return false;
    });
  }

  // ------------------------------------------------------------- tools
  function updateHint() {
    if (!els.hint) return;
    if (!isMember()) { els.hint.textContent = ''; els.hint.hidden = true; return; }
    var text = '';
    if (tool === 'arrow') text = '按住鼠标左键从起点拖到终点绘制箭头（松开完成，Esc 取消）';
    else if (tool === 'line') text = draft.length ? ('已选 ' + draft.length + ' 个点：双击 / Enter / 点「完成」结束（Esc 取消）') : '依次点击地图添加路线节点';
    else if (tool === 'freehand') text = '按住鼠标左键拖动自由绘制（松开完成，Esc 取消）';
    else if (tool === 'rect') text = '按住鼠标左键拖动绘制矩形（松开完成，Esc 取消）';
    else if (tool === 'text') text = '点击地图输入文字，回车确认，Esc 取消（可调字号和颜色）';
    else if (tool === 'emoji') text = '选择表情后，点击地图放置（可连续放置多个）';
    else if (tool === 'parcel') text = parcelMode === 'territory' ? '点击已有地块：按领土边界整块填充（无领土时填充当前 16×16 区块）；按住 Shift 可填充单个区块' : '点击地图：填充当前 16×16 区块';
    els.hint.textContent = text;
    els.hint.hidden = !text;
    if (els.parcelRow) els.parcelRow.style.display = tool === 'parcel' ? 'flex' : 'none';
    if (els.fontRow) els.fontRow.style.display = tool === 'text' ? 'flex' : 'none';
    if (els.actions) els.actions.style.display = (tool === 'line' && draft.length) ? 'flex' : 'none';
    if (els.finishBtn) els.finishBtn.style.display = tool === 'line' ? '' : 'none';
  }

  function updateCursor() {
    var c = map.getContainer();
    c.classList.toggle('sb-cursor-crosshair', !!tool && tool !== 'text');
    c.classList.toggle('sb-cursor-text', tool === 'text');
    c.style.touchAction = (tool === 'freehand' || tool === 'arrow' || tool === 'rect') ? 'none' : '';
  }

  function updateToolButtons() {
    if (!els.panel) return;
    Array.prototype.forEach.call(els.panel.querySelectorAll('[data-tool]'), function (btn) {
      btn.classList.toggle('active', btn.getAttribute('data-tool') === tool);
    });
  }

  function setTool(next) {
    if (!isMember()) return;
    closeTextEditor(false);
    clearDraft();
    removeLineGuide();
    tool = (tool === next) ? null : next;
    if (tool === 'line') map.doubleClickZoom.disable(); else map.doubleClickZoom.enable();
    updateToolButtons();
    updateCursor();
    updateHint();
    if (hoverGroup) hoverGroup.clearLayers();
    if (els.hoverInfo) els.hoverInfo.textContent = '';
  }

  function renderDraftPreview() {
    clearPreview();
    if (tool === 'line') {
      if (draft.length >= 2) {
        addPreview(L.polyline(draft, { pane: 'simmcBoardPane', color: currentColor, weight: currentWidth, opacity: 0.75, dashArray: '6 5', interactive: false }));
      }
      draft.forEach(function (p) {
        addPreview(L.circleMarker(p, { pane: 'simmcBoardPane', radius: 3.5, color: '#fff', weight: 1.5, fillColor: currentColor, fillOpacity: 1, interactive: false }));
      });
    }
  }

  function updateLineGuide(ll) {
    if (!draft.length) return;
    var pts = [draft[draft.length - 1], ll];
    if (!lineGuide) {
      lineGuide = L.polyline(pts, { pane: 'simmcBoardPane', color: currentColor, weight: currentWidth, opacity: 0.55, dashArray: '4 5', interactive: false }).addTo(map);
    } else {
      lineGuide.setLatLngs(pts);
    }
  }

  function openTextEditor(e, latlng) {
    closeTextEditor(false);
    var input = document.createElement('input');
    input.type = 'text';
    input.className = 'sb-text-input';
    input.maxLength = 200;
    input.placeholder = '输入文字…';
    var oe = e.originalEvent || {};
    var x = (oe.clientX != null) ? oe.clientX : 0;
    var y = (oe.clientY != null) ? oe.clientY : 0;
    input.style.left = Math.round(x) + 'px';
    input.style.top = Math.round(y) + 'px';
    input.style.color = currentColor;
    input.style.fontSize = Math.max(12, Math.min(40, fontSize)) + 'px';
    document.body.appendChild(input);
    var composing = false;
    var finished = false;
    var editor = {
      input: input,
      finish: function (save) {
        if (finished) return;
        finished = true;
        var val = input.value.trim();
        if (input.parentNode) input.parentNode.removeChild(input);
        if (textEditor === editor) textEditor = null;
        if (save && val) {
          submitDrawing({ kind: 'text', color: currentColor, width: 1, text: val, font_size: fontSize, point: [latlng.lat, latlng.lng] });
        }
      }
    };
    textEditor = editor;
    input.addEventListener('compositionstart', function () { composing = true; });
    input.addEventListener('compositionend', function () { composing = false; });
    input.addEventListener('keydown', function (ev) {
      if (ev.isComposing || composing || ev.keyCode === 229) return;
      if (ev.key === 'Enter') { ev.preventDefault(); ev.stopPropagation(); editor.finish(true); }
      else if (ev.key === 'Escape') { ev.preventDefault(); ev.stopPropagation(); editor.finish(false); }
      else { ev.stopPropagation(); }
    });
    input.addEventListener('blur', function () {
      if (textEditor === editor) setTimeout(function () { if (textEditor === editor) editor.finish(false); }, 120);
    });
    setTimeout(function () { try { input.focus(); } catch (e) {} }, 10);
  }

  function onMapClick(e) {
    if (!tool || !isMember()) return;
    if (tool === 'arrow' || tool === 'freehand' || tool === 'rect') return;
    var raw = e.latlng;
    if (tool === 'parcel') {
      var info = charInfoAt(raw);
      if (!info) { toast('这里不在已有地块范围内'); return; }
      var useTerritory = parcelMode === 'territory' && !(e.originalEvent && e.originalEvent.shiftKey) && info.territoryIndex && info.territory;
      submitDrawing({
        kind: 'parcel', color: currentColor, width: 1,
        cell: [info.cx, info.cz],
        mode: useTerritory ? 'territory' : 'cell',
        territory_index: useTerritory ? info.territoryIndex : null,
        territory_id: useTerritory && info.territory ? info.territory.id : null,
        territory_name: useTerritory && info.territory ? info.territory.name : ''
      });
      return;
    }
    if (tool === 'text') {
      if (textEditor) return;
      openTextEditor(e, snapLatLng(raw));
      return;
    }
    var ll = snapLatLng(raw);
    if (tool === 'line') {
      var last = draft[draft.length - 1];
      if (last && map.distance(last, ll) < 0.2) return;
      draft.push(ll);
      renderDraftPreview();
      updateLineGuide(ll);
      updateHint();
    } else if (tool === 'emoji') {
      submitDrawing({ kind: 'emoji', color: currentColor, width: currentWidth, emoji: currentEmoji, size: emojiSize, point: [ll.lat, ll.lng] });
    }
  }

  function onMapDblClick(e) {
    if (tool === 'line' && isMember()) {
      if (e && e.originalEvent) { e.originalEvent.preventDefault(); e.originalEvent.stopPropagation(); }
      finishLine();
    }
  }

  function finishLine() {
    if (tool !== 'line') return;
    var pts = draft.slice();
    if (pts.length > 1) {
      var a = pts[pts.length - 1], b = pts[pts.length - 2];
      if (Math.abs(a.lat - b.lat) < 1e-7 && Math.abs(a.lng - b.lng) < 1e-7) pts.pop();
    }
    if (pts.length < 2) { toast('路线至少需要 2 个点'); return; }
    draft = [];
    clearPreview();
    removeLineGuide();
    submitDrawing({ kind: 'line', color: currentColor, width: currentWidth, points: pts.map(function (p) { return [p.lat, p.lng]; }) });
    updateHint();
  }

  function onMapMouseMove(e) {
    if (!tool || !isMember()) return;
    updateHover(e.latlng);
    if (tool === 'line' && draft.length) {
      updateLineGuide(snapLatLng(e.latlng));
    }
  }

  // unified pointer drag handlers: arrow / freehand / rect
  function pointerLatLng(e) {
    return snapLatLng(map.mouseEventToLatLng(e));
  }

  function onPointerDown(e) {
    if (!tool || !isMember() || e.button !== 0) return;
    if (!(tool === 'freehand' || tool === 'arrow' || tool === 'rect')) return;
    e.preventDefault();
    e.stopPropagation();
    closeTextEditor(false);
    clearPointerAction();
    removeLineGuide();
    clearPreview();
    var start = pointerLatLng(e);
    pointerAction = { tool: tool, pointerId: e.pointerId, start: start, current: start };
    map.dragging.disable();
    if (tool === 'freehand') {
      pointerAction.line = addPreview(L.polyline([start], { pane: 'simmcBoardPane', color: currentColor, weight: currentWidth, opacity: 0.88, interactive: false, lineCap: 'round', lineJoin: 'round' }));
    } else if (tool === 'arrow') {
      pointerAction.line = addPreview(L.polyline([start, start], { pane: 'simmcBoardPane', color: currentColor, weight: currentWidth, opacity: 0.85, interactive: false, lineCap: 'round' }));
      pointerAction.head = L.marker(start, {
        pane: 'simmcBoardPane', interactive: false,
        icon: L.divIcon({ className: 'sb-arrow-icon', html: arrowSvg(currentColor, 0), iconSize: [18, 18], iconAnchor: [9, 9] })
      }).addTo(map);
    } else if (tool === 'rect') {
      pointerAction.rect = addPreview(L.rectangle(L.latLngBounds(start, start), {
        pane: 'simmcBoardPane', color: currentColor, weight: currentWidth, opacity: 0.85,
        fillColor: currentColor, fillOpacity: 0.16, dashArray: '5 4', interactive: false
      }));
    }
    try { map.getContainer().setPointerCapture(e.pointerId); } catch (err) {}
    updateHover(map.mouseEventToLatLng(e));
  }

  function onPointerMove(e) {
    if (!pointerAction) return;
    e.preventDefault();
    var raw = map.mouseEventToLatLng(e);
    updateHover(raw);
    var cur = snapLatLng(raw);
    var pa = pointerAction;
    if (pa.tool === 'freehand') {
      var pts = pa.line.getLatLngs();
      var last = pts[pts.length - 1];
      if (last && map.distance(last, cur) < 0.12) return;
      pa.line.addLatLng(cur);
      pa.current = cur;
    } else if (pa.tool === 'arrow') {
      pa.current = cur;
      pa.line.setLatLngs([pa.start, cur]);
      if (pa.head) {
        pa.head.setLatLng(cur);
        rotateArrowElement(pa.head.getElement(), arrowAngle([pa.start.lat, pa.start.lng], [cur.lat, cur.lng]));
      }
    } else if (pa.tool === 'rect') {
      pa.current = cur;
      pa.rect.setBounds(L.latLngBounds(pa.start, cur));
    }
  }

  function onPointerUp(e) {
    if (!pointerAction) return;
    e.preventDefault();
    e.stopPropagation();
    var pa = pointerAction;
    pointerAction = null;
    try { map.getContainer().releasePointerCapture(pa.pointerId); } catch (err) {}
    if (pa.head && map.hasLayer(pa.head)) map.removeLayer(pa.head);
    map.dragging.enable();
    if (pa.tool === 'freehand') {
      var pts = pa.line.getLatLngs();
      clearPreview();
      var arr = pts.map(function (p) { return [p.lat, p.lng]; });
      if (arr.length >= 2) submitDrawing({ kind: 'freehand', color: currentColor, width: currentWidth, points: arr });
    } else if (pa.tool === 'arrow') {
      var cur = pa.current;
      clearPreview();
      if (pa.start && cur && map.distance(pa.start, cur) >= 1.2) {
        submitDrawing({ kind: 'arrow', color: currentColor, width: currentWidth, points: [[pa.start.lat, pa.start.lng], [cur.lat, cur.lng]] });
      }
    } else if (pa.tool === 'rect') {
      var a = pa.start, b = pa.current;
      clearPreview();
      if (a && b && Math.abs(a.lat - b.lat) > 0.01 && Math.abs(a.lng - b.lng) > 0.01) {
        submitDrawing({ kind: 'rect', color: currentColor, width: currentWidth, points: [[a.lat, a.lng], [b.lat, b.lng]] });
      }
    }
    updateHint();
  }

  function onPointerCancel() {
    if (!pointerAction) return;
    clearPointerAction();
    clearPreview();
    updateHint();
  }

  function undoLastMine() {
    if (!me) return;
    var mine = drawings.filter(function (d) { return d.user_id === me.id; });
    if (!mine.length) { toast('没有可撤销的绘制'); return; }
    var last = mine[mine.length - 1];
    api('/auth-api/drawings/' + last.id, 'DELETE').then(function (res) {
      if (!res.ok) { toast(res.error || '撤销失败'); return; }
      toast('已撤销上一条');
      fetchDrawings(true);
    }).catch(function () { toast('网络错误'); });
  }

  function onKeyDown(e) {
    var tag = ((e.target && e.target.tagName) || '').toLowerCase();
    if (tag === 'input' || tag === 'select' || tag === 'textarea' || (e.target && e.target.isContentEditable)) return;
    if (textEditor) return;
    if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && (e.key === 'z' || e.key === 'Z')) {
      if (isMember()) { e.preventDefault(); undoLastMine(); }
      return;
    }
    if (e.key === 'Enter' && tool === 'line' && draft.length >= 2) {
      e.preventDefault();
      finishLine();
      return;
    }
    if (e.key === 'Escape') {
      if (tool) {
        closeTextEditor(false);
        clearDraft();
        removeLineGuide();
        tool = null;
        map.doubleClickZoom.enable();
        updateToolButtons();
        updateCursor();
        updateHint();
        if (hoverGroup) hoverGroup.clearLayers();
        if (els.hoverInfo) els.hoverInfo.textContent = '';
      }
      if (els.modal && els.modal.classList.contains('show')) closeModal();
    }
  }

  // ------------------------------------------------------------- UI construction
  function buildChip() {
    var chip = el('div', 'sb-chip');
    chip.id = 'sb-chip';
    chip.appendChild(el('span', 'sb-user', me.username));
    if (me.is_owner) {
      chip.appendChild(el('span', 'sb-role', '超级管理员'));
    } else if (me.role !== 'guest') {
      chip.appendChild(el('span', 'sb-role', ROLE_LABEL[me.role] || me.role));
    }
    if (isManager()) {
      var adminBtn = el('button', 'sb-admin-btn', '管理');
      adminBtn.type = 'button';
      adminBtn.addEventListener('click', openModal);
      chip.appendChild(adminBtn);
    }
    var logout = el('button', null, '退出');
    logout.type = 'button';
    logout.addEventListener('click', function () {
      api('/auth-api/logout', 'POST', {}).then(function () { location.replace('/login'); }).catch(function () { location.replace('/login'); });
    });
    chip.appendChild(logout);
    var wrap = document.getElementById('simmc-board-ui');
    wrap.appendChild(chip);
  }

  function buildPanel() {
    var panel = el('div', 'sb-panel');
    panel.id = 'sb-panel';
    var head = el('div', 'sb-head');
    head.appendChild(el('span', null, '战略板'));
    var syncEl = el('span', 'sb-sync', '');
    head.appendChild(syncEl);
    els.sync = syncEl;
    var arrow = el('span', 'sb-arrow', '收起 ▾');
    head.appendChild(arrow);
    head.addEventListener('click', function () {
      var collapsed = panel.classList.toggle('collapsed');
      arrow.textContent = collapsed ? '展开 ▴' : '收起 ▾';
    });
    panel.appendChild(head);
    var body = el('div', 'sb-body');
    panel.appendChild(body);

    if (isMember()) {
      var tools = el('div', 'sb-tools');
      [['arrow', '箭头'], ['line', '路线'], ['freehand', '自由'], ['rect', '矩形'], ['text', '文字'], ['emoji', '表情'], ['parcel', '地块']].forEach(function (pair) {
        var btn = el('button', null, pair[1]);
        btn.type = 'button';
        btn.setAttribute('data-tool', pair[0]);
        btn.addEventListener('click', function () { setTool(pair[0]); });
        tools.appendChild(btn);
      });
      body.appendChild(tools);

      var colorRow = el('div', 'sb-row');
      colorRow.appendChild(el('span', 'sb-label', '颜色'));
      var colors = el('div', 'sb-colors');
      var colorInput = document.createElement('input');
      colorInput.type = 'color';
      colorInput.value = currentColor;
      colorInput.className = 'sb-color-input';
      colorInput.title = '自定义颜色';
      function selectColor(hex, swatch) {
        currentColor = hex;
        colorInput.value = hex;
        Array.prototype.forEach.call(colors.querySelectorAll('.sb-swatch'), function (s) { s.classList.toggle('active', s === swatch); });
      }
      COLORS.forEach(function (hex) {
        var sw = document.createElement('button');
        sw.type = 'button';
        sw.className = 'sb-swatch' + (hex === currentColor ? ' active' : '');
        sw.style.background = hex;
        sw.title = hex;
        sw.addEventListener('click', function () { selectColor(hex, sw); });
        colors.appendChild(sw);
      });
      colorInput.addEventListener('input', function () { selectColor(colorInput.value, null); });
      colors.appendChild(colorInput);
      colorRow.appendChild(colors);
      body.appendChild(colorRow);

      var widthRow = el('div', 'sb-row');
      widthRow.appendChild(el('span', 'sb-label', '线宽'));
      var range = document.createElement('input');
      range.type = 'range';
      range.className = 'sb-range';
      range.min = '2';
      range.max = '12';
      range.value = String(currentWidth);
      var rangeVal = el('span', 'sb-range-val', String(currentWidth));
      range.addEventListener('input', function () {
        currentWidth = Math.max(2, Math.min(12, Number(range.value) || 4));
        rangeVal.textContent = String(currentWidth);
      });
      widthRow.appendChild(range);
      widthRow.appendChild(rangeVal);
      body.appendChild(widthRow);

      var fontRow = el('div', 'sb-row');
      fontRow.style.display = 'none';
      fontRow.appendChild(el('span', 'sb-label', '字号'));
      var fRange = document.createElement('input');
      fRange.type = 'range';
      fRange.className = 'sb-range';
      fRange.min = '10';
      fRange.max = '64';
      fRange.value = String(fontSize);
      var fVal = el('span', 'sb-range-val', String(fontSize));
      fRange.addEventListener('input', function () {
        fontSize = Math.max(10, Math.min(64, Number(fRange.value) || 20));
        fVal.textContent = String(fontSize);
      });
      fontRow.appendChild(fRange);
      fontRow.appendChild(fVal);
      body.appendChild(fontRow);
      els.fontRow = fontRow;
      els.fontSizeRange = fRange;
      els.fontSizeVal = fVal;

      var emojiRow = el('div', 'sb-emojis');
      EMOJIS.forEach(function (em) {
        var b = el('button', em === currentEmoji ? 'active' : '', em);
        b.type = 'button';
        b.addEventListener('click', function () {
          currentEmoji = em;
          Array.prototype.forEach.call(emojiRow.children, function (c) { c.classList.toggle('active', c === b); });
          if (tool !== 'emoji') setTool('emoji');
        });
        emojiRow.appendChild(b);
      });
      body.appendChild(emojiRow);

      var snapRow = el('label', 'sb-snap-row');
      var snapCb = document.createElement('input');
      snapCb.type = 'checkbox';
      snapCb.id = 'sb-snap';
      snapCb.checked = snapEnabled;
      snapCb.addEventListener('change', function () {
        snapEnabled = snapCb.checked;
        updateHint();
      });
      snapRow.appendChild(snapCb);
      snapRow.appendChild(document.createTextNode('吸附已有地块（对齐 16×16 区块中心）'));
      body.appendChild(snapRow);

      var parcelRow = el('div', 'sb-parcel-row');
      parcelRow.style.display = 'none';
      parcelRow.appendChild(el('span', 'sb-label', '地块'));
      var psel = document.createElement('select');
      psel.className = 'sb-select';
      psel.id = 'sb-parcel-mode';
      [['territory', '整块领土（Shift 单区块）'], ['cell', '单个 16×16 区块']].forEach(function (opt) {
        var o = document.createElement('option');
        o.value = opt[0]; o.textContent = opt[1];
        if (opt[0] === parcelMode) o.selected = true;
        psel.appendChild(o);
      });
      psel.addEventListener('change', function () {
        parcelMode = psel.value;
        updateHint();
      });
      parcelRow.appendChild(psel);
      body.appendChild(parcelRow);
      els.parcelRow = parcelRow;
      els.parcelModeSel = psel;

      var hinfo = el('div', 'sb-hover-info');
      body.appendChild(hinfo);
      els.hoverInfo = hinfo;

      var hint = el('div', 'sb-hint');
      hint.hidden = true;
      body.appendChild(hint);
      els.hint = hint;

      var actions = el('div', 'sb-actions');
      actions.style.display = 'none';
      var finishBtn = el('button', 'primary', '完成路线');
      finishBtn.type = 'button';
      finishBtn.addEventListener('click', finishLine);
      var cancelBtn = el('button', null, '取消 (Esc)');
      cancelBtn.type = 'button';
      cancelBtn.addEventListener('click', function () {
        clearDraft();
        removeLineGuide();
        tool = null;
        map.doubleClickZoom.enable();
        updateToolButtons();
        updateCursor();
        updateHint();
      });
      actions.appendChild(finishBtn);
      actions.appendChild(cancelBtn);
      els.finishBtn = finishBtn;
      els.actions = actions;
      body.appendChild(actions);

      var undoRow = el('div', 'sb-row-btns');
      var undoBtn = el('button', 'sb-btn', '↶ 撤销上一条 (Ctrl+Z)');
      undoBtn.type = 'button';
      undoBtn.addEventListener('click', undoLastMine);
      undoRow.appendChild(undoBtn);
      body.appendChild(undoRow);
    }

    var list = el('div', 'sb-list');
    els.list = list;
    body.appendChild(list);

    var wrap = document.getElementById('simmc-board-ui');
    wrap.appendChild(panel);
    els.panel = panel;
    if (window.innerWidth <= 720) {
      panel.classList.add('collapsed');
      arrow.textContent = '展开 ▴';
    }
  }

  // ------------------------------------------------------------- admin modal
  var ROLE_PRESETS_JS = {
    guest: { can_view_coords: false, can_draw: false, can_manage: false },
    member: { can_view_coords: true, can_draw: true, can_manage: false },
    admin: { can_view_coords: true, can_draw: true, can_manage: true }
  };

  function canManageUser(target) {
    if (!me || !me.can_manage || !target) return false;
    if (target.is_owner) return false;
    if (target.id === me.id) return false;
    if (!me.is_owner && (target.can_manage || target.role === 'admin')) return false;
    return true;
  }

  function closeModal() {
    if (els.modal) els.modal.classList.remove('show');
  }

  function buildModal() {
    var modal = el('div', 'sb-modal');
    modal.id = 'sb-modal';
    var dialog = el('div', 'sb-dialog');
    var head = el('div', 'sb-dialog-head');
    head.appendChild(el('span', null, '账号管理'));
    var close = el('button', 'sb-btn', '关闭');
    close.type = 'button';
    close.addEventListener('click', closeModal);
    head.appendChild(close);
    dialog.appendChild(head);
    var body = el('div', 'sb-dialog-body');
    var tabs = el('div', 'sb-modal-tabs');
    [['users', '用户管理'], ['create', '创建账号'], ['drawlogs', '绘制记录'], ['adminlogs', '管理日志'], ['settings', '设置']].forEach(function (pair) {
      var b = el('button', null, pair[1]);
      b.type = 'button';
      b.setAttribute('data-mtab', pair[0]);
      b.addEventListener('click', function () { switchAdminTab(pair[0]); });
      tabs.appendChild(b);
    });
    body.appendChild(tabs);
    var content = el('div', 'sb-modal-content');
    body.appendChild(content);
    dialog.appendChild(body);
    modal.appendChild(dialog);
    modal.addEventListener('click', function (e) { if (e.target === modal) closeModal(); });
    document.body.appendChild(modal);
    els.modal = modal;
    els.modalContent = content;
    els.modalTabs = tabs;
  }

  function openModal() {
    if (!isManager()) return;
    if (!els.modal) buildModal();
    els.modal.classList.add('show');
    switchAdminTab('users');
  }

  function switchAdminTab(tab) {
    if (!els.modal) return;
    Array.prototype.forEach.call(els.modalTabs.querySelectorAll('[data-mtab]'), function (b) {
      b.classList.toggle('active', b.getAttribute('data-mtab') === tab);
    });
    if (tab === 'users') renderUsersTab();
    else if (tab === 'create') renderCreateTab();
    else if (tab === 'drawlogs') renderDrawLogsTab();
    else if (tab === 'adminlogs') renderAdminLogsTab();
    else renderSettingsTab();
  }

  function adminFail(res) {
    els.modalContent.textContent = (res && res.error) || '加载失败';
  }

  function renderUsersTab() {
    els.modalContent.textContent = '加载中…';
    api('/auth-api/admin/users').then(function (data) {
      if (!data.ok) { adminFail(data); return; }
      els.modalContent.textContent = '';
      els.modalContent.appendChild(el('div', 'sb-admin-note', '超级管理员账号受保护；只有超级管理员可以授予管理权限或调整管理员账号。修改权限/禁用/重置密码后该用户需重新登录。'));
      var table = el('table', 'sb-table');
      var thead = document.createElement('thead');
      var hr = document.createElement('tr');
      ['ID', '用户名', '角色', '坐标', '绘制', '管理', '状态', '注册时间', '操作'].forEach(function (h) { hr.appendChild(el('th', null, h)); });
      thead.appendChild(hr);
      table.appendChild(thead);
      var tbody = document.createElement('tbody');
      (data.users || []).forEach(function (u) {
        var tr = document.createElement('tr');
        tr.appendChild(el('td', null, String(u.id)));
        var nameTd = el('td', null, u.username);
        if (u.is_owner) nameTd.appendChild(el('span', 'sb-owner-tag', ' 超管'));
        if (u.id === me.id) nameTd.appendChild(el('span', 'sb-muted-tag', ' 本人'));
        tr.appendChild(nameTd);
        tr.appendChild(el('td', null, u.is_owner ? '超级管理员' : (ROLE_LABEL[u.role] || u.role)));
        tr.appendChild(el('td', u.can_view_coords ? 'sb-badge-on' : 'sb-badge-off', u.can_view_coords ? '✓' : '—'));
        tr.appendChild(el('td', u.can_draw ? 'sb-badge-on' : 'sb-badge-off', u.can_draw ? '✓' : '—'));
        tr.appendChild(el('td', u.can_manage ? 'sb-badge-on' : 'sb-badge-off', u.can_manage ? '✓' : '—'));
        tr.appendChild(el('td', u.disabled ? 'sb-badge-off' : 'sb-badge-on', u.disabled ? '已禁用' : '正常'));
        tr.appendChild(el('td', 'sb-muted', fmtTime(u.created_ms)));
        var op = el('td');
        if (canManageUser(u)) {
          var edit = el('button', null, '编辑');
          edit.type = 'button';
          edit.addEventListener('click', function () { renderUserEdit(u); });
          op.appendChild(edit);
        } else {
          op.appendChild(el('span', 'sb-muted', '—'));
        }
        tr.appendChild(op);
        tbody.appendChild(tr);
      });
      table.appendChild(tbody);
      els.modalContent.appendChild(table);
    }).catch(function () { els.modalContent.textContent = '网络错误'; });
  }

  function renderUserEdit(u) {
    els.modalContent.textContent = '';
    var box = el('div', 'sb-form');
    var head = el('div', 'sb-edit-head');
    var back = el('button', 'sb-btn', '← 返回列表');
    back.type = 'button';
    back.addEventListener('click', renderUsersTab);
    head.appendChild(back);
    head.appendChild(el('strong', null, '编辑账号：' + u.username));
    box.appendChild(head);

    var roleRow = el('div', 'sb-form-row');
    roleRow.appendChild(el('label', null, '角色（更改角色会套用默认权限）'));
    var roleSel = document.createElement('select');
    roleSel.id = 'sb-edit-role';
    var roles = me.is_owner ? ['guest', 'member', 'admin'] : ['guest', 'member'];
    roles.forEach(function (r) {
      var o = document.createElement('option');
      o.value = r;
      o.textContent = ROLE_LABEL[r] || r;
      if (r === u.role) o.selected = true;
      roleSel.appendChild(o);
    });
    roleRow.appendChild(roleSel);
    box.appendChild(roleRow);

    function addCheck(id, label, checked, disabled) {
      var lab = el('label', 'sb-check');
      var cb = document.createElement('input');
      cb.type = 'checkbox'; cb.id = id; cb.checked = !!checked; cb.disabled = !!disabled;
      lab.appendChild(cb);
      lab.appendChild(document.createTextNode(label));
      box.appendChild(lab);
      return cb;
    }
    var manageDisabled = !me.is_owner;
    var cbView = addCheck('sb-edit-view', '查看实时坐标（玩家点 / 玩家列表）', u.can_view_coords, false);
    var cbDraw = addCheck('sb-edit-draw', '查看战略板并绘制（箭头/路线/自由/表情）', u.can_draw, false);
    var cbManage = addCheck('sb-edit-manage', '账号管理权限' + (manageDisabled ? '（仅超级管理员可授予）' : ''), u.can_manage, manageDisabled);
    roleSel.addEventListener('change', function () {
      var p = ROLE_PRESETS_JS[roleSel.value] || ROLE_PRESETS_JS.guest;
      cbView.checked = p.can_view_coords;
      cbDraw.checked = p.can_draw;
      cbManage.checked = manageDisabled ? false : p.can_manage;
    });
    var cbDisabled = addCheck('sb-edit-disabled', '禁用账号（禁用后立即强制下线，无法登录）', u.disabled, false);

    var pwRow = el('div', 'sb-form-row');
    pwRow.appendChild(el('label', null, '重置密码（留空不修改；8-72 位且包含字母和数字）'));
    var pw = document.createElement('input');
    pw.type = 'password'; pw.id = 'sb-edit-password'; pw.maxLength = 72; pw.autocomplete = 'new-password';
    pwRow.appendChild(pw);
    box.appendChild(pwRow);

    var btns = el('div', 'sb-row-btns');
    var save = el('button', 'sb-btn primary', '保存修改');
    save.type = 'button';
    save.addEventListener('click', function () {
      var body = {
        user_id: u.id, role: roleSel.value,
        can_view_coords: cbView.checked, can_draw: cbDraw.checked, can_manage: cbManage.checked,
        disabled: cbDisabled.checked
      };
      if (pw.value) body.password = pw.value;
      save.disabled = true;
      api('/auth-api/admin/update-user', 'POST', body).then(function (res) {
        save.disabled = false;
        if (!res.ok) { toast(res.error || '保存失败'); return; }
        toast('已更新 ' + u.username);
        renderUsersTab();
      }).catch(function () { save.disabled = false; toast('网络错误'); });
    });
    var logoutBtn = el('button', 'sb-btn', '强制下线');
    logoutBtn.type = 'button';
    logoutBtn.addEventListener('click', function () {
      api('/auth-api/admin/force-logout', 'POST', { user_id: u.id }).then(function (res) {
        if (!res.ok) { toast(res.error || '操作失败'); return; }
        toast('已强制下线');
        renderUsersTab();
      }).catch(function () { toast('网络错误'); });
    });
    var delBtn = el('button', 'sb-btn danger', '删除账号');
    delBtn.type = 'button';
    delBtn.addEventListener('click', function () {
      api('/auth-api/admin/delete-user', 'POST', { user_id: u.id }).then(function (res) {
        if (!res.ok) { toast(res.error || '删除失败'); return; }
        toast('已删除 ' + u.username);
        renderUsersTab();
      }).catch(function () { toast('网络错误'); });
    });
    btns.appendChild(save);
    btns.appendChild(logoutBtn);
    btns.appendChild(delBtn);
    box.appendChild(btns);
    els.modalContent.appendChild(box);
  }

  function renderCreateTab() {
    els.modalContent.textContent = '';
    var box = el('div', 'sb-form');
    box.appendChild(el('strong', null, '创建新账号'));
    var urow = el('div', 'sb-form-row');
    urow.appendChild(el('label', null, '用户名（2-20 位中文、字母、数字或下划线）'));
    var uname = document.createElement('input');
    uname.type = 'text'; uname.id = 'sb-new-username'; uname.maxLength = 20;
    urow.appendChild(uname);
    box.appendChild(urow);
    var prow = el('div', 'sb-form-row');
    prow.appendChild(el('label', null, '初始密码（8-72 位且包含字母和数字）'));
    var pass = document.createElement('input');
    pass.type = 'password'; pass.id = 'sb-new-password'; pass.maxLength = 72; pass.autocomplete = 'new-password';
    prow.appendChild(pass);
    box.appendChild(prow);
    var rrow = el('div', 'sb-form-row');
    rrow.appendChild(el('label', null, '角色'));
    var roleSel = document.createElement('select');
    roleSel.id = 'sb-new-role';
    var roles = me.is_owner ? ['guest', 'member', 'admin'] : ['guest', 'member'];
    roles.forEach(function (r) {
      var o = document.createElement('option');
      o.value = r; o.textContent = ROLE_LABEL[r] || r;
      roleSel.appendChild(o);
    });
    rrow.appendChild(roleSel);
    box.appendChild(rrow);
    function addNewCheck(id, label, disabled) {
      var lab = el('label', 'sb-check');
      var cb = document.createElement('input');
      cb.type = 'checkbox'; cb.id = id; cb.disabled = !!disabled;
      lab.appendChild(cb);
      lab.appendChild(document.createTextNode(label));
      box.appendChild(lab);
      return cb;
    }
    var manageDisabled = !me.is_owner;
    var cbView = addNewCheck('sb-new-view', '查看实时坐标（玩家点 / 玩家列表）', false);
    var cbDraw = addNewCheck('sb-new-draw', '查看战略板并绘制', false);
    var cbManage = addNewCheck('sb-new-manage', '账号管理权限' + (manageDisabled ? '（仅超级管理员可授予）' : ''), manageDisabled);
    roleSel.addEventListener('change', function () {
      var p = ROLE_PRESETS_JS[roleSel.value] || ROLE_PRESETS_JS.guest;
      cbView.checked = p.can_view_coords;
      cbDraw.checked = p.can_draw;
      cbManage.checked = manageDisabled ? false : p.can_manage;
    });
    var btn = el('button', 'sb-btn primary', '创建账号');
    btn.type = 'button';
    btn.addEventListener('click', function () {
      var body = {
        username: uname.value.trim(), password: pass.value, role: roleSel.value,
        can_view_coords: cbView.checked, can_draw: cbDraw.checked, can_manage: cbManage.checked
      };
      btn.disabled = true;
      api('/auth-api/admin/create-user', 'POST', body).then(function (res) {
        btn.disabled = false;
        if (!res.ok) { toast(res.error || '创建失败'); return; }
        toast('已创建 ' + res.user.username);
        renderUsersTab();
      }).catch(function () { btn.disabled = false; toast('网络错误'); });
    });
    var row = el('div', 'sb-row-btns');
    row.appendChild(btn);
    box.appendChild(row);
    els.modalContent.appendChild(box);
  }

  function renderDrawLogsTab() {
    els.modalContent.textContent = '加载中…';
    api('/auth-api/drawings/logs?limit=150').then(function (data) {
      if (!data.ok) { adminFail(data); return; }
      els.modalContent.textContent = '';
      var table = el('table', 'sb-table');
      var thead = document.createElement('thead');
      var hr = document.createElement('tr');
      ['时间', '成员', '操作', '类型', '内容'].forEach(function (h) { hr.appendChild(el('th', null, h)); });
      thead.appendChild(hr);
      table.appendChild(thead);
      var tbody = document.createElement('tbody');
      (data.logs || []).forEach(function (log) {
        var tr = document.createElement('tr');
        tr.appendChild(el('td', 'sb-muted', fmtTime(log.created_ms)));
        tr.appendChild(el('td', null, log.username));
        var a = el('td');
        a.appendChild(el('span', log.action === 'create' ? 'sb-log-action-create' : 'sb-log-action-delete', log.action === 'create' ? '创建' : '删除'));
        tr.appendChild(a);
        tr.appendChild(el('td', null, KIND_LABEL[log.kind] || log.kind));
        var summary = '';
        if (log.kind === 'emoji') {
          summary = (log.geometry && log.geometry.point) ? String(log.geometry.emoji || '') + ' @ ' + log.geometry.point.map(function (v) { return Number(v).toFixed(2); }).join(', ') : '';
        } else if (log.kind === 'text') {
          summary = '“' + String((log.geometry && log.geometry.text) || '').slice(0, 24) + '” · ' + log.color;
        } else if (log.kind === 'parcel') {
          summary = ((log.geometry && log.geometry.mode === 'territory' && log.geometry.territory_name ? '领土 ' + log.geometry.territory_name : ('区块 ' + ((log.geometry && log.geometry.cell) || []).join(','))) + ' · ' + log.color);
        } else if (log.geometry && log.geometry.points) {
          summary = log.geometry.points.length + ' 点 · ' + log.color;
        }
        tr.appendChild(el('td', 'sb-muted', summary));
        tbody.appendChild(tr);
      });
      table.appendChild(tbody);
      els.modalContent.appendChild(table);
      if (!(data.logs || []).length) els.modalContent.appendChild(el('div', 'sb-empty', '暂无记录'));
    }).catch(function () { els.modalContent.textContent = '网络错误'; });
  }

  function renderAdminLogsTab() {
    els.modalContent.textContent = '加载中…';
    api('/auth-api/admin/admin-logs?limit=200').then(function (data) {
      if (!data.ok) { adminFail(data); return; }
      els.modalContent.textContent = '';
      var table = el('table', 'sb-table');
      var thead = document.createElement('thead');
      var hr = document.createElement('tr');
      ['时间', '操作者', '动作', '目标', '详情'].forEach(function (h) { hr.appendChild(el('th', null, h)); });
      thead.appendChild(hr);
      table.appendChild(thead);
      var tbody = document.createElement('tbody');
      (data.logs || []).forEach(function (log) {
        var tr = document.createElement('tr');
        tr.appendChild(el('td', 'sb-muted', fmtTime(log.created_ms)));
        tr.appendChild(el('td', null, log.actor_username));
        tr.appendChild(el('td', null, log.action));
        tr.appendChild(el('td', null, log.target_username || '—'));
        var detail = '';
        if (log.detail) {
          try {
            var d = JSON.parse(log.detail);
            detail = Object.keys(d).map(function (k) { return k + '=' + d[k]; }).join(', ');
          } catch (e) { detail = log.detail; }
        }
        tr.appendChild(el('td', 'sb-muted', detail.slice(0, 140)));
        tbody.appendChild(tr);
      });
      table.appendChild(tbody);
      els.modalContent.appendChild(table);
      if (!(data.logs || []).length) els.modalContent.appendChild(el('div', 'sb-empty', '暂无管理日志'));
    }).catch(function () { els.modalContent.textContent = '网络错误'; });
  }

  function renderSettingsTab() {
    els.modalContent.textContent = '加载中…';
    api('/auth-api/admin/settings').then(function (data) {
      if (!data.ok) { adminFail(data); return; }
      els.modalContent.textContent = '';
      var box = el('div', 'sb-form');
      var lab = el('label', 'sb-check');
      var cb = document.createElement('input');
      cb.type = 'checkbox'; cb.id = 'sb-set-reg'; cb.checked = !!data.registration_enabled;
      lab.appendChild(cb);
      lab.appendChild(document.createTextNode('允许新用户自助注册（关闭后只能由管理员创建账号）'));
      box.appendChild(lab);
      var btn = el('button', 'sb-btn primary', '保存设置');
      btn.type = 'button';
      btn.addEventListener('click', function () {
        btn.disabled = true;
        api('/auth-api/admin/settings', 'POST', { registration_enabled: cb.checked }).then(function (res) {
          btn.disabled = false;
          if (!res.ok) { toast(res.error || '保存失败'); return; }
          toast('设置已保存');
        }).catch(function () { btn.disabled = false; toast('网络错误'); });
      });
      var row = el('div', 'sb-row-btns');
      row.appendChild(btn);
      box.appendChild(row);
      els.modalContent.appendChild(box);
    }).catch(function () { els.modalContent.textContent = '网络错误'; });
  }

  // ------------------------------------------------------------- init
  function init() {
    injectCss();
    ensurePane();
    boardGroup = L.layerGroup().addTo(map);
    hoverGroup = L.layerGroup().addTo(map);
    var wrap = el('div');
    wrap.id = 'simmc-board-ui';
    document.body.appendChild(wrap);
    var toastEl = el('div', 'sb-toast');
    toastEl.id = 'sb-toast';
    document.body.appendChild(toastEl);
    els.toast = toastEl;

    if (!me.can_view_coords) {
      var st = document.createElement('style');
      st.id = 'simmc-board-guest-style';
      st.textContent = '#tab-players{display:none !important;}';
      document.head.appendChild(st);
    }

    buildChip();

    if (isMember()) {
      buildPanel();
      map.on('click', onMapClick);
      map.on('dblclick', onMapDblClick);
      map.on('mousemove', onMapMouseMove);
      map.getContainer().addEventListener('mouseleave', function () {
        if (hoverGroup) hoverGroup.clearLayers();
        if (els.hoverInfo) els.hoverInfo.textContent = '';
      });

      var container = map.getContainer();
      container.addEventListener('pointerdown', onPointerDown, true);
      container.addEventListener('pointermove', onPointerMove, true);
      container.addEventListener('pointerup', onPointerUp, true);
      container.addEventListener('pointercancel', onPointerCancel, true);
      window.addEventListener('keydown', onKeyDown);

      loadParcelData();
      fetchDrawings(true);
      pollTimer = setInterval(function () {
        if (!document.hidden) fetchDrawings(false);
      }, 4000);
      document.addEventListener('visibilitychange', function () {
        if (!document.hidden) fetchDrawings(true);
      });
      window.addEventListener('online', function () { fetchDrawings(true); });
    } else {
      // guest: stay quiet, no strategic board UI/content; silently pick up a promotion after reload
      pollTimer = setInterval(function () {
        if (!document.hidden) pollGuestMe();
      }, 12000);
      document.addEventListener('visibilitychange', function () {
        if (!document.hidden) pollGuestMe();
      });
      window.addEventListener('online', pollGuestMe);
    }

    window.__simmcBoard = {
      get me() { return me; },
      get drawings() { return drawings; },
      get tool() { return tool; },
      refresh: fetchDrawings,
      openAdmin: openModal,
      selectTool: setTool,
      get parcelData() { return parcelData; }
    };
  }

  function pollGuestMe() {
    if (guestPolling || !me || isMember()) return;
    guestPolling = true;
    api('/auth-api/me', 'GET', undefined, 7000).then(function (data) {
      var u = data && data.user;
      if (u && (!!u.can_draw !== !!me.can_draw || !!u.can_view_coords !== !!me.can_view_coords || !!u.disabled !== !!me.disabled)) {
        location.reload();
      }
    }).then(function () { guestPolling = false; });
  }

  var bootLoading = false;
  var initialized = false;
  function fetchMeForBoot() {
    if (bootLoading) return;
    bootLoading = true;
    var controller = (typeof AbortController !== 'undefined') ? new AbortController() : null;
    var timer = controller ? setTimeout(function () { controller.abort(); }, 8000) : null;
    var opts = { cache: 'no-store', credentials: 'same-origin' };
    if (controller) opts.signal = controller.signal;
    fetch('/auth-api/me', opts)
      .then(function (r) {
        if (timer) clearTimeout(timer);
        if (r.status === 401) {
          bootLoading = false;
          location.replace('/login?next=' + encodeURIComponent(location.pathname + location.search));
          return null;
        }
        if (!r.ok) throw new Error('HTTP ' + r.status);
        return r.json();
      })
      .then(function (data) {
        if (data === null) return;
        bootLoading = false;
        if (!data || !data.user) {
          location.replace('/login?next=' + encodeURIComponent(location.pathname + location.search));
          return;
        }
        if (initialized) return;
        initialized = true;
        me = data.user;
        init();
      })
      .catch(function () {
        if (timer) clearTimeout(timer);
        if (initialized) return;
        // Backend briefly unavailable: stay on the page and retry instead of
        // bouncing a logged-in user to the login screen.
        setTimeout(function () { bootLoading = false; fetchMeForBoot(); }, 1800);
      });
  }

  function boot() {
    if (!window.__kmap || !window.L) {
      setTimeout(boot, 150);
      return;
    }
    map = window.__kmap;
    L = window.L;
    fetchMeForBoot();
  }

  boot();
})();
