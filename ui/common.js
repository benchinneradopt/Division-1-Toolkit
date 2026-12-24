// Shared by all Division Toolkit apps: app switcher, inbox, sending, list files, setup prompt.
var $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
var esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
var fmt = n => (n ?? 0).toLocaleString();
var fmtBytes = n => n >= 1073741824 ? (n / 1073741824).toFixed(2) + ' GB' : n >= 1048576 ? (n / 1048576).toFixed(1) + ' MB' : n >= 1024 ? (n / 1024).toFixed(1) + ' KB' : n + ' B';
var api = async function (path, body) {
  const r = await fetch(path, body ? {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)} : {});
  const t = r.headers.get('content-type') || '';
  const d = t.includes('json') ? await r.json() : await r.text();
  if (!r.ok) throw new Error(d.error || d);
  return d;
};

var DT = {
  app: null, apps: [], inbox: [], seen: new Set(), handlers: {},
  icons: {toolkit: '▣', textures: '▧', audio: '♪', maps: '⌗'},

  toast(msg, bad) {
    let box = $('.dt-toasts');
    if (!box) { box = document.createElement('div'); box.className = 'dt-toasts'; document.body.append(box); }
    const t = document.createElement('div'); t.className = 'dt-toast' + (bad ? ' bad' : ''); t.textContent = msg; box.append(t);
    setTimeout(() => t.remove(), bad ? 6000 : 3500);
  },

  // mount the app switcher + inbox button into `el` (a header element)
  async mount(appId, el, opts = {}) {
    DT.app = appId; DT.opts = opts;
    const bar = document.createElement('div'); bar.className = 'dt-bar'; el.append(bar); DT.bar = bar;
    const drawer = document.createElement('div'); drawer.className = 'dt-drawer';
    drawer.innerHTML = `<div class="hd"><b>Inbox</b><span class="muted" style="font-size:12px">lists sent from the other apps</span>
      <span style="margin-left:auto"></span><button class="dt-small" id="dtImport">Import list…</button><button class="dt-small" id="dtClear">Clear</button><button class="dt-small" id="dtClose">✕</button></div>
      <div class="bd" id="dtInboxBody"></div><input type="file" id="dtFile" accept=".json" style="display:none">`;
    document.body.append(drawer); DT.drawer = drawer;
    $('#dtClose', drawer).onclick = () => drawer.classList.remove('open');
    $('#dtClear', drawer).onclick = async () => { await api('/api/inbox/clear', {}); DT.poll(); };
    $('#dtImport', drawer).onclick = () => $('#dtFile', drawer).click();
    $('#dtFile', drawer).onchange = async e => {
      const f = e.target.files[0]; if (!f) return;
      try { await api('/api/import', {list: JSON.parse(await f.text())}); DT.toast('List imported'); DT.poll(); }
      catch (x) { DT.toast('Could not import: ' + x.message, true); }
      e.target.value = '';
    };
    await DT.refreshApps();
    setInterval(DT.refreshApps, 5000);
    setInterval(DT.poll, 2500); DT.poll();
    if (opts.needsGame !== false) DT.checkSetup();
    if (location.pathname === '/' || location.pathname === '/index.html') DT.loadInjections(appId);
  },

  // scripts that plugins add to this tool (plugin.json "inject")
  async loadInjections(appId) {
    let list = [];
    try { list = await api('/api/pluginmgr/inject?app=' + encodeURIComponent(appId)); } catch (e) { return; }
    for (const x of list) {
      const s = document.createElement('script'); s.src = x.url; s.dataset.plugin = x.plugin;
      s.onerror = () => DT.toast('Plugin ' + x.plugin + ': could not load ' + x.url, true);
      document.body.append(s);
    }
    DT.injected = list;
  },

  embedded: /DivisionToolkitApp\//.test(navigator.userAgent),

  async refreshApps() {
    try { DT.apps = await api('/api/apps'); } catch (e) { return; }
    const bar = DT.bar;
    const tk = DT.apps.find(a => a.id === 'toolkit');
    bar.innerHTML = (tk && tk.running && !tk.gui ? `<button class="dt-app-btn${location.pathname === '/launcher' ? ' self' : ''}" id="dtHome" title="Launcher">⌂</button>` : '') + DT.apps.map(a => `<button class="dt-app-btn${a.self ? ' self' : ''}" data-app="${a.id}" title="${a.self ? 'This app' : a.running ? 'Running - click to switch to it' : 'Click to start it'}"><span class="dot${a.running ? ' on' : ''}"></span>${DT.icons[a.id] || ''} ${esc(a.title)}</button>`).join('') +
      `<button class="dt-app-btn" id="dtModels" title="Model Viewer: weapons and wearables in 3D">◆ Models</button>` +
      `<button class="dt-app-btn" id="dtWork" title="Mod Workshop: make and edit plugins, API reference, game data map, ideas">🛠 Workshop</button>` +
      `<button class="dt-app-btn dt-inbox-btn" id="dtInboxBtn">Inbox${DT.inbox.length ? `<span class="dt-badge">${DT.inbox.length}</span>` : ''}</button>`;
    if (DT.embedded) {
      document.body.classList.add('dt-embedded');
      // inside the Division Toolkit app the sidebar switches tools; keep only the Inbox here
      $$('.dt-app-btn:not(.dt-inbox-btn)', bar).forEach(b => b.style.display = 'none');
    }
    $$('.dt-app-btn[data-app]', bar).forEach(b => b.onclick = () => DT.openApp(b.dataset.app));
    if (location.pathname === '/workshop') $('#dtWork', bar).classList.add('self');
    $('#dtWork', bar).onclick = () => { if (location.pathname !== '/workshop') DT.openPage('workshop', '/workshop'); };
    if (location.pathname === '/models') $('#dtModels', bar).classList.add('self');
    $('#dtModels', bar).onclick = () => { if (location.pathname !== '/models') DT.openPage('models', '/models', 'textures'); };
    if ($('#dtHome', bar)) $('#dtHome', bar).onclick = () => { if (location.pathname !== '/launcher') window.open(tk.url + 'launcher', 'dt_launcher'); };
    $('#dtInboxBtn', bar).onclick = () => { DT.drawer.classList.toggle('open'); DT.renderInbox(); };
  },

  async openApp(id) {
    if (id === DT.app) { if (location.pathname === '/launcher') window.open('/', 'dt_' + id); return; }
    const a = DT.apps.find(x => x.id === id);
    try {
      const r = await api('/api/launch', {app: id});
      if (r.opened) setTimeout(DT.refreshApps, 400);
      else if (r.url) { window.open(r.url, 'dt_' + id); setTimeout(DT.refreshApps, 400); }
      else { DT.toast(`Starting ${a.title}… it opens in its own window and browser tab.`); setTimeout(DT.refreshApps, 2500); }
    } catch (e) { DT.toast(e.message, true); }
  },

  async send(to, message) {
    try {
      const r = await api('/api/send', {to, message});
      DT.toast(r.delivered === 'live' ? `Sent to ${r.to} - check its Inbox.` : `${r.to} is not running. Saved to its mailbox; it will show up there next time it starts.`);
      return r;
    } catch (e) { DT.toast('Could not send: ' + e.message, true); }
  },

  exportList(message, filename) {
    const data = {format: 'dtlist', version: 1, created: new Date().toISOString(), message: Object.assign({from: DT.app}, message)};
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([JSON.stringify(data, null, 1)], {type: 'application/json'}));
    a.download = (filename || 'division-list') + '.dtlist.json'; a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  },

  async poll() {
    let list;
    try { list = await api('/api/inbox'); } catch (e) { return; }
    const fresh = list.filter(m => !DT.seen.has(m.id));
    fresh.forEach(m => DT.seen.add(m.id));
    DT.inbox = list;
    const btn = $('#dtInboxBtn');
    if (btn) btn.innerHTML = 'Inbox' + (list.length ? `<span class="dt-badge">${list.length}</span>` : '');
    if (fresh.length && DT.loaded) fresh.forEach(m => DT.toast(`New in Inbox from ${DT.title(m.from)}: ${DT.summary(m)}`));
    DT.loaded = true;
    if (DT.drawer.classList.contains('open')) DT.renderInbox();
  },

  title(id) { return id === 'file' ? 'a list file' : (DT.apps.find(a => a.id === id) || {}).title || id; },
  summary(m) {
    if (m.kind === 'files') return `${fmt((m.names || []).length)} file${(m.names || []).length === 1 ? '' : 's'}${m.archive && m.archive !== 'main' ? ' from map tile ' + m.archive.replace('streaming:', '') : ''}`;
    if (m.kind === 'search') return `search "${m.query}"`;
    if (m.kind === 'open') return m.name;
    return m.note || m.kind;
  },

  renderInbox() {
    const body = $('#dtInboxBody');
    if (!DT.inbox.length) { body.innerHTML = '<p class="muted">Nothing here yet. Use "Send to …" in another app.</p>'; return; }
    body.innerHTML = '';
    [...DT.inbox].reverse().forEach(m => {
      const d = document.createElement('div'); d.className = 'dt-msg';
      const names = m.names || [];
      d.innerHTML = `<div class="t">from ${esc(DT.title(m.from))} · ${m.time ? new Date(m.time * 1000).toLocaleTimeString() : ''}</div>
        <div><b>${esc(DT.summary(m))}</b></div>${m.note ? `<div class="muted">${esc(m.note)}</div>` : ''}
        ${names.length ? `<ul>${names.slice(0, 40).map(n => `<li>${esc(n)}</li>`).join('')}${names.length > 40 ? `<li>… ${fmt(names.length - 40)} more</li>` : ''}</ul>` : ''}
        <div class="acts"></div>`;
      const acts = $('.acts', d);
      const actions = (DT.handlers.actions ? DT.handlers.actions(m) : []);
      actions.push(['Export list…', () => DT.exportList(m, 'from-' + m.from)]);
      actions.push(['Remove', async () => { await api('/api/inbox/clear', {ids: [m.id]}); DT.poll(); }]);
      actions.forEach(([label, fn, main], i) => {
        const b = document.createElement('button'); b.className = 'dt-small' + (main ? ' main' : ''); b.textContent = label;
        b.onclick = async () => { try { await fn(); } catch (e) { DT.toast(e.message, true); } };
        acts.append(b);
      });
      body.append(d);
    });
  },

  async addToProject(kind, item) {
    try { const pr = await api('/api/project/add', {kind, item}); DT.toast(`Added to project "${pr.name}"`); return pr; }
    catch (e) { DT.toast('Could not add: ' + e.message, true); }
  },

  // open a toolkit page (e.g. a plugin) in its own window when the launcher window is used, else a tab
  async openPage(key, path, app) {
    try { const r = await api('/api/openwindow', {key, path, app: app || 'toolkit'}); if (!r.opened) window.open(r.url, 'dt_' + key); }
    catch (e) {
      const a = app && DT.apps.find(x => x.id === app);
      window.open(a && a.url ? a.url.replace(/\/$/, '') + path : path, 'dt_' + key);
    }
  },

  // context menu helper: items = [[label, fn], ...]
  menu(ev, items) {
    ev.preventDefault();
    $$('.dt-menu').forEach(x => x.remove());
    const m = document.createElement('div'); m.className = 'dt-menu';
    items.forEach(([label, fn]) => { const i = document.createElement('div'); i.textContent = label; i.onclick = () => { m.remove(); fn(); }; m.append(i); });
    document.body.append(m);
    m.style.left = Math.min(ev.clientX, innerWidth - 230) + 'px'; m.style.top = Math.min(ev.clientY, innerHeight - m.offsetHeight - 10) + 'px';
    setTimeout(() => document.addEventListener('click', () => m.remove(), {once: true}), 0);
  },

  async checkSetup() {
    const s = await api('/api/settings');
    DT.settings = s;
    if (s.game) return s;
    let o = $('.dt-setup');
    if (!o) {
      o = document.createElement('div'); o.className = 'dt-setup';
      o.innerHTML = `<div class="box"><h2 style="margin:0 0 6px;font-size:17px">Where is The Division installed?</h2>
        <p class="muted" style="margin:0 0 8px">Pick the folder that contains <span class="mono">rogue</span>. All four apps share this setting, so you only do it once. The folder is only ever read.</p>
        <input type="text" id="dtGame" placeholder="D:\\Games\\SteamLibrary\\steamapps\\common\\Tom Clancy's The Division">
        <div class="row" style="justify-content:flex-end;gap:8px;margin-top:6px"><span id="dtSetupMsg" class="muted" style="margin-right:auto"></span><button class="btn" id="dtSave">Save</button></div></div>`;
      document.body.append(o);
      $('#dtGame', o).value = s.suggested || '';
      $('#dtSave', o).onclick = async () => {
        try { await api('/api/settings', {game: $('#dtGame', o).value}); o.classList.remove('open'); location.reload(); }
        catch (e) { $('#dtSetupMsg', o).innerHTML = '<span class="pill bad">error</span> ' + esc(e.message); }
      };
    }
    o.classList.add('open');
    return s;
  },
};

// ---- page language: Ukrainian or Russian when the app is set to it. Text, placeholders and tooltips that
// match an English line in dtcore/i18n_pages.py exactly are swapped; anything else stays in English.
(function () {
  let D = null, PAT = [];
  const ATTR = ['placeholder', 'title'];
  const one = s => {
    const k = s.trim(); if (!k) return null;
    const v = D[k]; if (v) return s.replace(k, v);
    for (const [rx, to] of PAT) { const m = k.match(rx); if (m) return s.replace(k, to.replace('{n}', m[1])); }
    return null;
  };
  function node(n) {
    if (n.nodeType === 3) { const v = one(n.nodeValue); if (v !== null) n.nodeValue = v; return; }
    if (n.nodeType !== 1 || n.tagName === 'SCRIPT' || n.tagName === 'STYLE') return;
    ATTR.forEach(a => { const s = n.getAttribute(a); if (s) { const v = one(s); if (v !== null) n.setAttribute(a, v); } });
    if (n.tagName === 'INPUT' && (n.type === 'button' || n.type === 'submit') && n.value) { const v = one(n.value); if (v !== null) n.value = v; }
    for (let c = n.firstChild; c; c = c.nextSibling) node(c);
  }
  function start() {
    fetch('/api/i18n').then(r => r.json()).then(d => {
      if (!d || !d.lang || d.lang === 'en' || !d.strings) return;
      D = d.strings; document.documentElement.lang = d.lang;
      PAT = Object.keys(D).filter(k => k.includes('{n}')).map(k => [new RegExp('^' + k.replace(/[.*+?^$()|[\]\\]/g, '\\$&').replace('{n}', '([\\d][\\d,. ]*)') + '$'), D[k]]);
      node(document.body);
      const t = document.title.split(' - '); if (D[t[0]]) document.title = D[t[0]] + (t[1] ? ' - ' + t[1] : '');
      new MutationObserver(ms => ms.forEach(m => {
        if (m.type === 'characterData') node(m.target);
        else if (m.type === 'attributes') node(m.target);
        else m.addedNodes.forEach(node);
      })).observe(document.body, {subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ATTR});
    }).catch(() => {});
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
})();
