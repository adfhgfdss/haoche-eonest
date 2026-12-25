/* ===========================================================
   与安时册 Eonest · 前端 v1.2
   数据全部走后端 /api/ui/*，本地只存登录态与外观偏好
   服务器地址固定，界面任何位置都不出现端口
   =========================================================== */
(function () {
  'use strict';

  /* ---------------- 常量 ---------------- */
  var LS = {
    token: 'eonest.token',
    glass: 'eonest.glass',
    theme: 'eonest.theme',
    bg: 'eonest.bg',
    seenNotice: 'eonest.seenNotice',
    seenRelease: 'eonest.seenRelease',
    pairSeen: 'eonest.pairSeen',
    widget: 'eonest.widget',
    unpairedText: 'eonest.unpairedText'
  };

  // 直连地址：后台可增删排序，顺序即优先级；第一条为主，其余备用
  // 开源版预置为空：第一次启动会让用户填自己的服务器地址，不存在任何内置域名
  var DEF_BASES = [];
  var BASES_KEY = 'eonest.bases';
  var BASE_KEY = 'eonest.base';

  function loadBases() {
    var arr = null;
    try {
      arr = JSON.parse(localStorage.getItem(BASES_KEY) || 'null');
    } catch (e) { arr = null; }
    if (!arr || !arr.length || !arr[0]) return DEF_BASES.slice();
    return arr.filter(function (u) { return /^https?:\/\//.test(u); }).length
      ? arr : DEF_BASES.slice();
  }

  var BASE_LIST = loadBases();
  var BASE = localStorage.getItem(BASE_KEY) || BASE_LIST[0];
  if (BASE_LIST.indexOf(BASE) < 0) BASE = BASE_LIST[0];
  var SITE = (BASE || '').replace(/^https?:\/\//, '').split('/')[0];
  var IS_FILE = location.protocol === 'file:';

  /* 换下一个地址（只在网络层失败时调用，返回是否还有可用地址） */
  function nextBase() {
    var i = BASE_LIST.indexOf(BASE);
    if (i < 0) i = 0;
    if (i + 1 >= BASE_LIST.length) return false;
    BASE = BASE_LIST[i + 1];
    try { localStorage.setItem(BASE_KEY, BASE); } catch (e) {}
    return true;
  }

  /* ---------------- 小工具 ---------------- */
  function $(sel, root) { return (root || document).querySelector(sel); }
  function $$(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }
  function pad(n) { return n < 10 ? '0' + n : '' + n; }
  function toDate(v) {
    if (v == null || v === '') return null;
    if (typeof v === 'number' || /^\d{9,13}$/.test(String(v))) {
      var n = Number(v);
      if (String(v).length <= 10) n *= 1000;
      var dd = new Date(n);
      return isNaN(dd.getTime()) ? null : dd;
    }
    var d = new Date(String(v).replace(' ', 'T'));
    return isNaN(d.getTime()) ? null : d;
  }
  function fmtTime(str) {
    if (!str) return '';
    var d = toDate(str);
    if (!d) return String(str).slice(0, 16);
    var now = new Date();
    var sameDay = d.toDateString() === now.toDateString();
    var hm = pad(d.getHours()) + ':' + pad(d.getMinutes());
    if (sameDay) return '今天 ' + hm;
    return (d.getMonth() + 1) + '月' + d.getDate() + '日 ' + hm;
  }
  function fmtAgo(ts) {
    if (!ts) return '暂无';
    var sec = Math.max(0, Math.floor(Date.now() / 1000) - Number(ts));
    if (sec < 60) return '刚刚';
    if (sec < 3600) return Math.floor(sec / 60) + ' 分钟前';
    if (sec < 86400) return Math.floor(sec / 3600) + ' 小时前';
    return Math.floor(sec / 86400) + ' 天前';
  }
  function fmtDur(sec) {
    sec = Number(sec) || 0;
    if (!sec) return '--:--';
    return Math.floor(sec / 60) + ':' + pad(Math.floor(sec % 60));
  }
  function fmtHours(sec) {
    sec = Number(sec) || 0;
    var h = Math.floor(sec / 3600), m = Math.floor(sec % 3600 / 60);
    if (h) return h + ' 小时' + (m ? ' ' + m + ' 分' : '');
    return m + ' 分钟';
  }
  function todayStr() {
    var d = new Date();
    return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate());
  }
  function initial(name) {
    var t = String(name || '').trim();
    return t ? t.charAt(0).toUpperCase() : '·';
  }

  var toastTimer = null;
  function toast(msg) {
    var el = $('#toast');
    el.textContent = msg;
    el.classList.add('on');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { el.classList.remove('on'); }, 2400);
  }

  /* ---------------- 二级页面（全屏跳转，不是抽屉） ---------------- */
  function fmtDay(ts) {
    var d = new Date((Number(ts) || 0) * 1000);
    return (d.getMonth() + 1) + '月' + d.getDate() + '日';
  }
  function fmtDayFull(ts) {
    var d = new Date((Number(ts) || 0) * 1000);
    return d.getFullYear() + '年' + (d.getMonth() + 1) + '月' + d.getDate() + '日';
  }
  function monthLabel(ts) {
    var d = new Date((Number(ts) || 0) * 1000);
    return d.getFullYear() + ' 年 ' + (d.getMonth() + 1) + ' 月';
  }

  function openSub(id) {
    closeSheet();              // 子页是全屏页，先把弹层收掉
    SUB.id = id;
    var el = $('#subpage');
    el.classList.add('on');
    document.body.classList.add('sub-open');
    renderSub();
    el.scrollTop = 0;
  }

  function closeSub() {
    SUB.id = null;
    var el = $('#subpage');
    el.classList.remove('on');
    el.innerHTML = '';
    document.body.classList.remove('sub-open');
  }

  function subShell(title, sub, body, extra) {
    return '<div class="sub-head">' +
      '<button class="sub-back" data-sub-back>‹</button>' +
      '<div class="sub-tt"><h2>' + esc(title) + '</h2>' +
      (sub ? '<div class="sub-desc">' + esc(sub) + '</div>' : '') + '</div>' +
      '<div class="sub-extra">' + (extra || '') + '</div></div>' +
      '<div class="sub-body">' + body + '</div>';
  }

  function renderSub() {
    var el = $('#subpage');
    if (!el || !SUB.id) return;
    if (SUB.id === 'album') return renderAlbumPage(el);
    if (SUB.id === 'msglog') return renderMsgLogPage(el);
    if (SUB.id === 'notes') return renderNotesPage(el);
    if (SUB.id === 'ann') return renderAnnPage(el);
    if (SUB.id === 'notice') return renderNoticePage(el);
    if (SUB.id === 'picker') return renderPickerPage(el);
    if (SUB.id === 'feedback') return renderFeedbackPage(el);
    if (SUB.id === 'usage') return renderUsagePage(el);
  }

  /* ---------------- 登录态 & 接口 ---------------- */
  var APP_VER='1.3.24';
  var APP_CODE=154;
  var TOKEN = localStorage.getItem(LS.token) || '';
  var S = null;
  var CFG = null;
  var SUB = { id: null };
  var UI = { tab: 'home', sub: 'listen', track: -1, playing: false };

  function ApiError(msg, status) { this.message = msg; this.status = status || 0; }
  ApiError.prototype = Object.create(Error.prototype);

  function api(path, data, method, tried) {
    method = method || 'POST';
    var headers = {};
    if (TOKEN) headers['Authorization'] = 'Bearer ' + TOKEN;
    var body = null;
    if (data) {
      var sp = new URLSearchParams();
      Object.keys(data).forEach(function (k) {
        if (data[k] !== undefined && data[k] !== null) sp.append(k, data[k]);
      });
      body = sp;
      headers['Content-Type'] = 'application/x-www-form-urlencoded;charset=UTF-8';
    }
    return fetch(BASE + path, {
      method: method, headers: headers, body: body, cache: 'no-store'
    }).then(function (res) {
      return res.text().then(function (txt) {
        var json = null;
        try { json = JSON.parse(txt); } catch (e) { /* 非 JSON */ }
        if (res.status === 401) {
          clearSession();
          throw new ApiError('登录已过期，请重新登录', 401);
        }
        if (!json) throw new ApiError('服务器返回异常（' + res.status + '）', res.status);
        if (!json.ok) throw new ApiError(json.error || '请求失败', res.status);
        return json.data;
      });
    }, function () {
      if (!tried && nextBase()) return api(path, data, method, true);
      throw new ApiError('连不上服务器，检查网络后重试', 0);
    });
  }

  function apiJson(path, obj, tried) {
    return fetch(BASE + path, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Authorization': TOKEN ? 'Bearer ' + TOKEN : ''
      },
      body: JSON.stringify(obj),
      cache: 'no-store'
    }).then(function (res) {
      return res.json().then(function (j) {
        if (res.status === 401) { clearSession(); throw new ApiError('登录已过期', 401); }
        if (!j.ok) throw new ApiError(j.error || '请求失败', res.status);
        return j.data;
      });
    }, function () {
      if (!tried && nextBase()) return apiJson(path, obj, true);
      throw new ApiError('连不上服务器', 0);
    });
  }

  /* 需要 Bearer 的图片：先取 blob 再挂 objectURL（相册修复的关键） */
  var photoCache = {};
  function loadPhoto(url, imgEl, cb) {
    if (!url || !imgEl) return;
    var abs = /^https?:/.test(url) ? url : BASE + url;
    if (photoCache[abs]) { imgEl.src = photoCache[abs]; if (cb) cb(photoCache[abs]); return; }
    fetch(abs, { headers: TOKEN ? { 'Authorization': 'Bearer ' + TOKEN } : {}, cache: 'force-cache' })
      .then(function (r) { if (!r.ok) throw new Error('image'); return r.blob(); })
      .then(function (b) {
        var u = URL.createObjectURL(b);
        photoCache[abs] = u;
        imgEl.src = u;
        if (cb) cb(u);
      })
      .catch(function () { imgEl.style.opacity = '.25'; });
  }
  function blobFor(url) {
    var abs = /^https?:/.test(url) ? url : BASE + url;
    if (photoCache[abs]) return Promise.resolve(photoCache[abs]);
    return fetch(abs, { headers: TOKEN ? { 'Authorization': 'Bearer ' + TOKEN } : {} })
      .then(function (r) { if (!r.ok) throw new Error('404'); return r.blob(); })
      .then(function (b) { var u = URL.createObjectURL(b); photoCache[abs] = u; return u; });
  }

  function clearSession() {
    TOKEN = '';
    localStorage.removeItem(LS.token);
    S = null;
    showAuth();
  }

  function setBusy(btn, busy, label) {
    if (!btn) return;
    if (busy) {
      btn.dataset.label = btn.innerHTML;
      btn.disabled = true;
      btn.innerHTML = '<span class="spinner"></span>';
    } else {
      btn.disabled = false;
      if (btn.dataset.label) btn.innerHTML = btn.dataset.label;
      if (label) btn.textContent = label;
    }
  }

  /* ---------------- 原生桥 ---------------- */
  var N = window.EonestNative || null;
  function has(fn) { return !!(N && typeof N[fn] === 'function'); }

  /* ---------------- 外观 ---------------- */
  function applyAppearance() {
    var glass = localStorage.getItem(LS.glass) || 'natural';
    var pref = localStorage.getItem(LS.theme) || 'follow';
    var dark = pref === 'dark' ||
      (pref === 'follow' && window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches);
    document.documentElement.setAttribute('data-glass', glass);
    document.documentElement.setAttribute('data-theme', dark ? 'dark' : 'light');
    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute('content', dark ? '#241a1e' : '#f8e7e1');
    try {
      if (has('setStatusBar')) N.setStatusBar(dark);
    } catch (e) { /* 浏览器 */ }

    var bg = localStorage.getItem(LS.bg) || '';
    var layer = $('#bgPhoto');
    if (bg) {
      layer.style.backgroundImage = 'url("' + bg + '")';
      document.documentElement.classList.add('has-bg-photo');
    } else {
      layer.style.backgroundImage = '';
      document.documentElement.classList.remove('has-bg-photo');
    }
  }

  function compressDataUrl(src, maxSide, quality) {
    return new Promise(function (resolve) {
      var img = new Image();
      img.onload = function () {
        var w = img.width, h = img.height;
        var s = Math.min(1, maxSide / Math.max(w, h));
        var c = document.createElement('canvas');
        c.width = Math.round(w * s); c.height = Math.round(h * s);
        c.getContext('2d').drawImage(img, 0, 0, c.width, c.height);
        try { resolve(c.toDataURL('image/jpeg', quality)); }
        catch (e) { resolve(src); }
      };
      img.onerror = function () { resolve(src); };
      img.src = src;
    });
  }

  function compressFile(file, maxSide, quality) {
    return new Promise(function (resolve) {
      var fr = new FileReader();
      fr.onload = function () { compressDataUrl(fr.result, maxSide, quality).then(resolve); };
      fr.onerror = function () { resolve(''); };
      fr.readAsDataURL(file);
    });
  }

  /* ---------------- 抽屉 / 查看器 ---------------- */
  function openSheet(html, cls) {
    var mask = $('#sheetMask');
    var body = $('#sheetBody');
    body.className = 'sheet' + (cls ? ' ' + cls : '');
    body.innerHTML = '<div class="sheet-grip"></div>' + html;
    mask.classList.add('on');
  }
  function closeSheet() {
    $('#sheetMask').classList.remove('on');
  }
  $('#sheetMask').addEventListener('click', function (e) {
    if (e.target === this) closeSheet();
  });

  var VIEW = { list: [], idx: 0 };

  function openViewer(items, idx) {
    VIEW.list = items || [];
    VIEW.idx = idx || 0;
    if (!VIEW.list.length) return;
    $('#viewer').classList.add('on');
    renderViewer();
  }
  function renderViewer() {
    var list = VIEW.list, i = VIEW.idx;
    if (!list.length) return;
    var it = list[i];
    $('#viewerIdx').textContent = (i + 1) + ' / ' + list.length;
    $('#viewerCap').textContent = (it.note || '') ||
      (list.length > 1 ? '左右滑动翻页 · 下滑关闭' : '');
    var stage = $('#viewerStage');
    stage.innerHTML = '';
    /* 全屏看图：图按原比例铺满整块屏幕，不再做卡片 */
    var holder = document.createElement('div');
    holder.className = 'vfull';
    holder.innerHTML = '<div class="spinner" style="width:26px;height:26px"></div>';
    stage.appendChild(holder);
    blobFor(it.src).then(function (u) {
      holder.innerHTML = '';
      var img = new Image();
      img.src = u;
      img.alt = '';
      holder.appendChild(img);
    }).catch(function () {
      holder.innerHTML = '<div style="color:#bbb;font-size:13px">这张图打不开了</div>';
    });
  }
  function viewerStep(d) {
    if (!VIEW.list.length) return;
    VIEW.idx = (VIEW.idx + d + VIEW.list.length) % VIEW.list.length;
    renderViewer();
  }
  $('#viewerClose').addEventListener('click', function () {
    $('#viewer').classList.remove('on');
    $('#viewerStage').innerHTML = '';
  });
  /* 1.3.17 共享相册：把这照片存进手机相册 */
  function saveCurrentPhoto() {
    var it = VIEW.list[VIEW.idx];
    if (!it) return;
    var url = BASE + it.src + (it.src.indexOf('?') >= 0 ? '&' : '?') + 'dl=1';
    if (has('saveImage')) {
      try { N.saveImage(url, TOKEN || ''); }
      catch (e) { toast('保存失败，换一张试试'); }
      return;
    }
    fetch(url, { headers: TOKEN ? { 'Authorization': 'Bearer ' + TOKEN } : {}, cache: 'no-store' })
      .then(function (r) { return r.blob(); })
      .then(function (b) {
        var u = URL.createObjectURL(b);
        var a = document.createElement('a');
        a.href = u; a.download = 'eonest-' + Date.now() + '.jpg';
        document.body.appendChild(a); a.click(); a.remove();
        setTimeout(function () { URL.revokeObjectURL(u); }, 4000);
        toast('已保存');
      }).catch(function () { toast('保存失败，换一张试试'); });
  }
  var vSave = $('#viewerSave');
  if (vSave) vSave.addEventListener('click', saveCurrentPhoto);
  (function bindViewerSwipe() {
    var stage = $('#viewerStage'), sx = 0, sy = 0;
    stage.addEventListener('touchstart', function (e) {
      sx = e.touches[0].clientX; sy = e.touches[0].clientY;
    }, { passive: true });
    stage.addEventListener('touchend', function (e) {
      var dx = e.changedTouches[0].clientX - sx;
      var dy = e.changedTouches[0].clientY - sy;
      if (Math.abs(dx) > 46 && Math.abs(dx) > Math.abs(dy)) viewerStep(dx < 0 ? 1 : -1);
      else if (dy > 90 && Math.abs(dy) > Math.abs(dx)) $('#viewerClose').click();
    }, { passive: true });
  })();

  /* ---------------- 路由 ---------------- */
  function readHash() {
    var h = (location.hash || '').replace(/^#\/?/, '');
    if (!h) return null;
    var parts = h.split('?');
    var tab = parts[0] || 'home';
    var sub = '';
    if (parts[1]) {
      var m = /(?:^|&)sub=([^&]+)/.exec(parts[1]);
      if (m) sub = decodeURIComponent(m[1]);
    }
    return { tab: tab, sub: sub };
  }
  function writeHash() {
    var h = '#/' + UI.tab + (UI.tab === 'together' && UI.sub ? '?sub=' + UI.sub : '');
    if (location.hash !== h) {
      try { history.replaceState(null, '', h); } catch (e) { location.hash = h; }
    }
  }
  window.addEventListener('hashchange', function () {
    var h = readHash();
    if (!h || !S) return;
    UI.tab = h.tab; if (h.sub) UI.sub = h.sub;
    renderAll();
  });

  /* ---------------- 登录页 ---------------- */
  var AUTH_MODE = 'login';
  var AUTH_CFG = null;

  function showAuth() {
    stopGeo();
    $('#app').classList.add('hide');
    $('#auth').classList.remove('hide');
    $('#boot').classList.add('hide');
  }
  function showApp() {
    $('#auth').classList.add('hide');
    $('#boot').classList.add('hide');
    $('#app').classList.remove('hide');
  }

  function needCode(mode) {
    if (mode === 'login') return false;
    if (mode === 'reset') return true;          // 找回密码始终要码
    return !(AUTH_CFG && AUTH_CFG.mail_verify === false);
  }

  function setAuthMode(mode) {
    AUTH_MODE = mode;
    $$('.auth-tabs button').forEach(function (b) { b.classList.toggle('on', b.dataset.mode === mode); });
    $('#codeField').style.display = needCode(mode) ? 'block' : 'none';
    $('#nickField').style.display = mode === 'register' ? 'block' : 'none';
    $('#authSubmit').textContent = mode === 'login' ? '登录' : (mode === 'register' ? '注册' : '重设密码');
    $('#authFoot').textContent = mode === 'login' ? '还没有账号？' : '已有账号？';
    $('#authSwitch').textContent = mode === 'login' ? '去注册' : '去登录';
  }

  function sendCode() {
    var email = $('#authEmail').value.trim();
    if (!email) { toast('先填邮箱'); return; }
    var btn = $('#sendCodeBtn');
    setBusy(btn, true);
    api('/api/auth/send_code', { email: email, purpose: AUTH_MODE === 'reset' ? 'reset' : 'register' })
      .then(function (d) {
        if (d && d.skip) {
          setBusy(btn, false);
          toast('已关闭邮箱验证，直接填密码就能注册');
          return;
        }
        toast('验证码已发送');
        var left = 60;
        var t = setInterval(function () {
          left--;
          if (left <= 0) { clearInterval(t); setBusy(btn, false); btn.textContent = '获取'; return; }
          btn.textContent = left + 's';
        }, 1000);
        btn.textContent = left + 's';
      })
      .catch(function (e) { setBusy(btn, false); toast(e.message); });
  }

  function submitAuth(e) {
    e.preventDefault();
    var email = $('#authEmail').value.trim();
    var pass = $('#authPass').value;
    var code = $('#authCode').value.trim();
    var nick = $('#authNick').value.trim();
    var btn = $('#authSubmit');
    setBusy(btn, true);
    var p;
    if (AUTH_MODE === 'login') {
      p = api('/api/auth/login', { email: email, password: pass });
    } else if (AUTH_MODE === 'register') {
      p = api('/api/auth/register', { email: email, code: code, password: pass, nickname: nick });
    } else {
      p = api('/api/auth/reset_password', { email: email, code: code, password: pass });
    }
    p.then(function (d) {
      if (AUTH_MODE === 'reset') {
        setBusy(btn, false);
        toast('密码已重设，去登录');
        setAuthMode('login');
        return;
      }
      TOKEN = d.token;
      localStorage.setItem(LS.token, TOKEN);
      return boot();
    }).catch(function (er) {
      setBusy(btn, false);
      toast(er.message);
    });
  }

  /* ---------------- 启动 ---------------- */
  /* 依次探测列表里的地址，用第一个通的（最多试 4 条，每条 3.2 秒） */
  function probeBase(url) {
    var ctl = ('AbortController' in window) ? new AbortController() : null;
    var timer = setTimeout(function () { if (ctl) ctl.abort(); }, 3200);
    return fetch(url + '/api/health', { cache: 'no-store', signal: ctl ? ctl.signal : undefined })
      .then(function (r) { return r.ok ? r.text() : Promise.reject(new Error('bad')); })
      .then(function (txt) {
        clearTimeout(timer);
        var j = null; try { j = JSON.parse(txt); } catch (e) { j = null; }
        return !!(j && j.ok);
      })
      .catch(function () { clearTimeout(timer); return false; });
  }

  function probeBases() {
    var list = BASE_LIST.slice(0, 4);
    var i = 0;
    function step() {
      if (i >= list.length) return Promise.resolve();
      var u = list[i++];
      return probeBase(u).then(function (good) {
        if (good) {
          BASE = u;
          try { localStorage.setItem(BASE_KEY, BASE); } catch (e) {}
          return;
        }
        return step();
      });
    }
    return step();
  }

  /* 后台改了地址列表：存到本地，下次启动按新顺序走 */
  function applyEndpoints(list) {
    if (!list || !list.length) return;
    var clean = [];
    list.forEach(function (u) { if (u && clean.indexOf(u) < 0) clean.push(u); });
    if (!clean.length) return;
    BASE_LIST = clean;
    try { localStorage.setItem(BASES_KEY, JSON.stringify(clean)); } catch (e) {}
  }

  /* ---------------- 第一次启动：填自己的服务器地址 ---------------- */
  function serverSetup() {
    if (document.getElementById('serverGate')) return;
    var mask = document.createElement('div');
    mask.id = 'serverGate';
    mask.className = 'server-gate';
    mask.innerHTML =
      '<div class="server-card glass">' +
        '<h2>连接服务器</h2>' +
        '<p>填你部署的与安时册地址，只需填一次。之后后台改地址，App 会自动同步。</p>' +
        '<input id="serverInput" class="input" type="url" inputmode="url" ' +
          'placeholder="https://your-server.com" autocapitalize="off" autocomplete="off" spellcheck="false">' +
        '<div class="server-err" id="serverErr"></div>' +
        '<button class="btn primary" id="serverOk" type="button">连接</button>' +
      '</div>';
    document.body.appendChild(mask);
    var inp = document.getElementById('serverInput');
    var err = document.getElementById('serverErr');
    var btn = document.getElementById('serverOk');
    setTimeout(function () { try { inp.focus(); } catch (e) {} }, 150);

    function submit() {
      var u = (inp.value || '').trim();
      if (!u) { err.textContent = '先填地址'; return; }
      if (!/^https?:\/\//i.test(u)) u = 'https://' + u.replace(/^\/+/, '');
      u = u.replace(/\/+$/, '');
      btn.disabled = true; btn.textContent = '连接中…'; err.textContent = '';
      probeBase(u).then(function (good) {
        btn.disabled = false; btn.textContent = '连接';
        if (!good) {
          err.textContent = '连不上，检查域名 / 端口 / 服务是否在跑';
          return;
        }
        try {
          localStorage.setItem(BASES_KEY, JSON.stringify([u]));
          localStorage.setItem(BASE_KEY, u);
        } catch (e) {}
        window.location.reload();
      });
    }
    btn.addEventListener('click', submit);
    inp.addEventListener('keydown', function (e) {
      if (e.key === 'Enter') { e.preventDefault(); submit(); }
    });
  }

  function boot() {
    if (!BASE) { serverSetup(); return Promise.resolve(); }
    $('#boot').classList.remove('hide');
    $('#auth').classList.add('hide');
    $('#app').classList.add('hide');
    $('#bootText').textContent = '正在连接';
    return probeBases().then(function () {
      return api('/api/ui/bootstrap', null, 'GET');
    }).then(function (d) {
      S = d;
      showApp();
      renderHead();
      renderAll();
      startLocationEngine();
      loadConfig().then(function () { renderHome(); showNoticeModal(); });
      startPairPoll();
      initNative(d);
      startNotifyPoll(d);
      checkPairInvites(d);
      syncWidget(d);
      pullCloudSettings();
      return d;
    }).catch(function (e) {
      if (e.status === 401) { clearSession(); return; }
      $('#bootText').textContent = e.message + '，点一下重试';
      $('#boot').onclick = function () { $('#boot').onclick = null; boot(); };
    });
  }

  function refresh() {
    return api('/api/ui/bootstrap', null, 'GET').then(function (d) {
      S = d;
      renderHead();
      renderAll();
      if (SUB.id) renderSub();
      checkPairInvites(d);
      return d;
    }).catch(function (e) {
      if (e.status !== 401) toast(e.message);
    });
  }

  /* 公告 + 版本：/api/app/config 是公开接口，顺手拉一次 */
  function loadConfig() {
    return api('/api/app/config', null, 'GET').then(function (d) {
      CFG = d;
      if (d && d.endpoints) applyEndpoints(d.endpoints);
      /* 再问一次「最高版本」：不管现在落后几个版本，都直接给到最新的那一版 */
      return api('/api/app/update?code=' + APP_CODE + '&uid=' + ((S&&S.user&&(S.user.uid||S.user.id))||0), null, 'GET').then(function (u) {
        if (CFG && u) CFG.update = u;
        return api('/api/app/releases', null, 'GET').then(function (rs) {
          if (CFG && rs) CFG.releases = rs;
          if (SUB.id === 'notice') renderSub();
          return CFG;
        }, function () {
          if (SUB.id === 'notice') renderSub();
          return CFG;
        });
      }, function () { return CFG; });
    }).catch(function () { CFG = null; return null; });
  }

  /* 公告 + 更新：以弹窗形式弹给用户，同一条公告/同一版只弹一次 */
  function showNoticeModal() {
    if (!CFG) return;
    var box = $('#noticeModal');
    if (!box) return;
    var rel = CFG.latest_release;
    var needUpdate = hasUpdate();
    var anns = (CFG.announcements || []).slice(0, 5);
    var seenRel = localStorage.getItem(LS.seenRelease) || '';
    var freshRel = needUpdate && String(rel.version_code) !== seenRel;

    var seen = {};
    try { seen = JSON.parse(localStorage.getItem(LS.seenNotice) || '{}'); } catch (e) { seen = {}; }
    var fresh = anns.filter(function (a) { return !seen[String(a.id)]; });
    if (!freshRel && !fresh.length) return;

    var h = [];
    h.push('<div class="nm-mask" data-nm-close></div>');
    h.push('<div class="nm-card glass">');
    h.push('<div class="nm-ic">' + (freshRel ? '↑' : '✦') + '</div>');
    h.push('<div class="nm-title">' + (freshRel ? '发现新版本' : '新的公告') + '</div>');
    if (freshRel) {
      h.push('<div class="nm-ver">v' + esc(rel.version) + ' · build ' + esc(String(rel.version_code)) +
        '<span>当前 v' + APP_VER + '</span></div>');
      var upInfo = (CFG && CFG.update) || {};
      if (Number(upInfo.skipped) > 0) {
        h.push('<div class="nm-direct">可以直接从 v' + APP_VER + ' 升到 v' + esc(rel.version) +
          '，中间 ' + String(upInfo.skipped) + ' 个版本一并跳过</div>');
      }
      if (rel.notes) h.push('<div class="nm-body">' + esc(rel.notes) + '</div>');
    }
    fresh.forEach(function (a) {
      h.push('<div class="nm-ann"><b>' + esc(a.title) + '</b>' +
        '<div>' + esc(String(a.body || '')) + '</div>' +
        '<span>' + fmtTime(a.at || a.created_at || 0) + '</span></div>');
    });
    h.push('<div class="nm-actions">');
    h.push('<button class="btn ghost" data-nm-later>稍后</button>');
    if (freshRel) {
      h.push('<button class="btn" data-nm-update>去更新</button>');
    } else {
      h.push('<button class="btn" data-nm-ok>知道了</button>');
    }
    h.push('</div></div>');
    box.innerHTML = h.join('');
    box.classList.add('on');

    function markSeen() {
      if (freshRel) localStorage.setItem(LS.seenRelease, String(rel.version_code));
      fresh.forEach(function (a) { seen[String(a.id)] = 1; });
      try { localStorage.setItem(LS.seenNotice, JSON.stringify(seen)); } catch (e) {}
      box.classList.remove('on');
      box.innerHTML = '';
    }
    $$('[data-nm-close],[data-nm-ok],[data-nm-later]', box).forEach(function (b) {
      b.onclick = markSeen;
    });
    var up = $('[data-nm-update]', box);
    if (up) up.onclick = function () { markSeen(); goUpdate(); };
  }

  function latestAnn() {
    var a = (CFG && CFG.announcements) || [];
    return a.length ? a[0] : null;
  }

  function hasUpdate() {
    if (CFG && CFG.update) {
      return !!(CFG.update.need && CFG.update.download_url);
    }
    var r = CFG && CFG.latest_release;
    return !!(r && Number(r.version_code) > APP_CODE && r.download_url);
  }

  /* 1.3.18 手动检查更新：一次问清服务器上的最高版本与未发布草稿 */
  var CHK = null;
  function checkUpdateNow() {
    var box = $('#relChk');
    if (box) box.textContent = '正在问服务器…';
    return api('/api/app/update?code=' + APP_CODE + '&uid=' + ((S&&S.user&&(S.user.uid||S.user.id))||0), null, 'GET').then(function (u) {
      if (!u) return;
      CHK = u;
      if (CFG) {
        CFG.update = u;
        if (u.need) {
          CFG.latest_release = {
            version: u.version, version_code: u.version_code, notes: u.notes || '',
            download_url: u.download_url, force_update: u.force_update
          };
        }
      }
      if (u.need) {
        toast('发现 v' + u.version + (u.skipped ? '，跳过 ' + u.skipped + ' 个中间版本' : '') + '，可直接升级');
      } else if (u.draft && Number(u.draft.version_code) > APP_CODE) {
        toast('服务器已有 v' + u.draft.version + '，等管理员发布后就能升');
      } else {
        toast('已经是最新 v' + APP_VER);
      }
      renderSub();
    }).catch(function (e) {
      if (box) box.textContent = '检查失败：' + (e.message || '网络不通');
      toast(e.message || '检查失败');
    });
  }

  /* ---------------- 头部 ---------------- */
  function renderHead() {
    var now = new Date();
    var week = ['周日', '周一', '周二', '周三', '周四', '周五', '周六'][now.getDay()];
    $('#headDate').innerHTML = (now.getMonth() + 1) + '月' + now.getDate() + '日<br>' + week;
    $('#headSub').textContent = (S && S.days) ? 'DAY ' + S.days : 'EONEST';
  }

  function renderAll() {
    var h = readHash();
    if (h) { UI.tab = h.tab; if (h.sub) UI.sub = h.sub; }
    writeHash();
    renderHome();
    renderTogether();
    renderLocation();
    renderMe();
    $$('.page').forEach(function (p) { p.classList.remove('on'); });
    var pg = $('#page-' + UI.tab);
    if (pg) pg.classList.add('on');
    $$('.tab').forEach(function (t) { t.classList.toggle('on', t.dataset.tab === UI.tab); });
    if (UI.tab === 'location') drawMap();
  }

  /* ---------------- 首页 ---------------- */
  function msgBubbles(list, emptyText) {
    if (!list || !list.length) {
      return '<div class="msg-empty">' + esc(emptyText || '还没有留言，说一句吧') + '</div>';
    }
    return list.map(function (m) {
      return '<div class="msg-line ' + (m.mine ? 'me' : 'ta') + '">' +
        '<div class="msg-bub">' + esc(m.content) + '</div>' +
        '<div class="msg-time">' + (m.mine ? '我' : esc(m.from || 'TA')) + ' · ' + fmtTime(m.at) + '</div>' +
        '</div>';
    }).join('');
  }

  /* 1.3.17 未配对时，倒计时位置显示一句随机的话（后台可改） */
  function unpairedText() {
    var def = ['TA还没有来到你的世界中哦(Ｔ▽Ｔ)', '你还没有被坚定的选择哦(Ｔ▽Ｔ)'];
    var list = (CFG && CFG.unpaired_texts && CFG.unpaired_texts.length) ? CFG.unpaired_texts : def;
    var cached = '';
    try { cached = sessionStorage.getItem(LS.unpairedText) || ''; } catch (e) {}
    if (cached) return cached;
    var t = list[Math.floor(Math.random() * list.length)] || list[0];
    try { sessionStorage.setItem(LS.unpairedText, t); } catch (e) {}
    return t;
  }

  function renderHome() {
    if (!S) return;
    var h = [];

    h.push('<div class="hero glass" data-act="' + (S.paired ? 'profile' : 'pair') + '">');
    h.push('<span class="orb a"></span><span class="orb b"></span>');
    if (S.paired) {
      h.push('<div class="hero-days"><span class="num">' + (S.days || 0) + '</span><span class="unit">天</span></div>');
    } else {
      h.push('<div class="hero-alone"><div class="ha-txt">' + esc(unpairedText()) + '</div></div>');
    }
    h.push('<div class="hero-foot">' +
      (S.paired
        ? (S.start_date
            ? '从 ' + esc(S.start_date) + ' 开始 · ' + esc(S.names.me) + ' × ' + esc(S.names.ta)
            : '还没有设置开始日期，点这里设置')
        : '还没有配对 · 点这里输入 TA 的配对码') + '</div>');
    h.push('</div>');

    /* 公告 + 更新提示 */
    var ann0 = latestAnn();
    if (hasUpdate()) {
      var r = CFG.latest_release;
      h.push('<div class="banner up" data-act="update">' +
        '<span class="bg-ic">↑</span><div class="banner-t">有新版本 ' + esc(r.version) +
        '<b>点这里更新</b></div><span class="chev">›</span></div>');
    }
    if (ann0) {
      h.push('<div class="banner" data-act="notice">' +
        '<span class="bg-ic">✦</span><div class="banner-t">' + esc(ann0.title) +
        '<b>' + esc(String(ann0.body || '').slice(0, 26)) + '</b></div>' +
        ((CFG.announcements || []).length > 1
          ? '<span class="banner-n">' + CFG.announcements.length + '</span>' : '') +
        '</div>');
    }

    /* 快捷入口：相册 + 笔记记录 */
    h.push('<div class="quick-row">');
    h.push('<button class="quick glass" data-act="album"><span class="qi">▤</span>' +
      '<span class="qt">共享相册<b>' + (S.stats.photos || 0) + ' 张</b></span></button>');
    h.push('<button class="quick glass" data-act="notes"><span class="qi">✎</span>' +
      '<span class="qt">笔记记录<b>' + (S.stats.records || 0) + ' 条</b></span></button>');
    h.push('</div>');

    /* 待赴的日子：倒计时，放在留言上面 */
    h.push('<div class="sec"><div class="sec-head"><div class="sec-title"><i></i>待赴的日子</div>');
    h.push('<div class="sec-more" data-act="ann-all">全部 ' + (S.anniversaries.length ? S.anniversaries.length + ' ›' : '›') + '</div></div>');
    if (!S.anniversaries.length) {
      h.push('<div class="empty" data-act="add-ann"><div class="ic">▤</div><div>' +
        '<div class="t">还没有待赴的日子</div><div class="d">添加重要的日子</div></div></div>');
    } else {
      S.anniversaries.slice(0, 4).forEach(function (a) {
        var d = new Date(a.date + 'T00:00:00');
        var n = a.days_left;
        var tag = (n === null || n === undefined) ? ''
          : (n === 0 ? '就是今天' : (n > 0 ? '还有 ' + n + ' 天' : '已过 ' + (-n) + ' 天'));
        h.push('<div class="ann-item glass' + (n === 0 ? ' today' : '') + '">');
        h.push('<div class="ann-date"><div class="m">' + (d.getMonth() + 1) + '月</div>' +
          '<div class="d">' + pad(d.getDate()) + '</div></div>');
        h.push('<div class="ann-main"><div class="ann-name">' + esc(a.title) + '</div>' +
          '<div class="ann-sub">' + esc(a.date) + '</div></div>');
        h.push('<div class="ann-left">' + tag + '</div>');
        h.push('</div>');
      });
    }
    h.push('</div>');

    /* 留言：评论区，按天结算 */
    var list = S.messages || [];
    var wk = S.msg_week || { count: 0, total: 0 };
    h.push('<div class="sec"><div class="sec-head">');
    h.push('<div class="sec-title"><i></i>留言</div>');
    h.push('<div class="sec-more" data-act="msg-log">今天 ' + (wk.today || 0) + ' 条 · 记录 ›</div>');
    h.push('</div>');
    h.push('<div class="msg-card glass">');
    h.push('<div class="msg-list" id="msgList">' + msgBubbles(list.slice(-12)) + '</div>');
    h.push('<div class="msg-input"><input class="input" id="msgInput" maxlength="500" ' +
      'placeholder="写一句，回车发送"><button class="btn sm" data-act="msg-send">发送</button></div>');
    h.push('</div></div>');

    var total = S.progress.total || 0, mine = S.progress.mine || 0, ta = S.progress.partner || 0;
    h.push('<div class="sec"><div class="sec-head">');
    h.push('<div class="sec-title"><i></i>双人清单</div>');
    h.push('<div class="sec-more" id="checkScore">' + mine + '/' + total + ' · ' + ta + '/' + total + '</div></div>');
    h.push('<div class="list-card glass"><div class="bars">');
    h.push('<div class="bar-row"><span class="who">我</span><span class="bar-track"><i class="bar-fill" id="barMine" style="width:' +
      (total ? mine / total * 100 : 0) + '%"></i></span><span class="bar-num" id="numMine">' + mine + '/' + total + '</span></div>');
    h.push('<div class="bar-row"><span class="who">TA</span><span class="bar-track"><i class="bar-fill ta" id="barTa" style="width:' +
      (total ? ta / total * 100 : 0) + '%"></i></span><span class="bar-num" id="numTa">' + ta + '/' + total + '</span></div>');
    h.push('</div>');

    if (!S.checks.length) {
      h.push('<div class="empty" data-act="add-check"><div class="ic">♡</div><div><div class="t">还没有清单</div>' +
        '<div class="d">添加第一件想一起做的事</div></div></div>');
    } else {
      S.checks.forEach(function (c) {
        h.push('<div class="check-row' + (c.done ? ' is-done' : '') + '" data-cid="' + esc(c.id) + '" data-act="tick">');
        h.push('<span class="tick ' + (c.done ? 'on' : '') + '">' +
          '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="3.4" ' +
          'stroke-linecap="round" stroke-linejoin="round"><path d="M4.5 12.5l5 5 10-11"/></svg></span>');
        h.push('<span class="check-text ' + (c.done ? 'done' : '') + '">' + esc(c.text) + '</span>');
        h.push('<span class="check-ta ' + (c.ta ? 'on' : '') + '" title="TA 今天完成">TA</span>');
        h.push('<button class="icon-del" data-act="del-check">×</button>');
        h.push('</div>');
      });
    }
    h.push('<div style="padding:6px 0 12px"><button class="btn ghost sm" data-act="add-check">+ 添加清单</button></div>');
    h.push('</div>');

    /* 近期点滴：点开进共享相册 */
    if (S.photos.length) {
      h.push('<div class="sec"><div class="sec-head">');
      h.push('<div class="sec-title"><i></i>近期点滴</div>');
      h.push('<div class="sec-more" data-act="album">共享相册 ' + (S.stats.photos || '') + ' ›</div>');
      h.push('</div><div class="photo-grid">');
      S.photos.slice(0, 9).forEach(function (p, i) {
        h.push('<div class="photo-cell" data-act="open-photo" data-i="' + i + '">' +
          '<img alt="" id="ph' + i + '">' +
          (p.note ? '<div class="cap">' + esc(p.note) + '</div>' : '') + '</div>');
      });
      h.push('</div></div>');
    }

    $('#page-home').innerHTML = h.join('');
    S.photos.slice(0, 9).forEach(function (p, i) {
      var img = $('#ph' + i);
      if (!img) return;
      var parent = img.parentNode;
      var item = (S.album || []).filter(function (a) { return a.id === p.id; })[0];
      var cnt = item ? item.count : 1;
      loadPhoto(p.url, img);
      parent.setAttribute('data-id', p.id);
      parent.setAttribute('data-count', cnt);
    });
    var box = $('#msgList');
    if (box) box.scrollTop = box.scrollHeight;
    bindHome();
  }

  function sendMessage() {
    var inp = $('#msgInput');
    if (!inp) return;
    var v = inp.value.trim();
    if (!v) { toast('写点什么'); return; }
    inp.value = '';
    /* 先画出来，再等服务器，避免“发了没反应” */
    var box = $('#msgList');
    if (box) {
      var empty = box.querySelector('.msg-empty');
      if (empty) box.innerHTML = '';
      var tmp = document.createElement('div');
      tmp.className = 'msg-line me';
      tmp.innerHTML = '<div class="msg-bub">' + esc(v) + '</div>' +
        '<div class="msg-time">我 · 刚刚</div>';
      box.appendChild(tmp);
      box.scrollTop = box.scrollHeight;
    }
    api('/api/ui/message', { content: v })
      .then(function () { return refresh(); })
      .then(function () { toast('已发送'); })
      .catch(function (e) {
        toast(e.message);
        refresh();
      });
  }

  /* 清单进度条：不重绘整页，只改数字和宽度 */
  function paintChecks() {
    var total = (S.progress && S.progress.total) || (S.checks || []).length || 0;
    var mine = (S.checks || []).filter(function (c) { return c.done; }).length;
    var setW = function (id, n) {
      var el = $('#' + id);
      if (el) el.style.width = (total ? n / total * 100 : 0) + '%';
    };
    setW('barMine', mine);
    var a = $('#numMine'); if (a) a.textContent = mine + '/' + total;
    var b = $('#checkScore');
    if (b) b.textContent = mine + '/' + total + ' · ' + ((S.progress && S.progress.partner) || 0) + '/' + total;
  }

  function bindHome() {
    var page = $('#page-home');
    page.onclick = function (e) {
      var el = e.target.closest('[data-act]');
      if (!el) return;
      var act = el.dataset.act;
      if (act === 'profile') openProfileSheet();
      else if (act === 'avatar') openAvatarSheet();
      else if (act === 'widget') openWidgetSheet();
      else if (act === 'perm') openPermSheet();
      else if (act === 'pair') openPairSheet();
      else if (act === 'msg') openMessageSheet();
      else if (act === 'msg-send') sendMessage();
      else if (act === 'msg-log') openSub('msglog');
      else if (act === 'notice') openSub('notice');
      else if (act === 'update') goUpdate();
      else if (act === 'record') openRecordSheet();
      else if (act === 'notes') openSub('notes');
      else if (act === 'add-check') openAddCheckSheet();
      else if (act === 'add-ann') openAddAnnSheet();
      else if (act === 'ann-all') openSub('ann');
      else if (act === 'album') openSub('album');
      else if (act === 'open-photo') openPhotoItem(el.dataset.id, Number(el.dataset.count || 1), 0);
      else if (act === 'tick' || act === 'del-check') {
        var row = el.closest('[data-cid]');
        var cid = row && row.dataset.cid;
        if (!cid) return;
        if (act === 'tick') {
          /* 先本地勾上，界面秒响应，再等服务器；失败再回滚 */
          var item = (S.checks || []).filter(function (c) { return c.id === cid; })[0];
          if (!item) return;
          var want = !item.done;
          item.done = want;
          row.classList.toggle('is-done', want);
          var tk = row.querySelector('.tick'); if (tk) tk.classList.toggle('on', want);
          var tx = row.querySelector('.check-text'); if (tx) tx.classList.toggle('done', want);
          if (navigator.vibrate) { try { navigator.vibrate(8); } catch (e) {} }
          paintChecks();
          api('/api/ui/checks/' + encodeURIComponent(cid) + '/toggle', { on: want ? 1 : 0 })
            .then(function (d) {
              if (d && d.checks) { S.checks = d.checks; paintChecks(); }
            })
            .catch(function (er) {
              item.done = !want;
              row.classList.toggle('is-done', item.done);
              if (tk) tk.classList.toggle('on', item.done);
              if (tx) tx.classList.toggle('done', item.done);
              paintChecks();
              toast(er.message);
            });
        } else {
          if (row) { row.style.transition = 'opacity .12s'; row.style.opacity = '0.35'; }
          api('/api/ui/checks/' + encodeURIComponent(cid) + '/delete')
            .then(function () { if (row && row.parentNode) row.parentNode.removeChild(row); paintChecks(); })
            .catch(function (er) { if (row) row.style.opacity = ''; toast(er.message); });
        }
      }
    };
    var inp = $('#msgInput');
    if (inp) {
      inp.addEventListener('keydown', function (e) {
        if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); sendMessage(); }
      });
    }
  }

  /* ---------------- 相册 ---------------- */
  function albumItemsOf(id, count, note) {
    var out = [];
    for (var i = 0; i < count; i++) {
      out.push({ src: '/api/ui/photo/' + id + '?i=' + i, note: note || '' });
    }
    return out;
  }

  function openPhotoItem(id, count, start) {
    if (!id) { openSub('album'); return; }
    var note = '';
    (S.photos || []).forEach(function (p) { if (p.id === id) note = p.note; });
    openViewer(albumItemsOf(id, Math.max(1, count || 1), note), start || 0);
  }

  function openAlbumSheet() {
    var list = S.album || [];
    var h = [];
    h.push('<div class="sheet-title">共享相册</div>');
    h.push('<div class="small muted" style="margin:2px 2px 8px">' +
      (list.length ? '共 ' + list.length + ' 组 · 点开直接看' : '还没有照片') + '</div>');
    if (!list.length) {
      h.push('<div class="empty" style="padding:30px 0"><div class="ic">▤</div>' +
        '<div><div class="t">还没有照片</div><div class="d">用右下角的 + 记录第一张</div></div></div>');
    } else {
      h.push('<div class="album-grid">');
      list.forEach(function (a, i) { h.push('<div class="album-cell" data-ai="' + i + '"><img id="ac' + i + '" alt="">' +
        (a.count > 1 ? '<span class="more">' + a.count + '</span>' : '') + '</div>'); });
      h.push('</div>');
    }
    h.push('<div class="sheet-actions"><button class="btn ghost" id="albumAdd">上传照片</button>' +
      '<button class="btn" id="albumClose">关闭</button></div>');
    openSheet(h.join(''));
    list.forEach(function (a, i) {
      var img = $('#ac' + i);
      loadPhoto('/api/ui/photo/' + a.id, img);
    });
    $('#albumClose').onclick = closeSheet;
    $('#albumAdd').onclick = function () { closeSheet(); openAlbumUploadSheet(); };
    $$('.album-cell').forEach(function (cell) {
      cell.onclick = function () {
        var a = list[Number(cell.dataset.ai)];
        closeSheet();
        openPhotoItem(a.id, a.count, 0);
      };
    });
  }

  /* ---------------- 相册（整页，卡片按时间排） ---------------- */
  function renderAlbumPage(el) {
    var list = (S.album || []).slice().sort(function (a, b) { return (b.at || 0) - (a.at || 0); });
    var body = '';
    if (!list.length) {
      body = '<div class="sub-empty"><div class="ic">▤</div><div class="t">还没有照片</div>' +
        '<div class="d">照片只彼此可见，点右上角上传</div></div>';
    } else {
      var groups = {}, order = [];
      list.forEach(function (a) {
        var k = monthLabel(a.at);
        if (!groups[k]) { groups[k] = []; order.push(k); }
        groups[k].push(a);
      });
      body = order.map(function (k) {
        var cards = groups[k].map(function (a) {
          var i = list.indexOf(a);
          return '<button class="acard glass" data-i="' + i + '">' +
            '<span class="ac-ph"><img alt="" id="ap' + i + '"></span>' +
            '<span class="ac-tx"><b>' + esc(a.note || '共享时刻') + '</b>' +
            '<span>' + fmtDay(a.at) + (a.count > 1 ? ' · ' + a.count + ' 张' : '') + '</span></span>' +
            '</button>';
        }).join('');
        return '<div class="acap">' + esc(k) + '<span>' + groups[k].length + ' 组</span></div>' +
          '<div class="acards">' + cards + '</div>';
      }).join('');
    }
    el.innerHTML = subShell('共享相册',
      list.length ? '共 ' + list.length + ' 组 · 最新的在前' : '只彼此可见',
      body,
      '<button class="sub-btn" data-album-add>上传</button>');
    el.querySelector('[data-sub-back]').onclick = closeSub;
    el.querySelector('[data-album-add]').onclick = function () { openAlbumUploadSheet(); };
    $$('.acard', el).forEach(function (card) {
      var a = list[Number(card.dataset.i)];
      var img = $('img', card);
      if (img) loadPhoto('/api/ui/photo/' + a.id, img);
      card.onclick = function () { openPhotoItem(a.id, a.count, 0); };
    });
  }

  /* ---------------- 笔记记录（整天一张卡，卡里是一条条小卡） ---------------- */
  var NB = { items: [], open: {} };

  function renderNotesPage(el) {
    el.innerHTML = subShell('笔记记录', '一天里的碎碎念，都在这儿',
      '<div id="nbBody"><div class="sub-loading">读取中…</div></div>',
      '<button class="sub-btn" data-nb-add>写一条</button>');
    el.querySelector('[data-sub-back]').onclick = closeSub;
    el.querySelector('[data-nb-add]').onclick = function () {
      openRecordSheet(function () { NB.items = []; renderNotesPage(el); });
    };

    api('/api/ui/notes', null, 'GET').then(function (d) {
      NB.items = (d && d.items) || [];
      paint();
    }).catch(function (e) {
      var box = $('#nbBody');
      if (box) box.innerHTML = '<div class="sub-empty"><div class="t">' + esc(e.message) + '</div></div>';
    });

    function paint() {
      var box = $('#nbBody');
      if (!box) return;
      if (!NB.items.length) {
        box.innerHTML = '<div class="sub-empty"><div class="ic">✎</div>' +
          '<div class="t">还没有笔记</div><div class="d">点右上角「写一条」，记下今天</div></div>';
        return;
      }
      var days = {}, order = [];
      NB.items.forEach(function (n) {
        var k = dayKey(n.at);
        if (!days[k]) { days[k] = { key: k, label: dayLabel(n.at), items: [] }; order.push(k); }
        days[k].items.push(n);
      });
      box.innerHTML = order.map(function (k, di) {
        var g = days[k];
        var open = NB.open[k];
        if (open === undefined) open = true;
        var cards = g.items.map(function (n) {
          var imgs = (n.media || []).slice(0, 3);
          var html = '<div class="ncard glass" data-nid="' + esc(n.id) + '">';
          html += '<div class="ncard-h"><span class="ncard-who">' + (n.mine ? '我' : esc(n.author || 'TA')) +
            '</span><span class="ncard-tm">' + timeOnly(n.at) + '</span>' +
            '<button class="ncard-del" data-nb-del="' + esc(n.id) + '">×</button></div>';
          if (n.content) html += '<div class="ncard-tx">' + esc(n.content) + '</div>';
          if (imgs.length) {
            html += '<div class="ncard-ph">' + imgs.map(function (u) {
              return '<img src="' + esc(u) + '" alt="">';
            }).join('') + ((n.media || []).length > 3
              ? '<span class="ncard-more">+' + ((n.media || []).length - 3) + '</span>' : '') + '</div>';
          }
          return html + '</div>';
        }).join('');
        return '<div class="nsec">' +
          '<div class="nsec-h" data-nb-day="' + k + '"><b>' + esc(g.label) + '</b>' +
          '<span>' + g.items.length + ' 条</span></div>' +
          (open ? '<div class="nsec-b">' + cards + '</div>' : '') + '</div>';
      }).join('');

      $$('[data-nb-del]', box).forEach(function (b) {
        b.onclick = function (e) {
          e.stopPropagation();
          var nid = b.dataset.nbDel;
          if (!confirm('删掉这条笔记？')) return;
          apiJson('/api/ui/notes/' + nid + '/delete', {})
            .then(function () {
              NB.items = NB.items.filter(function (n) { return n.id !== nid; });
              toast('已删除');
              paint();
              refresh();
            })
            .catch(function (err) { toast(err.message); });
        };
      });
      $$('[data-nb-day]', box).forEach(function (h) {
        h.onclick = function () {
          var k = h.dataset.nbDay;
          NB.open[k] = !(NB.open[k] === undefined ? true : NB.open[k]);
          paint();
        };
      });
    }
  }

  function dayKey(ts) {
    var d = toDate(ts);
    if (!d) return '';
    return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate());
  }

  function dayLabel(ts) {
    var d = toDate(ts);
    if (!d) return '';
    var w = '日一二三四五六'.charAt(d.getDay());
    return (d.getMonth() + 1) + '月' + d.getDate() + '日 周' + w;
  }

  function timeOnly(ts) {
    var d = toDate(ts);
    if (!d) return '';
    return pad(d.getHours()) + ':' + pad(d.getMinutes());
  }

  /* ---------------- 留言记录（整页，按天结算 · 折叠小卡） ---------------- */
  var ML = { q: '', date: '', open: {} };

  function renderMsgLogPage(el, q) {
    if (q === undefined) q = ML.q;
    el.innerHTML = subShell('留言记录', '按天结算 · 点卡片展开',
      '<div class="ml-tools">' +
        '<div class="sub-search"><input class="input" id="mlQ" value="' + esc(q) + '"' +
        ' placeholder="搜留言内容"><span class="sub-cnt" id="mlCnt"></span></div>' +
        '<div class="ml-date"><input type="date" class="input" id="mlDate" value="' +
        esc(ML.date) + '"><button class="btn ghost sm" id="mlToday">今天</button>' +
        '<button class="btn ghost sm" id="mlClear">全部</button></div>' +
        '<div class="ml-chips" id="mlChips"></div>' +
      '</div>' +
      '<div id="mlBody"><div class="sub-loading">读取中…</div></div>');
    el.querySelector('[data-sub-back]').onclick = closeSub;

    var seq = 0;
    function load(qq, dd) {
      var my = ++seq;
      ML.q = qq || '';
      ML.date = dd || '';
      var url = '/api/ui/messages?q=' + encodeURIComponent(ML.q) +
        (ML.date ? '&date=' + encodeURIComponent(ML.date) : '');
      api(url, null, 'GET').then(function (d) {
        if (my !== seq || !SUB.id) return;
        var cnt = $('#mlCnt');
        if (cnt) cnt.textContent = (d.count || 0) + ' 条';
        renderChips(d.dates || []);
        var box = $('#mlBody');
        if (!d.days || !d.days.length) {
          box.innerHTML = '<div class="sub-empty"><div class="ic">✎</div><div class="t">' +
            (ML.q ? '没有搜到「' + esc(ML.q) + '」' : (ML.date ? '这一天没有留言' : '还没有记录')) +
            '</div><div class="d">首页底部就能写留言</div></div>';
          return;
        }
        box.innerHTML = d.days.map(function (day, di) {
          var open = ML.open[day.date];
          if (open === undefined) open = di === 0;
          var head = '<button class="mday-h" data-day="' + esc(day.date) + '">' +
            '<span class="mday-d"><b>' + esc(day.label) + '</b><i>' + esc(day.date) + '</i></span>' +
            '<span class="mday-n">' + day.count + ' 条</span>' +
            '<span class="mday-chev">' + (open ? '▾' : '▸') + '</span></button>';
          var body = day.items.map(function (m) {
            var txt = String(m.content || '');
            var short = txt.length > 22 ? txt.slice(0, 22) + '…' : txt;
            return '<div class="mc2 ' + (m.mine ? 'me' : 'ta') + '" data-mid="' + esc(m.id) + '">' +
              '<div class="mc2-h"><span class="mc2-who">' + (m.mine ? '我' : esc(m.from || 'TA')) + '</span>' +
              '<span class="mc2-tm">' + fmtTime(m.at) + '</span>' +
              '<span class="mc2-pv">' + esc(short) + '</span></div>' +
              '<div class="mc2-b">' + esc(txt) + '</div></div>';
          }).join('');
          return '<div class="mday glass' + (open ? ' open' : '') + '" data-d="' + esc(day.date) + '">' +
            head + '<div class="mday-b"><div class="mday-in">' + body + '</div></div></div>';
        }).join('');
        bindDays(box);
      }).catch(function (e) {
        if (my !== seq) return;
        $('#mlBody').innerHTML = '<div class="sub-empty"><div class="t">' + esc(e.message) + '</div></div>';
      });
    }

    function renderChips(dates) {
      var box = $('#mlChips');
      if (!box) return;
      var list = dates.slice(0, 10);
      box.innerHTML = '<button class="chip' + (ML.date ? '' : ' on') + '" data-d="">全部</button>' +
        list.map(function (x) {
          return '<button class="chip' + (ML.date === x.date ? ' on' : '') + '" data-d="' + esc(x.date) +
            '">' + esc(x.label) + '<i>' + x.count + '</i></button>';
        }).join('');
      $$('.chip', box).forEach(function (c) {
        c.onclick = function () { load(ML.q, c.dataset.d); };
      });
    }

    function bindDays(box) {
      $$('.mday-h', box).forEach(function (h) {
        h.onclick = function () {
          var card = h.parentNode;
          var d = card.dataset.d;
          var open = card.classList.toggle('open');
          ML.open[d] = open;
          var chev = h.querySelector('.mday-chev');
          if (chev) chev.textContent = open ? '▾' : '▸';
        };
      });
      $$('.mc2', box).forEach(function (card) {
        card.onclick = function () { card.classList.toggle('open'); };
      });
    }

    load(q, ML.date);

    var timer = null;
    var qi = $('#mlQ');
    if (qi) {
      qi.oninput = function () {
        clearTimeout(timer);
        var v = this.value.trim();
        timer = setTimeout(function () { load(v, ML.date); }, 300);
      };
    }
    var di = $('#mlDate');
    if (di) di.onchange = function () { load(ML.q, this.value); };
    var tl = $('#mlToday');
    if (tl) tl.onclick = function () {
      var d = new Date();
      var v = d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate());
      ML.date = v;
      if (di) di.value = v;
      load(ML.q, v);
    };
    var cl = $('#mlClear');
    if (cl) cl.onclick = function () {
      ML.date = '';
      if (di) di.value = '';
      load(ML.q, '');
    };
  }

  /* ---------------- 待赴的日子 ---------------- */
  function renderAnnPage(el) {
    var list = (S.anniversaries || []).slice();
    var body = '';
    if (!list.length) {
      body = '<div class="sub-empty"><div class="ic">▤</div><div class="t">还没有日子</div>' +
        '<div class="d">生日、纪念日、约好的那天</div></div>';
    } else {
      body = list.map(function (a) {
        var d = new Date(a.date + 'T00:00:00');
        var left = a.days_left === null || a.days_left === undefined ? ''
          : (a.days_left > 0 ? '还有 ' + a.days_left + ' 天'
            : (a.days_left === 0 ? '就是今天' : '已过 ' + (-a.days_left) + ' 天'));
        return '<div class="ancard glass" data-aid="' + esc(a.id) + '">' +
          '<div class="an-d"><b>' + d.getDate() + '</b><span>' + (d.getMonth() + 1) + '月</span></div>' +
          '<div class="an-m"><b>' + esc(a.title) + '</b><span>' + esc(a.date) +
          (left ? ' · ' + left : '') + '</span></div>' +
          '<button class="icon-del" data-ann-del="' + esc(a.id) + '">×</button></div>';
      }).join('');
    }
    el.innerHTML = subShell('待赴的日子',
      list.length ? '共 ' + list.length + ' 个 · 近的在前' : '记下重要的那天',
      body, '<button class="sub-btn" data-ann-add>添加</button>');
    el.querySelector('[data-sub-back]').onclick = closeSub;
    el.querySelector('[data-ann-add]').onclick = function () { openAddAnnSheet(); };
    $$('[data-ann-del]', el).forEach(function (b) {
      b.onclick = function (ev) {
        ev.stopPropagation();
        var aid = b.dataset.annDel;
        api('/api/ui/anniversaries/' + encodeURIComponent(aid) + '/delete').then(function () {
          toast('已删除');
          return refresh();
        }).catch(function (e2) { toast(e2.message); });
      };
    });
  }

  /* ---------------- 公告与版本 ---------------- */
  function goUpdate() {
    var r = CFG && CFG.latest_release;
    var url = (r && r.download_url) || (CFG && CFG.apk_url) || '';
    if (!url) { toast('管理员还没填下载地址'); return; }
    if (has('downloadAndInstall')) {
      toast('开始下载更新，完成后会自动弹出安装');
      try {
        N.downloadAndInstall(url);
        return;
      } catch (e) { /* 落到外链 */ }
    }
    if (has('openUrl')) N.openUrl(url);
    else window.open(url, '_blank');
  }

  /* 外壳下载进度回调 */
  window.EonestInstall = function (state, detail) {
    if (state === 'start') toast('正在下载更新…');
    else if (state === 'progress') { /* 静默 */ }
    else if (state === 'done') toast('下载完成，正在打开安装');
    else if (state === 'retry') toast(detail || '正在换地址重新下载');
    else if (state === 'stale') toast('服务器上的安装包还是旧版（' + (detail || '') + '），请稍后再试或联系管理员');
    else if (state === 'error') toast('下载失败：' + (detail || '检查网络后重试'));
  };

  function renderNoticePage(el) {
    var anns = (CFG && CFG.announcements) || [];
    var rel = CFG && CFG.latest_release;
    var body = '';
    var about = String((CFG && CFG.about_text) || '').trim();
    body += '<div class="about-block glass"><div class="ab-t">关于与安时册</div>' +
      '<div class="ab-b">' + esc(about || '两个人的日记、相册、日子和清单，都放在这一个地方。数据只存在我们自己的服务器上，不对外。') + '</div></div>';
    var chkTxt = '';
    if (CHK) {
      if (CHK.need) chkTxt = '服务器最高 v' + CHK.version + '，可以直接升级' +
        (CHK.skipped ? '（跳过 ' + CHK.skipped + ' 个中间版本）' : '');
      else if (CHK.draft && Number(CHK.draft.version_code) > APP_CODE)
        chkTxt = '服务器已有 v' + CHK.draft.version + '，等管理员发布';
      else chkTxt = '已经是最新（服务器 v' + CHK.version + '）';
    }
    body += '<div class="relcard glass"><div class="rel-l"><b>当前版本 ' + APP_VER + '</b>' +
      '<span>build ' + APP_CODE + (hasUpdate() ? ' · 有新版本' : '') + '</span></div>' +
      '<div class="rel-r">' +
      (hasUpdate() ? '<button class="sub-btn" data-up>更新到 ' + esc(rel.version) + '</button>' : '') +
      '<button class="sub-btn ghost" data-check>检查更新</button></div></div>' +
      '<div class="rel-chk" id="relChk">' + esc(chkTxt) + '</div>';
    if (anns.length) {
      body += anns.map(function (a) {
        return '<div class="ann-card glass"><div class="anc-h"><b>' +
          (a.pinned ? '<i class="pin">置顶</i>' : '') + esc(a.title) + '</b>' +
          '<span>' + fmtDay(a.created_at) + '</span></div>' +
          '<div class="anc-b">' + esc(a.body) + '</div></div>';
      }).join('');
    } else {
      body += '<div class="sub-empty sm"><div class="t">还没有公告</div></div>';
    }
    /* 版本说明：只放「当前这一版」，不再罗列历史 */
    var rels = (CFG && CFG.releases) || [];
    var mine = null;
    for (var ri = 0; ri < rels.length; ri++) {
      if (Number(rels[ri].version_code) === APP_CODE) { mine = rels[ri]; break; }
    }
    var notes = mine ? String(mine.notes || '') : '';
    var shownAt = mine ? mine.created_at : 0;
    if (!notes && rel && String(rel.version) === String(APP_VER)) {
      notes = String(rel.notes || '');
      shownAt = 0;
    }
    body += '<div class="sec-h">当前版本说明</div>';
    if (notes) {
      body += '<div class="rel-item cur"><div class="ri-dot"></div>' +
        '<div class="ri-h"><b>v' + APP_VER + '</b>' +
        '<span>build ' + APP_CODE + ' · 正在用</span></div>' +
        (shownAt ? '<div class="ri-t">' + fmtDay(shownAt) + '</div>' : '') +
        '<div class="ri-b">' + esc(notes) + '</div></div>';
    } else {
      body += '<div class="sub-empty sm"><div class="t">这一版还没写说明</div></div>';
    }
    el.innerHTML = subShell('公告与版本', '有新公告会显示在首页顶部 · 下线可查每版说明', body);
    el.querySelector('[data-sub-back]').onclick = closeSub;
    var up = el.querySelector('[data-up]');
    if (up) up.onclick = goUpdate;
    var ck = el.querySelector('[data-check]');
    if (ck) ck.onclick = checkUpdateNow;
  }

  /* ---------------- 一起 ---------------- */
  function renderTogether() {
    if (!S) return;
    var h = [];
    h.push('<div class="seg"><button data-sub="listen" class="' + (UI.sub === 'listen' ? 'on' : '') +
      '">一起听</button><button data-sub="watch" class="' + (UI.sub === 'watch' ? 'on' : '') +
      '">一起看</button></div>');

    if (UI.sub === 'listen') {
      /* 只显示总时长，不设目标 */
      var ls = S.listen || { seconds: 0 };
      h.push('<div class="listen-total glass">');
      h.push('<div class="lt-label">一起听了</div>');
      h.push('<div class="lt-time">' + fmtHours(ls.seconds) + '</div>');
      h.push('<div class="lt-sub">' + (UI.playing
        ? '正在播放，时长自动累加'
        : '两个人一起累计，播放时自动计时') + '</div>');
      h.push('</div>');

      /* 音源：只显示后台配好的，前端不提供设置入口 */
      h.push('<div class="sec"><div class="sec-head"><div class="sec-title"><i></i>音源</div>' +
        '<div class="sec-more">后台配置</div></div>');
      if (S.music_sources && S.music_sources.length) {
        h.push('<div class="src-chips">');
        S.music_sources.forEach(function (m, i) {
          h.push('<button class="src-chip" data-src="' + i + '">' + esc(m.name) + '</button>');
        });
        h.push('</div>');
      } else {
        h.push('<div class="small muted" style="margin:2px 2px 8px">还没有音源，等管理员在后台加一个</div>');
      }
      h.push('</div>');

      /* 播放器 */
      var cur = UI.track >= 0 && S.tracks[UI.track] ? S.tracks[UI.track] : null;
      h.push('<div class="sec"><div class="player glass">');
      h.push('<div class="p-top"><div class="cover">♪</div><div class="p-meta">');
      h.push('<div class="p-title">' + (cur ? esc(cur.title) : '还没有在听') + '</div>');
      h.push('<div class="p-artist">' + (cur ? esc(cur.artist || '未知歌手') : '选一个音源，或从曲目里点一首') + '</div>');
      h.push('</div></div>');
      h.push('<div class="p-bar"><i id="pBar"></i></div>');
      h.push('<div class="p-time"><span id="pNow">0:00</span><span>' + (cur ? fmtDur(cur.duration) : '--:--') + '</span></div>');
      h.push('<div class="p-ctrl">' +
        '<button class="p-btn" data-act="prev">⏮</button>' +
        '<button class="p-btn main" data-act="play">' + (UI.playing ? '❚❚' : '▶') + '</button>' +
        '<button class="p-btn" data-act="next">⏭</button></div>');
      h.push('</div>');

      h.push('<div class="sec-head" style="margin-top:20px"><div class="sec-title"><i></i>曲目' +
        (S.tracks.length ? ' · ' + S.tracks.length : '') + '</div>' +
        '<div class="sec-more">来自音源</div></div>');
      if (!S.tracks.length) {
        h.push('<div class="empty"><div class="ic">♪</div><div><div class="t">还没有曲目</div>' +
          '<div class="d">点上面的音源一键导入</div></div></div>');
      } else {
        h.push('<div class="glass" style="padding:6px 4px">');
        S.tracks.forEach(function (t, i) {
          h.push('<div class="track-row ' + (i === UI.track ? 'on' : '') + '" data-track="' + i + '">');
          h.push('<span class="track-idx">' + (i === UI.track ? '♪' : (i + 1)) + '</span>');
          h.push('<span class="track-main"><div class="track-name">' + esc(t.title) + '</div>' +
            '<div class="track-art">' + esc(t.artist || '') + '</div></span>');
          h.push('<span class="track-dur">' + fmtDur(t.duration) + '</span>');
          h.push('<button class="icon-del" data-act="del-track" data-i="' + i + '">×</button>');
          h.push('</div>');
        });
        h.push('</div>');
      }
      h.push('</div>');
    } else {
      /* 一起看：片名搜索（片单在后台导入） */
      h.push('<div class="nas-box glass" style="display:flex;align-items:center;gap:14px">');
      h.push('<div style="width:44px;height:44px;border-radius:14px;background:var(--rose-soft);' +
        'color:var(--rose-deep);display:flex;align-items:center;justify-content:center;font-size:18px">▶</div>');
      h.push('<div class="grow"><div class="sec-title" style="font-size:14px">已一起看 ' + S.watch.length + ' 部</div>' +
        '<div class="small muted" style="margin-top:2px">搜片名，点一下就同步到两边</div></div>');
      h.push('</div>');

      h.push('<div class="sec"><div class="sec-head">');
      h.push('<div class="sec-title"><i></i>搜片名</div>');
      h.push('<div class="sec-more">来自后台视频源</div></div>');
      h.push('<div class="search-wrap"><input class="input" id="watchQ" ' +
        'placeholder="输入片名，比如：爱在黎明"></div>');
      h.push('<div id="watchHits" class="hit-list"></div>');
      h.push('</div>');

      if (S.video_sources && S.video_sources.length) {
        h.push('<div class="sec"><div class="sec-head"><div class="sec-title"><i></i>视频源</div>' +
          '<div class="sec-more" data-act="add-watch">+ 贴链接</div></div>');
        h.push('<div class="src-chips">');
        S.video_sources.forEach(function (v, i) {
          h.push('<button class="src-chip" data-vsrc="' + i + '">' + esc(v.name) + '</button>');
        });
        h.push('</div></div>');
      }

      h.push('<div class="sec"><div class="sec-head">');
      h.push('<div class="sec-title"><i></i>已一起看</div>');
      h.push('<div class="sec-more" data-act="add-watch">+ 添加链接</div>');
      h.push('</div>');
      if (!S.watch.length) {
        h.push('<div class="empty"><div class="ic">▶</div><div><div class="t">还没有一起看</div>' +
          '<div class="d">搜片名或贴一个链接，TA 那边同步可见</div></div></div>');
      } else {
        S.watch.forEach(function (w) {
          h.push('<div class="watch-row glass">');
          h.push('<div class="watch-ic">▶</div>');
          h.push('<div class="watch-main" data-act="open-watch" data-url="' + esc(w.url) + '" data-title="' + esc(w.title) + '">' +
            '<div class="watch-title">' + esc(w.title) + '</div>' +
            '<div class="watch-host">' + esc(w.site || '') + ' · ' + fmtDur(w.duration) + '</div></div>');
          h.push('<button class="icon-del" data-act="del-watch" data-id="' + esc(w.id) + '">×</button>');
          h.push('</div>');
        });
      }
      h.push('</div>');
    }

    $('#page-together').innerHTML = h.join('');
    bindTogether();
    updatePlayerBar();
  }

  function bindTogether() {
    var page = $('#page-together');
    page.onclick = function (e) {
      var seg = e.target.closest('[data-sub]');
      if (seg) { UI.sub = seg.dataset.sub; writeHash(); renderTogether(); return; }
      var src = e.target.closest('[data-src]');
      if (src) {
        var m = S.music_sources[Number(src.dataset.src)];
        if (m) importMusic(m);
        return;
      }
      var vsrc = e.target.closest('[data-vsrc]');
      if (vsrc) {
        var v = S.video_sources[Number(vsrc.dataset.vsrc)];
        if (v) addWatchFromSource(v);
        return;
      }
      var tr = e.target.closest('[data-track]');
      if (tr && !e.target.closest('[data-act="del-track"]')) {
        playTrack(Number(tr.dataset.track));
        return;
      }
      var el = e.target.closest('[data-act]');
      if (!el) return;
      var act = el.dataset.act;
      if (act === 'del-track') {
        var i = Number(el.dataset.i);
        saveTracks(S.tracks.filter(function (_, k) { return k !== i; }));
      } else if (act === 'add-watch') openAddWatchSheet();
      else if (act === 'del-watch') {
        api('/api/ui/watch/' + encodeURIComponent(el.dataset.id) + '/delete')
          .then(refresh).catch(function (er) { toast(er.message); });
      } else if (act === 'open-watch') {
        openWatchPlayer(el.dataset.url, el.dataset.title);
      } else if (act === 'play') togglePlay();
      else if (act === 'next') playNext();
      else if (act === 'prev') playPrev();
    };

    var q = $('#watchQ');
    if (q) {
      q.addEventListener('keydown', function (e) {
        if (e.key === 'Enter') { e.preventDefault(); this.blur(); searchWatch(this.value.trim()); }
      });
      var timer = null;
      q.oninput = function () {
        var v = this.value.trim();
        clearTimeout(timer);
        if (!v) { var box = $('#watchHits'); if (box) box.innerHTML = ''; return; }
        timer = setTimeout(function () { searchWatch(v); }, 300);
      };
    }
  }

  var HITS = [];

  function searchWatch(q) {
    var box = $('#watchHits');
    if (!box) return;
    var my = ++watchSeq;
    box.innerHTML = '<div class="hit-tip">搜索中…</div>';
    api('/api/ui/video/search?q=' + encodeURIComponent(q), null, 'GET').then(function (d) {
      if (my !== watchSeq) return;
      if (!d.items || !d.items.length) {
        box.innerHTML = '<div class="hit-tip">没有搜到「' + esc(q) + '」，让管理员在后台导入片单</div>';
        return;
      }
      HITS = d.items;
      box.innerHTML = d.items.map(function (it, i) {
        return '<div class="hit-row" data-hit="' + i + '">' +
          '<span class="hit-ic">▶</span>' +
          '<span class="hit-main"><b>' + esc(it.title) + '</b>' +
          '<small>' + esc(it.source || '视频源') + '</small></span>' +
          '<span class="hit-act">' + (it.saved ? '看' : '加入') + '</span></div>';
      }).join('');
      $$('#watchHits .hit-row').forEach(function (row) {
        row.onclick = function () {
          var it = HITS[Number(row.dataset.hit)];
          if (!it) return;
          if (it.saved) { openWatchPlayer(it.url, it.title); return; }
          toast('正在加入…');
          api('/api/ui/watch', { url: it.url, title: it.title })
            .then(function () { return refresh(); })
            .then(function () { openWatchPlayer(it.url, it.title); })
            .catch(function (er) { toast(er.message); });
        };
      });
    }).catch(function (e) {
      if (my !== watchSeq) return;
      box.innerHTML = '<div class="hit-tip">' + esc(e.message) + '</div>';
    });
  }
  var watchSeq = 0;

  function importMusic(m) {
    toast('正在从「' + m.name + '」导入…');
    api('/api/ui/music/import', { source_id: m.id })
      .then(function (d) { toast('导入 ' + d.count + ' 首'); return refresh(); })
      .catch(function (e) { toast(e.message); });
  }

  function openMsgLogSheet(q) {
    var h = [];
    h.push('<div class="sheet-title">留言记录</div>');
    h.push('<div class="small muted" style="margin:0 2px 10px">按周结算，一周一段，可以搜</div>');
    h.push('<input class="input" id="mlQ" value="' + esc(q || '') + '" placeholder="搜留言内容">');
    h.push('<div id="mlBody" class="msg-log"><div class="msg-empty">读取中…</div></div>');
    h.push('<div class="sheet-actions"><button class="btn ghost" id="mlClose">关闭</button></div>');
    openSheet(h.join(''), 'tall');
    var box = $('#mlBody');
    if (box) box.style.maxHeight = 'calc(72vh - 190px)';
    var seq = 0;
    function load(qq) {
      var my = ++seq;
      api('/api/ui/messages?q=' + encodeURIComponent(qq || ''), null, 'GET').then(function (d) {
        if (my !== seq) return;
        if (!d.weeks || !d.weeks.length) {
          box.innerHTML = '<div class="msg-empty">还没有记录</div>';
          return;
        }
        box.innerHTML = d.weeks.map(function (w) {
          return '<div class="msg-week"><div class="mw-head"><span class="mw-l">' + esc(w.label) + '</span>' +
            '<span class="mw-c">' + w.count + ' 条</span></div>' +
            w.items.map(function (m) { return msgBubbles([m]); }).join('') + '</div>';
        }).join('');
      }).catch(function (e) {
        if (my !== seq) return;
        box.innerHTML = '<div class="msg-empty">' + esc(e.message) + '</div>';
      });
    }
    load(q || '');
    var timer = null;
    $('#mlQ').oninput = function () {
      clearTimeout(timer);
      var v = this.value.trim();
      timer = setTimeout(function () { load(v); }, 320);
    };
    $('#mlClose').onclick = closeSheet;
  }

  /* ---- 播放器 ---- */
  var audio = $('#audio');
  var tickTimer = null;

  function resolveTrackUrl(u) {
    if (!u) return '';
    if (/^https?:\/\//.test(u)) return u;
    if (S.nas_url && u.charAt(0) === '/') {
      try {
        var m = /^(https?:\/\/[^/]+)/.exec(S.nas_url);
        if (m) return m[1] + u;
      } catch (e) { /* ignore */ }
    }
    return u;
  }

  function playTrack(i) {
    if (!S.tracks[i]) return;
    UI.track = i;
    var t = S.tracks[i];
    audio.src = resolveTrackUrl(t.url);
    audio.play().then(function () {
      UI.playing = true; renderTogether(); startTick();
    }).catch(function () {
      UI.playing = false; renderTogether();
      toast('这首播不了，检查地址');
    });
  }
  function togglePlay() {
    if (!audio.src && S.tracks.length) { playTrack(UI.track >= 0 ? UI.track : 0); return; }
    if (audio.paused) {
      audio.play().then(function () { UI.playing = true; renderTogether(); startTick(); })
        .catch(function () { toast('播放失败'); });
    } else {
      audio.pause(); UI.playing = false; renderTogether(); stopTick();
    }
  }
  function playNext() { if (S.tracks.length) playTrack((UI.track + 1) % S.tracks.length); }
  function playPrev() { if (S.tracks.length) playTrack((UI.track - 1 + S.tracks.length) % S.tracks.length); }

  function startTick() {
    stopTick();
    var acc = 0;
    tickTimer = setInterval(function () {
      acc += 5;
      if (acc >= 30) {
        acc = 0;
        api('/api/ui/listen/tick', { seconds: 30 }).then(function (d) {
          if (S) { S.listen = d; }
        }).catch(function () {});
      }
    }, 5000);
  }
  function stopTick() { if (tickTimer) { clearInterval(tickTimer); tickTimer = null; } }

  function updatePlayerBar() {
    var bar = $('#pBar'), now = $('#pNow');
    if (!bar) return;
    var d = audio.duration;
    if (d && isFinite(d)) {
      bar.style.width = (audio.currentTime / d * 100) + '%';
      if (now) now.textContent = fmtDur(audio.currentTime);
    }
  }
  audio.addEventListener('timeupdate', updatePlayerBar);
  audio.addEventListener('ended', function () { playNext(); });
  audio.addEventListener('pause', function () { UI.playing = false; stopTick(); });
  audio.addEventListener('play', function () { UI.playing = true; });

  function saveTracks(list) {
    api('/api/ui/tracks', { tracks: JSON.stringify(list) })
      .then(function () { UI.track = -1; return refresh(); })
      .catch(function (e) { toast(e.message); });
  }

  /* ---- 一起看播放 ---- */
  function openWatchPlayer(url, title) {
    var h = [];
    h.push('<div class="sheet-title">' + esc(title || '一起看') + '</div>');
    h.push('<div class="small muted" style="margin:2px 2px 10px;word-break:break-all">' + esc(url) + '</div>');
    if (/\.(mp4|m3u8|webm|mov)(\?|$)/i.test(url)) {
      h.push('<video src="' + esc(url) + '" controls playsinline style="width:100%;border-radius:14px;background:#000"></video>');
    } else {
      h.push('<iframe src="' + esc(url) + '" style="width:100%;height:52vh;border:none;border-radius:14px;background:#000"' +
        ' allowfullscreen referrerpolicy="no-referrer"></iframe>');
    }
    h.push('<div class="sheet-actions"><button class="btn ghost" id="wOpen">浏览器打开</button>' +
      '<button class="btn" id="wClose">关闭</button></div>');
    openSheet(h.join(''), 'tall');
    $('#wClose').onclick = function () { closeSheet(); };
    $('#wOpen').onclick = function () {
      if (has('openUrl')) N.openUrl(url); else window.open(url, '_blank');
    };
  }

  function addWatchFromSource(v) {
    api('/api/ui/watch', { source_id: v.id, title: v.name })
      .then(function () { return refresh(); })
      .then(function () {
        var w = (S.watch || []).filter(function (x) { return x.url === v.url; })[0];
        openWatchPlayer(v.url, v.name || (w && w.title));
      })
      .catch(function (e) { toast(e.message); });
  }

  /* ---------------- 位置 + 地图 ---------------- */
  var MAP = { center: null, zoom: 15, cfg: null, drag: false, moved: false, started: false,
              MAXZ: 18, fly: 0, pendingRender: 0 };
  var GEO = { watchId: null, timer: null, native: false, last: null, lastPost: 0 };

  function lonToX(lng, z) { return (lng + 180) / 360 * Math.pow(2, z) * 256; }
  function latToY(lat, z) {
    var s = Math.sin(lat * Math.PI / 180);
    return (0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI)) * Math.pow(2, z) * 256;
  }
  function xToLon(x, z) { return x / (Math.pow(2, z) * 256) * 360 - 180; }
  function yToLat(y, z) {
    var n = Math.PI - 2 * Math.PI * y / (Math.pow(2, z) * 256);
    return 180 / Math.PI * Math.atan(0.5 * (Math.exp(n) - Math.exp(-n)));
  }

  /* WGS84 → GCJ02（高德/腾讯瓦片是火星坐标，不转会偏几百米） */
  function toGCJ(lat, lng) {
    var a = 6378245.0, ee = 0.00669342162296594323;
    function out(lat, lng) {
      return !(lng > 73.66 && lng < 135.05 && lat > 3.86 && lat < 53.55);
    }
    function tlat(x, y) {
      var r = -100 + 2 * x + 3 * y + 0.2 * y * y + 0.1 * x * y + 0.2 * Math.sqrt(Math.abs(x));
      r += (20 * Math.sin(6 * x * Math.PI) + 20 * Math.sin(2 * x * Math.PI)) * 2 / 3;
      r += (20 * Math.sin(y * Math.PI) + 40 * Math.sin(y / 3 * Math.PI)) * 2 / 3;
      r += (160 * Math.sin(y / 12 * Math.PI) + 320 * Math.sin(y * Math.PI / 30)) * 2 / 3;
      return r;
    }
    function tlng(x, y) {
      var r = 300 + x + 2 * y + 0.1 * x * x + 0.1 * x * y + 0.1 * Math.sqrt(Math.abs(x));
      r += (20 * Math.sin(6 * x * Math.PI) + 20 * Math.sin(2 * x * Math.PI)) * 2 / 3;
      r += (20 * Math.sin(x * Math.PI) + 40 * Math.sin(x / 3 * Math.PI)) * 2 / 3;
      r += (150 * Math.sin(x / 12 * Math.PI) + 300 * Math.sin(x / 30 * Math.PI)) * 2 / 3;
      return r;
    }
    if (out(lat, lng)) return [lat, lng];
    var dLat = tlat(lng - 105, lat - 35), dLng = tlng(lng - 105, lat - 35);
    var rad = lat / 180 * Math.PI;
    var magic = Math.sin(rad);
    magic = 1 - ee * magic * magic;
    var sq = Math.sqrt(magic);
    dLat = (dLat * 180) / ((a * (1 - ee)) / (magic * sq) * Math.PI);
    dLng = (dLng * 180) / (a / sq * Math.cos(rad) * Math.PI);
    return [lat + dLat, lng + dLng];
  }

  function disp(lat, lng) {
    if (MAP.cfg && MAP.cfg.gcj) return toGCJ(lat, lng);
    return [lat, lng];
  }

  function tileUrl(z, x, y) {
    var t = MAP.cfg.tile;
    var sub = MAP.cfg.sub && MAP.cfg.sub.length ? MAP.cfg.sub[(x + y) % MAP.cfg.sub.length] : '';
    return t.replace(/\{z\}/g, z).replace(/\{x\}/g, x).replace(/\{y\}/g, y)
      .replace(/\{s\}/g, sub).replace(/\{key\}/g, MAP.cfg.key || '');
  }

  function mapWorld(z, lat, lng) {
    var world = 256 * Math.pow(2, z);
    var x = (lng + 180) / 360 * world;
    var s = Math.sin(lat * Math.PI / 180);
    var y = (0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI)) * world;
    return { x: x, y: y, world: world };
  }
  function mapLatLng(z, x, y) {
    var world = 256 * Math.pow(2, z);
    /* 经度绕回 -180~180：一直往一个方向拖也不会越界 */
    var lng = ((x / world * 360 - 180) % 360 + 540) % 360 - 180;
    var n = Math.PI - 2 * Math.PI * (y / world);
    var lat = 180 / Math.PI * Math.atan(0.5 * (Math.exp(n) - Math.exp(-n)));
    return { lat: Math.max(-85, Math.min(85, lat)), lng: lng };
  }
  /* 拖动/缩放时每帧只重排瓦片，不再整块 innerHTML 重画（原来会闪、会卡） */
  function scheduleMap() {
    if (MAP.raf) return;
    MAP.raf = requestAnimationFrame(function () { MAP.raf = 0; drawMap(); });
  }

  function drawMap() {
    var canvas = $('#mapCanvas');
    if (!canvas || !S) return;
    MAP.cfg = S.map || MAP.cfg;
    if (!MAP.cfg || !MAP.cfg.enabled || !MAP.cfg.tile) {
      canvas.innerHTML = '<div style="position:absolute;inset:0;display:flex;align-items:center;' +
        'justify-content:center;color:#8a8486;font-size:12.5px">地图未配置</div>';
      return;
    }
    if (!MAP.center) {
      var loc = S.location || {};
      var p0 = loc.mine || loc.partner;
      var d0 = p0 ? disp(p0.lat, p0.lng) : [34.34, 108.94];
      MAP.center = { lat: d0[0], lng: d0[1] };
      MAP.zoom = MAP.cfg.zoom || 15;
    }
    var W = canvas.clientWidth, H = canvas.clientHeight;
    if (!W || !H) return;

    var zoom = Math.max(3, Math.min(MAP.MAXZ || 18, MAP.zoom));
    var z = Math.min(MAP.MAXZ || 18, Math.floor(zoom));
    /* MAP.center 一律存「显示坐标」（WGS 已转过 GCJ），这里不再二次转换 */
    var cw = mapWorld(zoom, MAP.center.lat, MAP.center.lng);
    var tilePx = cw.world / Math.pow(2, z);
    var left = cw.x - W / 2, top = cw.y - H / 2;

    var layer = canvas.querySelector('.map-tiles');
    var pinsBox = canvas.querySelector('.map-pins');
    if (!layer || !pinsBox) {
      canvas.innerHTML = '';
      layer = document.createElement('div'); layer.className = 'map-tiles'; canvas.appendChild(layer);
      pinsBox = document.createElement('div'); pinsBox.className = 'map-pins'; canvas.appendChild(pinsBox);
    }

    var keep = {}, max = Math.pow(2, z);
    var t0x = Math.floor(left / tilePx), t1x = Math.floor((left + W) / tilePx);
    var t0y = Math.floor(top / tilePx), t1y = Math.floor((top + H) / tilePx);
    for (var x = t0x; x <= t1x; x++) {
      for (var y = t0y; y <= t1y; y++) {
        if (y < 0 || y >= max) continue;
        var xx = ((x % max) + max) % max;
        var k = z + '_' + xx + '_' + y + '_' + x;
        keep[k] = 1;
        var el = layer.querySelector('[data-k="' + k + '"]');
        if (!el) {
          el = document.createElement('img');
          el.setAttribute('data-k', k);
          el.setAttribute('draggable', 'false');
          el.onerror = function () { this.style.opacity = '0.15'; };
          el.src = tileUrl(z, xx, y);
          layer.appendChild(el);
        }
        el.style.left = (x * tilePx - left) + 'px';
        el.style.top = (y * tilePx - top) + 'px';
        el.style.width = tilePx + 'px';
        el.style.height = tilePx + 'px';
      }
    }
    var kids = Array.prototype.slice.call(layer.children);
    for (var i = 0; i < kids.length; i++) {
      if (!keep[kids[i].getAttribute('data-k')]) kids[i].remove();
    }

    function toPx(pt) {
      var q = disp(pt.lat, pt.lng);
      var w = mapWorld(zoom, q[0], q[1]);
      return [w.x - left, w.y - top];
    }
    var loc2 = S.location || {};
    function pin(pt, cls, label) {
      if (!pt) return '';
      var xy = toPx(pt);
      var px = xy[0], py = xy[1];
      if (px < -40 || px > W + 40 || py < -40 || py > H + 40) return '';
      return '<div class="map-pin ' + cls + '" style="left:' + px + 'px;top:' + py + 'px">' +
        '<i>' + esc(label) + '</i><b>' + esc(pt.label || '') + '</b></div>';
    }
    pinsBox.innerHTML = pin(loc2.mine, '', '我') + pin(loc2.partner, 'ta', 'TA');

    var attr = $('#mapAttr');
    if (attr) attr.textContent = MAP.cfg.attr || '';
    var dist = $('#mapDist');
    if (dist) {
      dist.textContent = loc2.distance_km != null ? '相距 ' + loc2.distance_km + ' km' : '还没有对方位置';
    }
    var lv = $('#mapZoom');
    if (lv) lv.textContent = zoom.toFixed(1);
  }

  function bindMapDrag() {
    var canvas = $('#mapCanvas');
    if (!canvas || canvas.__mapBound) return;
    canvas.__mapBound = true;
    var sx = 0, sy = 0, cx0 = 0, cy0 = 0;
    var pinch = null;
    var vx = 0, vy = 0, lt = 0, lx = 0, ly = 0;

    function settle() {
      if (MAP.pendingRender) { MAP.pendingRender = 0; renderLocation(); }
    }
    function localXY(t) {
      var r = canvas.getBoundingClientRect();
      return [t.clientX - r.left, t.clientY - r.top];
    }
    function centerWorld() {
      return mapWorld(MAP.zoom, MAP.center.lat, MAP.center.lng);
    }
    function startPinch(e) {
      var a = localXY(e.touches[0]), b = localXY(e.touches[1]);
      var W = canvas.clientWidth, H = canvas.clientHeight;
      var mid = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
      var cw = centerWorld();
      pinch = {
        d0: Math.max(30, Math.hypot(a[0] - b[0], a[1] - b[1]) || 1),
        zoom0: MAP.zoom,
        /* 两指中点下面的那块地物（绝对世界坐标），缩放时让它钉在手指上 */
        ax: cw.x + (mid[0] - W / 2),
        ay: cw.y + (mid[1] - H / 2)
      };
      MAP.drag = false;
    }
    function beginDrag(t) {
      MAP.drag = true; MAP.moved = false;
      vx = vy = 0; lt = 0; lx = t.clientX; ly = t.clientY;
      sx = t.clientX; sy = t.clientY;
      var cw = centerWorld();
      cx0 = cw.x; cy0 = cw.y;
    }

    canvas.addEventListener('touchstart', function (e) {
      if (e.touches.length >= 2) { e.preventDefault(); startPinch(e); return; }
      if (e.touches.length !== 1) return;
      pinch = null;
      beginDrag(e.touches[0]);
    }, { passive: false });

    canvas.addEventListener('touchmove', function (e) {
      if (e.touches.length === 2) {
        e.preventDefault();
        if (!pinch) startPinch(e);
        var a = localXY(e.touches[0]), b = localXY(e.touches[1]);
        var W = canvas.clientWidth, H = canvas.clientHeight;
        var d = Math.hypot(a[0] - b[0], a[1] - b[1]) || 1;
        var mid = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
        var TOP = Math.min(18, MAP.MAXZ || 18);
        var nz = Math.max(3, Math.min(TOP, pinch.zoom0 + Math.log2(d / pinch.d0)));
        var k = Math.pow(2, nz - pinch.zoom0);
        /* 锚点：两指中点下的那块地物钉在原地；中点移动时地图跟着平移
           （ax/ay 是起始时的世界坐标，乘 k 换算到新缩放级别） */
        var nx = pinch.ax * k - (mid[0] - W / 2);
        var ny = pinch.ay * k - (mid[1] - H / 2);
        MAP.zoom = nz;
        MAP.center = mapLatLng(nz, nx, ny);
        scheduleMap();
        return;
      }
      if (!MAP.drag || e.touches.length !== 1) return;
      e.preventDefault();
      var t1 = e.touches[0];
      var dx = t1.clientX - sx, dy = t1.clientY - sy;
      if (Math.abs(dx) + Math.abs(dy) > 4) MAP.moved = true;
      var ts = e.timeStamp || Date.now();
      if (lt) {
        var nvx = (t1.clientX - lx) / Math.max(1, ts - lt);
        var nvy = (t1.clientY - ly) / Math.max(1, ts - lt);
        vx = vx * 0.4 + nvx * 0.6; vy = vy * 0.4 + nvy * 0.6;
      }
      lt = ts; lx = t1.clientX; ly = t1.clientY;
      MAP.center = mapLatLng(MAP.zoom, cx0 - dx, cy0 - dy);
      scheduleMap();
    }, { passive: false });

    var lastTap = { t: 0, x: 0, y: 0 };
    canvas.addEventListener('touchend', function (e) {
      if (e.touches.length === 0) {
        MAP.drag = false;
        if (pinch) {
          pinch = null;
          /* 松手后吸附到 0.5 级，瓦片不再拉成一格模糊图 */
          var sn = Math.round(MAP.zoom * 2) / 2;
          if (Math.abs(sn - MAP.zoom) > 0.01) {
            var cwS = centerWorld();
            var kS = Math.pow(2, sn - MAP.zoom);
            MAP.zoom = sn;
            MAP.center = mapLatLng(sn, cwS.x * kS, cwS.y * kS);
          }
          drawMap();
          settle();
          return;
        }
        /* 双击放大一级，并让点中的地方留在原地 */
        if (!MAP.moved && e.changedTouches && e.changedTouches.length) {
          var t = e.changedTouches[0], ts = Date.now();
          if (ts - lastTap.t < 320 &&
              Math.abs(t.clientX - lastTap.x) < 32 && Math.abs(t.clientY - lastTap.y) < 32) {
            var xy = localXY(t);
            var W = canvas.clientWidth, H = canvas.clientHeight;
            var cw0 = centerWorld();
            var ax = cw0.x + (xy[0] - W / 2), ay = cw0.y + (xy[1] - H / 2);
            var nz = Math.min(18, MAP.zoom + 1);
            var k = Math.pow(2, nz - MAP.zoom);
            MAP.zoom = nz;
            MAP.center = mapLatLng(nz, ax * k - (xy[0] - W / 2), ay * k - (xy[1] - H / 2));
            drawMap();
            lastTap.t = 0;
          } else {
            lastTap = { t: ts, x: t.clientX, y: t.clientY };
          }
        }
        settle();
        return;
      }
      /* 松开一根手指后还能继续单指拖动 */
      if (e.touches.length === 1) {
        pinch = null;
        MAP.drag = true;
        MAP.moved = true;
        sx = e.touches[0].clientX; sy = e.touches[0].clientY;
        var cw = centerWorld();
        cx0 = cw.x; cy0 = cw.y;
      }
    }, { passive: true });

    canvas.addEventListener('touchcancel', function () {
      MAP.drag = false; MAP.moved = false; pinch = null;
      vx = vy = 0;
      settle();
    }, { passive: true });

    canvas.addEventListener('wheel', function (e) {
      e.preventDefault();
      MAP.zoom = Math.max(3, Math.min(18, MAP.zoom - e.deltaY * 0.003));
      drawMap();
    }, { passive: false });
  }

  function renderLocation() {
    if (!S) return;
    /* 手指按着的时候重建 DOM 会把拖动打断：先跳过，但最多跳过两次，
       否则一旦手势结束事件丢了，位置页会永远不刷新 */
    if (MAP.drag) {
      MAP.skipRender = (MAP.skipRender || 0) + 1;
      if (MAP.skipRender <= 2) { MAP.pendingRender = 1; return; }
      MAP.drag = false; MAP.skipRender = 0; MAP.pendingRender = 0;
    }
    MAP.skipRender = 0;
    var loc = S.location || { mine: null, partner: null, share: false, arrive: false };
    var h = [];
    h.push('<div class="map-wrap">');
    h.push('<div class="map-canvas" id="mapCanvas"></div>');
    h.push('<span class="map-attr" id="mapAttr"></span>');
    h.push('<div class="map-bar"><span id="mapDist">' +
      (loc.distance_km != null ? '相距 ' + loc.distance_km + ' km' : '还没有对方位置') + '</span>' +
      '<span class="row" style="gap:6px">' +
      '<button data-map="out">−</button><button data-map="in">+</button>' +
      '<button data-map="me">定位</button></span></div>');
    h.push('<div class="map-tip">双指缩放 · 双击放大 · 单指拖动 <b id="mapZoom">15.0</b></div>');
    h.push('</div>');

    h.push('<div class="loc-grid">');
    [['me', '我', loc.mine, '我'], ['ta', 'TA', loc.partner, 'TA']].forEach(function (x) {
      var p = x[2];
      h.push('<div class="loc-card glass">');
      h.push('<div class="loc-head"><span class="loc-dot ' + (p ? 'on' : '') + '"></span>' +
        '<span class="loc-name">' + x[1] + ' · ' + (p ? '已共享' : '未共享') + '</span></div>');
      h.push('<div class="loc-sub">' + (p ? esc(p.label || '当前位置') + '<br>' + fmtAgo(p.at) : '还没有位置') + '</div>');
      h.push('</div>');
    });
    h.push('</div>');

    h.push('<div class="glass" style="padding:8px 16px;margin-top:14px">');
    h.push('<div class="switch-row" data-toggle="share"><div class="switch-main"><div class="switch-t">位置共享</div>' +
      '<div class="switch-d">仅彼此可见，随时可关</div></div>' +
      '<span class="switch ' + (loc.share ? 'on' : '') + '"><i></i></span></div>');
    h.push('<div class="switch-row" data-toggle="arrive"><div class="switch-main"><div class="switch-t">到达提醒</div>' +
      '<div class="switch-d">TA 到时通知我</div></div>' +
      '<span class="switch ' + (loc.arrive ? 'on' : '') + '"><i></i></span></div>');
    h.push('</div>');

    if (loc.share && !loc.mine) {
      h.push('<div class="perm-bar">还没拿到定位。' +
        (has('startLocation') ? '' : '浏览器里需要允许定位。') +
        '<button data-act="ask-loc">现在获取</button></div>');
    }
    h.push('<div class="glass" style="padding:14px 16px;margin-top:14px">');
    h.push('<div class="share-h"><div><div class="share-t">TA 的应用使用</div>' +
      '<div class="share-d">今天 TA 在玩什么，只有你俩能看见</div></div>' +
      '<button class="btn ghost sm" id="shareUsageRf">刷新</button></div>');
    h.push('<div id="shareUsage"><div class="usage-none">读取中…</div></div>');
    h.push('</div>');

    h.push('<div class="small muted" style="margin:14px 4px 0;text-align:center">位置每 10 秒刷新一次' +
      (has('startLocation') ? ' · 已在后台持续定位' : '') + '</div>');

    $('#page-location').innerHTML = h.join('');
    bindLocation();
    var rf = $('#shareUsageRf');
    if (rf) rf.onclick = function () { this.disabled = true; syncShareUsage(); setTimeout(function () { rf.disabled = false; }, 1200); };
    syncShareUsage();
  }

  /* 共享页里的「TA 的应用使用」：先上报自己的，再拉双方的 */
  function syncShareUsage() {
    var box = $('#shareUsage');
    if (!box) return;
    var n = usageNative();
    if (n) {
      try {
        if (n.hasUsageAccess()) {
          var raw = n.usageStats(1);
          var mine = JSON.parse(raw);
          if (mine && mine.ok) {
            api('/api/ui/usage', { day: mine.day, items: JSON.stringify(mine.items || []) })
              .catch(function () {});
          }
        }
      } catch (e) {}
    }
    api('/api/ui/usage', null, 'GET').then(function (d) {
      if (!$('#shareUsage')) return;
      var ta = d.ta || [];
      var h = [];
      if (!ta.length) {
        h.push('<div class="usage-none">' + (d.paired
          ? 'TA 今天还没上报，让 TA 用最新版打开一次共享页'
          : '还没配对，没有对方数据') + '</div>');
      } else {
        var max = 1;
        ta.forEach(function (x) { if (x.ms > max) max = x.ms; });
        ta.slice(0, 10).forEach(function (x) {
          h.push('<div class="usage-row">' +
            '<div class="usage-name">' + esc(x.label || x.pkg) + '</div>' +
            '<div class="usage-bar"><i style="width:' + Math.max(3, Math.round(x.ms / max * 100)) + '%"></i></div>' +
            '<div class="usage-dur">' + fmtDur(x.ms) + '</div></div>');
        });
      }
      box.innerHTML = h.join('');
    }).catch(function (e) {
      if ($('#shareUsage')) $('#shareUsage').innerHTML =
        '<div class="usage-none">' + esc(e.message) + '</div>';
    });
    drawMap();
  }

  function bindLocation() {
    var page = $('#page-location');
    page.onclick = function (e) {
      var tg = e.target.closest('[data-toggle]');
      if (tg) {
        var key = tg.dataset.toggle;
        var sw = tg.querySelector('.switch');
        if (tg.dataset.busy === '1') return;
        tg.dataset.busy = '1';
        var on = !(sw && sw.classList.contains('on'));
        if (sw) sw.classList.toggle('on', on);
        var payload = {};
        payload[key === 'share' ? 'share' : 'arrive'] = on ? '1' : '0';
        api('/api/ui/location', payload).then(function () {
          if (key === 'share') {
            if (on) startGeo(); else stopGeo();
          }
          toast(on ? (key === 'share' ? '已开启位置共享' : '已开启到达提醒')
            : (key === 'share' ? '已关闭位置共享' : '已关闭到达提醒'));
          return refresh();
        }).catch(function (er) {
          if (sw) sw.classList.toggle('on', !on);
          toast(er.message);
        }).then(function () { delete tg.dataset.busy; });
        return;
      }
      var mb = e.target.closest('[data-map]');
      if (mb) {
        var a = mb.dataset.map;
        if (a === 'in') MAP.zoom = Math.min(18, MAP.zoom + 1);
        else if (a === 'out') MAP.zoom = Math.max(4, MAP.zoom - 1);
        else if (a === 'me') {
          if (S.location && S.location.mine) {
            var mm = disp(S.location.mine.lat, S.location.mine.lng);
            MAP.center = { lat: mm[0], lng: mm[1] };
            toast('回到我的位置');
          } else { getPositionOnce(); }
        }
        drawMap();
        return;
      }
      var al = e.target.closest('[data-act="ask-loc"]');
      if (al) { getPositionOnce(); return; }
    };
    bindMapDrag();
  }

  function postLocation(lat, lng, acc) {
    if (!TOKEN) return;
    api('/api/ui/location', { lat: lat, lng: lng, acc: acc || 0, label: '当前位置' })
      .then(function () {
        if (S && S.location) {
          S.location.mine = { lat: lat, lng: lng, acc: acc || 0, label: '当前位置', at: Math.floor(Date.now() / 1000) };
          if (S.location.partner) {
            S.location.distance_km = haversine(lat, lng, S.location.partner.lat, S.location.partner.lng);
          }
          if (UI.tab === 'location') drawMap();
        }
      }).catch(function () {});
  }

  function haversine(lat1, lng1, lat2, lng2) {
    var R = 6371, dLat = (lat2 - lat1) * Math.PI / 180, dLng = (lng2 - lng1) * Math.PI / 180;
    var a = Math.sin(dLat / 2) * Math.sin(dLat / 2) +
      Math.cos(lat1 * Math.PI / 180) * Math.cos(lat2 * Math.PI / 180) *
      Math.sin(dLng / 2) * Math.sin(dLng / 2);
    return Math.round(R * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a)) * 10) / 10;
  }

  window.EonestLocation = function (lat, lng, acc) {
    GEO.last = { lat: lat, lng: lng };
    postLocation(lat, lng, acc);
  };

  function startLocationEngine() {
    if (!S) return;
    if (S.location && S.location.share) startGeo();
    // 对方位置轮询
    if (GEO.timer) clearInterval(GEO.timer);
    GEO.timer = setInterval(pollPartner, 10000);
  }

  function pollPartner() {
    if (!TOKEN || !S) return;
    api('/api/ui/location/now', null, 'GET').then(function (d) {
      if (!S) return;
      S.location = {
        mine: d.mine || S.location.mine,
        partner: d.partner,
        distance_km: d.distance_km,
        share: d.share,
        arrive: d.arrive
      };
      if (UI.tab === 'location') {
        var dist = $('#mapDist');
        if (dist) dist.textContent = d.distance_km != null ? '相距 ' + d.distance_km + ' km' : '还没有对方位置';
        drawMap();
        var cards = $$('#page-location .loc-sub');
        if (cards[1]) cards[1].innerHTML = d.partner ? (esc(d.partner.label || '当前位置') + '<br>' + fmtAgo(d.partner.at)) : '还没有位置';
      }
    }).catch(function () {});
  }

  function startGeo() {
    if (GEO.watchId || GEO.native) return;
    if (has('startLocation')) {
      GEO.native = true;
      try { N.startLocation(); } catch (e) { GEO.native = false; }
      return;
    }
    if (navigator.geolocation) {
      GEO.watchId = navigator.geolocation.watchPosition(function (p) {
        postLocation(p.coords.latitude, p.coords.longitude, p.coords.accuracy);
      }, function () {
        if (S && S.location && S.location.share) toast('定位被拒绝，去系统设置里打开权限');
      }, { enableHighAccuracy: true, maximumAge: 5000, timeout: 20000 });
    }
  }

  function stopGeo() {
    if (GEO.watchId && navigator.geolocation) navigator.geolocation.clearWatch(GEO.watchId);
    GEO.watchId = null;
    if (GEO.native && has('stopLocation')) { try { N.stopLocation(); } catch (e) {} }
    GEO.native = false;
  }

  function getPositionOnce() {
    if (has('locateOnce')) {
      try { N.locateOnce(); return; } catch (e) {}
    }
    if (!navigator.geolocation) { toast('这台设备不支持定位'); return; }
    toast('正在定位…');
    navigator.geolocation.getCurrentPosition(function (p) {
      postLocation(p.coords.latitude, p.coords.longitude, p.coords.accuracy);
      toast('位置已更新');
    }, function () { toast('定位失败，检查权限'); },
      { enableHighAccuracy: true, timeout: 15000 });
  }

  /* ---------------- 我的 ---------------- */
  function renderMe() {
    if (!S) return;
    var h = [];
    h.push('<div class="me-card glass">');
    h.push('<div class="me-top">');
    h.push('<div class="me-avatar" data-act="avatar">' +
      (S.user.avatar
        ? '<img src="' + esc(S.user.avatar) + '" alt="">'
        : esc(initial(S.user.nickname || S.user.email))) + '</div>');
    h.push('<div class="me-info"><div class="me-name">' + esc(S.names.me) + '</div>');
    h.push('<div class="me-mail">' + esc(S.user.email) + '</div>');
    h.push(S.paired
      ? '<div class="me-badge">已配对 · ' + esc(S.names.ta) + '</div>'
      : '<div class="me-badge off">未配对</div>');
    h.push('</div></div>');
    h.push('<div class="stats">' +
      '<div class="stat"><span class="n">' + (S.stats.records || 0) + '</span><span class="l">记录</span></div>' +
      '<div class="stat"><span class="n">' + (S.stats.photos || 0) + '</span><span class="l">照片</span></div>' +
      '<div class="stat"><span class="n">' + (S.stats.anniversaries || 0) + '</span><span class="l">日子</span></div>' +
      '</div>');
    h.push('</div>');

    h.push('<div class="setting-list glass">');
    h.push(settingRow('profile', '✎', '资料与开始日期', S.start_date || '未设置'));
    h.push(settingRow('pair', '⌘', '双人配对', S.paired ? '已配对' : '未配对'));
    h.push(settingRow('album', '▤', '共享相册', (S.stats.photos || 0) + ' 张'));
    h.push(settingRow('ann', '◷', '待赴的日子', (S.stats.anniversaries || 0) + ' 个'));
    h.push(settingRow('appearance', '◐', '外观', glassLabel() + ' · ' + themeLabel()));
    if (N) h.push(settingRow('widget', '▦', '桌面小组件', widgetLabel()));
    h.push(settingRow('prefs', '♧', '提醒', prefsLabel()));
    h.push(settingRow('usage', '◔', '应用使用', '看 TA 今天在用哪些应用'));
    h.push(settingRow('feedback', '✎', '意见反馈', '有问题、想要什么功能都能说'));
    h.push(settingRow('perm', '✓', '权限', (function () {
      var b = permBad(permInfo());
      return b.length ? (b.join('、') + ' 没开') : (N ? '都开着' : '仅 APK 可设');
    })()));
    h.push(settingRow('about', 'ⓘ', '公告与版本', 'v' + APP_VER + (hasUpdate() ? ' · 可更新' : ' · 已最新')));
    h.push('</div>');

    h.push('<div style="padding:18px 4px"><button class="btn ghost wide" data-act="logout">退出登录</button></div>');
    $('#page-me').innerHTML = h.join('');
    bindMe();
  }

  function settingRow(act, icon, title, value) {
    return '<div class="setting-row" data-act="' + act + '">' +
      '<div class="setting-ic">' + icon + '</div>' +
      '<div class="setting-t">' + title + '<div class="setting-v">' + esc(value || '') + '</div></div>' +
      '<span class="chev">›</span></div>';
  }

  function glassLabel() {
    var g = localStorage.getItem(LS.glass) || 'natural';
    return ({ soft: '柔和', natural: '自然', real: '真实' })[g] || '自然';
  }
  function themeLabel() {
    var t = localStorage.getItem(LS.theme) || 'follow';
    return ({ follow: '跟随系统', light: '浅色', dark: '深色' })[t] || '跟随系统';
  }
  function prefsLabel() {
    var p = (S && S.prefs) || {};
    var n = [p.daily_remind, p.anniversary_remind].filter(Boolean).length;
    return n ? n + ' 项开启' : '全部关闭';
  }

  function bindMe() {
    var page = $('#page-me');
    page.onclick = function (e) {
      var el = e.target.closest('[data-act]');
      if (!el) return;
      var act = el.dataset.act;
      if (act === 'profile') openProfileSheet();
      else if (act === 'avatar') openAvatarSheet();
      else if (act === 'widget') openWidgetSheet();
      else if (act === 'pair') openPairSheet();
      else if (act === 'album') openSub('album');
      else if (act === 'ann') openSub('ann');
      else if (act === 'appearance') openAppearanceSheet();
      else if (act === 'prefs') openPrefsSheet();
      else if (act === 'about') openSub('notice');
      else if (act === 'feedback') openSub('feedback');
      else if (act === 'usage') openSub('usage');
      else if (act === 'logout') {
        api('/api/auth/logout').catch(function () {}).then(function () {
          clearSession(); toast('已退出');
        });
      }
    };
  }

  /* ---------------- 各种抽屉 ---------------- */
  function openMessageSheet() {
    var h = ['<div class="sheet-title">写留言</div>',
      '<textarea class="input" id="msgText" rows="4" maxlength="500" placeholder="想对 TA 说的话"></textarea>',
      '<div class="sheet-actions"><button class="btn ghost" id="mCancel">取消</button>' +
      '<button class="btn" id="mSave">发送</button></div>'];
    openSheet(h.join(''));
    $('#mCancel').onclick = closeSheet;
    $('#mSave').onclick = function () {
      var v = $('#msgText').value.trim();
      if (!v) { toast('写点什么'); return; }
      api('/api/ui/message', { content: v }).then(function () {
        closeSheet(); refresh();
      }).catch(function (e) { toast(e.message); });
    };
  }

  function openAddCheckSheet() {
    var h = ['<div class="sheet-title">添加清单</div>',
      '<input class="input" id="ckText" maxlength="60" placeholder="想一起做的事">',
      '<div class="sheet-actions"><button class="btn ghost" id="ckCancel">取消</button>' +
      '<button class="btn" id="ckSave">添加</button></div>'];
    openSheet(h.join(''));
    $('#ckCancel').onclick = closeSheet;
    $('#ckSave').onclick = function () {
      var v = $('#ckText').value.trim();
      if (!v) { toast('写点什么'); return; }
      api('/api/ui/checks', { title: v }).then(function () {
        closeSheet(); refresh();
      }).catch(function (e) { toast(e.message); });
    };
  }

  function openAddAnnSheet() {
    var h = ['<div class="sheet-title">添加日子</div>',
      '<label class="small muted">名称</label><input class="input" id="anTitle" maxlength="40" placeholder="纪念日 / 生日">',
      '<label class="small muted" style="margin-top:10px;display:block">日期</label>',
      '<input class="input" type="date" id="anDate" value="' + todayStr() + '">',
      '<div class="sheet-actions"><button class="btn ghost" id="anCancel">取消</button>' +
      '<button class="btn" id="anSave">添加</button></div>'];
    openSheet(h.join(''));
    $('#anCancel').onclick = closeSheet;
    $('#anSave').onclick = function () {
      var t = $('#anTitle').value.trim(), d = $('#anDate').value;
      if (!t || !d) { toast('名称和日期都要填'); return; }
      api('/api/ui/anniversaries', { title: t, date: d }).then(function () {
        closeSheet(); refresh();
      }).catch(function (e) { toast(e.message); });
    };
  }

  function openProfileSheet() {
    var h = ['<div class="sheet-title">资料</div>',
      '<label class="small muted">我的称呼</label><input class="input" id="pfMe" value="' + esc(S.names.me) + '">',
      '<label class="small muted" style="margin-top:10px;display:block">TA 的称呼</label>' +
      '<input class="input" id="pfTa" value="' + esc(S.names.ta) + '">',
      '<label class="small muted" style="margin-top:10px;display:block">在一起的第一天</label>' +
      '<input class="input" type="date" id="pfDate" value="' + esc(S.start_date || todayStr()) + '">',
      '<div class="sheet-actions"><button class="btn ghost" id="pfCancel">取消</button>' +
      '<button class="btn" id="pfSave">保存</button></div>'];
    openSheet(h.join(''));
    $('#pfCancel').onclick = closeSheet;
    $('#pfSave').onclick = function () {
      api('/api/ui/profile', {
        name_me: $('#pfMe').value.trim(),
        name_ta: $('#pfTa').value.trim(),
        start_date: $('#pfDate').value
      }).then(function () { closeSheet(); refresh(); })
        .catch(function (e) { toast(e.message); });
    };
  }

  /* ---------------- 1.3.17 头像 ---------------- */
  function openAvatarSheet() {
    var h = ['<div class="sheet-title">头像</div>',
      '<div class="small muted" style="margin:2px 2px 14px">选一张照片当头像，后台和 TA 那边都能看到</div>',
      '<div class="sheet-actions"><button class="btn ghost" id="avCancel">关闭</button>' +
      '<button class="btn" id="avPick">选一张照片</button></div>'];
    openSheet(h.join(''));
    $('#avCancel').onclick = closeSheet;
    $('#avPick').onclick = function () {
      pickImages(1).then(function (list) {
        if (!list.length) return;
        compressDataUrl(list[0], 320, 0.75).then(function (d) {
          if (d.length > 1100000) { toast('这张太大了，换一张'); return; }
          apiJson('/api/ui/avatar', { avatar: d }).then(function (r) {
            if (S && S.user) S.user.avatar = (r && r.avatar) || d;
            closeSheet(); renderMe(); toast('头像已换');
            return refresh();
          }).catch(function (e) { toast(e.message); });
        });
      });
    };
  }

  /* ---------------- 1.3.17 应用设置云同步 ---------------------------- */
  function pushCloudSettings() {
    if (!TOKEN) return;
    var payload = {
      glass: localStorage.getItem(LS.glass) || '',
      theme: localStorage.getItem(LS.theme) || '',
      bg: localStorage.getItem(LS.bg) || ''
    };
    apiJson('/api/ui/appsettings', payload).catch(function () {});
  }

  function pullCloudSettings() {
    if (!TOKEN) return Promise.resolve();
    return api('/api/ui/appsettings', null, 'GET').then(function (d) {
      if (!d) return;
      var cg = d.glass || '', ct = d.theme || '', cb = d.bg || '';
      if (cg || ct || cb) {
        /* 云端有设置：以云端为准（换手机也长一样） */
        if (cg) localStorage.setItem(LS.glass, cg);
        if (ct) localStorage.setItem(LS.theme, ct);
        if (cb) localStorage.setItem(LS.bg, cb);
        applyAppearance();
      } else {
        /* 云端还是空的：把本地这套先存上去 */
        pushCloudSettings();
      }
    }).catch(function () {});
  }

  /* ---------------- 1.3.18 桌面小组件设置 ---------------- */
  var WGSIZE = { 1: '1×2 小卡', 2: '2×2 方卡', 3: '2×3 长卡' };
  var WGMODE = { days: '在一起天数', check: '今日清单', photo: '一张照片' };

  function widgetCfg() {
    var d = { size: 1, bg: '#FFF7EE', text: '#221D1F', accent: '#B35D78', mode: 'days', radius: 18, photo: '' };
    try {
      var v = JSON.parse(localStorage.getItem(LS.widget) || 'null');
      if (v && typeof v === 'object') {
        ['size', 'bg', 'text', 'accent', 'mode', 'photo'].forEach(function (k) {
          if (v[k]) d[k] = v[k];
        });
        if (v.radius != null) d.radius = Number(v.radius) || 0;
      }
    } catch (e) {}
    return d;
  }
  function saveWidgetCfg(v) {
    try { localStorage.setItem(LS.widget, JSON.stringify(v)); } catch (e) {}
  }
  function widgetLabel() {
    if (!N) return '仅 APK 可用';
    var c = widgetCfg();
    return (WGSIZE[c.size] || WGSIZE[1]) + ' · ' + (WGMODE[c.mode] || WGMODE.days);
  }
  function applyWidgetNative() {
    var c = widgetCfg();
    try {
      if (has('applyWidgetStyle')) N.applyWidgetStyle(c.bg, c.text, c.accent);
      if (has('setWidgetRadius')) N.setWidgetRadius(Number(c.radius) || 0);
      if (has('setWidgetMode')) N.setWidgetMode(c.mode === 'photo' ? 'photo' : 'text');
    } catch (e) { toast('这台设备暂时调不了'); }
  }

  /* 小卡上写什么：按内容形态算 */
  function widgetText(d) {
    d = d || S || {};
    var c = widgetCfg();
    var days = d.days ? '第 ' + d.days + ' 天' : '在一起';
    var sub = (d.names && d.names.ta) ? '和 ' + d.names.ta + ' 一起' : '两个人的小空间';
    if (c.mode === 'check') {
      var pending = (d.checks || []).filter(function (x) { return !x.done; });
      if (pending.length) {
        days = String(pending[0].title || '今天要做的').slice(0, 12);
        sub = pending.length > 1 ? '还有 ' + (pending.length - 1) + ' 项没做' : '只剩这一项了';
      } else {
        days = '清单都做完了';
        sub = (d.days ? '第 ' + d.days + ' 天 · ' : '') + '点开添一项';
      }
    } else if (c.mode === 'photo') {
      var n = (d.stats && d.stats.photos) || 0;
      days = '共 ' + n + ' 张照片';
      sub = (d.names && d.names.ta) ? '和 ' + d.names.ta + ' 一起拍的' : '共享相册';
    }
    return { days: days, sub: sub };
  }

  function widgetPhotoItem() {
    var c = widgetCfg();
    var list = (S && S.photos) || [];
    if (c.photo) {
      for (var i = 0; i < list.length; i++) if (String(list[i].id) === String(c.photo)) return list[i];
    }
    return list[0] || null;
  }
  function widgetPhotoUrl() {
    var it = widgetPhotoItem();
    if (!it) return '';
    return location.origin + '/api/ui/photo/' + it.id + '?i=0';
  }
  function pushWidgetPhoto() {
    try {
      var u = widgetPhotoUrl();
      if (!u) { toast('共享相册还没有照片'); return; }
      if (!has('setWidgetPhoto')) { toast('这台设备不支持照片小卡'); return; }
      N.setWidgetPhoto(u, TOKEN || '');
    } catch (e) { toast('照片没送到小卡上'); }
  }

  /* ---- 取色圆盘 ---- */
  function hsl2rgb(h, s, l) {
    h = ((h % 360) + 360) % 360 / 360;
    var q = l < 0.5 ? l * (1 + s) : l + s - l * s, p = 2 * l - q;
    function ch(t) {
      if (t < 0) t += 1; if (t > 1) t -= 1;
      if (t < 1 / 6) return p + (q - p) * 6 * t;
      if (t < 1 / 2) return q;
      if (t < 2 / 3) return p + (q - p) * (2 / 3 - t) * 6;
      return p;
    }
    return [Math.round(ch(h + 1 / 3) * 255), Math.round(ch(h) * 255), Math.round(ch(h - 1 / 3) * 255)];
  }
  function hsl2hex(h, s, l) {
    var c = hsl2rgb(h, s, l);
    return '#' + c.map(function (v) { return ('0' + v.toString(16)).slice(-2); }).join('');
  }
  function hex2hsl(hex) {
    var m = /^#?([0-9a-f]{6})$/i.exec(hex || '');
    if (!m) return { h: 0, s: 0 };
    var v = parseInt(m[1], 16);
    var r = ((v >> 16) & 255) / 255, g = ((v >> 8) & 255) / 255, b = (v & 255) / 255;
    var mx = Math.max(r, g, b), mn = Math.min(r, g, b), d = mx - mn;
    var h = 0;
    if (d > 0) {
      if (mx === r) h = ((g - b) / d + (g < b ? 6 : 0)) / 6;
      else if (mx === g) h = ((b - r) / d + 2) / 6;
      else h = ((r - g) / d + 4) / 6;
    }
    var l = (mx + mn) / 2;
    var s = d === 0 ? 0 : d / (1 - Math.abs(2 * l - 1));
    return { h: h * 360, s: Math.max(0, Math.min(1, s)), l: l };
  }
  function mountWheel(box, cur, cb) {
    var SZ = 188;
    var cv = box.querySelector('canvas');
    var dot = box.querySelector('.wheel-dot');
    var dpr = Math.min(2, window.devicePixelRatio || 1);
    cv.width = SZ * dpr; cv.height = SZ * dpr;
    cv.style.width = SZ + 'px'; cv.style.height = SZ + 'px';
    var ctx = cv.getContext('2d');
    var img = ctx.createImageData(SZ * dpr, SZ * dpr);
    var R = (SZ * dpr) / 2 - 1;
    for (var y = 0; y < SZ * dpr; y++) {
      for (var x = 0; x < SZ * dpr; x++) {
        var dx = x - R - 1, dy = y - R - 1;
        var rr = Math.sqrt(dx * dx + dy * dy);
        var i4 = (y * SZ * dpr + x) * 4;
        if (rr > R) { img.data[i4 + 3] = 0; continue; }
        var hue = Math.atan2(dy, dx) * 180 / Math.PI + 180;
        var sat = Math.min(1, rr / R);
        var c = hsl2rgb(hue, sat, 0.52);
        img.data[i4] = c[0]; img.data[i4 + 1] = c[1]; img.data[i4 + 2] = c[2];
        img.data[i4 + 3] = 255;
      }
    }
    ctx.putImageData(img, 0, 0);

    function place(hex) {
      var h = hex2hsl(hex);
      var ang = (h.h - 180) * Math.PI / 180;
      var rad = h.s * (SZ / 2 - 6);
      dot.style.left = (SZ / 2 + Math.cos(ang) * rad) + 'px';
      dot.style.top = (SZ / 2 + Math.sin(ang) * rad) + 'px';
      dot.style.background = hex;
    }

    function pick(ev) {
      var r = cv.getBoundingClientRect();
      var px = (ev.touches ? ev.touches[0].clientX : ev.clientX) - r.left;
      var py = (ev.touches ? ev.touches[0].clientY : ev.clientY) - r.top;
      var dx = px - SZ / 2, dy = py - SZ / 2;
      var rr = Math.sqrt(dx * dx + dy * dy);
      var hue = Math.atan2(dy, dx) * 180 / Math.PI + 180;
      var sat = Math.min(1, rr / (SZ / 2 - 6));
      var hex = hsl2hex(hue, sat, 0.52);
      place(hex);
      cb(hex);
    }
    var down = false;
    box.onpointerdown = function (e) { down = true; pick(e); e.preventDefault(); };
    box.onpointermove = function (e) { if (down) pick(e); };
    box.onpointerup = function () { down = false; };
    box.onpointercancel = function () { down = false; };
    try { place(cur); } catch (e) {}
  }

  function openWidgetSheet() {
    var c = widgetCfg();
    var pt = widgetText(S);
    var h = ['<div class="sheet-title">桌面小组件</div>'];
    h.push('<div class="small muted" style="margin:2px 2px 10px">圆角方块小卡，内容和配色都能自己定</div>');

    h.push('<div class="small muted" style="margin:2px 2px 8px">尺寸</div>');
    h.push('<div class="opt-row" id="wgSize">');
    [1, 2, 3].forEach(function (n) {
      h.push('<button class="opt ' + (c.size === n ? 'on' : '') + '" data-ws="' + n + '">' + WGSIZE[n] + '</button>');
    });
    h.push('</div>');

    h.push('<div class="small muted" style="margin:16px 2px 8px">小卡显示什么</div>');
    h.push('<div class="opt-row" id="wgMode">');
    ['days', 'check', 'photo'].forEach(function (k) {
      h.push('<button class="opt ' + (c.mode === k ? 'on' : '') + '" data-wm="' + k + '">' + WGMODE[k] + '</button>');
    });
    h.push('</div>');

    h.push('<div id="wgPhotoBox" style="' + (c.mode === 'photo' ? '' : 'display:none') + '">');
    h.push('<div class="small muted" style="margin:14px 2px 8px">选一张共享相册里的照片</div>');
    var list = (S && S.photos) || [];
    if (list.length) {
      h.push('<div class="thumb-row" id="wgThumbs">');
      list.slice(0, 8).forEach(function (p, i) {
        h.push('<button class="thumb ' + ((String(c.photo) === String(p.id) || (!c.photo && i === 0)) ? 'on' : '') +
          '" data-wp="' + p.id + '"><img src="/api/ui/photo/' + p.id + '?i=0&t=' + (TOKEN || '') + '" alt=""></button>');
      });
      h.push('</div>');
    } else {
      h.push('<div class="small muted" style="margin:0 2px 8px">共享相册还没有照片</div>');
    }
    h.push('</div>');

    h.push('<div class="small muted" style="margin:16px 2px 4px">背景色 · 转动圆盘取色</div>');
    h.push('<div class="wheel-wrap"><div class="wheel" id="wgWheelBg"><canvas></canvas><span class="wheel-dot"></span></div>' +
      '<div class="wheel-side"><span class="wheel-hex" id="wgBgHex">' + esc(c.bg) + '</span>' +
      '<div class="opt-row" style="margin-top:8px"><button class="swatch ' +
      (c.bg.toLowerCase() === '#fff7ee' ? 'on' : '') + '" data-wb="#FFF7EE" style="background:#FFF7EE"></button>' +
      '<button class="swatch" data-wb="#221D1F" style="background:#221D1F"></button>' +
      '<button class="swatch" data-wb="#FF4E6C" style="background:#FF4E6C"></button>' +
      '<button class="swatch" data-wb="#F3E7DA" style="background:#F3E7DA"></button></div></div></div>');

    h.push('<div class="small muted" style="margin:16px 2px 4px">文字色 · 转动圆盘取色</div>');
    h.push('<div class="wheel-wrap"><div class="wheel" id="wgWheelTx"><canvas></canvas><span class="wheel-dot"></span></div>' +
      '<div class="wheel-side"><span class="wheel-hex" id="wgTxHex">' + esc(c.text) + '</span>' +
      '<div class="opt-row" style="margin-top:8px"><button class="swatch" data-wt="#221D1F" style="background:#221D1F"></button>' +
      '<button class="swatch" data-wt="#FFFFFF" style="background:#FFFFFF"></button>' +
      '<button class="swatch" data-wt="#B35D78" style="background:#B35D78"></button>' +
      '<button class="swatch" data-wt="#FFF7EE" style="background:#FFF7EE"></button></div></div></div>');

    h.push('<div class="small muted" style="margin:16px 2px 6px">圆角 <span id="wgRadTxt">' + (c.radius | 0) + '</span> dp</div>');
    h.push('<input type="range" id="wgRadius" min="0" max="30" step="1" value="' + (c.radius | 0) + '" style="width:100%">');

    h.push('<div class="wg-preview" id="wgPreview" style="background:' + esc(c.bg) + ';color:' + esc(c.text) +
      ';border-radius:' + (c.radius | 0) + 'px">' +
      '<div class="wg-pt" style="color:' + esc(c.accent) + '">与安时册</div>' +
      '<div class="wg-pd" id="wgPd">' + esc(pt.days) + '</div>' +
      '<div class="wg-ps" id="wgPs">' + esc(pt.sub) + '</div></div>');

    h.push('<div class="sheet-actions"><button class="btn ghost" id="wgClose">关闭</button>' +
      '<button class="btn ghost" id="wgApply">应用到小卡</button>' +
      '<button class="btn" id="wgPin">放到桌面</button></div>');
    openSheet(h.join(''), 'tall');

    var bgWheel = $('#wgWheelBg'), txWheel = $('#wgWheelTx');
    function paint() {
      var pv = $('#wgPreview');
      if (pv) {
        pv.style.background = c.bg; pv.style.color = c.text;
        pv.style.borderRadius = (Number(c.radius) || 0) + 'px';
      }
      var t = $('#wgPreview .wg-pt'); if (t) t.style.color = c.accent;
      var pd = $('#wgPd'); if (pd) pd.textContent = widgetText(S).days;
      var ps = $('#wgPs'); if (ps) ps.textContent = widgetText(S).sub;
      var bh = $('#wgBgHex'); if (bh) bh.textContent = c.bg;
      var th = $('#wgTxHex'); if (th) th.textContent = c.text;
      var rt = $('#wgRadTxt'); if (rt) rt.textContent = (Number(c.radius) || 0);
    }
    mountWheel(bgWheel, c.bg, function (hex) {
      c.bg = hex;
      var dark = isDarkHex(hex);
      c.accent = dark ? '#FFB3C1' : '#B35D78';
      if (!isDarkHex(hex) && isDarkHex(c.text)) c.text = '#221D1F';
      if (isDarkHex(hex) && !isDarkHex(c.text)) c.text = '#FFFFFF';
      paint();
    });
    mountWheel(txWheel, c.text, function (hex) { c.text = hex; paint(); });

    $$('#wgSize .opt').forEach(function (b) {
      b.onclick = function () {
        $$('#wgSize .opt').forEach(function (x) { x.classList.toggle('on', x === b); });
        c.size = Number(b.dataset.ws); saveWidgetCfg(c); paint();
      };
    });
    $$('#wgMode .opt').forEach(function (b) {
      b.onclick = function () {
        $$('#wgMode .opt').forEach(function (x) { x.classList.toggle('on', x === b); });
        c.mode = b.dataset.wm; saveWidgetCfg(c);
        var box = $('#wgPhotoBox'); if (box) box.style.display = c.mode === 'photo' ? '' : 'none';
        paint();
      };
    });
    $$('#wgThumbs .thumb').forEach(function (b) {
      b.onclick = function () {
        $$('#wgThumbs .thumb').forEach(function (x) { x.classList.toggle('on', x === b); });
        c.photo = b.dataset.wp; saveWidgetCfg(c);
      };
    });
    $$('.wheel-side .swatch[data-wb]').forEach(function (b) {
      b.onclick = function () {
        c.bg = b.dataset.wb;
        if (isDarkHex(c.bg)) { c.text = '#FFFFFF'; c.accent = '#FFB3C1'; } else { c.text = '#221D1F'; c.accent = '#B35D78'; }
        paint();
      };
    });
    $$('.wheel-side .swatch[data-wt]').forEach(function (b) {
      b.onclick = function () { c.text = b.dataset.wt; paint(); };
    });
    var rad = $('#wgRadius');
    if (rad) rad.oninput = function () { c.radius = Number(rad.value); paint(); };

    $('#wgClose').onclick = function () { saveWidgetCfg(c); closeSheet(); renderMe(); };
    $('#wgApply').onclick = function () {
      saveWidgetCfg(c); applyWidgetNative();
      try { if (has('setWidget') && S) syncWidget(S); } catch (e) {}
      if (c.mode === 'photo') pushWidgetPhoto();
      toast('小卡已更新');
    };
    $('#wgPin').onclick = function () {
      saveWidgetCfg(c); applyWidgetNative();
      try { if (has('setWidget') && S) syncWidget(S); } catch (e) {}
      if (c.mode === 'photo') pushWidgetPhoto();
      try {
        if (has('pinWidget')) { N.pinWidget(Number(c.size) || 1); toast('请在弹出的窗口确认添加'); }
        else { toast('这台设备不支持一键加桌面，去桌面长按空白处添加'); }
      } catch (e) { toast('加桌面失败，去桌面手动添加'); }
    };
  }
  function isDarkHex(h) {
    var m = /^#?([0-9a-f]{6})$/i.exec(h || '');
    if (!m) return false;
    var v = parseInt(m[1], 16);
    var r = (v >> 16) & 255, g = (v >> 8) & 255, b = v & 255;
    return (r * 299 + g * 587 + b * 114) / 1000 < 128;
  }

  /* ---------------- 配对邀请：主页弹窗提醒 ---------------- */
  var PINV = { timer: null, seen: {} };

  function pinvLoad() {
    try { PINV.seen = JSON.parse(localStorage.getItem(LS.pairSeen) || '{}') || {}; }
    catch (e) { PINV.seen = {}; }
  }
  function pinvMark(id) {
    PINV.seen[String(id)] = 1;
    try { localStorage.setItem(LS.pairSeen, JSON.stringify(PINV.seen)); } catch (e) {}
  }

  function checkPairInvites(d) {
    if (!d || d.paired) return;
    var inc = (d.pair_requests && d.pair_requests.incoming) || [];
    for (var i = 0; i < inc.length; i++) {
      if (!PINV.seen[String(inc[i].id)]) { showPairInvite(inc[i]); return; }
    }
  }

  function showPairInvite(req) {
    if (!req || $('#pinv')) return;
    pinvMark(req.id);
    nativeNotify('配对邀请', (req.name || '有人') + ' 想和你配对');
    var el = document.createElement('div');
    el.className = 'pinv-mask';
    el.id = 'pinv';
    el.innerHTML =
      '<div class="pinv-card glass">' +
        '<div class="pinv-av">' + esc(initial(req.name)) + '</div>' +
        '<div class="pinv-name">' + esc(req.name || '有人') + '</div>' +
        '<div class="pinv-txt">想和你配对到「与安时册」<br>同意后两个人的记录会合并</div>' +
        '<div class="pinv-time">' + esc(fmtTime(req.at)) + '</div>' +
        '<div class="pinv-acts">' +
          '<button class="btn ghost" data-pinv-no>拒绝</button>' +
          '<button class="btn" data-pinv-ok>同意配对</button>' +
        '</div>' +
      '</div>';
    document.body.appendChild(el);
    requestAnimationFrame(function () { el.classList.add('on'); });

    function close() {
      el.classList.remove('on');
      setTimeout(function () { el.remove(); }, 220);
    }
    el.querySelector('[data-pinv-no]').onclick = function () {
      api('/api/pair/reject', { id: req.id }).then(function () {
        close(); toast('已拒绝'); refresh();
      }).catch(function (e) { toast(e.message); close(); });
    };
    el.querySelector('[data-pinv-ok]').onclick = function () {
      api('/api/pair/confirm', { id: req.id }).then(function () {
        close(); toast('已和 ' + (req.name || 'TA') + ' 配对'); refresh();
      }).catch(function (e) { toast(e.message); });
    };
  }

  /* ---------------- 1.3.16 系统通知 & 桌面小组件 ---------------- */
  var NOTIFY = { last: 0, timer: null };

  function nativeNotify(title, body) {
    try {
      if (N && has('notify')) N.notify(title, body);
    } catch (e) { /* 网页版没有原生桥，忽略 */ }
  }

  function syncWidget(d) {
    d = d || S;
    if (!d) return;
    try {
      if (!N || !has('setWidget')) return;
      var t = widgetText(d);
      N.setWidget(t.days, t.sub);
    } catch (e) {}
  }

  function permInfo() {
    try {
      if (has('permState')) return JSON.parse(N.permState());
    } catch (e) {}
    return null;
  }
  function permBad(p) {
    if (!p) return [];
    var out = [];
    if (!p.notify) out.push('通知');
    if (p.media !== 'full') out.push('整个相册');
    if (!p.camera) out.push('相机');
    if (!p.geo) out.push('位置');
    return out;
  }

  /* 1.3.18 权限引导页：缺什么列什么，一键去系统设置 */
  function openPermSheet() {
    var p = permInfo();
    var h = ['<div class="sheet-title">权限</div>'];
    if (!p) {
      h.push('<div class="small muted" style="margin:6px 2px 14px">网页版没有系统权限，装 APK 后这里可以逐个开</div>');
    } else {
      var rows = [
        ['notify', '通知', 'TA 留言、配对邀请、版本更新推到通知栏'],
        ['media', '整个相册', '不给「整个相册」时只能挑单张照片'],
        ['camera', '相机', '拍一张直接放进共享相册'],
        ['geo', '位置', '看到彼此在哪，也能算距离']
      ];
      h.push('<div class="perm-list">');
      rows.forEach(function (r) {
        var ok = r[0] === 'media' ? (p.media === 'full') : !!p[r[0]];
        var tail = r[0] === 'media' && p.media === 'partial' ? '只选了部分照片' : '';
        h.push('<div class="perm-row"><div class="perm-t"><b>' + r[1] + '</b>' +
          '<span>' + (tail || r[2]) + '</span></div>' +
          '<span class="perm-flag ' + (ok ? 'ok' : 'no') + '">' + (ok ? '已开' : '未开') + '</span></div>');
      });
      h.push('</div>');
    }
    h.push('<div class="small muted" style="margin:14px 2px 0">被系统拒过一次后，只能从这里跳到系统的应用设置页打开。</div>');
    h.push('<div class="sheet-actions"><button class="btn ghost" id="pmClose">关闭</button>' +
      (p ? '<button class="btn ghost" id="pmAsk">再申请一次</button>' : '') +
      '<button class="btn" id="pmGo">去系统设置</button></div>');
    openSheet(h.join(''), 'tall');
    $('#pmClose').onclick = function () { closeSheet(); renderMe(); };
    var ask = $('#pmAsk');
    if (ask) ask.onclick = function () {
      try { if (has('requestAllPerms')) { N.requestAllPerms(); toast('弹窗里全部允许就行'); } } catch (e) {}
      setTimeout(function () { closeSheet(); openPermSheet(); }, 1200);
    };
    $('#pmGo').onclick = function () {
      var done = false;
      try { if (has('openSettings')) done = N.openSettings(); } catch (e) {}
      if (!done) toast('这台设备打不开系统设置');
      else toast('在设置里把权限打开，再回来');
    };
  }

  /* 首次缺权限时自动把引导页推出来（只自动弹一次） */
  function maybePermGuide() {
    var p = permInfo();
    if (!p) return;
    if (!permBad(p).length) return;
    var asked = '0';
    try { asked = localStorage.getItem('eonest_perm_guide') || '0'; } catch (e) {}
    if (asked === '1') return;
    try { localStorage.setItem('eonest_perm_guide', '1'); } catch (e) {}
    try { if (has('requestAllPerms')) N.requestAllPerms(); } catch (e) {}
    setTimeout(function () { if (!SUB.id || SUB.id === 'me') openPermSheet(); }, 900);
  }

  function initNative(d) {
    try {
      if (!N) return;
      if (has('hasNotify') && has('askNotifyPerm') && N.hasNotify && !N.hasNotify()) {
        // 首次进 App 静默申请一次；拒了就不再骚扰，用户可在「提醒」里手动开
        N.askNotifyPerm();
      }
    } catch (e) {}
    syncWidget(d);
    applyWidgetNative();
    setTimeout(maybePermGuide, 1200);
  }

  function startNotifyPoll(d) {
    if (!N || !has('notify')) return;
    var history = (d && d.messages) || [];
    NOTIFY.last = history.reduce(function (last, message) {
      return Math.max(last, Number(message.id) || 0);
    }, 0);
    if (NOTIFY.timer) return;
    NOTIFY.timer = setInterval(function () {
      if (!TOKEN || document.hidden !== true) return;   // 只在前台静默时轮询，避免多占流量
      var session = TOKEN;
      api('/api/ui/messages?limit=6', null, 'GET').then(function (r) {
        if (session !== TOKEN || !document.hidden || !r) return;
        var groups = r.days || [r];
        var maxId = NOTIFY.last;
        var fromTa = null;
        groups.forEach(function (group) {
          (group.items || []).forEach(function (message) {
            var id = Number(message.id) || 0;
            if (id > maxId) maxId = id;
            if (!message.mine && id > NOTIFY.last && (!fromTa || id > Number(fromTa.id))) {
              fromTa = message;
            }
          });
        });
        if (fromTa) {
          nativeNotify('TA 留了句话',
            (fromTa.from || 'TA') + '：' + String(fromTa.content || '').slice(0, 60));
        }
        if (maxId > NOTIFY.last) NOTIFY.last = maxId;
      }).catch(function () {});
    }, 20000);
  }

  function startPairPoll() {
    if (PINV.timer) return;
    PINV.timer = setInterval(pollPairOnce, 12000);
  }
  function pollPairOnce() {
    if (document.hidden || !TOKEN || (S && S.paired)) return;
    api('/api/ui/pair/inbox', null, 'GET').then(function (d) {
      if (!d) return;
      if (d.paired && S && !S.paired) { refresh(); return; }
      var inc = d.incoming || [];
      for (var i = 0; i < inc.length; i++) {
        if (!PINV.seen[String(inc[i].id)]) { showPairInvite(inc[i]); return; }
      }
    }).catch(function () {});
  }

  function openPairSheet() {
    var h = [];
    h.push('<div class="sheet-title">双人配对</div>');
    if (S.paired) {
      h.push('<div class="glass" style="padding:16px;margin-bottom:10px">已和 <b>' + esc(S.names.ta) +
        '</b> 配对，数据两人共用。</div>');
      h.push('<div class="sheet-actions"><button class="btn danger" id="unbind">解除配对</button>' +
        '<button class="btn ghost" id="pairClose">关闭</button></div>');
      openSheet(h.join(''), 'tall');
      var ub0 = $('#unbind');
      if (ub0) ub0.onclick = function () {
        api('/api/pair/unbind').then(function () { closeSheet(); refresh(); })
          .catch(function (e) { toast(e.message); });
      };
      $('#pairClose').onclick = closeSheet;
      return;
    }

    var reqs = S.pair_requests || { incoming: [], outgoing: [] };

    /* 别人发来的请求：确认按钮 */
    if (reqs.incoming && reqs.incoming.length) {
      h.push('<div class="sect-title" style="margin:2px 2px 8px">等我确认</div>');
      reqs.incoming.forEach(function (r) {
        h.push('<div class="pair-req glass" data-req="' + esc(r.id) + '">');
        h.push('<div class="pr-main"><div class="pr-name">' + esc(r.name) + '</div>' +
          '<div class="pr-sub">' + esc(fmtTime(r.at)) + ' 发来的配对请求</div></div>');
        h.push('<button class="btn sm" data-pair-ok="' + esc(r.id) + '">确认</button>');
        h.push('<button class="btn ghost sm" data-pair-no="' + esc(r.id) + '">拒绝</button>');
        h.push('</div>');
      });
    }

    /* 我发出去还在等的 */
    if (reqs.outgoing && reqs.outgoing.length) {
      reqs.outgoing.forEach(function (r) {
        h.push('<div class="pair-req glass">');
        h.push('<div class="pr-main"><div class="pr-name">' + esc(r.name) + '</div>' +
          '<div class="pr-sub">已发出请求，等 TA 点确认</div></div>');
        h.push('<button class="btn ghost sm" data-pair-cancel="' + esc(r.id) + '">撤回</button>');
        h.push('</div>');
      });
    }

    h.push('<div class="small muted" style="margin:2px 2px 10px">把你的配对码给 TA，或填 TA 的配对码；对方点「确认」后才绑定</div>');
    h.push('<div class="glass" style="padding:18px;text-align:center;margin-bottom:12px">' +
      '<div class="small muted">我的配对码</div>' +
      '<div id="pairCodeBig" style="font-size:28px;font-weight:700;letter-spacing:6px;color:var(--rose-deep)">' +
      esc(S.pair_code || '------') + '</div>' +
      '<div class="small muted" id="pairCodeLeft" style="margin-top:6px"></div></div>');
    h.push('<input class="input" id="pairCode" maxlength="8" placeholder="输入 TA 的 6 位配对码" style="text-transform:uppercase">');
    h.push('<div class="sheet-actions"><button class="btn ghost" id="pairClose">关闭</button>' +
      '<button class="btn" id="pairBind">发送配对请求</button></div>');
    openSheet(h.join(''), 'tall');

    /* 流动配对码：每 2 小时换新，这里显示还剩多少时间 */
    (function pairCountdown() {
      var left = Number(S.pair_code_left || 0);
      var box = $('#pairCodeLeft');
      if (!box) return;
      var t0 = Date.now();
      var tick = function () {
        var rest = Math.max(0, left - Math.floor((Date.now() - t0) / 1000));
        if (rest <= 0) {
          box.textContent = '这张码已到期，下拉刷新换新码';
          return;
        }
        var hh = Math.floor(rest / 3600), mm = Math.floor((rest % 3600) / 60);
        box.textContent = '还有 ' + (hh ? hh + ' 小时 ' : '') + mm + ' 分钟换新';
      };
      tick();
      if (SUB.timer) clearInterval(SUB.timer);
      SUB.timer = setInterval(tick, 20000);
    })();

    $('#pairClose').onclick = closeSheet;
    $('#pairBind').onclick = function () {
      var c = $('#pairCode').value.trim().toUpperCase();
      if (!c) { toast('填配对码'); return; }
      api('/api/pair/request', { code: c }).then(function (d) {
        if (d.paired) { closeSheet(); toast('配对成功'); }
        else { toast('请求已发给 ' + (d.partner || 'TA') + '，等对方确认'); closeSheet(); }
        return refresh();
      }).catch(function (e) { toast(e.message); });
    };
    $$('[data-pair-ok]').forEach(function (b) {
      b.onclick = function (e) {
        e.stopPropagation();
        api('/api/pair/confirm', { id: b.dataset.pairOk }).then(function () {
          closeSheet(); toast('已配对'); return refresh();
        }).catch(function (er) { toast(er.message); });
      };
    });
    $$('[data-pair-no]').forEach(function (b) {
      b.onclick = function (e) {
        e.stopPropagation();
        api('/api/pair/reject', { id: b.dataset.pairNo }).then(function () {
          closeSheet(); toast('已拒绝'); return refresh();
        }).catch(function (er) { toast(er.message); });
      };
    });
    $$('[data-pair-cancel]').forEach(function (b) {
      b.onclick = function (e) {
        e.stopPropagation();
        api('/api/pair/cancel', { id: b.dataset.pairCancel }).then(function () {
          closeSheet(); toast('已撤回'); return refresh();
        }).catch(function (er) { toast(er.message); });
      };
    });
  }

  function openAddWatchSheet() {
    var h = ['<div class="sheet-title">添加视频链接</div>',
      '<input class="input" id="wUrl" placeholder="https://…">',
      '<div class="sheet-actions"><button class="btn ghost" id="wCancel">取消</button>' +
      '<button class="btn" id="wSave">添加</button></div>'];
    openSheet(h.join(''));
    $('#wCancel').onclick = closeSheet;
    $('#wSave').onclick = function () {
      var u = $('#wUrl').value.trim();
      if (!/^https?:\/\//.test(u)) { toast('http:// 或 https:// 开头'); return; }
      api('/api/ui/watch', { url: u }).then(function () {
        closeSheet(); refresh();
      }).catch(function (e) { toast(e.message); });
    };
  }

  function openNasSheet() {
    var h = ['<div class="sheet-title">NAS 音乐库</div>',
      '<div class="small muted" style="margin:2px 2px 10px">填 HTTP 目录地址，后端会把里面的音频抓成曲目</div>',
      '<input class="input" id="nasUrl" value="' + esc(S.nas_url || '') + '" placeholder="http://192.168.1.10:5000/music/">',
      '<div class="sheet-actions"><button class="btn ghost" id="nasCancel">取消</button>' +
      '<button class="btn" id="nasSave">保存</button></div>'];
    openSheet(h.join(''));
    $('#nasCancel').onclick = closeSheet;
    $('#nasSave').onclick = function () {
      var u = $('#nasUrl').value.trim();
      api('/api/ui/nas', { url: u }).then(function (d) {
        closeSheet(); toast(d.tracks ? '抓到 ' + d.tracks + ' 首' : '已保存'); refresh();
      }).catch(function (e) { toast(e.message); });
    };
  }

  function openAddTrackSheet() {
    var h = ['<div class="sheet-title">添加曲目</div>',
      '<input class="input" id="tTitle" placeholder="歌名">',
      '<input class="input" id="tArtist" placeholder="歌手" style="margin-top:8px">',
      '<input class="input" id="tUrl" placeholder="音频地址 https://…mp3" style="margin-top:8px">',
      '<div class="sheet-actions"><button class="btn ghost" id="tCancel">取消</button>' +
      '<button class="btn" id="tSave">添加</button></div>'];
    openSheet(h.join(''));
    $('#tCancel').onclick = closeSheet;
    $('#tSave').onclick = function () {
      var t = $('#tTitle').value.trim(), a = $('#tArtist').value.trim(), u = $('#tUrl').value.trim();
      if (!t || !/^https?:\/\//.test(u)) { toast('歌名和地址要填'); return; }
      var list = S.tracks.slice();
      list.push({ title: t, artist: a, url: u, duration: 0 });
      saveTracks(list); closeSheet();
    };
  }

  function openAppearanceSheet() {
    var h = [];
    h.push('<div class="sheet-title">外观</div>');
    h.push('<div class="small muted" style="margin:2px 2px 8px">玻璃质感</div>');
    h.push('<div class="opt-row" id="glassRow">');
    [['soft', '柔和'], ['natural', '自然'], ['real', '真实']].forEach(function (g) {
      h.push('<button class="opt ' + ((localStorage.getItem(LS.glass) || 'natural') === g[0] ? 'on' : '') +
        '" data-g="' + g[0] + '">' + g[1] + '</button>');
    });
    h.push('</div>');
    h.push('<div class="small muted" style="margin:16px 2px 8px">显示模式</div>');
    h.push('<div class="opt-row" id="themeRow">');
    [['follow', '跟随系统'], ['light', '浅色'], ['dark', '深色']].forEach(function (t) {
      h.push('<button class="opt ' + ((localStorage.getItem(LS.theme) || 'follow') === t[0] ? 'on' : '') +
        '" data-t="' + t[0] + '">' + t[1] + '</button>');
    });
    h.push('</div>');
    h.push('<div class="small muted" style="margin:16px 2px 8px">自定义背景</div>');
    h.push('<div class="row" style="gap:8px"><button class="btn ghost sm" id="bgPick">选一张照片</button>' +
      '<button class="btn ghost sm" id="bgClear">恢复默认</button></div>');
    h.push('<div class="sheet-actions"><button class="btn" id="apClose">完成</button></div>');
    openSheet(h.join(''));

    $$('#glassRow .opt').forEach(function (b) {
      b.onclick = function () {
        localStorage.setItem(LS.glass, b.dataset.g);
        $$('#glassRow .opt').forEach(function (x) { x.classList.toggle('on', x === b); });
        applyAppearance();
        if (S) renderMe();
        pushCloudSettings();
      };
    });
    $$('#themeRow .opt').forEach(function (b) {
      b.onclick = function () {
        localStorage.setItem(LS.theme, b.dataset.t);
        $$('#themeRow .opt').forEach(function (x) { x.classList.toggle('on', x === b); });
        applyAppearance();
        if (S) renderMe();
        pushCloudSettings();
      };
    });
    $('#bgPick').onclick = function () {
      pickImages(1, false).then(function (list) {
        if (!list.length) return;
        compressDataUrl(list[0], 1280, 0.78).then(function (d) {
          localStorage.setItem(LS.bg, d);
          applyAppearance();
          toast('背景已换');
          pushCloudSettings();
        });
      });
    };
    $('#bgClear').onclick = function () {
      localStorage.removeItem(LS.bg);
      applyAppearance();
      toast('已恢复默认背景');
      pushCloudSettings();
    };
    $('#apClose').onclick = closeSheet;
  }

  function openPrefsSheet() {
    var p = S.prefs || {};
    var h = ['<div class="sheet-title">提醒</div>'];
    h.push('<div class="switch-row"><div class="switch-main"><div class="switch-t">每日提醒</div>' +
      '<div class="switch-d">每天提醒看一眼</div></div>' +
      '<span class="switch ' + (p.daily_remind ? 'on' : '') + '" data-p="daily_remind"><i></i></span></div>');
    h.push('<div class="switch-row"><div class="switch-main"><div class="switch-t">纪念日提醒</div>' +
      '<div class="switch-d">重要的日子提前说</div></div>' +
      '<span class="switch ' + (p.anniversary_remind ? 'on' : '') + '" data-p="anniversary_remind"><i></i></span></div>');
    var nOK = false;
    try { nOK = !!(N && has('hasNotify') && N.hasNotify()); } catch (e) { nOK = false; }
    var canN = !!(N && has('hasNotify'));
    h.push('<div class="switch-row" id="prNotify"><div class="switch-main"><div class="switch-t">系统通知</div>' +
      '<div class="switch-d">' + (canN
        ? (nOK ? '已允许，TA 的留言和配对邀请会进通知栏' : '没允许，点一下去开启')
        : '网页版没有通知栏，装 APK 才能用') + '</div></div>' +
      '<span class="switch ' + (nOK ? 'on' : '') + '"><i></i></span></div>');
    h.push('<div class="sheet-actions"><button class="btn" id="prClose">完成</button></div>');
    openSheet(h.join(''));
    $$('[data-p]').forEach(function (sw) {
      sw.onclick = function () {
        var on = !sw.classList.contains('on');
        sw.classList.toggle('on', on);
        var patch = {};
        patch[sw.dataset.p] = on;
        api('/api/ui/prefs', { prefs: JSON.stringify(patch) })
          .then(function (d) { S.prefs = d; })
          .catch(function (e) { toast(e.message); });
      };
    });
    var pn = $('#prNotify');
    if (pn && canN) {
      pn.onclick = function () {
        try {
          if (N.hasNotify && N.hasNotify()) { toast('系统通知已经开着了'); return; }
          N.askNotifyPerm();
          setTimeout(function () {
            var ok2 = false;
            try { ok2 = N.hasNotify() && N.hasNotify(); } catch (e) {}
            var sw = pn.querySelector('.switch');
            if (sw) sw.classList.toggle('on', !!ok2);
            if (ok2) toast('通知已开启');
          }, 900);
        } catch (e) { toast('这台设备开不了通知'); }
      };
    }
    $('#prClose').onclick = function () { closeSheet(); if (S) renderMe(); };
  }

  function openAboutSheet() {
    var h = [];
    h.push('<div class="sheet-title">关于</div>');
    h.push('<div class="glass" style="padding:16px">');
    h.push('<div class="small muted">与安时册 EONEST</div>');
    h.push('<div style="font-weight:650;margin-top:2px">版本 ' + APP_VER + '</div>');
    h.push('<div class="small muted" style="margin-top:10px">连接状态</div>');
    h.push('<div><span class="badge ok">已连接</span></div>');
    h.push('<div class="small muted" style="margin-top:10px">线路</div>');
    h.push('<div style="font-weight:600">' +
      (BASE_LIST.length > 1 ? '主线路 + ' + (BASE_LIST.length - 1) + ' 条备用，自动切换'
                            : '直连') + '</div>');
    h.push('</div>');
    h.push('<div class="sheet-actions"><button class="btn" id="abClose">关闭</button></div>');
    openSheet(h.join(''));
    $('#abClose').onclick = closeSheet;
  }

  /* ---------------- 选图 / 拍照 ---------------- */
  var pickSeq = 0;

  /* 相册索引：id/name/date/w/h/bucket/thumb，按时间倒序，最多 200 张 */
  function mediaItems() {
    if (!has('listPhotos')) return [];
    var raw = '[]';
    try { raw = N.listPhotos(200); } catch (e) { raw = '[]'; }
    try { return JSON.parse(raw || '[]') || []; } catch (e) { return []; }
  }
  /* full=整个相册；partial=安卓 14 只允许了部分照片；none=没权限 */
  function mediaStateStr() {
    if (!has('storageState')) return 'full';
    try { return String(N.storageState() || 'full'); } catch (e) { return 'full'; }
  }

  function pickImages(max, useCameraFirst) {
    return new Promise(function (resolve) {
      if (!has('listPhotos')) {
        // 浏览器兜底：普通 file input
        var inp = document.createElement('input');
        inp.type = 'file';
        inp.accept = 'image/*';
        inp.multiple = max > 1;
        inp.style.display = 'none';
        document.body.appendChild(inp);
        inp.onchange = function () {
          var files = Array.prototype.slice.call(inp.files || []);
          document.body.removeChild(inp);
          if (!files.length) { resolve([]); return; }
          Promise.all(files.slice(0, max).map(function (f) {
            return compressFile(f, 1280, 0.8);
          })).then(function (list) { resolve(list.filter(Boolean)); });
        };
        inp.click();
        return;
      }
      var items = mediaItems();
      var reopen = $('#sheetMask').classList.contains('on');

      /* 整页选图：不再弹小窗，直接进「选择照片」页 */
      SUB.pick = {
        items: items, sel: {}, max: max, resolve: resolve, empty: !items.length,
        reopen: reopen,                       // 从弹层进来的，选完要回去
        state: mediaStateStr(), bucket: ''
      };
      openSub('picker');
    });
  }

  function leavePicker(out) {
    var P = SUB.pick || {};
    var done = P.resolve;
    var reopen = P.reopen;
    SUB.pick = null;
    closeSub();
    if (typeof done === 'function') done(out || []);
    if (reopen) $('#sheetMask').classList.add('on');   // 回到上一步的弹层
  }

  /* 整页「选择照片」：按系统文件夹分类，选完回上一步 */
  /* ---------------- 应用使用（Android UsageStats） ---------------- */
  function usageNative() {
    try { return (window.EonestNative && EonestNative.usageStats) ? EonestNative : null; }
    catch (e) { return null; }
  }

  function fmtDur(ms) {
    var m = Math.round((ms || 0) / 60000);
    if (m < 60) return m + ' 分钟';
    return Math.floor(m / 60) + ' 小时 ' + (m % 60 ? (m % 60) + ' 分' : '');
  }

  function renderUsagePage(el) {
    var body = '<div class="usage-wrap">' +
      '<div class="usage-tip">这里只有你和 TA 能看到；数据只留今天，换天自动清掉。</div>' +
      '<div id="usageBox" class="usage-box"><div class="usage-empty">读取中…</div></div>' +
      '</div>';
    el.innerHTML = subShell('应用使用', '看看 TA 今天在玩什么', body);
    el.querySelector('[data-sub-back]').onclick = closeSub;
    var n = usageNative();
    if (!n) {
      el.querySelector('#usageBox').innerHTML =
        '<div class="usage-empty">网页版读不到手机应用使用</div>';
      return;
    }
    var allowed = false;
    try { allowed = !!n.hasUsageAccess(); } catch (e) { allowed = false; }
    if (!allowed) {
      el.querySelector('#usageBox').innerHTML =
        '<div class="usage-empty">还没开「使用情况访问」权限' +
        '<div class="usage-sub">开了才能读到各应用的使用时长</div>' +
        '<button class="btn sm" id="usageGo">去开启</button></div>';
      el.querySelector('#usageGo').onclick = function () {
        try { n.openUsageAccess(); } catch (e) { toast('打不开设置'); }
      };
      return;
    }
    syncUsage(el, n, true);
    document.addEventListener('visibilitychange', function back() {
      if (SUB.id !== 'usage') { document.removeEventListener('visibilitychange', back); return; }
      var ok2 = false;
      try { ok2 = !!n.hasUsageAccess(); } catch (e) {}
      if (ok2 && el.querySelector('#usageGo')) { document.removeEventListener('visibilitychange', back); renderUsagePage(el); }
    });
  }

  function syncUsage(el, n, report) {
    var box = el.querySelector('#usageBox');
    var raw = '';
    try { raw = n.usageStats(1); } catch (e) { raw = ''; }
    var data = null;
    try { data = JSON.parse(raw); } catch (e) { data = null; }
    if (!data || !data.ok) { box.innerHTML = '<div class="usage-empty">暂时读不到，稍后再试</div>'; return; }
    var items = data.items || [];
    if (report) api('/api/ui/usage', { day: data.day, items: JSON.stringify(items) }).catch(function () {});
    api('/api/ui/usage?day=' + encodeURIComponent(data.day), null, 'GET').then(function (d) {
      paintUsage(box, d, data.day);
    }).catch(function (e) { box.innerHTML = '<div class="usage-empty">' + esc(e.message) + '</div>'; });
  }

  function paintUsage(box, d, day) {
    var mine = d.mine || [], ta = d.ta || [];
    var max = 1;
    mine.concat(ta).forEach(function (x) { if (x.ms > max) max = x.ms; });
    function col(title, list, who, emptyText) {
      var h = ['<div class="usage-col"><div class="usage-col-t">' + title + '</div>'];
      if (!list.length) {
        h.push('<div class="usage-none">' + esc(emptyText) + '</div>');
      } else {
        list.slice(0, 20).forEach(function (x, i) {
          h.push('<div class="usage-row">' +
            '<div class="usage-name">' + esc(x.label || x.pkg) + '</div>' +
            '<div class="usage-bar"><i style="width:' + Math.max(3, Math.round(x.ms / max * 100)) + '%"></i></div>' +
            '<div class="usage-dur">' + fmtDur(x.ms) + '</div></div>');
        });
      }
      h.push('</div>');
      return h.join('');
    }
    var h = '<div class="usage-day">' + esc(day) + ' 的使用情况</div><div class="usage-grid">';
    h += col('我', mine, 'me', '今天还没有记录');
    h += col('TA', ta, 'ta', d.paired ? 'TA 今天还没上报，让 TA 打开一次应用' : '还没配对');
    h += '</div>';
    box.innerHTML = h;
  }

  /* ---------------- 意见反馈 ---------------- */
  var FB_KINDS = ['问题反馈', '功能建议', '内容/体验', '其他'];
  function renderFeedbackPage(el) {
    var kinds = FB_KINDS.map(function (k, i) {
      return '<button class="fb-kind' + (i === 0 ? ' on' : '') + '" data-kind="' + k + '">' + k + '</button>';
    }).join('');
    var body = '<div class="fb-wrap">' +
      '<div class="fb-tip">写清楚在哪一步出的问题，最好带上手机型号；我们都会看。</div>' +
      '<div class="fb-kinds">' + kinds + '</div>' +
      '<textarea class="input fb-text" id="fbText" rows="6" maxlength="1000" ' +
      'placeholder="想说的话…（至少 5 个字）"></textarea>' +
      '<input class="input" id="fbContact" maxlength="60" placeholder="联系方式（选填，方便回你）">' +
      '<div class="fb-actions"><button class="btn wide" id="fbSend">提交反馈</button></div>' +
      '<div class="fb-hint">提交后，我们的回复会出现在下面；一天最多 5 条。</div>' +
      '<div id="fbMine" style="margin-top:18px"></div>' +
      '</div>';
    el.innerHTML = subShell('意见反馈', '你的每一句我们都会看', body);
    var kind = FB_KINDS[0];
    var kb = el.querySelectorAll('.fb-kind');
    for (var i = 0; i < kb.length; i++) {
      kb[i].onclick = function () {
        var all = el.querySelectorAll('.fb-kind');
        for (var j = 0; j < all.length; j++) all[j].classList.remove('on');
        this.classList.add('on');
        kind = this.dataset.kind;
      };
    }
    el.querySelector('[data-sub-back]').onclick = closeSub;
    loadMyFeedback(el);
    el.querySelector('#fbSend').onclick = function () {
      var txt = (el.querySelector('#fbText').value || '').trim();
      if (txt.length < 5) { toast('再多写几个字吧（至少 5 个字）'); return; }
      var btn = this;
      btn.disabled = true;
      api('/api/ui/feedback', {
        kind: kind, content: txt, contact: (el.querySelector('#fbContact').value || '').trim()
      }).then(function () {
        toast('收到了，谢谢你');
        btn.disabled = false;
        el.querySelector('#fbText').value = '';
        el.querySelector('#fbContact').value = '';
        loadMyFeedback(el);
      }).catch(function (e) {
        btn.disabled = false;
        toast(e.message);
      });
    };
  }

  function loadMyFeedback(el) {
    var box = el.querySelector('#fbMine');
    if (!box) return;
    api('/api/ui/feedback/mine', null, 'GET').then(function (list) {
      if (!list || !list.length) { box.innerHTML = ''; return; }
      var h = ['<div class="fb-mine-t">我的反馈</div>'];
      list.slice(0, 10).forEach(function (f) {
        h.push('<div class="fb-mine-item">' +
          '<div class="fb-mine-top"><span class="fb-mine-kind">' + esc(f.kind || '反馈') + '</span>' +
          '<span class="fb-mine-st ' + (f.reply ? 'done' : '') + '">' +
          (f.reply ? '已回复' : '待回复') + '</span></div>' +
          '<div class="fb-mine-txt">' + esc(f.content || '') + '</div>' +
          (f.reply ? '<div class="fb-mine-reply">官方回复：' + esc(f.reply) + '</div>' : '') +
          '</div>');
      });
      box.innerHTML = h.join('');
    }).catch(function () { box.innerHTML = ''; });
  }

  function renderPickerPage(el) {
    var P = SUB.pick;
    if (!P) { el.innerHTML = ''; return; }
    /* 1.3.13 防止上一次的横向滚动位置残留，把页面顶到右边去 */
    el.scrollLeft = 0;

    var st = P.state || 'full';
    var tip = '';
    if (st === 'partial') {
      tip = '<div class="pick-tip">现在只看到你选的那几张 · ' +
        '<b data-pick-all>允许查看全部照片</b></div>';
    } else if (st === 'none') {
      tip = '<div class="pick-tip">相册权限还没开 · <b data-pick-all>去允许</b></div>';
    }

    if (!P.items.length) {
      el.innerHTML = subShell('选择照片', '按文件夹分好类', tip +
        '<div class="pick-empty">相册里没有照片。<br>如果手机里明明有，点上面的「允许查看全部照片」。</div>', '');
      el.querySelector('[data-sub-back]').onclick = function () { leavePicker([]); };
      var ask0 = el.querySelector('[data-pick-all]');
      if (ask0) ask0.onclick = function () { if (has('requestFullMedia')) N.requestFullMedia(); };
      return;
    }

    /* 按系统相册文件夹归类：截图 / 相机 / 下载 / 微信 … */
    var buckets = {}, order = [];
    P.items.forEach(function (it) {
      var b = it.bucket || '其他';
      if (!buckets[b]) { buckets[b] = 0; order.push(b); }
      buckets[b]++;
    });
    order.sort(function (a, b) { return buckets[b] - buckets[a]; });
    var cur = P.bucket || '';
    var vis = cur ? P.items.filter(function (it) { return (it.bucket || '其他') === cur; })
                  : P.items;

    var tabs = '<button class="pick-tab' + (cur ? '' : ' on') + '" data-bk="">全部' +
      '<span>' + P.items.length + '</span></button>';
    order.forEach(function (b) {
      tabs += '<button class="pick-tab' + (cur === b ? ' on' : '') + '" data-bk="' + esc(b) + '">' +
        esc(b) + '<span>' + buckets[b] + '</span></button>';
    });

    var grid = '';
    vis.forEach(function (it) {
      var i = P.items.indexOf(it);
      grid += '<div class="pick-cell' + (P.sel[i] ? ' on' : '') + '" data-pi="' + i + '">' +
        '<span class="pick-ph"></span><img alt="" data-thumb="' + i + '"></div>';
    });

    var body = '<div class="pick-page">' + tip +
      '<div class="pick-tabs">' + tabs + '</div>' +
      '<div class="pick-grid">' + grid + '</div></div>' +
      '<div class="pick-bar">' +
      '<button class="btn ghost" id="pkCancel">取消</button>' +
      '<button class="btn" id="pkOk">用这些（0）</button></div>';

    el.innerHTML = subShell('选择照片',
      '最多 ' + P.max + ' 张 · ' + (cur ? esc(cur) : '按文件夹分好类'), body, '');
    el.querySelector('[data-sub-back]').onclick = function () { leavePicker([]); };

    /* 1.3.13 顶栏加一层底，照片滚上来不会和标题糊在一起 */
    var hd = el.querySelector('.sub-head');
    if (hd) hd.classList.add('pick-head');

    var okBtn = el.querySelector('#pkOk');
    var cnt = function () { return Object.keys(P.sel).length; };
    var paint = function () { okBtn.textContent = '用这些（' + cnt() + '）'; };
    paint();

    /* 缩略图逐张塞，避免超长 HTML 把 WebView 卡住 */
    vis.forEach(function (it) {
      var i = P.items.indexOf(it);
      var cell = el.querySelector('.pick-cell[data-pi="' + i + '"]');
      var img = cell && cell.querySelector('img');
      if (!img || !it.thumb) return;
      img.onload = function () { img.classList.add('ok'); };
      img.onerror = function () { img.style.display = 'none'; };
      img.src = it.thumb;
    });

    $$('.pick-cell', el).forEach(function (cell) {
      cell.onclick = function () {
        var i = cell.dataset.pi;
        if (P.sel[i]) { delete P.sel[i]; cell.classList.remove('on'); }
        else {
          if (cnt() >= P.max) { toast('最多 ' + P.max + ' 张'); return; }
          P.sel[i] = P.items[Number(i)];
          cell.classList.add('on');
        }
        paint();
      };
    });

    /* 切换文件夹：选中状态保留，只换网格 */
    $$('.pick-tab', el).forEach(function (tb) {
      tb.onclick = function () {
        P.bucket = tb.dataset.bk || '';
        renderPickerPage(el);
      };
    });

    var ask = el.querySelector('[data-pick-all]');
    if (ask) ask.onclick = function () {
      if (has('requestFullMedia')) { toast('在弹出的系统窗口里选「允许全部」'); N.requestFullMedia(); }
    };

    el.querySelector('#pkCancel').onclick = function () { leavePicker([]); };

    okBtn.onclick = function () {
      if (okBtn.disabled) return;
      var ids = Object.keys(P.sel);
      if (!ids.length) { toast('先选一张'); return; }
      okBtn.textContent = '读取中…';
      okBtn.disabled = true;
      var out = [];
      (function step(k) {
        if (k >= ids.length) { leavePicker(out); return; }
        var it = P.sel[ids[k]];
        var data = '';
        try { data = N.readPhoto(it.id, 1600); } catch (e) { data = ''; }
        if (!data || data.indexOf('data:') !== 0) { step(k + 1); return; }
        compressDataUrl(data, 1280, 0.8).then(function (d) {
          if (d) out.push(d);
          step(k + 1);
        });
      })(0);
    };
  }

  function takePhoto() {
    return new Promise(function (resolve) {
      if (!has('takePhoto')) {
        // 浏览器兜底：文件选择里的拍照
        var inp = document.createElement('input');
        inp.type = 'file'; inp.accept = 'image/*'; inp.capture = 'environment';
        inp.onchange = function () {
          if (!inp.files || !inp.files[0]) { resolve(''); return; }
          compressFile(inp.files[0], 1280, 0.8).then(resolve);
        };
        inp.click();
        return;
      }
      pickSeq++;
      window.__cameraCb = resolve;
      try { N.takePhoto(); }
      catch (e) { window.__cameraCb = null; resolve(''); }
    });
  }

  // 外壳拍完照回调
  window.EonestPhoto = function (data) {
    var cb = window.__cameraCb;
    window.__cameraCb = null;
    if (typeof cb === 'function') {
      if (data && data.indexOf('data:') === 0) {
        compressDataUrl(data, 1280, 0.8).then(cb);
      } else { cb(''); }
    }
  };
  // 权限被拒时外壳回调
  window.EonestPermission = function (what) {
    toast(what === 'camera' ? '没有相机权限' : (what === 'storage' ? '没有相册权限' : '没有定位权限'));
  };
  // 相册权限级别变化（用户在系统弹窗里选了「允许全部照片/允许部分」）
  window.EonestStorage = function (state) {
    if (!SUB.pick) return;
    SUB.pick.state = String(state || 'full');
    SUB.pick.items = mediaItems();
    SUB.pick.bucket = '';
    if (!SUB.pick.items.length) SUB.pick.empty = true;
    toast(SUB.pick.state === 'partial' ? '已允许部分照片，可以再点一次允许全部' : '相册已全部允许');
    renderSub();
  };

  /* ---------------- 相册上传 ---------------- */
  var ALB = { media: [] };

  function openAlbumUploadSheet() {
    ALB.media = [];
    var h = ['<div class="sheet-title">上传照片</div>'];
    h.push('<div class="small muted" style="margin:0 2px 8px">最多 9 张，只有你们俩能看</div>');
    h.push('<textarea class="input" id="albNote" rows="2" maxlength="200" placeholder="给这组照片写句话（可留空）"></textarea>');
    h.push('<div class="rec-thumbs" id="albThumbs"></div>');
    h.push('<div class="row" style="gap:8px;margin-top:10px">' +
      '<button class="btn ghost sm" id="albCam">拍照</button>' +
      '<button class="btn ghost sm" id="albPick">从相册选</button></div>');
    h.push('<div class="sheet-actions"><button class="btn ghost" id="albCancel">取消</button>' +
      '<button class="btn" id="albSave">上传</button></div>');
    openSheet(h.join(''));

    function renderThumbs() {
      var box = $('#albThumbs');
      if (!box) return;
      box.innerHTML = ALB.media.map(function (m, i) {
        return '<div class="rec-thumb"><img src="' + m + '"><button data-ai="' + i + '">×</button></div>';
      }).join('');
      $$('[data-ai]', box).forEach(function (b) {
        b.onclick = function () { ALB.media.splice(Number(b.dataset.ai), 1); renderThumbs(); };
      });
    }

    $('#albCam').onclick = function () {
      takePhoto().then(function (d) {
        if (!d) { toast('没有拍到照片'); return; }
        if (ALB.media.length >= 9) { toast('最多 9 张'); return; }
        ALB.media.push(d); renderThumbs();
      });
    };
    $('#albPick').onclick = function () {
      pickImages(9 - ALB.media.length, false).then(function (list) {
        list.forEach(function (d) { if (ALB.media.length < 9) ALB.media.push(d); });
        renderThumbs();
      });
    };
    $('#albCancel').onclick = closeSheet;
    $('#albSave').onclick = function () {
      if (!ALB.media.length) { toast('先选照片'); return; }
      var btn = $('#albSave');
      setBusy(btn, true, '上传中');
      apiJson('/api/ui/album', { note: ($('#albNote') || {}).value || '', media: ALB.media })
        .then(function (d) {
          closeSheet();
          toast('已上传 ' + ((d && d.count) || ALB.media.length) + ' 张');
          return refresh();
        })
        .catch(function (e) { setBusy(btn, false); toast(e.message); });
    };
  }

  /* ---------------- 记录 ---------------- */
  var REC = { media: [] };

  function openRecordSheet(onDone) {
    REC.media = [];
    var h = ['<div class="sheet-title">写一条笔记</div>'];
    h.push('<textarea class="input" id="recText" rows="3" maxlength="500" placeholder="今天想记下什么"></textarea>');
    h.push('<div class="rec-thumbs" id="recThumbs"></div>');
    h.push('<div class="row" style="gap:8px;margin-top:10px">' +
      '<button class="btn ghost sm" id="recCam">拍照</button>' +
      '<button class="btn ghost sm" id="recPick">从相册选</button></div>');
    h.push('<div class="sheet-actions"><button class="btn ghost" id="recCancel">取消</button>' +
      '<button class="btn" id="recSave">保存</button></div>');
    openSheet(h.join(''));

    function renderThumbs() {
      var box = $('#recThumbs');
      box.innerHTML = REC.media.map(function (m, i) {
        return '<div class="rec-thumb"><img src="' + m + '"><button data-ri="' + i + '">×</button></div>';
      }).join('');
      $$('[data-ri]', box).forEach(function (b) {
        b.onclick = function () {
          REC.media.splice(Number(b.dataset.ri), 1);
          renderThumbs();
        };
      });
    }

    $('#recCam').onclick = function () {
      takePhoto().then(function (d) {
        if (!d) { toast('没有拍到照片'); return; }
        if (REC.media.length >= 9) { toast('最多 9 张'); return; }
        REC.media.push(d); renderThumbs();
      });
    };
    $('#recPick').onclick = function () {
      pickImages(9 - REC.media.length, false).then(function (list) {
        list.forEach(function (d) { if (REC.media.length < 9) REC.media.push(d); });
        renderThumbs();
      });
    };
    $('#recCancel').onclick = closeSheet;
    $('#recSave').onclick = function () {
      var txt = $('#recText').value.trim();
      if (!txt && !REC.media.length) { toast('写点什么或选张图'); return; }
      var btn = $('#recSave');
      setBusy(btn, true);
      apiJson('/api/ui/record', { content: txt, media: REC.media })
        .then(function () {
          closeSheet();
          toast('已保存');
          return refresh().then(function () { if (onDone) onDone(); });
        })
        .catch(function (e) { setBusy(btn, false); toast(e.message); });
    };
  }

  /* ---------------- 事件绑定 ---------------- */
  $('#fab').addEventListener('click', openRecordSheet);
  $$('.tab').forEach(function (t) {
    t.addEventListener('click', function () {
      closeSheet();
      closeSub();
      UI.tab = t.dataset.tab;
      writeHash();
      renderAll();
      if (UI.tab === 'location') setTimeout(drawMap, 50);
    });
  });
  $$('.auth-tabs button').forEach(function (b) {
    b.addEventListener('click', function () { setAuthMode(b.dataset.mode); });
  });
  $('#authSwitch').addEventListener('click', function () {
    setAuthMode(AUTH_MODE === 'login' ? 'register' : 'login');
  });
  $('#sendCodeBtn').addEventListener('click', sendCode);
  $('#authForm').addEventListener('submit', submitAuth);

  window.addEventListener('resize', function () {
    if (UI.tab === 'location') drawMap();
  });
  document.addEventListener('visibilitychange', function () {
    if (!S) return;
    if (document.hidden) {
      stopTick();
      if (GEO.native && has('stopLocation')) { try { N.stopLocation(); } catch (e) {} GEO.native = false; }
    } else {
      if (S.location && S.location.share) startGeo();
      pollPartner();
      pollPairOnce();
      if (UI.playing && !audio.paused) startTick();
    }
  });

  /* ---------------- 入口 ---------------- */
  pinvLoad();
  applyAppearance();
  if (window.matchMedia) {
    var mq = window.matchMedia('(prefers-color-scheme: dark)');
    var onChange = function () {
      if ((localStorage.getItem(LS.theme) || 'follow') === 'follow') applyAppearance();
    };
    if (mq.addEventListener) mq.addEventListener('change', onChange);
    else if (mq.addListener) mq.addListener(onChange);
  }

  if (!BASE) {
    // 没配过服务器：先让填地址，填完 reload 再走正常流程
    $('#boot').classList.add('hide');
    serverSetup();
  } else if (TOKEN) boot();
  else {
    showAuth();
    // 未登录也要知道后台开没开邮箱验证
    api('/api/app/config', null, 'GET').then(function (c) {
      AUTH_CFG = c || {};
      setAuthMode(AUTH_MODE);
    }).catch(function () {});
  }

  /* ---------------- 系统返回键：App 内逐级返回 ---------------- */
  window.EonestBack = function () {
    try {
      var pinv = document.getElementById('pinv');
      if (pinv) {
        pinv.classList.remove('on');
        setTimeout(function () { if (pinv.parentNode) pinv.parentNode.removeChild(pinv); }, 220);
        return 'handled';
      }
      var nm = $('#noticeModal');
      if (nm && nm.classList.contains('on')) {
        nm.classList.remove('on'); nm.innerHTML = ''; return 'handled';
      }
      var vw = $('#viewer');
      if (vw && vw.classList.contains('on')) {
        vw.classList.remove('on'); $('#viewerStage').innerHTML = ''; return 'handled';
      }
      if ($('#sheetMask').classList.contains('on')) { closeSheet(); return 'handled'; }
      if (SUB.id) {
        if (SUB.id === 'picker') leavePicker([]); else closeSub();
        return 'handled';
      }
      if (UI.tab && UI.tab !== 'home') {
        UI.tab = 'home'; writeHash(); renderAll();
        return 'handled';
      }
      return 'exit';
    } catch (e) { return 'exit'; }
  };

  // 暴露极少量调试入口，方便真机排查
  window.__eonest = { refresh: refresh, state: function () { return S; }, base: BASE,
    mapInfo: function () { return { zoom: MAP.zoom, center: MAP.center }; } };
})();
