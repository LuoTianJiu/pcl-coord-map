/* Strategic board + login/role UI injected into the mirrored squaremap page. */
(function () {
  'use strict';

  var ROLE_LABEL = { guest: '游客', member: '成员', admin: '管理员' };
  var KIND_LABEL = { arrow: '箭头', line: '路线', freehand: '自由绘制', emoji: '表情' };
  var KIND_ICON = { arrow: '➤', line: '〰', freehand: '✏️', emoji: '🙂' };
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
  var tool = null;
  var draft = [];
  var strokeActive = false;
  var currentColor = '#e53935';
  var currentWidth = 4;
  var currentEmoji = '🚩';
  var emojiSize = 32;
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
    '.sb-body{padding:10px 11px 12px;max-height:calc(100vh - 170px);overflow:auto}',
    '.sb-tools{display:grid;grid-template-columns:repeat(4,1fr);gap:6px;margin-bottom:9px}',
    '.sb-tools button{appearance:none;border:1px solid rgba(255,255,255,.14);background:rgba(255,255,255,.05);color:#dce5ee;border-radius:8px;padding:7px 2px;font:inherit;font-size:11.5px;cursor:pointer;white-space:nowrap}',
    '.sb-tools button:hover{background:rgba(255,255,255,.11)}',
    '.sb-tools button.active{background:#d9b36c;border-color:#d9b36c;color:#24180a;font-weight:700}',
    '.sb-row{display:flex;align-items:center;gap:7px;margin-bottom:8px}',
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
    '.sb-log-action-create{color:#8ee0ab}',
    '.sb-log-action-delete{color:#ff9a93}',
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

  function api(path, method, body) {
    var opts = { method: method || 'GET', credentials: 'same-origin', cache: 'no-store', headers: { 'Accept': 'application/json' } };
    if (body !== undefined) {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(body);
    }
    return fetch(path, opts).then(function (res) {
      return res.json().catch(function () { return { ok: false, error: '服务器返回异常（' + res.status + '）' }; }).then(function (data) {
        data._status = res.status;
        if (res.status === 401) {
          location.replace('/login?next=' + encodeURIComponent(location.pathname + location.search));
        }
        return data;
      });
    });
  }

  function isMember() {
    return !!(me && (me.role === 'member' || me.role === 'admin'));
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

  function clearDraft() {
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

  function renderDrawings() {
    if (!boardGroup) return;
    boardGroup.clearLayers();
    drawings.forEach(function (d) {
      var g = d.geometry || {};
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
      meta.appendChild(el('div', 'sb-title', d.username + ' · ' + (KIND_LABEL[d.kind] || d.kind)));
      meta.appendChild(el('div', 'sb-sub', fmtTime(d.created_ms)));
      item.appendChild(meta);
      if (canSeeDelete && (me.role === 'admin' || d.user_id === me.id)) {
        var del = el('button', 'sb-del', '删除');
        del.type = 'button';
        del.addEventListener('click', function (ev) {
          ev.stopPropagation();
          if (!window.confirm('删除这条绘制？')) return;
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
        if (d._focus.length === 1) {
          map.setView(d._focus[0], Math.max(map.getZoom(), 3));
        } else {
          map.fitBounds(L.latLngBounds(d._focus), { padding: [80, 80], maxZoom: 4 });
        }
      });
      els.list.appendChild(item);
    });
  }

  function fetchDrawings(force) {
    if (!isMember()) return Promise.resolve();
    return api('/auth-api/drawings').then(function (data) {
      if (!data.ok) return;
      var next = data.drawings || [];
      var sig = JSON.stringify(next);
      if (!force && sig === signature) return;
      signature = sig;
      drawings = next;
      renderDrawings();
      renderList();
    }).catch(function () {});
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
    if (tool === 'arrow') text = draft.length ? '点击终点完成箭头（按 Esc 取消）' : '点击起点，再点击终点绘制箭头';
    else if (tool === 'line') text = draft.length ? ('已选 ' + draft.length + ' 个点：双击地图或点「完成」结束（Esc 取消）') : '依次点击地图添加路线节点';
    else if (tool === 'freehand') text = '按住鼠标左键在地图上拖动自由绘制（松开结束，Esc 取消）';
    else if (tool === 'emoji') text = '选择表情后，点击地图放置（可连续放置多个）';
    els.hint.textContent = text;
    els.hint.hidden = !text;
    if (els.actions) els.actions.style.display = (tool === 'line' && draft.length) || (tool === 'arrow' && draft.length) ? 'flex' : 'none';
    if (els.finishBtn) els.finishBtn.style.display = tool === 'line' ? '' : 'none';
  }

  function updateCursor() {
    var c = map.getContainer();
    if (tool) c.classList.add('sb-cursor-crosshair'); else c.classList.remove('sb-cursor-crosshair');
    c.style.touchAction = tool === 'freehand' ? 'none' : '';
  }

  function updateToolButtons() {
    if (!els.panel) return;
    Array.prototype.forEach.call(els.panel.querySelectorAll('[data-tool]'), function (btn) {
      btn.classList.toggle('active', btn.getAttribute('data-tool') === tool);
    });
  }

  function setTool(next) {
    if (!isMember()) return;
    clearDraft();
    tool = (tool === next) ? null : next;
    if (tool === 'line') map.doubleClickZoom.disable(); else map.doubleClickZoom.enable();
    updateToolButtons();
    updateCursor();
    updateHint();
  }

  function renderDraftPreview() {
    clearPreview();
    if (tool === 'arrow') {
      if (draft.length === 1) {
        addPreview(L.circleMarker(draft[0], { pane: 'simmcBoardPane', radius: 4, color: currentColor, weight: 2, fillColor: currentColor, fillOpacity: 0.9, interactive: false }));
      }
    } else if (tool === 'line') {
      if (draft.length >= 2) {
        addPreview(L.polyline(draft, { pane: 'simmcBoardPane', color: currentColor, weight: currentWidth, opacity: 0.75, dashArray: '6 5', interactive: false }));
      }
      draft.forEach(function (p) {
        addPreview(L.circleMarker(p, { pane: 'simmcBoardPane', radius: 3.5, color: '#fff', weight: 1.5, fillColor: currentColor, fillOpacity: 1, interactive: false }));
      });
    }
  }

  function onMapClick(e) {
    if (!tool || !isMember()) return;
    var ll = e.latlng;
    if (tool === 'arrow') {
      if (!draft.length) {
        draft = [ll];
        renderDraftPreview();
        updateHint();
      } else {
        var start = draft[0];
        draft = [];
        clearPreview();
        if (map.distance(start, ll) >= 2) {
          submitDrawing({ kind: 'arrow', color: currentColor, width: currentWidth, points: [[start.lat, start.lng], [ll.lat, ll.lng]] });
        } else {
          toast('箭头太短了');
        }
        updateHint();
      }
    } else if (tool === 'line') {
      var last = draft[draft.length - 1];
      if (last && map.distance(last, ll) < 0.5) return;
      draft.push(ll);
      renderDraftPreview();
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
    submitDrawing({ kind: 'line', color: currentColor, width: currentWidth, points: pts.map(function (p) { return [p.lat, p.lng]; }) });
    updateHint();
  }

  function onMapMouseMove(e) {
    if (!tool || !isMember()) return;
    if (tool === 'arrow' && draft.length === 1) {
      clearPreview();
      addPreview(L.polyline([draft[0], e.latlng], { pane: 'simmcBoardPane', color: currentColor, weight: currentWidth, opacity: 0.7, dashArray: '6 5', interactive: false }));
      addPreview(L.circleMarker(draft[0], { pane: 'simmcBoardPane', radius: 4, color: currentColor, weight: 2, fillColor: currentColor, fillOpacity: 0.9, interactive: false }));
    } else if (tool === 'line' && draft.length) {
      renderDraftPreview();
      addPreview(L.polyline([draft[draft.length - 1], e.latlng], { pane: 'simmcBoardPane', color: currentColor, weight: currentWidth, opacity: 0.55, dashArray: '4 5', interactive: false }));
    }
  }

  // freehand pointer handlers
  function freehandDown(e) {
    if (tool !== 'freehand' || !isMember() || e.button !== 0) return;
    e.preventDefault();
    e.stopPropagation();
    strokeActive = true;
    map.dragging.disable();
    draft = [map.mouseEventToLatLng(e)];
    clearPreview();
    var line = addPreview(L.polyline(draft, { pane: 'simmcBoardPane', color: currentColor, weight: currentWidth, opacity: 0.85, interactive: false }));
    line._freehand = true;
    try { map.getContainer().setPointerCapture(e.pointerId); } catch (err) {}
  }

  function freehandMove(e) {
    if (!strokeActive) return;
    e.preventDefault();
    var ll = map.mouseEventToLatLng(e);
    var last = draft[draft.length - 1];
    if (last && map.distance(last, ll) < 1.2) return;
    draft.push(ll);
    for (var i = previewLayers.length - 1; i >= 0; i--) {
      var layer = previewLayers[i];
      if (layer._freehand && layer.setLatLngs) { layer.setLatLngs(draft); break; }
    }
  }

  function freehandUp(e) {
    if (!strokeActive) return;
    strokeActive = false;
    try { map.getContainer().releasePointerCapture(e.pointerId); } catch (err) {}
    map.dragging.enable();
    var pts = draft.slice();
    draft = [];
    clearPreview();
    if (pts.length >= 2) {
      submitDrawing({ kind: 'freehand', color: currentColor, width: currentWidth, points: pts.map(function (p) { return [p.lat, p.lng]; }) });
    }
    updateHint();
  }

  function onKeyDown(e) {
    if (e.key === 'Escape') {
      if (tool) {
        clearDraft();
        tool = null;
        map.doubleClickZoom.enable();
        updateToolButtons();
        updateCursor();
        updateHint();
      }
      if (els.modal && els.modal.classList.contains('show')) closeModal();
    }
  }

  // ------------------------------------------------------------- UI construction
  function buildChip() {
    var chip = el('div', 'sb-chip');
    chip.id = 'sb-chip';
    chip.appendChild(el('span', 'sb-user', me.username));
    if (me.role !== 'guest') {
      chip.appendChild(el('span', 'sb-role', ROLE_LABEL[me.role] || me.role));
    }
    if (me.role === 'admin') {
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
      [['arrow', '箭头'], ['line', '路线'], ['freehand', '自由'], ['emoji', '表情']].forEach(function (pair) {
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
        tool = null;
        map.doubleClickZoom.enable();
        updateToolButtons();
        updateCursor();
      });
      actions.appendChild(finishBtn);
      actions.appendChild(cancelBtn);
      els.finishBtn = finishBtn;
      els.actions = actions;
      body.appendChild(actions);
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
  function closeModal() {
    if (els.modal) els.modal.classList.remove('show');
  }

  function openModal() {
    if (!els.modal) buildModal();
    els.modal.classList.add('show');
    switchModalTab('users');
  }

  function switchModalTab(tab) {
    if (!els.modal) return;
    Array.prototype.forEach.call(els.modal.querySelectorAll('[data-mtab]'), function (b) {
      b.classList.toggle('active', b.getAttribute('data-mtab') === tab);
    });
    if (tab === 'users') loadAdminUsers(); else loadAdminLogs();
  }

  function buildModal() {
    var modal = el('div', 'sb-modal');
    modal.id = 'sb-modal';
    var dialog = el('div', 'sb-dialog');
    var head = el('div', 'sb-dialog-head');
    head.appendChild(el('span', null, '管理面板'));
    var close = el('button', null, '关闭');
    close.type = 'button';
    close.addEventListener('click', closeModal);
    head.appendChild(close);
    dialog.appendChild(head);
    var body = el('div', 'sb-dialog-body');
    var tabs = el('div', 'sb-modal-tabs');
    [['users', '用户管理'], ['logs', '绘制记录']].forEach(function (pair) {
      var b = el('button', null, pair[1]);
      b.type = 'button';
      b.setAttribute('data-mtab', pair[0]);
      b.addEventListener('click', function () { switchModalTab(pair[0]); });
      tabs.appendChild(b);
    });
    body.appendChild(tabs);
    var content = el('div');
    body.appendChild(content);
    dialog.appendChild(body);
    modal.appendChild(dialog);
    modal.addEventListener('click', function (e) { if (e.target === modal) closeModal(); });
    document.body.appendChild(modal);
    els.modal = modal;
    els.modalContent = content;
  }

  function loadAdminUsers() {
    if (!els.modalContent) return;
    els.modalContent.textContent = '加载中…';
    api('/auth-api/admin/users').then(function (data) {
      if (!data.ok) { els.modalContent.textContent = data.error || '加载失败'; return; }
      els.modalContent.textContent = '';
      var table = el('table', 'sb-table');
      var thead = document.createElement('thead');
      var hr = document.createElement('tr');
      ['ID', '用户名', 'QQ', 'QQ 授权', '角色', '注册时间', '操作'].forEach(function (h) { hr.appendChild(el('th', null, h)); });
      thead.appendChild(hr);
      table.appendChild(thead);
      var tbody = document.createElement('tbody');
      (data.users || []).forEach(function (u) {
        var tr = document.createElement('tr');
        tr.appendChild(el('td', null, String(u.id)));
        tr.appendChild(el('td', null, u.username));
        tr.appendChild(el('td', null, u.qq_nickname || '—'));
        var qqState = u.role === 'admin' ? '管理员' : (u.qq_status === 'approved' ? '已认证' : '未认证');
        tr.appendChild(el('td', 'sb-muted', qqState));
        var roleTd = el('td');
        roleTd.appendChild(el('span', 'sb-role-badge', ROLE_LABEL[u.role] || u.role));
        tr.appendChild(roleTd);
        tr.appendChild(el('td', 'sb-muted', fmtTime(u.created_ms)));
        var opTd = el('td');
        if (u.role === 'admin') {
          opTd.appendChild(el('span', 'sb-muted', '—'));
        } else {
          var targetRole = u.role === 'member' ? 'guest' : 'member';
          var btn = el('button', null, u.role === 'member' ? '降为游客' : '提权为成员');
          btn.type = 'button';
          btn.addEventListener('click', function () {
            btn.disabled = true;
            api('/auth-api/admin/set-role', 'POST', { user_id: u.id, role: targetRole }).then(function (res) {
              if (!res.ok) { toast(res.error || '操作失败'); loadAdminUsers(); return; }
              toast('已更新 ' + u.username + ' 为' + (ROLE_LABEL[targetRole]));
              loadAdminUsers();
            }).catch(function () { toast('网络错误'); loadAdminUsers(); });
          });
          opTd.appendChild(btn);
        }
        tr.appendChild(opTd);
        tbody.appendChild(tr);
      });
      table.appendChild(tbody);
      els.modalContent.appendChild(table);
    }).catch(function () { els.modalContent.textContent = '网络错误'; });
  }

  function loadAdminLogs() {
    if (!els.modalContent) return;
    els.modalContent.textContent = '加载中…';
    api('/auth-api/drawings/logs?limit=150').then(function (data) {
      if (!data.ok) { els.modalContent.textContent = data.error || '加载失败'; return; }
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
        var actionTd = el('td');
        actionTd.appendChild(el('span', log.action === 'create' ? 'sb-log-action-create' : 'sb-log-action-delete', log.action === 'create' ? '创建' : '删除'));
        tr.appendChild(actionTd);
        tr.appendChild(el('td', null, KIND_LABEL[log.kind] || log.kind));
        var summary = log.kind === 'emoji'
          ? ((log.geometry && log.geometry.point) ? String(log.geometry.emoji || '') + ' @ ' + log.geometry.point.map(function (v) { return Number(v).toFixed(2); }).join(', ') : '')
          : ((log.geometry && log.geometry.points) ? (log.geometry.points.length + ' 点 · ' + log.color) : '');
        tr.appendChild(el('td', 'sb-muted', summary));
        tbody.appendChild(tr);
      });
      table.appendChild(tbody);
      els.modalContent.appendChild(table);
      if (!(data.logs || []).length) els.modalContent.appendChild(el('div', 'sb-empty', '暂无记录'));
    }).catch(function () { els.modalContent.textContent = '网络错误'; });
  }

  // ------------------------------------------------------------- init
  function init() {
    injectCss();
    ensurePane();
    boardGroup = L.layerGroup().addTo(map);
    var wrap = el('div');
    wrap.id = 'simmc-board-ui';
    document.body.appendChild(wrap);
    var toastEl = el('div', 'sb-toast');
    toastEl.id = 'sb-toast';
    document.body.appendChild(toastEl);
    els.toast = toastEl;

    if (me.role === 'guest') {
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

      var container = map.getContainer();
      container.addEventListener('pointerdown', freehandDown, true);
      container.addEventListener('pointermove', freehandMove, true);
      container.addEventListener('pointerup', freehandUp, true);
      container.addEventListener('pointercancel', freehandUp, true);
      window.addEventListener('keydown', onKeyDown);

      fetchDrawings(true);
      pollTimer = setInterval(function () { fetchDrawings(false); }, 4000);
    } else {
      // guest: stay quiet, no strategic board UI/content; silently pick up a promotion after reload
      pollTimer = setInterval(function () {
        fetch('/auth-api/me', { cache: 'no-store', credentials: 'same-origin' })
          .then(function (r) { return r.ok ? r.json() : null; })
          .then(function (data) {
            var u = data && data.user;
            if (u && u.role !== me.role && (u.role === 'member' || u.role === 'admin')) {
              location.reload();
            }
          }).catch(function () {});
      }, 12000);
    }

    window.__simmcBoard = {
      get me() { return me; },
      get drawings() { return drawings; },
      get tool() { return tool; },
      refresh: fetchDrawings,
      openAdmin: openModal,
      selectTool: setTool
    };
  }

  function boot() {
    if (!window.__kmap || !window.L) {
      setTimeout(boot, 150);
      return;
    }
    map = window.__kmap;
    L = window.L;
    fetch('/auth-api/me', { cache: 'no-store', credentials: 'same-origin' })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) {
        if (!data || !data.user) {
          location.replace('/login?next=' + encodeURIComponent(location.pathname + location.search));
          return;
        }
        me = data.user;
        var approved = !!(me.role === 'admin' || me.qq_status === 'approved');
        if (!approved) {
          location.replace('/login?next=' + encodeURIComponent(location.pathname + location.search));
          return;
        }
        init();
      })
      .catch(function () {
        location.replace('/login?next=' + encodeURIComponent(location.pathname + location.search));
      });
  }

  boot();
})();
