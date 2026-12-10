const ACCOUNTS_KEY = 'scp_accounts_v1';
const BOTS_KEY = 'scp_bots_v1';
const TRADES_KEY = 'scp_trades_v1';
const DELETED_KEY = 'scp_deleted_v1';
const BLOCKED_LOG_KEY = 'scp_blockedlog_v1';
const WORKER_SESSION_KEY = 'scp_worker_session_v1';
const WORKER_NOTES_KEY = 'scp_worker_notes_v1';
const ADMIN_SESSION_KEY = 'scp_admin_session_v1';
const API_BASE_URL = '/api';
const BACKEND_API = 'http://localhost:8082';

// SCP Control Panel — app.js v44 (несколько администраторов панели:
// вход через бэкенд, admin/admin — главный админ; выдать/отозвать админку
// может только главный. Сессия админа живёт на сервере: отзыв доступа
// срабатывает сразу — при обновлении страницы (F5) или в течение ~15с
// панель сама выходит на экран входа).

const ICONS = {
  cookie: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M11.496 2c.324-.016.558.292.529.615a4 4 0 0 0 4.235 4.368.713.713 0 0 1 .758.757 4 4 0 0 0 4.366 4.237c.323-.03.63.204.614.527a10 10 0 0 1-2.915 6.566A1 1 0 1 1 4.93 4.918 10 10 0 0 1 11.496 2"/><path d="M11 17h.01"/><path d="M12 12h.01"/><path d="M16 16h.01"/><path d="M16 3h.01"/><path d="M21 4h.01"/><path d="M21 8h.01"/><path d="M7 14h.01"/><path d="M9 8h.01"/></svg>',
  planet: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="5.5"/><path d="M20.8 7.6c1.5 1 2.2 2 1.9 2.9-.5 1.7-4.7 2.2-10.4 1.4C6.6 11.1 2.8 9.3 3.3 7.6c.3-.9 1.4-1.4 3-1.7"/><path d="M5.6 6.2C4.7 5.4 4.3 4.7 4.5 4c.5-1.4 4.6-1.5 9.5-.4 3.4.8 6 2 6.6 3"/></svg>',
  copyId: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="4" width="16" height="16" rx="2.5"/><path d="M8 9.5h8M8 12.5h5M8 15.5h8"/></svg>',
  copy: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><rect x="8" y="8" width="12" height="12" rx="2.5"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/></svg>',
  refresh: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8"/><path d="M21 3v5h-5"/><path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16"/><path d="M8 16H3v5"/></svg>',
  trash: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M10 11v6"/><path d="M14 11v6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6"/><path d="M3 6h18"/><path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/></svg>',
  key: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><circle cx="7.5" cy="15.5" r="4.5"/><path d="M10.7 12.3L20.5 2.5"/><path d="M15.5 7.5l3 3"/><path d="M13 10l2 2"/></svg>',
  download: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="M7 10l5 5 5-5"/><path d="M12 15V3"/></svg>'
};

const PANEL_VERSION = 25;
const PANEL_STARTED_AT = Date.now();

const backend = {
  listAccounts: () => fetch(`${API_BASE_URL}/accounts`),
  updateAccount: (id, payload) => fetch(`${API_BASE_URL}/accounts/${encodeURIComponent(id)}`, {method:'PATCH', headers:{'Content-Type':'application/json'}, body:JSON.stringify(payload)}),
  deleteAccount: id => fetch(`${API_BASE_URL}/accounts/${encodeURIComponent(id)}`, {method:'DELETE'}),
  inventory: id => fetch(`${API_BASE_URL}/accounts/${encodeURIComponent(id)}/inventory`)
};

let accounts = [];
let bots = [];
let trades = [];
let workers = [];          // работники теперь живут на бэкенде (data/workers.json)
let deletedSteamIds = [];
let editingId = null;
let _monitorCfgTimer = null;
let defaultMinDep = 0; // глобальный «мин деп по умолчанию» с бэкенда (v29)
// v30: мин деп уезжает на бэкенд мгновенно при вводе — событие input с
// коротким дебаунсом, Enter/blur сразу; 60-секундный цикл больше не нужен
// для доставки изменений (остался фоновым страховщиком).
const MIN_DEP_INPUT_DEBOUNCE_MS = 500;
const _minDepTimers = new Map();    // accountId -> таймер дебаунса
const _minDepLastPush = new Map();  // accountId -> { v, t } — защита от дублей
let _defaultMinDepTimer = null;
let _defaultMinDepLastPush = null;  // { v, t }

// ── Режим работника (v33) ────────────────────────────────────────────
// Работник входит своим логином/паролем (выдаёт админ во вкладке
// «Работники»), видит вкладки «Steam Главная», «Действия» и «Трейды»,
// и только аккаунты, закреплённые за ним через запрос закрепления.
let workerSession = null;  // { name, login, token }
let workerAccounts = [];   // закреплённые аккаунты работника (с бэкенда)
let _workerPanelTimer = null;
let _workerStatusTimer = null;
let _workerStatusBusy = false;
// v34: трейды работника — с бэкенда, только по закреплённым аккаунтам
let workerTrades = [];
let _workerTradesTimer = null;
let _tradesPushTimer = null;   // дебаунс пуша журнала трейдов на бэкенд
// v35: мин деп в таблице работника (только свои закреплённые аккаунты)
let workerDefaultMinDep = 0;   // глобальный дефолт с бэкенда — для подсказки в поле
const _wMinDepTimers = new Map();    // steamId -> таймер дебаунса
const _wMinDepLastPush = new Map(); // steamId -> { v, t } — защита от дублей

const $ = id => document.getElementById(id);

async function api(path, opts = {}) {
  const s = getAdminSession() || getWorkerSession();
  if (!s?.token) { logout(); throw new Error('no session'); }
  const headers = {
    'Content-Type': 'application/json',
    'Authorization': `Bearer ${s.token}`,
    ...(opts.headers || {})
  };
  const res = await fetch(`${BACKEND_API}${path}`, { ...opts, headers });
  if (res.status === 401) { logout(); throw new Error('unauthorized'); }
  return res;
}

// ── Администраторы панели (v44) ─────────────────────────────────────
// Сессия админа живёт на сервере (токен из /admin/login): sessionStorage
// хранит её только для восстановления после F5, а панель регулярно
// проверяет токен через /admin/me — отзыв доступа главным админом
// сразу выкидывает из панели.
let adminSession = null;  // { name, login, role, token }

function getAdminSession() {
  if (adminSession) return adminSession;
  try { adminSession = JSON.parse(sessionStorage.getItem(ADMIN_SESSION_KEY) || 'null'); } catch { adminSession = null; }
  return adminSession;
}
function setAdminSession(s) {
  adminSession = s;
  if (s) sessionStorage.setItem(ADMIN_SESSION_KEY, JSON.stringify(s));
  else sessionStorage.removeItem(ADMIN_SESSION_KEY);
}
function isAdmin() { return !!getAdminSession(); }
// главный админ — единственный, кто может выдавать и отзывать админку
function isMainAdmin() { const s = getAdminSession(); return !!s && s.role === 'main'; }

async function validateAdminSession() {
  const s = getAdminSession(); if (!s) return;
  try {
    const res = await fetch(`${BACKEND_API}/admin/me?token=${encodeURIComponent(s.token)}`);
    if (res.status === 401) {
      // доступ отозван (или сессию убила смена пароля) — выходим сразу
      setAdminSession(null);
      toast('Доступ отозван администратором', { type: 'error' });
      logout();
    }
  } catch (e) {} // временный сбой сети — проверим в следующий раз
}

function getWorkerSession() {
  if (workerSession) return workerSession;
  try { workerSession = JSON.parse(sessionStorage.getItem(WORKER_SESSION_KEY) || 'null'); } catch { workerSession = null; }
  return workerSession;
}
function setWorkerSession(s) {
  workerSession = s;
  if (s) sessionStorage.setItem(WORKER_SESSION_KEY, JSON.stringify(s));
  else sessionStorage.removeItem(WORKER_SESSION_KEY);
}
function isWorkerAuthed() { return !!getWorkerSession(); }
function isAuthed() { return isAdmin() || isWorkerAuthed(); }

async function pushMonitorConfig() {
  if (!isAdmin()) return; // конфиг монитора пушит только панель админа
  try {
    const cleanAccounts = (accounts || []).map(a => ({
      id: a.id,
      steamId: a.steamId,
      nick: a.nick || '',
      cookies: a.cookies || null,
      tradeUrl: a.tradeUrl || '',
      minDep: Number(a.minDep || 0)
    }));
    const cleanBots = (bots || [])
        .filter(b => b && b.status === 'ready' && b.steamId && b.cookies)
        .map(b => ({
          id: b.id,
          login: b.login || '',
          steamId: b.steamId,
          cookies: b.cookies
        }));

    await fetch(`${BACKEND_API}/monitor/config`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ accounts: cleanAccounts, bots: cleanBots })
    });
  } catch (e) {}
}

function scheduleMonitorConfigPush() {
  if (_monitorCfgTimer) clearTimeout(_monitorCfgTimer);
  _monitorCfgTimer = setTimeout(() => {
    _monitorCfgTimer = null;
    pushMonitorConfig();
  }, 250);
}

// v33: реестр «всех аккаунтов панели админа» — по нему бэкенд проверяет
// запросы закрепления от работников (есть такой аккаунт на панели или нет).
let _panelAccTimer = null;
function schedulePanelAccountsPush() {
  if (!isAdmin()) return;
  if (_panelAccTimer) clearTimeout(_panelAccTimer);
  _panelAccTimer = setTimeout(() => {
    _panelAccTimer = null;
    pushPanelAccounts();
  }, 400);
}
function pushPanelAccounts() {
  if (!isAdmin()) return;
  try {
    const list = (accounts || [])
        .filter(a => a && a.steamId && /^\d{17}$/.test(String(a.steamId)))
        .map(a => ({ steamId: String(a.steamId), nick: a.nick || '', avatar: a.avatar || '', loginDate: a.loginDate || '' }));
    fetch(`${BACKEND_API}/panel/accounts`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ accounts: list })
    }).catch(() => {});
  } catch (e) {}
}

function applyRoleUI() {
  const admin = isAdmin();
  // работнику доступны «Steam Главная», «Действия» и «Трейды» (v34)
  document.querySelectorAll('.sidebar .nav[data-page]').forEach(b => {
    const p = b.dataset.page;
    if (p === 'bots' || p === 'workers') b.style.display = admin ? '' : 'none';
  });
  const clearBtn = $('clearTradesBtn');
  if (clearBtn) clearBtn.style.display = admin ? '' : 'none'; // журнал трейдов чистит только админ
  const homeLabel = document.querySelector('.sidebar .nav[data-page="home"] .label');
  if (homeLabel) homeLabel.textContent = admin ? 'Главная' : 'Steam Главная';
  const adminCard = $('adminActionsCard'); if (adminCard) adminCard.style.display = admin ? '' : 'none';
  const workerCard = $('workerActionsCard'); if (workerCard) workerCard.style.display = admin ? 'none' : '';
  // v44: управлять администраторами (выдавать/отзывать админку) может
  // только главный админ — карточка остальным админам не показывается
  const adminsCard = $('adminsCard');
  if (adminsCard) adminsCard.style.display = (admin && isMainAdmin()) ? '' : 'none';
}

function showApp() {
  $('loginScreen').style.display = 'none';
  $('app').style.display = 'flex';
  applyRoleUI();
  if (isAdmin()) {
    validateAdminSession(); // v44: если доступ отозван — сразу на экран входа
    loadData();
    finalizeExpiredPreparing(false); // пока панель была закрыта, трейд-бан мог закончиться
    syncBotUsedStatus(); // v41: боты с принятым обменом — «использованные»
    render(); renderTrades(); renderBots(); refreshWorkers();
    if (isMainAdmin()) refreshAdmins(); // v44: карточка «Администраторы»
    syncMinDepAndPush(); pushPanelAccounts();
    pushTradesToBackend(); // v34: журнал трейдов на бэкенде — для вкладки «Трейды» работника
  } else {
    startWorkerMode();
  }
}

function showLogin() {
  $('app').style.display = 'none';
  $('loginScreen').style.display = 'flex';
  $('loginError').textContent = '';
  $('loginUser').value = '';
  $('loginPass').value = '';
}

let _loginInflight = false; // защита от двойного срабатывания (onclick + addEventListener)
async function attemptLogin() {
  if (_loginInflight) return;
  _loginInflight = true;
  try {
    const u = ($('loginUser').value || '').trim();
    const p = ($('loginPass').value || '').trim();
    if (!u || !p) { $('loginError').textContent = 'Введите логин и пароль'; return; }
    $('loginError').textContent = '';
    // v44: вход идёт через бэкенд — сначала администратор (главный или
    // выданный), затем работник. Локальной проверки пароля больше нет:
    // сессия админа живёт на сервере и может быть отозвана в любой момент
    try {
      const res = await fetch(`${BACKEND_API}/admin/login`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ login: u, pass: p }) });
      const data = await res.json().catch(() => null);
      if (data && data.success) {
        setWorkerSession(null);
        setAdminSession({ name: data.name, login: data.login, role: data.role, token: data.token });
        showApp(); return;
      }
      // логин найден, но доступ отозван — таким логином работника быть не может
      if (data && /отозван/i.test(String(data.error || ''))) {
        $('loginError').textContent = data.error; return;
      }
    } catch (e) {
      $('loginError').textContent = 'Сервер недоступен — проверьте соединение'; return;
    }
    // не админ — пробуем вход работника (логин/пароль выдаёт админ)
    try {
      const res = await fetch(`${BACKEND_API}/worker/login`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ login: u, pass: p }) });
      const data = await res.json().catch(() => null);
      if (data && data.success) {
        setAdminSession(null);
        setWorkerSession({ name: data.name, login: data.login, token: data.token });
        showApp();
      } else {
        $('loginError').textContent = (data && data.error) || 'Неверный логин или пароль';
      }
    } catch (e) {
      $('loginError').textContent = 'Сервер недоступен — проверьте соединение';
    }
  } finally {
    _loginInflight = false;
  }
}

function logout() {
  if (isAdmin()) {
    // v44: завершаем серверную сессию админа, а не только локальный флаг
    const s = getAdminSession();
    if (s && s.token) fetch(`${BACKEND_API}/admin/logout`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ token: s.token }) }).catch(() => {});
    setAdminSession(null);
  }
  else { setWorkerSession(null); stopWorkerLoops(); }
  showLogin();
}

function loadData() {
  try { accounts = JSON.parse(localStorage.getItem(ACCOUNTS_KEY) || '[]'); } catch { accounts = []; }
  try { bots = JSON.parse(localStorage.getItem(BOTS_KEY) || '[]'); } catch { bots = []; }
  try { trades = JSON.parse(localStorage.getItem(TRADES_KEY) || '[]'); } catch { trades = []; }
  try { deletedSteamIds = JSON.parse(localStorage.getItem(DELETED_KEY) || '[]'); } catch { deletedSteamIds = []; }
  try {
    for (const p of JSON.parse(localStorage.getItem(BLOCKED_LOG_KEY) || '[]')) {
      if (Array.isArray(p) && p[0]) tradeBlockedLog.set(String(p[0]), String(p[1] || ''));
    }
  } catch {}
  let migrated = false;
  const uid = () => (crypto.randomUUID ? crypto.randomUUID() : 't' + Date.now() + Math.random().toString(36).slice(2));
  for (const t of trades) {
    if (t && typeof t === 'object' && !t.id) { t.id = uid(); migrated = true; }
  }
  if (migrated) persistTrades();
}

function persistAccounts() {
  const safe = accounts.map(a => ({
    id: a.id, steamId: a.steamId, nick: a.nick || '', note: a.note || '',
    minDep: Number(a.minDep || 0), loginDate: a.loginDate || '', valid: a.valid || 'invalid',
    online: a.online || 'offline', game: a.game || null, balance: Number(a.balance || 0)
  }));
  localStorage.setItem(ACCOUNTS_KEY, JSON.stringify(safe));
  scheduleMonitorConfigPush();
  schedulePanelAccountsPush();
}
function persistBots() {
  localStorage.setItem(BOTS_KEY, JSON.stringify(bots));
  scheduleMonitorConfigPush();
}
function persistTrades() {
  localStorage.setItem(TRADES_KEY, JSON.stringify(trades));
  scheduleTradesPush(); // v34: чтобы работник видел свежие трейды
}
function persistDeleted() { localStorage.setItem(DELETED_KEY, JSON.stringify(deletedSteamIds)); }
function persistBlockedLog() {
  try { localStorage.setItem(BLOCKED_LOG_KEY, JSON.stringify([...tradeBlockedLog].slice(-2000))); } catch {}
}

function escapeHtml(v = '') {
  return String(v).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

(() => {
  const s = document.createElement('style');
  s.textContent = '.iconbtn.spin{animation:scp-rotate 0.9s linear infinite}'
      + '@keyframes scp-rotate{from{transform:rotate(0)}to{transform:rotate(360deg)}}'
      + 'input.min-dep{transition:border-color .25s,box-shadow .25s}'
      + 'input.min-dep.md-saved{border-color:#6ff08f!important;box-shadow:0 0 0 2px rgba(111,240,143,.22)}'
      + 'input.min-dep.md-error{border-color:#e05656!important;box-shadow:0 0 0 2px rgba(224,86,86,.22)}'
      // ── Всплывающие уведомления ──
      + '#toastStack{position:fixed;top:16px;right:16px;z-index:3000;display:flex;flex-direction:column;gap:10px;width:min(340px,calc(100vw - 32px));pointer-events:none;font-family:inherit}'
      + '.scp-toast{position:relative;pointer-events:auto;display:flex;align-items:flex-start;gap:11px;padding:12px 30px 15px 14px;border-radius:12px;background:rgba(26,20,31,.94);border:1px solid #2a2230;box-shadow:0 14px 34px rgba(0,0,0,.5);backdrop-filter:blur(10px);color:#e8d5dc;font-size:12.5px;line-height:1.45;overflow:hidden;transform:translateX(18px);opacity:0;transition:transform .32s cubic-bezier(.2,.9,.3,1.15),opacity .3s}'
      + '.scp-toast.in{transform:translateX(0);opacity:1}'
      + '.scp-toast.out{transform:translateX(18px);opacity:0;transition:transform .28s ease,opacity .22s ease}'
      + '.scp-toast .t-icon{flex:none;width:19px;height:19px;margin-top:1px}'
      + '.scp-toast .t-icon svg{width:100%;height:100%;display:block}'
      + '.scp-toast .t-title{font-size:10.5px;font-weight:700;letter-spacing:.7px;text-transform:uppercase;margin-bottom:3px}'
      + '.scp-toast .t-msg{word-break:break-word}'
      + '.scp-toast .t-close{position:absolute;top:7px;right:8px;width:18px;height:18px;border:0;border-radius:6px;background:transparent;color:#7d7290;font-size:14px;line-height:18px;text-align:center;cursor:pointer;opacity:0;transition:opacity .2s,background .2s;padding:0;font-family:inherit}'
      + '.scp-toast:hover .t-close{opacity:.85}'
      + '.scp-toast .t-close:hover{opacity:1;background:rgba(255,255,255,.08)}'
      + '.scp-toast .t-bar{position:absolute;left:0;bottom:0;height:2px;width:100%;transform-origin:left;background:#9db4f5;animation:scp-tbar linear forwards}'
      + '.scp-toast:hover .t-bar{animation-play-state:paused}'
      + '@keyframes scp-tbar{from{transform:scaleX(1)}to{transform:scaleX(0)}}'
      + '.scp-toast.t-success .t-icon,.scp-toast.t-success .t-title{color:#7ee0a3}'
      + '.scp-toast.t-success .t-bar{background:#7ee0a3}'
      + '.scp-toast.t-error .t-icon,.scp-toast.t-error .t-title{color:#ff8f9c}'
      + '.scp-toast.t-error .t-bar{background:#e05656}'
      + '.scp-toast.t-warning .t-icon,.scp-toast.t-warning .t-title{color:#e8c46f}'
      + '.scp-toast.t-warning .t-bar{background:#e8c46f}'
      + '.scp-toast.t-info .t-icon,.scp-toast.t-info .t-title{color:#9db4f5}'
      + '.scp-toast.t-info .t-bar{background:#9db4f5}'
      + '@media (prefers-reduced-motion: reduce){.scp-toast{transition:opacity .2s;transform:none}.scp-toast .t-bar{display:none}}';
  document.head.appendChild(s);
})();

function flashMinDep(el, ok) {
  if (!el) return;
  el.classList.remove('md-saved', 'md-error');
  el.classList.add(ok ? 'md-saved' : 'md-error');
  clearTimeout(el._mdFlash);
  el._mdFlash = setTimeout(() => el.classList.remove('md-saved', 'md-error'), ok ? 900 : 1800);
}

// ── Всплывающие уведомления ──────────────────────────────────────────
// Стек карточек в правом верхнем углу: иконка, заголовок, сообщение и
// прогресс-бар; плавное появление/скрытие, наведение ставит таймер на
// паузу. Совместимо со старыми вызовами toast(msg) и toast(msg, ms);
// новые вызовы: toast(msg, { type: 'success'|'error'|'warning'|'info',
//                            title: 'Заголовок', ms: 4000 })
const TOAST_ICONS = {
  success: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9.2"/><path d="M8.4 12.4l2.5 2.5 4.7-5.3"/></svg>',
  error: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9.2"/><path d="M12 7.6v5.2"/><path d="M12 16.5h.01"/></svg>',
  warning: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M10.3 3.9L2.9 16.9a2 2 0 0 0 1.7 3h14.8a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9.6v4"/><path d="M12 16.9h.01"/></svg>',
  info: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9.2"/><path d="M12 11.2v4.8"/><path d="M12 7.6h.01"/></svg>'
};

function toast(msg, ms, opts) {
  if (ms && typeof ms === 'object') { opts = ms; ms = opts.ms; }
  opts = opts || {};
  const type = TOAST_ICONS[opts.type] ? opts.type : 'info';
  const dur = Math.max(1200,
      Number(ms) > 0 ? Number(ms)
          : Number(opts.ms) > 0 ? Number(opts.ms)
              : (type === 'error' ? 4500 : 2800));
  let stack = $('toastStack');
  if (!stack) {
    stack = document.createElement('div');
    stack.id = 'toastStack';
    document.body.appendChild(stack);
  }
  while (stack.children.length >= 5) stack.firstElementChild.remove();
  const el = document.createElement('div');
  el.className = 'scp-toast t-' + type;
  el.setAttribute('role', 'status');
  const titleHtml = opts.title ? `<div class="t-title">${escapeHtml(opts.title)}</div>` : '';
  el.innerHTML = `<span class="t-icon">${TOAST_ICONS[type]}</span>`
      + `<div class="t-body">${titleHtml}<div class="t-msg">${escapeHtml(msg)}</div></div>`
      + `<button class="t-close" type="button" aria-label="Закрыть">×</button>`
      + `<span class="t-bar" style="animation-duration:${dur}ms"></span>`;
  stack.appendChild(el);
  requestAnimationFrame(() => requestAnimationFrame(() => el.classList.add('in')));
  const kill = () => {
    if (el._dead) return;
    el._dead = true;
    el.classList.remove('in');
    el.classList.add('out');
    setTimeout(() => el.remove(), 350);
  };
  let remain = dur, started = Date.now(), timer = setTimeout(kill, remain);
  el.querySelector('.t-close').addEventListener('click', () => { clearTimeout(timer); kill(); });
  el.addEventListener('mouseenter', () => { clearTimeout(timer); remain = Math.max(remain - (Date.now() - started), 900); });
  el.addEventListener('mouseleave', () => { started = Date.now(); timer = setTimeout(kill, remain); });
}

function switchPage(page) {
  const admin = isAdmin();
  // работнику доступны вкладки: home, actions и trades (v34)
  if (!admin && page !== 'actions' && page !== 'trades') page = 'home';
  const homeId = admin ? 'homePage' : 'workerHomePage';
  const pages = {home: homeId, trades:'tradesPage', actions:'actionsPage', bots:'botsPage', workers:'workersPage'};
  // прячем ОБЕ «главные» страницы: своя откроется ниже, а чужая
  // (homePage админа при входе работника, вместе с блоком
  // «Мин деп по умолчанию») гарантированно скрывается
  ['homePage', 'workerHomePage', 'tradesPage', 'actionsPage',
    'botsPage', 'workersPage'].forEach(id => {
    const el = $(id); if (el) el.style.display = 'none';
  });
  const target = $(pages[page] || homeId);
  if (target) target.style.display = 'block';
  const titles = { home:'Главная', trades:'Trades', actions:'Действия', bots:'Боты', workers:'Работники' };
  $('pageTitle').textContent = titles[page] || titles.home;
  document.querySelectorAll('.sidebar .nav[data-page]').forEach(b => b.classList.toggle('active', b.dataset.page === page));
  if (admin) {
    if (page === 'trades') { renderTrades(); refreshWorkers(); /* v36: свежие закрепления для колонки «Работник» */ }
    if (page === 'bots') renderBots();
    if (page === 'workers') { refreshWorkers(); if (isMainAdmin()) refreshAdmins(); } // v44: карточка «Администраторы»
  } else {
    if (page === 'home') renderWorkerHome();
    if (page === 'actions') renderWorkerActions();
    if (page === 'trades') renderWorkerTrades();
  }
}

function render() {
  const body = $('rows');
  if (!accounts.length) {
    body.innerHTML = '<tr><td colspan="10" class="empty"><div class="emptyicon">◈</div><strong>Список аккаунтов пуст</strong>Добавьте аккаунт во вкладке «Боты».</td></tr>';
  } else {
    body.innerHTML = accounts.map((a, i) => `<tr>
      <td style="color:#858ba3">${i+1}</td>
      <td><div style="display:flex;align-items:center;gap:10px"><a href="https://steamcommunity.com/profiles/${escapeHtml(a.steamId)}" target="_blank" rel="noopener" title="Открыть профиль Steam" style="display:flex;align-items:center;gap:10px;text-decoration:none;color:inherit;cursor:pointer"><div style="width:32px;height:32px;border-radius:9px;background:#2a1018;overflow:hidden;display:grid;place-items:center;color:#ffc0c8">${a.avatar ? `<img src="${escapeHtml(a.avatar)}" style="width:100%;height:100%;object-fit:cover">` : '◉'}</div><span>${escapeHtml(a.nick || a.login || '—')}</span></a></div></td>
      <td class="steamid">${escapeHtml(a.steamId)}</td>
      <td><button class="balance" onclick="openInventory('${a.id}')">${Number(a.balance || 0).toFixed(2)} $ ↗</button></td>
      <td><span class="status ${a.valid === 'valid' ? 'valid' : 'invalid'}">${a.valid === 'valid' ? '● VALID' : '● NOT VALID'}</span></td>
      <td>${presenceHtml(a)}</td>
      <td class="login-date">${escapeHtml(a.loginDate || '—')}</td>
      <td><input class="min-dep" type="number" data-id="${a.id}" value="${a.minDep || 0}" min="0" placeholder="${defaultMinDep > 0 ? 'по умолч. ' + defaultMinDep : '0'}" title="Мин. количество предметов для переброса. 0 — значение по умолчанию (${defaultMinDep > 0 ? defaultMinDep : 'выкл'}). Сохраняется автоматически при вводе." oninput="onMinDepInput(this,'${a.id}')" onchange="updateMinDep('${a.id}',this.value,this)"></td>
      <td><input class="note" value="${escapeHtml(a.note || '')}" placeholder="Добавить заметку..." onchange="updateNote('${a.id}',this.value)"></td>
      <td><div class="actions"><button class="iconbtn" title="Копировать Steam ID" onclick="copySteamId('${a.id}')">${ICONS.copyId}</button><button class="iconbtn" title="Копировать куки" onclick="copyCookies('${a.id}')">${ICONS.cookie}</button><button class="iconbtn" title="mBrowser" onclick="openMBrowser('${a.id}')">${ICONS.planet}</button><button class="iconbtn" title="Обновить сессию" onclick="refreshSession('${a.id}', this)">${ICONS.refresh}</button><button class="iconbtn danger" title="Удалить" onclick="removeAccount('${a.id}')">${ICONS.trash}</button></div></td>
    </tr>`).join('');
  }
  $('onlineCount').textContent = `Онлайн: ${accounts.filter(a => a.online && a.online !== 'offline').length}`;
  $('accountCount').textContent = `Аккаунтов: ${accounts.length}`;
  $('shownCount').textContent = `Показано ${accounts.length} аккаунтов`;
}

function presenceHtml(a) {
  const st = a.online || 'offline';
  const base = 'display:inline-flex;align-items:center;gap:7px;font-size:11px;font-weight:700;letter-spacing:.4px';
  if (st === 'ingame') {
    const g = a.game ? ` (${escapeHtml(a.game)})` : '';
    return `<span style="${base};color:#6ff08f"><i style="width:7px;height:7px;border-radius:50%;background:#6ff08f;box-shadow:0 0 6px #6ff08f"></i>В ИГРЕ${g}</span>`;
  }
  if (st === 'online') return `<span style="${base};color:#6ff08f"><i style="width:7px;height:7px;border-radius:50%;background:#6ff08f;box-shadow:0 0 6px #6ff08f"></i>ONLINE</span>`;
  if (st === 'away')   return `<span style="${base};color:#e8c46f"><i style="width:7px;height:7px;border-radius:50%;background:#e8c46f;box-shadow:0 0 6px #e8c46f"></i>AWAY</span>`;
  return `<span style="${base};color:#858ba3"><i style="width:7px;height:7px;border-radius:50%;background:#5a5f74"></i>OFFLINE</span>`;
}

function updateNote(id, value) { const a = accounts.find(x => x.id === id); if (a) { a.note = value; persistAccounts(); } }
function _cancelMinDepTimer(id) {
  if (_minDepTimers.has(id)) { clearTimeout(_minDepTimers.get(id)); _minDepTimers.delete(id); }
}

function _minDepInputEl(id) {
  try { return document.querySelector(`#rows input.min-dep[data-id="${id}"]`); } catch { return null; }
}

function onMinDepInput(el, id) {
  // v30: событие input = пользователь печатает значение. Пушим на бэкенд
  // через короткую паузу после последнего нажатия — не ждём blur/Enter
  // и точно не ждём 60-секундного цикла.
  _cancelMinDepTimer(id);
  if (!el) return;
  const raw = String(el.value != null ? el.value : '').trim();
  if (raw === '' || !/^\d+$/.test(raw)) {
    // пусто или недопечатано (стёр, чтобы ввести новое) — не отправляем
    return;
  }
  _minDepTimers.set(id, setTimeout(() => {
    _minDepTimers.delete(id);
    updateMinDep(id, el.value, el);
  }, MIN_DEP_INPUT_DEBOUNCE_MS));
}

async function updateMinDep(id, value, srcEl) {
  _cancelMinDepTimer(id);
  const a = accounts.find(x => x.id === id); if (!a) return;
  a.minDep = Math.max(0, Number(value) || 0);
  persistAccounts();
  const el = srcEl || _minDepInputEl(id);
  if (el && String(el.value).trim() !== '' && Number(el.value) !== a.minDep) el.value = a.minDep;
  const last = _minDepLastPush.get(id);
  if (last && Number(last.v) === Number(a.minDep) && Date.now() - last.t < 2000) {
    return; // то же самое значение только что успешно ушло на бэкенд
  }
  try {
    // v30: мин деп уезжает на бэкенд мгновенно — уже при вводе (input),
    // не только по Enter/blur и без ожидания 60-секундного цикла.
    const res = await fetch(`${BACKEND_API}/monitor/mindep`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ accountId: id, steamId: a.steamId, minDep: a.minDep }) });
    const data = await res.json().catch(() => null);
    if (data && data.success) {
      _minDepLastPush.set(id, { v: Number(data.minDep) || 0, t: Date.now() });
      if (Number(data.minDep) !== Number(a.minDep)) { a.minDep = Number(data.minDep) || 0; persistAccounts(); }
      if (el) { el.classList.remove('md-error'); if (String(el.value).trim() !== '' && Number(el.value) !== a.minDep) el.value = a.minDep; }
      flashMinDep(el, true);
      // сразу подтягиваем реальные значения с бэкенда, не ждём 60с
      syncMinDepFromBackend();
    } else {
      flashMinDep(el, false);
      toast('Мин. депозит не сохранён: аккаунт не найден в мониторе', { type: 'error' });
    }
  } catch (e) {
    flashMinDep(el, false);
    toast('Мин. депозит не сохранён: сервер недоступен', { type: 'error' });
  }
}

function onDefaultMinDepInput(el) {
  if (_defaultMinDepTimer) clearTimeout(_defaultMinDepTimer);
  if (!el) return;
  const raw = String(el.value != null ? el.value : '').trim();
  if (raw === '' || !/^\d+$/.test(raw)) return; // допечатывает — не спамим бэкенд
  _defaultMinDepTimer = setTimeout(() => {
    _defaultMinDepTimer = null;
    updateDefaultMinDep(el.value, el);
  }, MIN_DEP_INPUT_DEBOUNCE_MS);
}

async function updateDefaultMinDep(value, srcEl) {
  if (_defaultMinDepTimer) { clearTimeout(_defaultMinDepTimer); _defaultMinDepTimer = null; }
  const v = Math.max(0, Number(value) || 0);
  defaultMinDep = v;
  const el = srcEl || $('defaultMinDepInput');
  const last = _defaultMinDepLastPush;
  if (last && Number(last.v) === v && Date.now() - last.t < 2000) {
    applyMinDepToDom(); // подсказки «по умолч. N» в таблице обновим и так
    return;
  }
  try {
    // v30: глобальный дефолт тоже уезжает на бэкенд мгновенно при вводе
    const res = await fetch(`${BACKEND_API}/monitor/mindep`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ global: true, minDep: v }) });
    const data = await res.json().catch(() => null);
    if (data && data.success) {
      _defaultMinDepLastPush = { v: Number(data.minDep) || 0, t: Date.now() };
      if (Number(data.minDep) !== v) defaultMinDep = Number(data.minDep) || 0;
      applyMinDepToDom(); // подсказки во всей таблице — сразу
      flashMinDep(el, true);
    } else {
      flashMinDep(el, false);
    }
  } catch (e) {
    flashMinDep(el, false);
  }
}

function applyMinDepToDom() {
  // v30: обновляем значения и подсказки мин депа прямо в DOM, без полного
  // re-render таблицы — фокус и недопечатанный ввод не сбиваются.
  const inputs = document.querySelectorAll('#rows input.min-dep');
  if (inputs.length !== accounts.length) {
    const editing = document.activeElement && document.activeElement.closest && document.activeElement.closest('#rows');
    if (!editing) render(); // структура разошлась с моделью — перерисуем, когда никто не печатает
    return;
  }
  for (const el of inputs) {
    const a = accounts.find(x => x.id === el.dataset.id);
    if (!a) continue;
    if (document.activeElement !== el && String(el.value).trim() !== '' && Number(el.value || 0) !== Number(a.minDep || 0)) el.value = a.minDep || 0;
    const ph = defaultMinDep > 0 ? 'по умолч. ' + defaultMinDep : '0';
    if (el.placeholder !== ph) el.placeholder = ph;
    const tt = `Мин. количество предметов для переброса. 0 — значение по умолчанию (${defaultMinDep > 0 ? defaultMinDep : 'выкл'}). Сохраняется автоматически при вводе.`;
    if (el.title !== tt) el.title = tt;
  }
  const di = $('defaultMinDepInput');
  if (di && document.activeElement !== di && Number(di.value || 0) !== defaultMinDep) di.value = defaultMinDep;
}

async function syncMinDepFromBackend() {
  if (!isAdmin()) return;
  try {
    const res = await fetch(`${BACKEND_API}/monitor/state`);
    const data = await res.json().catch(() => null);
    if (!data || !data.success || !Array.isArray(data.accounts)) return;
    let changed = false;
    const newDef = Math.max(0, Number(data.defaultMinDep) || 0);
    if (newDef !== defaultMinDep) { defaultMinDep = newDef; changed = true; }
    for (const sa of data.accounts) {
      if (!sa || !sa.steamId) continue;
      const a = accounts.find(x => String(x.steamId) === String(sa.steamId)) || accounts.find(x => x.id && x.id === sa.id);
      if (!a) continue;
      const serverDep = Math.max(0, Number(sa.minDep) || 0);
      if (serverDep > 0 && Number(a.minDep || 0) !== serverDep) { a.minDep = serverDep; changed = true; }
    }
    if (changed) persistAccounts();
    applyMinDepToDom(); // v30: in-place, без потери фокуса (раньше был render())
  } catch (e) {}
}

async function syncMinDepAndPush() { await syncMinDepFromBackend(); pushMonitorConfig(); }
function copySteamId(id) { const a = accounts.find(x => x.id === id); if (!a) return; navigator.clipboard?.writeText(a.steamId).then(() => toast('Steam ID скопирован', { type: 'success' })).catch(() => toast('Не удалось скопировать', { type: 'error' })); }

function openEdit(id) {
  const a = accounts.find(x => x.id === id); if (!a) return;
  editingId = id;
  $('editNick').value = a.nick || ''; $('editAvatar').value = a.avatar || ''; $('editBio').value = a.bio || ''; $('editValid').value = a.valid || 'valid'; $('friendId').value = a.friendId || ''; $('blockId').value = a.blockId || ''; $('privacy').value = a.privacy || 'Не задана'; $('editMeta').value = a.meta || '';
  $('editModal').classList.add('show');
}

function saveEdit() {
  const a = accounts.find(x => x.id === editingId); if (!a) return;
  Object.assign(a, { nick: $('editNick').value, avatar: $('editAvatar').value, bio: $('editBio').value, valid: $('editValid').value, friendId: $('friendId').value, blockId: $('blockId').value, privacy: $('privacy').value, meta: $('editMeta').value });
  persistAccounts(); render(); closeModal('editModal'); toast('Изменения сохранены', { type: 'success' });
}

function removeAccount(id) {
  const a = accounts.find(x => x.id === id); if (!a) return;
  if (!confirm(`Удалить аккаунт «${a.nick || a.steamId}»?`)) return;
  if (a.steamId && !deletedSteamIds.includes(a.steamId)) { deletedSteamIds.push(a.steamId); persistDeleted(); }
  accounts = accounts.filter(x => x.id !== id);
  if (typeof stopTradeMonitor === 'function') stopTradeMonitor(id);
  persistAccounts(); render(); toast('Аккаунт удалён', { type: 'success' });
}

const INV_STALE_MS = 30 * 60 * 1000;
const invLoading = new Set();

function money(n) { return '$' + Number(n || 0).toFixed(2); }

function inventoryTotals(games) {
  return (games || []).reduce((t, g) => {
    t.value += Number(g.value || 0);
    t.tradableValue += Number(g.tradableValue || 0);
    t.tradableCount += Number(g.tradableCount || 0);
    t.untradableCount += Number(g.untradableCount || 0);
    return t;
  }, { value: 0, tradableValue: 0, tradableCount: 0, untradableCount: 0 });
}

function applyInventoryData(acc, data) {
  acc.inventory = data.games || [];
  acc.balance = Number((data.total && data.total.value) || 0);
  acc.inventoryUpdatedAt = data.updatedAt || Date.now();
  persistAccounts(); render();
  if (window._invAccountId && window._invAccountId === acc.id) renderInventoryModal(acc);
}

async function fetchInventory(steamid, opts = {}) {
  if (!steamid || steamid === '0' || invLoading.has(steamid)) return null;
  invLoading.add(steamid);
  if (opts.showToast) toast('Загрузка инвентаря: CS2, Dota 2, Rust', { type: 'info' });
  try {
    const res = await fetch(`${BACKEND_API}/inventory`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ steamid, force: !!opts.force }) });
    const data = await res.json().catch(() => ({}));
    if (!data.success) { if (opts.showToast) toast('Инвентарь не загружен: ' + (data.error || `HTTP ${res.status}`), { type: 'error' }); return null; }
    const acc = accounts.find(x => x.steamId === steamid);
    if (acc) applyInventoryData(acc, data);
    if (opts.showToast) toast(`Инвентарь: ${money(data.total.value)} · к обмену ${money(data.total.tradableValue)}`, { type: 'success' });
    return data;
  } catch (e) { if (opts.showToast) toast('Сервер недоступен', { type: 'error' }); return null; }
  finally { invLoading.delete(steamid); }
}

function renderInventoryModal(a) {
  const games = Array.isArray(a.inventory) ? a.inventory : [];
  const hasData = games.length > 0;
  $('inventoryList').innerHTML = hasData ? games.map(g => `
    <div class="gamecard">
      <div>
        <strong>${escapeHtml(g.game)}</strong>
        <small>К обмену: <b style="color:#7ee0a3">${Number(g.tradableCount || 0)}</b> шт · ${money(g.tradableValue)}&nbsp;&nbsp;·&nbsp;&nbsp;Не к обмену: <b style="color:#ffb36b">${Number(g.untradableCount || 0)}</b> шт</small>
        ${Number(g.unpricedCount || 0) > 0 ? `<div style="font-size:11px;color:#e8c46f;margin-top:2px">Без цены в файле: ${Number(g.unpricedCount || 0)} шт (в сумме не учтены)</div>` : ''}
        ${g.error ? `<div style="font-size:11px;color:#ff8f9c;margin-top:2px">${escapeHtml(g.error)}</div>` : ''}
      </div>
      <span class="gamevalue">${money(g.value)}</span>
    </div>`).join('') : '<div class="empty" style="height:100px;padding:28px">Нет данных об инвентаре.</div>';
  const t = inventoryTotals(games);
  $('inventoryTotal').textContent = money(t.value);
  const s = $('invSummary');
  if (s) s.innerHTML = hasData ? `
    <div style="display:flex;justify-content:space-between;font-size:12.5px;color:#b09098"><span>Доступно к обмену</span><b style="color:#7ee0a3">${t.tradableCount} шт · ${money(t.tradableValue)}</b></div>
    <div style="display:flex;justify-content:space-between;font-size:12.5px;color:#b09098"><span>Недоступно к обмену</span><b style="color:#ffb36b">${t.untradableCount} шт</b></div>` : '';
  const upd = $('inventoryUpdated');
  if (upd) upd.textContent = a.inventoryUpdatedAt
      ? 'Цены: локальные файлы · обновлено ' + new Date(a.inventoryUpdatedAt).toLocaleString()
      : 'Цены: локальные файлы · CS2 / Dota 2 / Rust';
}

function openInventory(id) {
  const a = accounts.find(x => x.id === id); if (!a) return;
  window._invAccountId = id;
  $('inventoryTitle').textContent = `Инвентарь · ${a.nick || a.steamId}`;
  renderInventoryModal(a);
  $('inventoryModal').classList.add('show');
  const stale = !a.inventoryUpdatedAt || Date.now() - a.inventoryUpdatedAt > INV_STALE_MS;
  if (!Array.isArray(a.inventory) || !a.inventory.length || stale) {
    fetchInventory(a.steamId, { force: stale, showToast: !a.inventory || !a.inventory.length });
  }
}

function refreshInventoryModal() {
  if (!isAdmin() && window._invWorkerSteamId) {
    // режим работника: инвентарь закреплённого аккаунта
    const wa = workerAccounts.find(x => String(x.steamId) === String(window._invWorkerSteamId));
    if (!wa) return;
    if (!wa.steamId || wa.steamId === '0') { toast('У аккаунта нет Steam ID', { type: 'warning' }); return; }
    wFetchInventory(wa.steamId, { force: true, showToast: true });
    return;
  }
  const a = accounts.find(x => x.id === window._invAccountId); if (!a) return;
  if (!a.steamId || a.steamId === '0') { toast('У аккаунта нет Steam ID', { type: 'warning' }); return; }
  fetchInventory(a.steamId, { force: true, showToast: true });
}

function closeModal(id) { const el = $(id); if (el) el.classList.remove('show'); }

const TRADE_STATUS_CLS = {
  'Завершён': 'completed', 'ACCEPTED': 'completed',
  'Ожидание': 'pending', 'SENT': 'pending',
  'Отменён': 'cancelled', 'CANCELLED': 'cancelled'
};

function fmtItems(t) {
  if (t && t.itemsCount != null) return `${t.itemsCount} шт.`;
  const m = String((t && t.items) || '').match(/\d+/);
  return m ? `${m[0]} шт.` : '—';
}

function renderTrades() {
  const body = $('tradeRows');
  const clearBtn = $('clearTradesBtn');
  // v38: столбец «Действия» есть только у админа — возвращаем его и
  // подсказку столбца «Работник» (если до этого в этом же браузере
  // открывали панель работника)
  const ath = $('tradeActionsTh'); if (ath) ath.style.display = '';
  const bth = $('tradeBotTh'); if (bth) bth.style.display = ''; // v39: «Бот» — тоже только у админа
  const wth = $('tradeWorkerTh'); if (wth) wth.title = 'Если аккаунт закреплён за работником — показывается его ник, иначе «admin»';
  const visibleTrades = trades.filter(t => t && t.status !== 'Заблокирован авто');
  if (clearBtn) clearBtn.disabled = !visibleTrades.length;
  if (!visibleTrades.length) {
    body.innerHTML = '<tr><td colspan="11" class="empty"><div class="emptyicon">⇄</div><strong>Обменов нет</strong>Журнал обменов пуст.</td></tr>';
  } else {
    const list = [...visibleTrades].reverse();
    body.innerHTML = list.map((t, i) => {
      const cls = TRADE_STATUS_CLS[t.status] || '';
      const hint = (t.status === 'SENT' && t.confirmPending)
          ? ' title="бот ещё не подтвердил оффер в мобильном Steam"' : '';
      const shown = fmtItems(t);
      const itemsTitle = (t.items && t.items !== shown)
          ? ` title="${escapeHtml(t.items)}"` : '';
      return `<tr>
      <td style="color:#858ba3">${i+1}</td>
      <td${itemsTitle}>${escapeHtml(shown)}</td>
      <td class="trade-price">${escapeHtml(t.price || '—')}</td>
      <td><span class="trade-status ${cls}"${hint}>${escapeHtml(t.status || '—')}</span></td>
      <td>${escapeHtml(t.game || '—')}</td>
      <td class="steamid">${escapeHtml(t.offerId || '—')}</td>
      <td class="steamid">${escapeHtml(t.steamId || '—')}</td>
      <td title="${workerNameBySteamId(t.steamId) ? 'Аккаунт закреплён за работником — показан его ник' : 'Работник, записанный в журнале'}">${escapeHtml(tradeWorkerName(t))}</td>
      <td>${escapeHtml(t.column2 || '—')}</td>
      <td>${escapeHtml(t.date || '—')}</td>
      <td><div class="actions"><button class="iconbtn danger" title="Удалить лог трейда" onclick="removeTrade('${t.id}')">${ICONS.trash}</button></div></td>
    </tr>`;
    }).join('');
  }
  $('tradeCount').textContent = `Показано ${visibleTrades.length} обменов`;
}

window.addSteamTrade = function(data) {
  if (!data || data.status === 'Заблокирован авто') return;
  const rec = Object.assign({ id: (crypto.randomUUID ? crypto.randomUUID() : 't' + Date.now() + Math.random().toString(36).slice(2)), ts: Date.now() }, data || {});
  trades.push(rec); persistTrades(); renderTrades(); syncBotUsedStatus();
};

function removeTrade(id) {
  const t = trades.find(x => x.id === id); if (!t) return;
  if (!confirm(`Удалить запись журнала ${t.offerId || t.steamId || t.date || ''}?`)) return;
  trades = trades.filter(x => x.id !== id);
  if (t.offerId) offerWatch.delete(String(t.offerId));
  persistTrades(); renderTrades();
  toast('Запись удалена', { type: 'success' });
}

function clearTrades() {
  if (!trades.length) return;
  if (!confirm(`Очистить журнал обменов (${trades.length} записей)? Действие необратимо.`)) return;
  trades = [];
  stopOfferWatch();
  persistTrades(); renderTrades();
  toast('Журнал обменов очищен', { type: 'success' });
}

// ── v34: журнал трейдов на бэкенде (вкладка «Трейды» у работника) ──
// Трейды создаются в браузере админа (localStorage). Чтобы работник
// видел их из своего браузера, панель админа пушит журнал на бэкенд
// (POST /trades/push), а панель работника читает GET /worker/trades —
// бэкенд сам фильтрует: работнику уходят только трейды аккаунтов,
// закреплённых за ним.
function cleanTradeForPush(t) {
  return {
    id: t.id || '',
    ts: t.ts || null,
    items: t.items || '',
    itemsCount: (t.itemsCount != null ? Number(t.itemsCount) : null),
    price: t.price || '',
    status: t.status || '',
    game: t.game || '',
    offerId: t.offerId || '',
    steamId: t.steamId || '',
    // v36: аккаунт закреплён за работником -> в журнале на бэкенде
    // (вкладка «Трейды» у работника) тоже стоит его ник
    column1: workerNameBySteamId(t.steamId) || t.column1 || '',
    column2: t.column2 || '',
    botId: t.botId || null,
    confirmPending: !!t.confirmPending,
    date: t.date || ''
  };
}

function scheduleTradesPush() {
  if (!isAdmin()) return; // журнал на бэкенд пушит только панель админа
  if (_tradesPushTimer) clearTimeout(_tradesPushTimer);
  _tradesPushTimer = setTimeout(() => {
    _tradesPushTimer = null;
    pushTradesToBackend();
  }, 1500);
}

async function pushTradesToBackend() {
  if (!isAdmin()) return;
  try {
    const list = trades.filter(t => t && t.status !== 'Заблокирован авто')
        .slice(-1000).map(cleanTradeForPush);
    await fetch(`${BACKEND_API}/trades/push`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ trades: list })
    });
  } catch (e) {}
}

async function loadWorkerTrades() {
  const s = getWorkerSession();
  if (!s || !s.token) return;
  try {
    const res = await fetch(`${BACKEND_API}/worker/trades?token=${encodeURIComponent(s.token)}`);
    const data = await res.json().catch(() => null);
    if (!data || !data.success || !Array.isArray(data.trades)) return;
    workerTrades = data.trades;
    const pageEl = $('tradesPage');
    if (pageEl && pageEl.style.display !== 'none') renderWorkerTrades();
  } catch (e) {}
}

function renderWorkerTrades() {
  const body = $('tradeRows');
  if (!body) return;
  // v38: у работника столбца «Действия» нет, а «Работник» — всегда
  // сам работник (что бы ни стояло в записи журнала: admin, бот или
  // чужой ник) — это обмены его закреплённых аккаунтов
  const ath = $('tradeActionsTh'); if (ath) ath.style.display = 'none';
  const wth = $('tradeWorkerTh'); if (wth) wth.title = 'Обмены ваших закреплённых аккаунтов — всегда помечаются вашим ником';
  // v39: каким ботом был переброшен оффер работнику не показываем —
  // столбца «Бот» у работника нет (бэкенд и данные о боте не присылает)
  const bth = $('tradeBotTh'); if (bth) bth.style.display = 'none';
  const me = String((getWorkerSession() || {}).name || '').trim();
  const list = workerTrades.filter(t => t && t.status !== 'Заблокирован авто');
  if (!list.length) {
    body.innerHTML = '<tr><td colspan="9" class="empty"><div class="emptyicon">⇄</div><strong>Обменов нет</strong>Здесь появятся обмены по закреплённым аккаунтам.</td></tr>';
  } else {
    const shown = [...list].reverse();
    body.innerHTML = shown.map((t, i) => {
      const cls = TRADE_STATUS_CLS[t.status] || '';
      const hint = (t.status === 'SENT' && t.confirmPending)
          ? ' title="бот ещё не подтвердил оффер в мобильном Steam"' : '';
      const items = fmtItems(t);
      const itemsTitle = (t.items && t.items !== items)
          ? ` title="${escapeHtml(t.items)}"` : '';
      return `<tr>
      <td style="color:#858ba3">${i+1}</td>
      <td${itemsTitle}>${escapeHtml(items)}</td>
      <td class="trade-price">${escapeHtml(t.price || '—')}</td>
      <td><span class="trade-status ${cls}"${hint}>${escapeHtml(t.status || '—')}</span></td>
      <td>${escapeHtml(t.game || '—')}</td>
      <td class="steamid">${escapeHtml(t.offerId || '—')}</td>
      <td class="steamid">${escapeHtml(t.steamId || '—')}</td>
      <td>${escapeHtml(me || t.column1 || '—')}</td>
      <td>${escapeHtml(t.date || '—')}</td>
    </tr>`;
    }).join('');
  }
  $('tradeCount').textContent = `Показано ${list.length} обменов`;
}

function getActionSteamId() { return $('actionSteamId').value.trim() || '76561198094436639'; }
function actionRequestPin() { toast(`Запрос закрепления · ${getActionSteamId()}`, { type: 'info' }); }
function actionCheckOfferSwap() { toast(`Проверка сессии в подмене офферов · ${getActionSteamId()}`, { type: 'info' }); }
function actionCheckAuthorizations() { toast(`Проверка активных авторизаций · ${getActionSteamId()}`, { type: 'info' }); }

// ── Работники (v33: хранятся на бэкенде — логин, пароль, доступ, закрепления) ──
// Столбец «Обменов» считает обмены аккаунтов, закреплённых за работником.
// v36: аккаунт закреплён за работником -> в журнале Trades вместо «admin»
// показывается (и записывается) ник этого работника.
function workerNameBySteamId(sid) {
  const s = String(sid || '').trim();
  if (!s) return '';
  const w = workers.find(x => Array.isArray(x.pinned) && x.pinned.some(p => String(p) === s));
  return w ? String(w.name || '').trim() : '';
}

// эффективный «Работник» трейда: закрепление аккаунта приоритетнее
// старого значения (все трейды писались с column1='admin')
function tradeWorkerName(t) {
  if (!t) return '—';
  return workerNameBySteamId(t.steamId) || String(t.column1 || '').trim() || '—';
}

function workerTradesCount(name) {
  const n = String(name || '').trim().toLowerCase();
  if (!n) return 0;
  return trades.filter(t => t && t.status !== 'Заблокирован авто' && tradeWorkerName(t).toLowerCase() === n).length;
}

function workerContactHtml(w) {
  const c = String(w.contact || '').trim();
  if (!c) return '<span style="color:#6b5a70">—</span>';
  if (/^https?:\/\//i.test(c)) return `<a href="${escapeHtml(c)}" target="_blank" rel="noopener" title="Открыть контакт" style="color:#8fd19e;text-decoration:none">${escapeHtml(c)}</a>`;
  if (c.startsWith('@')) return `<a href="https://t.me/${encodeURIComponent(c.slice(1))}" target="_blank" rel="noopener" title="Написать в Telegram" style="color:#8fd19e;text-decoration:none">${escapeHtml(c)}</a>`;
  return escapeHtml(c);
}

// ── v41: пароль работника — отдельная графа с копированием ──
const _revealedWorkerPass = new Set();
function workerPassHtml(w) {
  const p = String(w.pass || '');
  if (!p) return '<span style="color:#6b5a70">—</span>';
  const shown = _revealedWorkerPass.has(w.id);
  return `<div style="display:flex;gap:6px;align-items:center">
    <code class="steamid" id="wpass-${w.id}" style="cursor:pointer;max-width:130px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${shown ? 'Скрыть пароль' : 'Показать пароль'}" onclick="toggleWorkerPass('${w.id}')">${shown ? escapeHtml(p) : '••••••'}</code>
    <button class="iconbtn" title="Скопировать пароль" onclick="copyWorkerPass('${w.id}')">${ICONS.copy}</button>
  </div>`;
}
function toggleWorkerPass(id) {
  const w = workers.find(x => x.id === id); if (!w || !w.pass) return;
  const show = !_revealedWorkerPass.has(id);
  if (show) _revealedWorkerPass.add(id); else _revealedWorkerPass.delete(id);
  const el = $('wpass-' + id); if (!el) return;
  el.textContent = show ? String(w.pass) : '••••••';
  el.title = show ? 'Скрыть пароль' : 'Показать пароль';
}
function copyWorkerPass(id) {
  const w = workers.find(x => x.id === id); if (!w) return;
  const p = String(w.pass || '');
  if (!p) { toast('У работника нет пароля', { type: 'warning' }); return; }
  copyTextToClipboard(p, `Пароль «${w.login || w.name || ''}» скопирован`);
}

// Копирование в буфер: Clipboard API + фолбэк execCommand (контексты
// без разрешения на clipboard, например http не на localhost)
function copyTextToClipboard(value, okMsg) {
  const done = () => toast(okMsg, { type: 'success' });
  const fail = () => {
    try {
      const ta = document.createElement('textarea');
      ta.value = value;
      ta.style.cssText = 'position:fixed;top:0;left:0;opacity:0;pointer-events:none';
      document.body.appendChild(ta);
      ta.focus(); ta.select();
      const ok = document.execCommand('copy');
      ta.remove();
      if (ok) { done(); return; }
    } catch (e) {}
    toast('Не удалось скопировать', { type: 'error' });
  };
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(value).then(done).catch(fail);
  } else fail();
}

function renderWorkers() {
  const body = $('workerRows');
  if (!body) return;
  if (!workers.length) {
    body.innerHTML = '<tr><td colspan="10" class="empty"><div class="emptyicon">❖</div><strong>Список работников пуст</strong>Добавьте работника в форме выше.</td></tr>';
  } else {
    body.innerHTML = workers.map((w, i) => {
      const cnt = workerTradesCount(w.name);
      const pinned = Array.isArray(w.pinned) ? w.pinned : [];
      const pinList = (w.pinnedAccounts || []).map(p => `${p.nick || p.steamId} (${p.steamId})`).join('\n');
      const pinHtml = pinned.length
          ? `<b style="color:#7ee0a3" title="${escapeHtml(pinList)}">${pinned.length}</b>`
          : '<span style="color:#6b5a70">0</span>';
      const accBtn = w.enabled
          ? `<button class="btn" style="padding:5px 10px;font-size:11px;background:#1d3a2a;color:#9fe8b4" title="Отозвать доступ работника" onclick="toggleWorkerAccess('${w.id}')">Выдан</button>`
          : `<button class="btn" style="padding:5px 10px;font-size:11px" title="Выдать работнику доступ к панели" onclick="toggleWorkerAccess('${w.id}')">Выдать доступ</button>`;
      return `<tr>
      <td style="color:#858ba3">${i+1}</td>
      <td><strong>${escapeHtml(w.name || '—')}</strong></td>
      <td>${workerContactHtml(w)}</td>
      <td title="Логин для входа в панель">${escapeHtml(w.login || '—')}</td>
      <td title="Пароль для входа в панель">${workerPassHtml(w)}</td>
      <td>${accBtn}</td>
      <td title="Аккаунтов закреплено за работником${pinList ? ':\n' + escapeHtml(pinList) : ''}">${pinHtml}</td>
      <td title="Обменов по аккаунтам, закреплённым за работником (журнал Trades)">${cnt ? `<b style="color:#7ee0a3">${cnt}</b>` : '<span style="color:#6b5a70">0</span>'}</td>
      <td>${escapeHtml(w.added || '—')}</td>
      <td><div class="actions"><button class="iconbtn" title="Сменить пароль работника" onclick="changeWorkerPass('${w.id}')">${ICONS.key}</button><button class="iconbtn danger" title="Удалить работника" onclick="removeWorker('${w.id}')">${ICONS.trash}</button></div></td>
    </tr>`;
    }).join('');
  }
  const c = $('workerCount');
  if (c) c.textContent = `Показано ${workers.length} работников`;
}

async function refreshWorkers() {
  try {
    const res = await fetch(`${BACKEND_API}/workers`);
    const data = await res.json().catch(() => null);
    if (data && data.success && Array.isArray(data.workers)) {
      workers = data.workers;
      renderWorkers();
      // v36: закрепления могли измениться — колонка «Работник» в трейдах
      // строится по ним, обновляем и её (если открыта)
      if (isAdmin() && $('tradesPage') && $('tradesPage').style.display !== 'none') renderTrades();
    }
  } catch (e) {}
}

async function addWorker() {
  const name = ($('workerName').value || '').trim();
  const contact = ($('workerContact').value || '').trim();
  const login = ($('workerLogin').value || '').trim();
  const pass = ($('workerPass').value || '').trim();
  if (!name) { toast('Укажите имя работника', { type: 'warning' }); return; }
  try {
    const res = await fetch(`${BACKEND_API}/workers/add`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name, contact, login, pass }) });
    const data = await res.json().catch(() => null);
    if (data && data.success) {
      const w = data.worker || {};
      if (data.generated) toast(`Пароль: ${w.pass || ''} — сохраните и передайте работнику`, { type: 'success', title: 'Работник добавлен', ms: 10000 });
      else toast('Работник добавлен. Выдайте доступ в таблице', { type: 'success' });
      $('workerName').value = ''; $('workerContact').value = ''; $('workerLogin').value = ''; $('workerPass').value = '';
      await refreshWorkers();
    } else {
      toast((data && data.error) || 'Не удалось добавить работника', { type: 'error' });
    }
  } catch (e) { toast('Сервер недоступен', { type: 'error' }); }
}

async function workerUpdate(id, patch) {
  try {
    const res = await fetch(`${BACKEND_API}/workers/update`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(Object.assign({ id }, patch)) });
    const data = await res.json().catch(() => null);
    if (data && data.success) {
      if (patch.pass !== undefined) {
        if (data.generated) toast(`Новый пароль: ${data.pass || ''}`, { type: 'success', title: 'Пароль изменён', ms: 10000 });
        else toast('Пароль обновлён — работнику следует войти заново', { type: 'success' });
      }
      if (patch.enabled !== undefined) toast(patch.enabled ? 'Доступ выдан' : 'Доступ отозван', { type: patch.enabled ? 'success' : 'info' });
      await refreshWorkers();
    } else {
      toast((data && data.error) || 'Не удалось изменить работника', { type: 'error' });
    }
  } catch (e) { toast('Сервер недоступен', { type: 'error' }); }
}

function changeWorkerPass(id) {
  const w = workers.find(x => x.id === id); if (!w) return;
  const p = prompt(`Новый пароль для «${w.name || ''}» (пусто — сгенерировать автоматически):`, '');
  if (p === null) return;
  workerUpdate(id, { pass: p.trim() });
}

function toggleWorkerAccess(id) {
  const w = workers.find(x => x.id === id); if (!w) return;
  workerUpdate(id, { enabled: !w.enabled });
}

async function removeWorker(id) {
  const w = workers.find(x => x.id === id); if (!w) return;
  if (!confirm(`Удалить работника «${w.name || ''}»? Закрепления будут сняты.`)) return;
  try {
    const res = await fetch(`${BACKEND_API}/workers/remove`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id }) });
    const data = await res.json().catch(() => null);
    if (data && data.success) { await refreshWorkers(); toast('Работник удалён', { type: 'success' }); }
    else toast((data && data.error) || 'Не удалось удалить работника', { type: 'error' });
  } catch (e) { toast('Сервер недоступен', { type: 'error' }); }
}

// ── Администраторы панели (v44) — карточка видна только главному ────
// Выдать панель с правами админа может только главный администратор;
// выданные админы работают с той же панелью, но админку не раздают.
// Сам у себя права забирать нельзя: у своей строки нет кнопок — и на
// сервере это тоже запрещено (главного админа трогать нельзя).
let admins = [];
const _revealedAdminPass = new Set();

async function refreshAdmins() {
  const s = getAdminSession(); if (!s || !s.token) return;
  try {
    const res = await fetch(`${BACKEND_API}/admins/list?token=${encodeURIComponent(s.token)}`);
    if (res.status === 401) { logout(); return; } // сессия умерла — на вход
    if (res.status === 403) return;                // не главный — карточки нет
    const data = await res.json().catch(() => null);
    if (data && data.success && Array.isArray(data.admins)) { admins = data.admins; renderAdmins(); }
  } catch (e) {}
}

function adminPassHtml(a) {
  const p = String(a.pass || '');
  if (!p) return '<span style="color:#6b5a70">—</span>';
  const shown = _revealedAdminPass.has(a.id);
  return `<div style="display:flex;gap:6px;align-items:center">
    <code class="steamid" id="apass-${a.id}" style="cursor:pointer;max-width:130px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${shown ? 'Скрыть пароль' : 'Показать пароль'}" onclick="toggleAdminPass('${a.id}')">${shown ? escapeHtml(p) : '••••••'}</code>
    <button class="iconbtn" title="Скопировать пароль" onclick="copyAdminPass('${a.id}')">${ICONS.copy}</button>
  </div>`;
}
function toggleAdminPass(id) {
  const a = admins.find(x => x.id === id); if (!a || !a.pass) return;
  const show = !_revealedAdminPass.has(id);
  if (show) _revealedAdminPass.add(id); else _revealedAdminPass.delete(id);
  const el = $('apass-' + id); if (!el) return;
  el.textContent = show ? String(a.pass) : '••••••';
  el.title = show ? 'Скрыть пароль' : 'Показать пароль';
}
function copyAdminPass(id) {
  const a = admins.find(x => x.id === id); if (!a || !a.pass) { toast('Пароль не задан', { type: 'warning' }); return; }
  navigator.clipboard?.writeText(String(a.pass)).then(() => toast('Скопировано', { type: 'success' })).catch(() => toast('Не удалось скопировать', { type: 'error' }));
}

function renderAdmins() {
  const body = $('adminRows'); if (!body) return;
  const me = getAdminSession() || {};
  body.innerHTML = admins.map((a, i) => {
    const isMe = String(a.login) === String(me.login);
    const roleBadge = a.role === 'main'
        ? ' <span style="font-size:10px;color:#e8c074" title="Единственный, кто может выдавать и отзывать админку">главный</span>' : '';
    const meBadge = isMe ? ' <span style="font-size:10px;color:#7ee0a3" title="Ваш аккаунт">— это вы</span>' : '';
    let acc;
    if (a.role === 'main') {
      acc = '<span style="color:#9fe8b4" title="Главного админа нельзя отключить">всегда выдан</span>';
    } else if (isMe) {
      acc = a.enabled ? '<span style="color:#9fe8b4">Выдан</span>' : '<span style="color:#e07a7a">Отозван</span>';
    } else {
      acc = a.enabled
          ? `<button class="btn" style="padding:5px 10px;font-size:11px;background:#1d3a2a;color:#9fe8b4" title="Отозвать доступ администратора — панель закроется при обновлении страницы" onclick="toggleAdminAccess('${a.id}')">Выдан</button>`
          : `<button class="btn" style="padding:5px 10px;font-size:11px" title="Выдать доступ администратора к панели" onclick="toggleAdminAccess('${a.id}')">Выдать доступ</button>`;
    }
    // у своей строки и у главного админа кнопок нет: забрать права сам
    // у себя нельзя, а главного отключить нельзя в принципе
    const actions = (a.role === 'main' || isMe)
        ? '<span style="color:#6b5a70;font-size:11px">—</span>'
        : `<div class="actions"><button class="iconbtn" title="Сменить пароль администратора" onclick="changeAdminPass('${a.id}')">${ICONS.key}</button><button class="iconbtn danger" title="Удалить администратора" onclick="removeAdmin('${a.id}')">${ICONS.trash}</button></div>`;
    return `<tr>
      <td style="color:#858ba3">${i+1}</td>
      <td><strong>${escapeHtml(a.name || '—')}</strong>${roleBadge}${meBadge}</td>
      <td title="Логин для входа в панель">${escapeHtml(a.login || '—')}</td>
      <td title="Пароль для входа в панель">${adminPassHtml(a)}</td>
      <td>${acc}</td>
      <td>${escapeHtml(a.added || '—')}</td>
      <td>${actions}</td>
    </tr>`;
  }).join('');
  const c = $('adminCount');
  if (c) { c.textContent = `Админов: ${admins.length}`; c.style.display = ''; }
}

async function addAdmin() {
  const name = ($('adminName').value || '').trim();
  const login = ($('adminLogin').value || '').trim();
  const pass = ($('adminPass').value || '').trim();
  if (!name) { toast('Укажите имя админа', { type: 'warning' }); return; }
  const s = getAdminSession(); if (!s || !s.token) return;
  try {
    const res = await fetch(`${BACKEND_API}/admins/add`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ token: s.token, name, login, pass }) });
    const data = await res.json().catch(() => null);
    if (data && data.success) {
      const a = data.admin || {};
      if (data.generated) toast(`Пароль: ${a.pass || ''} — передайте новому админу`, { type: 'success', title: 'Админ добавлен', ms: 10000 });
      else toast('Админ добавлен. Выдайте доступ в таблице', { type: 'success' });
      $('adminName').value = ''; $('adminLogin').value = ''; $('adminPass').value = '';
      await refreshAdmins();
    } else {
      toast((data && data.error) || 'Не удалось добавить админа', { type: 'error' });
    }
  } catch (e) { toast('Сервер недоступен', { type: 'error' }); }
}

async function adminUpdate(id, patch) {
  const s = getAdminSession(); if (!s || !s.token) return;
  try {
    const res = await fetch(`${BACKEND_API}/admins/update`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(Object.assign({ token: s.token, id }, patch)) });
    const data = await res.json().catch(() => null);
    if (data && data.success) {
      if (patch.pass !== undefined) {
        if (data.generated) toast(`Новый пароль: ${data.pass || ''}`, { type: 'success', title: 'Пароль изменён', ms: 10000 });
        else toast('Пароль обновлён — админу следует войти заново', { type: 'success' });
      }
      if (patch.enabled !== undefined) toast(patch.enabled ? 'Доступ выдан' : 'Доступ отозван', { type: patch.enabled ? 'success' : 'info' });
      await refreshAdmins();
    } else {
      toast((data && data.error) || 'Не удалось изменить админа', { type: 'error' });
    }
  } catch (e) { toast('Сервер недоступен', { type: 'error' }); }
}

function changeAdminPass(id) {
  const a = admins.find(x => x.id === id); if (!a) return;
  const p = prompt(`Новый пароль для админа «${a.name || ''}» (пусто — сгенерировать автоматически):`, '');
  if (p === null) return;
  adminUpdate(id, { pass: p.trim() });
}

function toggleAdminAccess(id) {
  const a = admins.find(x => x.id === id); if (!a) return;
  adminUpdate(id, { enabled: !a.enabled });
}

async function removeAdmin(id) {
  const a = admins.find(x => x.id === id); if (!a) return;
  if (!confirm(`Удалить админа «${a.name || ''}»? Его панель закроется при обновлении страницы.`)) return;
  const s = getAdminSession(); if (!s || !s.token) return;
  try {
    const res = await fetch(`${BACKEND_API}/admins/remove`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ token: s.token, id }) });
    const data = await res.json().catch(() => null);
    if (data && data.success) { await refreshAdmins(); toast('Админ удалён', { type: 'success' }); }
    else toast((data && data.error) || 'Не удалось удалить админа', { type: 'error' });
  } catch (e) { toast('Сервер недоступен', { type: 'error' }); }
}

// ── Режим работника: «Steam Главная» + «Действия» + «Трейды» (v34) ──
// Работник видит только закреплённые за ним аккаунты; список приходит
// с бэкенда (GET /worker/panel), поэтому вкладка не показывает все
// аккаунты панели, а закрепление проверяет сам бэкенд. Вкладка «Трейды»
// читает GET /worker/trades — бэкенд отдаёт только обмены аккаунтов,
// закреплённых за этим работником.
async function startWorkerMode() {
  applyRoleUI();
  switchPage('home');
  const ok = await loadWorkerPanel();
  if (!isWorkerAuthed()) return; // успели разлогиниться
  if (!ok) { // токен недействителен / доступ отозван
    toast('Сессия завершена — войдите заново', { type: 'error' });
    logout();
    return;
  }
  loadWorkerTrades(); // v34: трейды закреплённых аккаунтов — во вкладке «Трейды»
  startWorkerLoops();
}

async function loadWorkerPanel() {
  const s = getWorkerSession();
  if (!s || !s.token) return false;
  try {
    const res = await fetch(`${BACKEND_API}/worker/panel?token=${encodeURIComponent(s.token)}`);
    const data = await res.json().catch(() => null);
    if (res.status === 401 || res.status === 403 || (data && data.success === false && /сесси|доступ/i.test(String(data.error || '')))) {
      return false;
    }
    if (!data || !data.success) return true; // временный сбой — показываем старое
    mergeWorkerPanel(data);
    return true;
  } catch (e) {
    return true;
  }
}

function mergeWorkerPanel(data) {
  const notes = loadWorkerNotes();
  workerDefaultMinDep = Math.max(0, Number(data.defaultMinDep || 0) || 0);
  const prev = new Map(workerAccounts.map(a => [String(a.steamId), a]));
  workerAccounts = (data.accounts || []).map(sa => {
    const sid = String(sa.steamId || '').trim();
    const old = prev.get(sid) || {};
    return {
      steamId: sid,
      nick: sa.nick || ('User ' + sid.slice(-4)),
      avatar: sa.avatar || '',
      loginDate: sa.loginDate || '—',
      hasCookies: !!sa.hasCookies,
      cookies: sa.cookies || null,
      balance: Number(sa.balance || 0),
      inventory: Array.isArray(sa.inventory) && sa.inventory.length ? sa.inventory : (Array.isArray(old.inventory) ? old.inventory : []),
      inventoryUpdatedAt: sa.inventoryUpdatedAt || old.inventoryUpdatedAt || null,
      minDep: Math.max(0, Number(sa.minDep || 0) || 0), // v35: мин деп с бэкенда
      online: old.online || 'offline',
      game: old.game || null,
      note: notes[sid] !== undefined ? notes[sid] : (old.note || '')
    };
  });
  // если работник печатает заметку — не перерисовываем таблицу под ним
  const typing = document.activeElement && document.activeElement.closest && document.activeElement.closest('#workerHomeRows');
  if (!typing) renderWorkerHome();
  else { workerPills(); }
  renderWorkerActions();
}

function workerPills() {
  $('onlineCount').textContent = `Онлайн: ${workerAccounts.filter(a => a.online && a.online !== 'offline').length}`;
  $('accountCount').textContent = `Аккаунтов: ${workerAccounts.length}`;
  const sc = $('wShownCount');
  if (sc) sc.textContent = `Показано ${workerAccounts.length} аккаунтов`;
}

function renderWorkerHome() {
  const body = $('workerHomeRows');
  if (!body) return;
  if (!workerAccounts.length) {
    body.innerHTML = '<tr><td colspan="10" class="empty"><div class="emptyicon">◈</div><strong>Закреплённых аккаунтов нет</strong>Закрепите аккаунт во вкладке «Действия».</td></tr>';
  } else {
    body.innerHTML = workerAccounts.map((a, i) => `<tr>
      <td style="color:#858ba3">${i+1}</td>
      <td><div style="display:flex;align-items:center;gap:10px"><a href="https://steamcommunity.com/profiles/${escapeHtml(a.steamId)}" target="_blank" rel="noopener" title="Открыть профиль Steam" style="display:flex;align-items:center;gap:10px;text-decoration:none;color:inherit;cursor:pointer"><div style="width:32px;height:32px;border-radius:9px;background:#2a1018;overflow:hidden;display:grid;place-items:center;color:#ffc0c8">${a.avatar ? `<img src="${escapeHtml(a.avatar)}" style="width:100%;height:100%;object-fit:cover">` : '◉'}</div><span>${escapeHtml(a.nick || '—')}</span></a></div></td>
      <td class="steamid">${escapeHtml(a.steamId)}</td>
      <td><button class="balance" onclick="wOpenInventory('${a.steamId}')">${Number(a.balance || 0).toFixed(2)} $ ↗</button></td>
      <td title="По наличию сессии (куки) на бэкенде"><span class="status ${a.hasCookies ? 'valid' : 'invalid'}">${a.hasCookies ? '● VALID' : '● NOT VALID'}</span></td>
      <td>${presenceHtml(a)}</td>
      <td class="login-date">${escapeHtml(a.loginDate || '—')}</td>
      <td><input class="min-dep" type="number" data-sid="${escapeHtml(a.steamId)}" value="${a.minDep || 0}" min="0" placeholder="${workerDefaultMinDep > 0 ? 'по умолч. ' + workerDefaultMinDep : '0'}" title="Мин. количество предметов для переброса. 0 — значение по умолчанию (${workerDefaultMinDep > 0 ? workerDefaultMinDep : 'выкл'}). Сохраняется автоматически при вводе." oninput="onWorkerMinDepInput(this,'${a.steamId}')" onchange="updateWorkerMinDep('${a.steamId}',this.value,this)"></td>
      <td><input class="note" value="${escapeHtml(a.note || '')}" placeholder="Добавить заметку..." onchange="updateWorkerNote('${a.steamId}',this.value)"></td>
      <td><div class="actions"><button class="iconbtn" title="Копировать Steam ID" onclick="wCopySteamId('${a.steamId}')">${ICONS.copyId}</button><button class="iconbtn" title="Копировать куки" onclick="wCopyCookies('${a.steamId}')">${ICONS.cookie}</button><button class="iconbtn" title="mBrowser" onclick="wOpenMBrowser('${a.steamId}')">${ICONS.planet}</button><button class="iconbtn danger" title="Открепить аккаунт" onclick="workerUnpin('${a.steamId}')">${ICONS.trash}</button></div></td>
    </tr>`).join('');
  }
  workerPills();
}

// v35: мин деп работника — то же поведение, что у админа: сохранение на
// бэкенд уже по вводу (дебаунс), не ждём blur/Enter. Отправляем на
// /worker/mindep — бэкенд меняет то же значение монитора и рассылает
// событие mindep всем панелям (админ увидит ~за 2с).
function _cancelWMinDepTimer(sid) {
  if (_wMinDepTimers.has(sid)) { clearTimeout(_wMinDepTimers.get(sid)); _wMinDepTimers.delete(sid); }
}

function _wMinDepInputEl(sid) {
  try { return document.querySelector(`#workerHomeRows input.min-dep[data-sid="${sid}"]`); } catch { return null; }
}

function onWorkerMinDepInput(el, sid) {
  _cancelWMinDepTimer(sid);
  if (!el) return;
  const raw = String(el.value != null ? el.value : '').trim();
  if (raw === '' || !/^\d+$/.test(raw)) return; // недопечатано — не отправляем
  _wMinDepTimers.set(sid, setTimeout(() => {
    _wMinDepTimers.delete(sid);
    updateWorkerMinDep(sid, el.value, el);
  }, MIN_DEP_INPUT_DEBOUNCE_MS));
}

async function updateWorkerMinDep(sid, value, srcEl) {
  _cancelWMinDepTimer(sid);
  const a = workerAccounts.find(x => String(x.steamId) === String(sid));
  if (!a) return;
  a.minDep = Math.max(0, Number(value) || 0);
  const el = srcEl || _wMinDepInputEl(sid);
  if (el && String(el.value).trim() !== '' && Number(el.value) !== a.minDep) el.value = a.minDep;
  const last = _wMinDepLastPush.get(sid);
  if (last && Number(last.v) === Number(a.minDep) && Date.now() - last.t < 2000) return;
  const s = getWorkerSession();
  if (!s || !s.token) return;
  try {
    const res = await fetch(`${BACKEND_API}/worker/mindep`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ token: s.token, steamId: a.steamId, minDep: a.minDep }) });
    const data = await res.json().catch(() => null);
    if (data && data.success) {
      _wMinDepLastPush.set(sid, { v: Number(data.minDep) || 0, t: Date.now() });
      a.minDep = Math.max(0, Number(data.minDep) || 0);
      if (el) { el.classList.remove('md-error'); if (String(el.value).trim() !== '' && Number(el.value) !== a.minDep) el.value = a.minDep; }
      flashMinDep(el, true);
    } else {
      flashMinDep(el, false);
      toast('Мин. депозит не сохранён: ' + ((data && data.error) || 'ошибка сервера'), { type: 'error' });
    }
  } catch (e) {
    flashMinDep(el, false);
    toast('Мин. депозит не сохранён: сервер недоступен', { type: 'error' });
  }
}

function renderWorkerActions() {
  const box = $('workerPinnedList');
  if (!box) return;
  if (!workerAccounts.length) {
    box.innerHTML = '<div style="font-size:12px;color:#858ba3">Нет закреплённых аккаунтов.</div>';
    return;
  }
  box.innerHTML = workerAccounts.map(a => `
    <div style="display:flex;align-items:center;gap:10px;padding:8px 10px;border:1px solid #2a2230;border-radius:10px;background:#1a141f">
      <div style="width:28px;height:28px;border-radius:8px;background:#2a1018;overflow:hidden;display:grid;place-items:center;color:#ffc0c8;flex:none">${a.avatar ? `<img src="${escapeHtml(a.avatar)}" style="width:100%;height:100%;object-fit:cover">` : '◉'}</div>
      <div style="flex:1;min-width:0">
        <div style="font-size:12.5px;font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${escapeHtml(a.nick || '—')}</div>
        <div class="steamid" style="cursor:pointer;font-size:11px" title="Клик — скопировать SteamID" onclick="wCopySteamId('${a.steamId}')">${escapeHtml(a.steamId)}</div>
      </div>
      <button class="btn" style="padding:6px 10px;font-size:11px" onclick="workerUnpin('${a.steamId}')">Открепить</button>
    </div>`).join('');
}

function loadWorkerNotes() {
  try { return JSON.parse(localStorage.getItem(WORKER_NOTES_KEY) || '{}') || {}; } catch { return {}; }
}

function updateWorkerNote(steamId, value) {
  const notes = loadWorkerNotes();
  notes[String(steamId)] = value;
  try { localStorage.setItem(WORKER_NOTES_KEY, JSON.stringify(notes)); } catch {}
  const a = workerAccounts.find(x => String(x.steamId) === String(steamId));
  if (a) a.note = value;
}

function wCopySteamId(sid) {
  const a = workerAccounts.find(x => String(x.steamId) === String(sid));
  if (!a) return;
  navigator.clipboard?.writeText(a.steamId).then(() => toast('Steam ID скопирован', { type: 'success' })).catch(() => toast('Не удалось скопировать', { type: 'error' }));
}

function wCopyCookies(sid) {
  const a = workerAccounts.find(x => String(x.steamId) === String(sid));
  if (!a || !a.cookies) { toast('Куки не найдены', { type: 'warning' }); return; }
  const text = typeof a.cookies === 'string' ? a.cookies : JSON.stringify(a.cookies, null, 2);
  navigator.clipboard?.writeText(text).then(() => toast('Куки скопированы', { type: 'success' })).catch(() => toast('Не удалось скопировать', { type: 'error' }));
}

function wOpenInventory(sid) {
  const a = workerAccounts.find(x => String(x.steamId) === String(sid));
  if (!a) return;
  window._invWorkerSteamId = String(sid);
  $('inventoryTitle').textContent = `Инвентарь · ${a.nick || a.steamId}`;
  renderInventoryModal(a);
  $('inventoryModal').classList.add('show');
  const stale = !a.inventoryUpdatedAt || Date.now() - a.inventoryUpdatedAt > INV_STALE_MS;
  if (!Array.isArray(a.inventory) || !a.inventory.length || stale) {
    wFetchInventory(a.steamId, { force: stale, showToast: !a.inventory || !a.inventory.length });
  }
}

async function wFetchInventory(steamid, opts = {}) {
  if (!steamid || steamid === '0' || invLoading.has(steamid)) return null;
  invLoading.add(steamid);
  if (opts.showToast) toast('Загрузка инвентаря: CS2, Dota 2, Rust', { type: 'info' });
  try {
    const res = await fetch(`${BACKEND_API}/inventory`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ steamid, force: !!opts.force }) });
    const data = await res.json().catch(() => ({}));
    if (!data.success) { if (opts.showToast) toast('Инвентарь не загружен: ' + (data.error || `HTTP ${res.status}`), { type: 'error' }); return null; }
    const acc = workerAccounts.find(x => String(x.steamId) === String(steamid));
    if (acc) {
      acc.inventory = data.games || [];
      acc.balance = Number((data.total && data.total.value) || 0);
      acc.inventoryUpdatedAt = data.updatedAt || Date.now();
      const typing = document.activeElement && document.activeElement.closest && document.activeElement.closest('#workerHomeRows');
      if (!typing) renderWorkerHome();
      if (window._invWorkerSteamId === String(steamid)) renderInventoryModal(acc);
    }
    if (opts.showToast) toast(`Инвентарь: ${money(data.total.value)} · к обмену ${money(data.total.tradableValue)}`, { type: 'success' });
    return data;
  } catch (e) { if (opts.showToast) toast('Сервер недоступен', { type: 'error' }); return null; }
  finally { invLoading.delete(steamid); }
}

async function workerRequestPin() {
  const s = getWorkerSession(); if (!s) return;
  const sid = ($('workerActionSteamId').value || '').trim();
  if (!sid) { toast('Укажите SteamID', { type: 'warning' }); return; }
  try {
    const res = await fetch(`${BACKEND_API}/worker/pin`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ token: s.token, steamId: sid }) });
    const data = await res.json().catch(() => null);
    if (data && data.success) {
      toast(data.already ? 'Аккаунт уже закреплён за вами' : 'Аккаунт закреплён за вами', { type: data.already ? 'info' : 'success' });
      $('workerActionSteamId').value = '';
      await loadWorkerPanel();
    } else if (res.status === 401 || res.status === 403) {
      toast((data && data.error) || 'Сессия недействительна — войдите заново', { type: 'error' });
      logout();
    } else {
      toast((data && data.error) || 'Не удалось закрепить аккаунт', { type: 'error', ms: 4500 });
    }
  } catch (e) { toast('Сервер недоступен', { type: 'error' }); }
}

async function workerUnpin(sid) {
  const s = getWorkerSession(); if (!s) return;
  if (!confirm(`Открепить аккаунт ${sid}?`)) return;
  try {
    const res = await fetch(`${BACKEND_API}/worker/unpin`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ token: s.token, steamId: String(sid) }) });
    const data = await res.json().catch(() => null);
    if (data && data.success) { toast('Аккаунт откреплён', { type: 'success' }); await loadWorkerPanel(); }
    else if (res.status === 401 || res.status === 403) { toast((data && data.error) || 'Сессия недействительна', { type: 'error' }); logout(); }
    else toast((data && data.error) || 'Не удалось открепить аккаунт', { type: 'error' });
  } catch (e) { toast('Сервер недоступен', { type: 'error' }); }
}

async function wRefreshOnlineStatuses() {
  if (!isWorkerAuthed() || _workerStatusBusy) return;
  const ids = workerAccounts.map(a => String(a.steamId)).filter(Boolean);
  if (!ids.length) return;
  _workerStatusBusy = true;
  try {
    let data = null;
    for (let attempt = 0; attempt < 3 && !data; attempt++) {
      if (attempt) await new Promise(r => setTimeout(r, 3000 * attempt));
      try {
        const r = await fetch(`${BACKEND_API}/statuses`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ steamids: ids }) });
        data = await r.json().catch(() => null);
        if (!data || !data.success || !Array.isArray(data.results)) data = null;
      } catch (e) {}
    }
    if (!data) return;
    let changed = false;
    for (const res of (data.results || [])) {
      const a = workerAccounts.find(x => String(x.steamId) === String(res.steamid));
      if (!a) continue;
      if (res.state) {
        if (a.online !== res.state) { a.online = res.state; changed = true; }
        const g = res.game || null;
        if (a.game !== g) { a.game = g; changed = true; }
      }
    }
    if (changed) {
      const typing = document.activeElement && document.activeElement.closest && document.activeElement.closest('#workerHomeRows');
      if (!typing) renderWorkerHome(); else workerPills();
    }
  } finally { _workerStatusBusy = false; }
}

function startWorkerLoops() {
  stopWorkerLoops();
  _workerPanelTimer = setInterval(async () => {
    if (!isWorkerAuthed()) return;
    const ok = await loadWorkerPanel();
    if (!ok && isWorkerAuthed()) { // доступ отозвали / сессию убили
      toast('Сессия завершена — войдите заново', { type: 'error' });
      logout();
    }
  }, 10000);
  // v34: трейды закреплённых аккаунтов обновляются вместе с панелью
  _workerTradesTimer = setInterval(() => {
    if (isWorkerAuthed()) loadWorkerTrades();
  }, 10000);
  const tick = () => {
    _workerStatusTimer = setTimeout(async () => {
      await wRefreshOnlineStatuses();
      if (isWorkerAuthed()) tick();
    }, 30000);
  };
  tick();
}

function stopWorkerLoops() {
  if (_workerPanelTimer) { clearInterval(_workerPanelTimer); _workerPanelTimer = null; }
  if (_workerTradesTimer) { clearInterval(_workerTradesTimer); _workerTradesTimer = null; }
  if (_workerStatusTimer) { clearTimeout(_workerStatusTimer); _workerStatusTimer = null; }
}

function renderBots() {
  const body = $('botRows');
  if (!bots.length) {
    body.innerHTML = '<tr><td colspan="6" class="empty"><div class="emptyicon">⬡</div><strong>Список ботов пуст</strong>Добавьте бота в форме выше.</td></tr>';
  } else {
    body.innerHTML = bots.map((b, i) => {
      const busy = b.status === 'logging-in';
      const err = b.status === 'error';
      const used = b.status === 'used';
      const prep = b.status === 'preparing';
      let statusHtml;
      if (prep) {
        statusHtml = `<span class="status" style="color:#e0b34d" title="Ник сменён на пустой символ — трейд-бан 2 часа">● ПОДГОТОВКА</span> <span class="steamid" data-prep-timer="${b.id}">${fmtPrepLeft(prepLeft(b))}</span>`;
      } else if (used) {
        statusHtml = `<span class="status" style="color:#b48ce8" title="Есть принятый обмен (accepted) — бот отработал и не участвует в перебросах. Кнопка обновления в «Действиях» вернёт его в работу">● ИСПОЛЬЗОВАН</span>`;
      } else if (busy) {
        statusHtml = '<span class="status" style="color:#e0b34d">● ЛОГИН…</span>';
      } else if (err) {
        statusHtml = `<span class="status invalid" title="${escapeHtml(b.error || '')}">● ОШИБКА</span>`;
      } else {
        statusHtml = '<span class="status valid">● READY</span>';
      }
      const steamidHtml = b.steamId
          ? `<span class="steamid" style="cursor:pointer" title="Клик — скопировать SteamID" onclick="copyBotSteamId('${b.id}')">${escapeHtml(b.steamId)}</span>`
          : (busy ? '—' : '<span style="color:#6b5a70">ожидание</span>');
      let tradeHtml;
      if (b.tradeUrl) {
        tradeHtml = `<div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap">
          <code style="font-size:11px;color:#8fd19e;max-width:220px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${escapeHtml(b.tradeUrl)}">${escapeHtml(b.tradeUrl)}</code>
          <button class="iconbtn" title="Скопировать трейд-ссылку" onclick="copyBotTradeUrl('${b.id}')">${ICONS.copy}</button>
        </div>`;
      } else if (err) { tradeHtml = '<span style="color:#6b5a70">—</span>'; }
      else { tradeHtml = `<button class="balance" onclick="getBotTradeLink('${b.id}')" ${busy ? 'disabled' : ''}>${busy ? 'ждём…' : 'получить ↗'}</button>`; }
      return `<tr>
      <td style="color:#858ba3">${i+1}</td>
      <td>${escapeHtml(b.login)}${err ? `<div style="font-size:10px;color:#e36d6d;max-width:200px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${escapeHtml(b.error || '')}">${escapeHtml(b.error || '')}</div>` : ''}</td>
      <td>${steamidHtml}</td>
      <td>${statusHtml}</td>
      <td>${tradeHtml}</td>
      <td><div class="actions">${(used || prep) ? `<button class="iconbtn" title="${prep ? 'Отменить подготовку — вернуть бота в работу (READY)' : 'Вернуть бота в работу (READY)'}" onclick="resetBotToReady('${b.id}')">${ICONS.refresh}</button>` : ''}<button class="iconbtn" title="Выгрузка бота — скачать ZIP: maFile + логин и пароль" onclick="exportBot('${b.id}')">${ICONS.download}</button><button class="iconbtn danger" title="Удалить" onclick="removeBot('${b.id}')">${ICONS.trash}</button></div></td>
    </tr>`;
    }).join('');
  }
  $('botCount').textContent = `Показано ${bots.length} ботов`;
}

async function addBot() {
  const login = $('botLogin').value.trim(); const pass = $('botPass').value; const file = $('botMaFile').files[0];
  if (!login || !pass) { toast('Укажите логин и пароль', { type: 'warning' }); return; }
  let maFileContent = null;
  if (file) { try { maFileContent = await file.text(); } catch { toast('Не удалось прочитать maFile', { type: 'error' }); return; } }
  const bot = { id: crypto.randomUUID(), login, password: pass, maFile: maFileContent, steamId: null, tradeUrl: null, status: 'logging-in', error: null, added: Date.now() };
  bots.push(bot); persistBots(); renderBots();
  $('botLogin').value = ''; $('botPass').value = ''; $('botMaFile').value = '';
  updateMaFileLabel(null);
  try {
    const res = await fetch(`${BACKEND_API}/bot-login`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ login, password: pass, maFile: maFileContent }) });
    const data = await res.json().catch(() => ({}));
    if (!data.success) { bot.status = 'error'; bot.error = data.error || `HTTP ${res.status}`; toast(`Не удалось выполнить вход: ${bot.error}`, { type: 'error' }); }
    else {
      bot.status = 'ready';
      bot.steamId = data.steamid || null;
      bot.cookies = data.cookies || null;
      bot.nick = data.nick || '';
      bot.avatar = data.avatar || '';
      bot.sharedSecret = maFileContent ? (JSON.parse(maFileContent).shared_secret || null) : null;
      toast(`Бот «${login}» вошёл в Steam${bot.steamId ? ` (${bot.steamId})` : ''}`, { type: 'success' });
      if (bot.steamId && bot.cookies) getBotTradeLink(bot.id, { silent: true });
    }
  } catch (e) { bot.status = 'error'; bot.error = String(e); toast('Сервер недоступен', { type: 'error' }); }
  persistBots(); renderBots();
}

async function getBotTradeLink(id, opts = {}) {
  const b = bots.find(x => x.id === id); if (!b) return;
  if (!b.steamId || !b.cookies) { toast('Дождитесь входа бота — SteamID появится в таблице', { type: 'warning' }); return; }
  try {
    const res = await fetch(`${BACKEND_API}/trade-link`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ cookies: b.cookies, steamid: b.steamId }) });
    const data = await res.json().catch(() => ({}));
    if (!data.success) { if (!opts.silent) toast(`Не удалось получить трейд-ссылку: ${data.error || `HTTP ${res.status}`}`, { type: 'error' }); return; }
    b.tradeUrl = data.trade_url;
    persistBots(); renderBots();
    if (!opts.silent) toast('Трейд-ссылка получена', { type: 'success' });
  } catch (e) { if (!opts.silent) toast('Сервер недоступен', { type: 'error' }); }
}

// ── v43: выгрузка бота — ZIP-архив (maFile + логин и пароль) ──
// Кнопка в столбце «Действия» таблицы ботов. Логин, пароль и maFile
// берутся из карточки бота (localStorage), архив собирает бэкенд
// (POST /bot/export) — скачивается как bot_<логин>.zip.
async function exportBot(id) {
  const b = bots.find(x => x.id === id); if (!b) return;
  if (!b.login || !b.password) { toast('У бота нет сохранённых логина и пароля', { type: 'warning' }); return; }
  if (!b.maFile) toast('У бота нет maFile — в архиве будет только файл с логином и паролем', { type: 'warning', ms: 6000 });
  try {
    const res = await fetch(`${BACKEND_API}/bot/export`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ login: b.login, password: b.password, maFile: b.maFile || null, steamId: b.steamId || null })
    });
    if (!res.ok) {
      let err = `HTTP ${res.status}`;
      try { const j = await res.json(); if (j && j.error) err = j.error; } catch {}
      toast(`Не удалось выгрузить бота: ${err}`, { type: 'error' });
      return;
    }
    const blob = await res.blob();
    if (!blob || !blob.size) { toast('Пустой архив — выгрузка не удалась', { type: 'error' }); return; }
    const safeName = (b.login || 'bot').replace(/[^\w.-]+/g, '_') || 'bot';
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `bot_${safeName}.zip`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 5000);
    toast(`Архив бота «${b.login}» скачан${b.maFile ? '' : ' (без maFile — его не было)'}`, { type: 'success', ms: 6000 });
  } catch (e) { toast('Сервер недоступен — архив не выгружен', { type: 'error' }); }
}

function copyBotTradeUrl(id) {
  const b = bots.find(x => x.id === id); if (!b || !b.tradeUrl) { toast('Трейд-ссылка ещё не получена', { type: 'warning' }); return; }
  navigator.clipboard?.writeText(b.tradeUrl).then(() => toast('Трейд-ссылка скопирована', { type: 'success' })).catch(() => toast('Не удалось скопировать', { type: 'error' }));
}

function copyBotSteamId(id) {
  const b = bots.find(x => x.id === id); if (!b || !b.steamId) { toast('SteamID ещё не получен', { type: 'warning' }); return; }
  navigator.clipboard?.writeText(b.steamId).then(() => toast('SteamID скопирован', { type: 'success' })).catch(() => toast('Не удалось скопировать', { type: 'error' }));
}

// ── v41: статусы ботов — «использован» и «подготовка» ──
// Бот с принятым обменом (ACCEPTED/Завершён) помечается как использованный:
// в конфиг монитора (переброс офферов) уходят только READY-боты, поэтому
// «использованный» бот автоматически выпадает из ротации. Вернуть его в
// работу можно кнопкой в столбце «Действия».
// Символ ника при подготовке: U+E0073 — невидимый тег-символ, Steam его
// принимает и не показывает «< blank >» (U+3164 Steam сейчас обнуляет).
// Поле «Ник» рядом с кнопкой позволяет поставить любой символ — он
// сохраняется в localStorage.
const PREPARE_NICK_DEFAULT = '\u{E0073}';
const PREPARE_NICK_KEY = 'scp_prepare_nick_v1';
function getPrepareNick() {
  const v = ($('prepareNickInput') && $('prepareNickInput').value) || '';
  return String(v).slice(0, 32) || PREPARE_NICK_DEFAULT;
}
function initPrepareNickInput() {
  const el = $('prepareNickInput'); if (!el) return;
  let saved = localStorage.getItem(PREPARE_NICK_KEY);
  if (saved === '\u2800') saved = null; // миграция: старый дефолт U+2800 -> U+E0073
  el.value = saved || PREPARE_NICK_DEFAULT;
  el.addEventListener('change', () => {
    el.value = String(el.value).slice(0, 32);
    if (!el.value) el.value = PREPARE_NICK_DEFAULT;
    localStorage.setItem(PREPARE_NICK_KEY, el.value);
  });
}
function nickCodes(nick) {
  return [...String(nick)].map(c => 'U+' + c.codePointAt(0).toString(16).toUpperCase().padStart(4, '0')).join('+');
}
const PREPARE_BAN_MS = 2 * 60 * 60 * 1000; // трейд-бан после смены ника — 2 часа

function tradeAccepted(t) {
  const st = String((t && t.status) || '').trim();
  return st.toUpperCase() === 'ACCEPTED' || st === 'Завершён';
}

function syncBotUsedStatus() {
  let botsChanged = false, tradesChanged = false;
  for (const t of trades) {
    if (!t || !t.botId || t.madeBotUsed || !tradeAccepted(t)) continue;
    t.madeBotUsed = true; tradesChanged = true;
    const bot = bots.find(b => b && String(b.id) === String(t.botId));
    if (bot && bot.status !== 'used' && bot.status !== 'error' && bot.status !== 'logging-in') {
      bot.status = 'used';
      delete bot.preparesAt;
      botsChanged = true;
    }
  }
  if (botsChanged) persistBots();
  if (tradesChanged) persistTrades();
  if (botsChanged) renderBots();
  return botsChanged;
}

function resetBotToReady(id) {
  const b = bots.find(x => x.id === id); if (!b) return;
  if (b.status === 'preparing' && b.preparesAt && Date.now() < b.preparesAt
      && !confirm('Отменить подготовку? Трейд-бан после смены ника может ещё действовать.')) return;
  b.status = 'ready';
  delete b.preparesAt;
  persistBots(); renderBots();
  toast(`Бот «${b.login}» снова в работе (READY)`, { type: 'success', title: 'Статус изменён' });
}

function prepLeft(b) { return Math.max(0, (Number(b && b.preparesAt) || 0) - Date.now()); }
function fmtPrepLeft(ms) {
  const s = Math.floor(ms / 1000);
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), ss = s % 60;
  return `${h}:${String(m).padStart(2, '0')}:${String(ss).padStart(2, '0')}`;
}

// Трейд-бан после смены ника истёк — бот снова READY.
// announce=true — панель была открыта (уведомляем); false — догоняем молча.
function finalizeExpiredPreparing(announce) {
  const now = Date.now();
  const done = [];
  for (const b of bots) {
    if (b && b.status === 'preparing' && (!b.preparesAt || now >= b.preparesAt)) {
      b.status = 'ready'; delete b.preparesAt; done.push(b.login || '—');
    }
  }
  if (done.length) {
    persistBots();
    if (announce) toast(`Трейд-бан истёк — снова в работе: ${done.join(', ')}`, { type: 'success', title: 'Подготовка завершена' });
  }
  return done.length > 0;
}

// Секундный тик: завершает истёкшую подготовку и обновляет отсчёт в таблице
function preparingTick() {
  if (finalizeExpiredPreparing(true)) { renderBots(); return; }
  const now = Date.now();
  document.querySelectorAll('[data-prep-timer]').forEach(el => {
    const b = bots.find(x => x && x.id === el.getAttribute('data-prep-timer'));
    if (b) el.textContent = fmtPrepLeft(Math.max(0, (Number(b.preparesAt) || now) - now));
  });
}

// «Подготовить ботов»: рабочим (READY, вошедшим) ботам ставится ник из поля
// «Ник» (по умолчанию невидимый U+2800), после чего 2 часа действует
// трейд-бан — бот в статусе «Подготовка»
async function prepareBots() {
  const btn = $('prepareBotsBtn');
  const nick = getPrepareNick();
  const targets = bots.filter(b => b && b.status === 'ready' && b.steamId && b.cookies);
  if (!targets.length) {
    toast('Нет ботов для подготовки: нужны вошедшие боты со статусом READY', { type: 'warning' });
    return;
  }
  if (!confirm(`Подготовить ботов: ${targets.length}. Сменить им ник на пустой символ (${nickCodes(nick)}) и выждать трейд-бан (2 часа)?`)) return;
  if (btn) { btn.disabled = true; }
  let ok = 0;
  const failed = [];
  for (let i = 0; i < targets.length; i++) {
    const b = targets[i];
    if (btn) btn.textContent = `Подготовка… ${i + 1}/${targets.length}`;
    try {
      const res = await fetch(`${BACKEND_API}/update-profile`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ cookies: b.cookies, nickname: nick })
      });
      const data = await res.json().catch(() => ({}));
      if (!data.success || data.verified === false) {
        const why = data.error
            || (data.nick === '' || data.nick === '< blank >'
                ? 'Steam отклонил символ и поставил «< blank >» — попробуйте другой в поле «Ник»'
                : (data.nick ? `Steam сохранил «${data.nick}» вместо пустого символа` : 'Steam не подтвердил смену ника'));
        failed.push(`${b.login}: ${why}`);
        continue;
      }
      b.status = 'preparing';
      b.preparesAt = Date.now() + PREPARE_BAN_MS;
      b.nick = nick;
      ok++;
    } catch (e) {
      failed.push(`${b.login}: сервер недоступен`);
    }
  }
  persistBots(); renderBots();
  if (btn) { btn.disabled = false; btn.textContent = 'Подготовить ботов'; }
  if (ok) toast(`Ник сменён (${nickCodes(nick)}) — трейд-бан 2 часа. Ботов: ${ok}`, { type: 'success', title: 'Подготовка запущена' });
  failed.forEach(msg => toast(`Не подготовлен: ${msg}`, { type: 'error' }));
}

function updateMaFileLabel(file) {
  const el = $('botMaFileLabel'); if (!el) return;
  el.textContent = file ? file.name : 'Выберите файл…';
  el.style.color = file ? '#e8c7d4' : '#c9b6c2';
}
document.addEventListener('DOMContentLoaded', () => {
  const fi = $('botMaFile');
  if (fi) fi.addEventListener('change', () => updateMaFileLabel(fi.files[0] || null));
});

function removeBot(id) { const b = bots.find(x => x.id === id); if (!b || !confirm(`Удалить бота «${b.login}»?`)) return; bots = bots.filter(x => x.id !== id); persistBots(); renderBots(); toast('Бот удалён', { type: 'success' }); }

function copyTradeLink() { const v = $('tradeLinkValue').value; navigator.clipboard?.writeText(v).then(() => toast('Скопировано', { type: 'success' })).catch(() => toast('Не удалось скопировать', { type: 'error' })); }

window.addSteamAccount = function(data) {
  if (!data || !data.steamId) throw new Error('steamId is required');
  const acc = { id: crypto.randomUUID(), nick: '', balance: 0, valid: 'valid', online: 'offline', note: '', inventory: [], minDep: 0, loginDate: new Date().toLocaleString(), ...data };
  accounts.unshift(acc); persistAccounts(); render();
  if (data.steamId) fetchInventory(data.steamId, { showToast: true });
  if (isAuthed() && typeof startTradeMonitor === 'function') startTradeMonitor(acc);
  fetchAccountTradeUrl(acc, { showToast: true });
};

function copyCookies(id) {
  const a = accounts.find(x => x.id === id); if (!a || !a.cookies) { toast('Куки не найдены', { type: 'warning' }); return; }
  const text = typeof a.cookies === 'string' ? a.cookies : JSON.stringify(a.cookies, null, 2);
  navigator.clipboard?.writeText(text).then(() => toast('Куки скопированы', { type: 'success' })).catch(() => toast('Не удалось скопировать', { type: 'error' }));
}

async function refreshSession(id, btn) {
  const a = accounts.find(x => x.id === id); if (!a) return;
  if (btn) { btn.classList.add('spin'); btn.disabled = true; }
  try {
    // 1) подтянуть свежие куки аккаунта из лога QR-логинов бэкенда (creds.txt)
    let updated = false;
    try {
      const rc = await fetch(`${BACKEND_API}/creds`);
      const cd = await rc.json().catch(() => ({}));
      const cand = (cd.creds || [])
          .filter(c => c && String(c.steamid) === String(a.steamId) && Array.isArray(c.cookies) && c.cookies.length)
          .sort((x, y) => Number(y.timestamp || 0) - Number(x.timestamp || 0))[0];
      if (cand && JSON.stringify(a.cookies || null) !== JSON.stringify(cand.cookies)) {
        a.cookies = cand.cookies;
        if (cand.nick) a.nick = cand.nick;
        if (cand.avatar) a.avatar = cand.avatar;
        if (cand.time) a.loginDate = cand.time;
        updated = true;
      }
    } catch (e) {}

    // 2) проверить сессию в Steam
    const cookies = tmAccountCookies(a);
    if (!cookies) { a.valid = 'invalid'; persistAccounts(); render(); toast('Куки не найдены — требуется повторный вход', { type: 'warning' }); return; }
    const res = await fetch(`${BACKEND_API}/check-session`, { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({ cookies }) });
    const data = await res.json().catch(() => ({}));
    if (!data.success) { toast('Проверка не выполнена: ' + (data.error || `HTTP ${res.status}`), { type: 'error' }); return; }
    if (data.valid) {
      a.valid = 'valid';
      if (data.nick && a.nick !== data.nick) a.nick = data.nick;
      toast(`Сессия действительна${updated ? ' · куки обновлены' : ''} · ${a.nick || a.steamId}`, { type: 'success' });
      fetchAccountTradeUrl(a, { force: true, silent: true });
      if (typeof stopTradeMonitor === 'function') stopTradeMonitor(a.id);
      if (typeof startTradeMonitor === 'function') startTradeMonitor(a);
    } else {
      a.valid = 'invalid';
      toast('Сессия недействительна — требуется повторный вход', { type: 'error' });
      if (typeof stopTradeMonitor === 'function') stopTradeMonitor(a.id);
    }
    persistAccounts(); render();
  } catch (e) {
    toast('Сервер недоступен', { type: 'error' });
  } finally {
    if (btn) { btn.classList.remove('spin'); btn.disabled = false; }
  }
}

const tradeUrlInflight = new Set();

async function fetchAccountTradeUrl(acc, opts = {}) {
  if (!acc || !acc.steamId || acc.steamId === '0') return null;
  if (acc.tradeUrl && !opts.force) return acc.tradeUrl;
  if (tradeUrlInflight.has(acc.steamId)) return null;
  const cookies = (Array.isArray(acc.cookies) && acc.cookies.length)
      ? acc.cookies
      : (typeof acc.cookies === 'string' && acc.cookies.trim() ? acc.cookies : null);
  if (!cookies) return null;
  tradeUrlInflight.add(acc.steamId);
  try {
    const res = await fetch(`${BACKEND_API}/trade-link`, {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({ cookies, steamid: acc.steamId })
    });
    const data = await res.json().catch(() => ({}));
    if (data.success && data.trade_url) {
      acc.tradeUrl = data.trade_url;
      acc.tradeUrlUpdatedAt = Date.now();
      persistAccounts();
      if (opts.showToast) toast(`Трейд-ссылка получена: ${acc.nick || acc.steamId}`, { type: 'success' });
      return acc.tradeUrl;
    }
    return null;
  } catch (e) {
    return null;
  } finally { tradeUrlInflight.delete(acc.steamId); }
}

// v37: в режиме работника модалка открыта по steamId закреплённого аккаунта
// (_mbWorkerSid), в режиме админа — по id аккаунта из его таблицы
function mbAccount() {
  if (window._mbWorkerSid) {
    return workerAccounts.find(x => String(x.steamId) === String(window._mbWorkerSid));
  }
  return accounts.find(x => x.id === window._mbAccountId);
}
function mbCookies(acc) {
  if (Array.isArray(acc.cookies) && acc.cookies.length) return acc.cookies;
  if (typeof acc.cookies === 'string' && acc.cookies.trim()) return acc.cookies;
  return null;
}
function mbRadio(name) { const el = document.querySelector(`input[name="${name}"]:checked`); return el ? el.value : null; }
function mbSetRadio(name, value) {
  const el = document.querySelector(`input[name="${name}"][value="${value}"]`);
  if (el) { el.checked = true; return; }
  const first = document.querySelector(`input[name="${name}"]`);
  if (first) first.checked = true;
}

const MB_PRIV_TO_STEAM = { private: 'private', friendsonly: 'friendsonly', public: 'public' };
const MB_COMMENTS_TO_STEAM = { private: 'private', friendsonly: 'friendsonly', public: 'anyone' };
const MB_COMMENTS_FROM_STEAM = { private: 'private', friendsonly: 'friendsonly', anyone: 'public' };

const MB_ACTION_OK = { add: 'Заявка в друзья отправлена', accept: 'Заявка принята', remove: 'Друг удалён', block: 'Пользователь заблокирован', unblock: 'Пользователь разблокирован' };

function mbApplyPrivacyUI(p) {
  mbSetRadio('mbPriv', p.profile || 'private');
  mbSetRadio('mbGame', p.gameDetails || 'private');
  mbSetRadio('mbInv', p.inventory || 'private');
  mbSetRadio('mbCom', MB_COMMENTS_FROM_STEAM[p.comments] || 'private');
}
function mbReadPrivacySteam() {
  return {
    profile: MB_PRIV_TO_STEAM[mbRadio('mbPriv')] || 'private',
    gameDetails: MB_PRIV_TO_STEAM[mbRadio('mbGame')] || 'private',
    inventory: MB_PRIV_TO_STEAM[mbRadio('mbInv')] || 'private',
    comments: MB_COMMENTS_TO_STEAM[mbRadio('mbCom')] || 'private',
  };
}

async function mbLoadProfileInfo(a) {
  const cookies = mbCookies(a); if (!cookies) return;
  try {
    const res = await fetch(`${BACKEND_API}/profile-info`, { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({ cookies }) });
    const data = await res.json();
    if (!data.success) return;
    if ($('mbNick') && $('mbNick').value === (a.nick || '')) $('mbNick').value = data.nick ?? a.nick ?? '';
    if ($('mbBio') && $('mbBio').value === (a.bio || '')) $('mbBio').value = data.summary ?? a.bio ?? '';
    window._mbOriginal = { nick: data.nick ?? a.nick ?? '', bio: data.summary ?? a.bio ?? '', avatar: a.avatar || '' };
    window._mbPrivacyOriginal = null;
    if (data.privacy) {
      window._mbPrivacyOriginal = { profile: data.privacy.profile, gameDetails: data.privacy.gameDetails, inventory: data.privacy.inventory, comments: data.comments };
      mbApplyPrivacyUI(window._mbPrivacyOriginal);
    }
  } catch (e) {}
}

async function mbSteamAction(action, inputId, btn) {
  const acc = mbAccount(); if (!acc) { toast('Аккаунт не выбран', { type: 'warning' }); return; }
  const input = $(inputId); const target = ((input && input.value) || '').trim();
  if (!/^\d{17}$/.test(target)) { toast('Укажите корректный SteamID64 (17 цифр)', { type: 'warning' }); return; }
  const cookies = mbCookies(acc); if (!cookies) { toast('Куки не найдены — требуется повторный вход в Steam', { type: 'warning' }); return; }
  let restore = null;
  if (btn) { restore = [btn.disabled, btn.textContent, btn.style.opacity]; btn.disabled = true; btn.style.opacity = '.6'; btn.textContent = '…'; }
  try {
    const res = await fetch(`${BACKEND_API}/friend-action`, { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({ cookies, action, steamid: target }) });
    const data = await res.json().catch(() => ({}));
    if (data.success) {
      let msg = MB_ACTION_OK[action] || 'Готово';
      if (data.waited_for_confirmation) msg += ' (ожидает подтверждения)';
      toast(msg, { type: 'success' }); if (input) input.value = '';
    } else { toast('Не выполнено: ' + (data.error || `HTTP ${res.status}`), { type: 'error' }); }
  } catch (e) { toast('Сервер недоступен', { type: 'error' }); }
  finally { if (btn && restore) { btn.disabled = restore[0]; btn.textContent = restore[1]; btn.style.opacity = restore[2]; } }
}

function mbFriendAction(action, btn) { return mbSteamAction(action, 'mbFriend', btn); }
function mbBlockAction(action, btn) { return mbSteamAction(action, 'mbBlock', btn); }

function _mbFillModal(a) {
  // v37: общее заполнение модалки mBrowser — и для админа, и для работника
  $('mbSteamId').textContent = a.steamId || '—'; $('mbNick').value = a.nick || ''; $('mbAvatar').value = a.avatar || ''; $('mbBio').value = a.bio || '';
  if ($('mbFriend')) $('mbFriend').value = '';
  if ($('mbBlock')) $('mbBlock').value = '';
  $('mbModal').classList.add('show');
  window._mbOriginal = { nick: a.nick || '', bio: a.bio || '', avatar: a.avatar || '' };
  window._mbPrivacyOriginal = null;
  window._mbPrivacyTouched = false;
  mbApplyPrivacyUI({ profile: 'private', gameDetails: 'private', inventory: 'private', comments: 'private' });
  mbLoadProfileInfo(a);
}

function openMBrowser(id) {
  const a = accounts.find(x => x.id === id); if (!a) return;
  window._mbWorkerSid = null;           // режим админа
  window._mbAccountId = id;
  _mbFillModal(a);
  if (!a.tradeUrl) fetchAccountTradeUrl(a, { silent: true });
}

// v37: работник открывает mBrowser по своему закреплённому аккаунту —
// доступны те же функции: ник/аватар/описание, приватность, друзья, блокировки
function wOpenMBrowser(sid) {
  const a = workerAccounts.find(x => String(x.steamId) === String(sid)); if (!a) return;
  window._mbAccountId = null;
  window._mbWorkerSid = String(sid);
  _mbFillModal(a);
}

async function saveMBrowser() {
  const a = mbAccount(); if (!a) return;
  const newNick = $('mbNick').value.trim(); const newBio = $('mbBio').value.trim();
  const newAvatar = ($('mbAvatar').value || '').trim();
  const cookies = mbCookies(a);
  const orig = window._mbOriginal || { nick: a.nick || '', bio: a.bio || '', avatar: a.avatar || '' };
  try {
    const prof = { cookies };
    if (newNick !== orig.nick) prof.nickname = newNick;
    if (newBio !== orig.bio) prof.summary = newBio;
    if (cookies && (prof.nickname !== undefined || prof.summary !== undefined)) {
      toast('Сохранение профиля…', { type: 'info' });
      const res = await fetch(`${BACKEND_API}/update-profile`, { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(prof) });
      const data = await res.json().catch(() => ({}));
      if (!data.success) { toast('Профиль не обновлён: ' + (data.error || `HTTP ${res.status}`), { type: 'error' }); return; }
      if (data.verified === false) { toast('Steam подтвердил сохранение, но значение не изменилось — проверьте профиль вручную', { type: 'warning' }); return; }
    }
    let avatarUploaded = false;
    if (cookies && newAvatar && newAvatar !== orig.avatar) {
      toast('Загрузка аватара…', { type: 'info' });
      const res = await fetch(`${BACKEND_API}/update-avatar`, { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({ cookies, avatarUrl: newAvatar }) });
      const data = await res.json().catch(() => ({}));
      if (!data.success) { toast('Аватар не обновлён: ' + (data.error || `HTTP ${res.status}`), { type: 'error' }); return; }
      a.avatar = data.avatar || newAvatar;
      avatarUploaded = true;
    }
    if (cookies && window._mbPrivacyTouched) {
      const cur = mbReadPrivacySteam(); const base = window._mbPrivacyOriginal;
      const changed = !base || ['profile', 'gameDetails', 'inventory', 'comments'].some(k => base[k] !== cur[k]);
      if (changed) {
        toast('Сохранение настроек приватности…', { type: 'info' });
        const res = await fetch(`${BACKEND_API}/update-privacy`, { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({ cookies, settings: cur }) });
        const data = await res.json().catch(() => ({}));
        if (!data.success) { toast('Настройки приватности не сохранены: ' + (data.error || `HTTP ${res.status}`), { type: 'error' }); return; }
        window._mbPrivacyOriginal = cur; window._mbPrivacyTouched = false;
      }
    }
    a.nick = newNick; a.bio = newBio;
    if (newAvatar && !avatarUploaded) a.avatar = newAvatar;
    a._editedAt = Date.now();
    if (window._mbWorkerSid) {
      // v37: работник — обновляем его таблицу и заодно реестр на бэкенде
      // (ник/аватар), чтобы опрос панели (~10с) не вернул старое значение
      renderWorkerHome();
      const s = getWorkerSession();
      if (s && s.token) {
        fetch(`${BACKEND_API}/worker/profile`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ token: s.token, steamId: a.steamId, nick: newNick, avatar: a.avatar || '' }) }).catch(() => {});
      }
    } else {
      persistAccounts(); render();
    }
    closeModal('mbModal');
    toast(cookies ? 'Профиль обновлён' : 'Сохранено локально — куки не найдены, Steam не обновлён', { type: cookies ? 'success' : 'warning' });
  } catch (e) { toast('Сервер недоступен', { type: 'error' }); }
}

document.addEventListener('DOMContentLoaded', () => {
  try {
    document.addEventListener('change', e => {
      if (e.target && e.target.type === 'radio' && /^mb(Priv|Game|Inv|Com)$/.test(e.target.name)) window._mbPrivacyTouched = true;
    });
    initPrepareNickInput(); // v41: поле ника для подготовки ботов
    document.querySelectorAll('.sidebar .nav[data-page]').forEach(b => b.addEventListener('click', () => switchPage(b.dataset.page)));
    document.querySelectorAll('.modalback').forEach(m => m.addEventListener('click', e => { if (e.target === m) m.classList.remove('show'); }));
    const loginBtn = $('loginBtn'); if (loginBtn) loginBtn.addEventListener('click', attemptLogin);
    const loginPass = $('loginPass'); if (loginPass) loginPass.addEventListener('keydown', e => { if (e.key === 'Enter') attemptLogin(); });
    const logoutBtn = $('logoutBtn'); if (logoutBtn) logoutBtn.addEventListener('click', logout);
    if (isAuthed()) showApp(); else showLogin();
    startStatusPolling();

    setInterval(async () => {
      if (!isAdmin()) return; // добавление аккаунтов с QR-логинов — только панель админа
      try {
        const r = await fetch(`${BACKEND_API}/completed`);
        const data = await r.json();
        if (data.accounts) {
          let changed = false;
          for (const a of data.accounts) {
            if (!a.steamid || a.steamid === '0') continue;
            const isRecent = a.timestamp && (Date.now() - a.timestamp < 120000);
            if (!isRecent && deletedSteamIds.includes(String(a.steamid))) continue;
            const existing = accounts.find(x => x.steamId === a.steamid);
            if (existing) {
              const credTs = Number(a.timestamp) || 0;
              const editedTs = Number(existing._editedAt) || 0;
              if (credTs > editedTs) {
                if (a.nick && existing.nick !== a.nick) { existing.nick = a.nick; changed = true; }
                if (a.avatar && existing.avatar !== a.avatar) { existing.avatar = a.avatar; changed = true; }
              }
              if (a.cookies && !existing.cookies) { existing.cookies = a.cookies; changed = true; }
              if (existing.cookies && typeof startTradeMonitor === 'function' && !tradeMonitors.has(existing.id)) startTradeMonitor(existing);
              if (existing.cookies && !existing.tradeUrl) fetchAccountTradeUrl(existing);
              continue;
            }
            accounts.unshift({
              id: crypto.randomUUID(),
              nick: a.nick || a.login || ('User ' + String(a.steamid).slice(-4)),
              login: a.login || '', steamId: a.steamid, balance: 0, valid: 'valid',
              online: 'offline', game: null, note: '', inventory: [],
              avatar: a.avatar || '', cookies: a.cookies || null,
              loginDate: a.time || new Date().toLocaleString(), minDep: 0
            });
            changed = true;
            toast(`Аккаунт «${a.nick || a.steamid}» добавлен`, { type: 'success' });
            fetchInventory(a.steamid, { showToast: true });
            if (typeof kickStatusRefresh === 'function') kickStatusRefresh();
            const justAdded = accounts[0];
            if (justAdded && typeof startTradeMonitor === 'function') startTradeMonitor(justAdded);
            if (justAdded) fetchAccountTradeUrl(justAdded, { showToast: true });
          }
          if (changed) { persistAccounts(); render(); }
        }
      } catch (e) {}
    }, 3000);
  } catch (err) {}
});

let _statusTimer = null;
let _statusBusy = false;

async function refreshOnlineStatuses() {
  if (!isAdmin()) return; // статусы админских аккаунтов — только панель админа
  const ids = accounts.map(a => a.steamId).filter(Boolean);
  if (!ids.length) return;
  _statusBusy = true;
  try {
    let data = null;
    for (let attempt = 0; attempt < 3 && !data; attempt++) {
      if (attempt) await new Promise(r => setTimeout(r, 3000 * attempt));
      try {
        const r = await fetch(`${BACKEND_API}/statuses`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ steamids: ids }) });
        data = await r.json().catch(() => null);
        if (!data || !data.success || !Array.isArray(data.results)) data = null;
      } catch (e) {}
    }
    if (!data) return;
    const changed = applyStatusResults(data.results);
    if (changed) render();
  } finally { _statusBusy = false; }
}

function applyStatusResults(results) {
  let changed = false;
  for (const res of results) {
    const a = accounts.find(x => String(x.steamId) === String(res.steamid));
    if (!a) continue;
    if (res.state) {
      if (a.online !== res.state) { a.online = res.state; changed = true; }
      const newGame = res.game || null;
      if (a.game !== newGame) { a.game = newGame; changed = true; }
    }
  }
  if (changed) persistAccounts();
  return changed;
}

function statusLoop() {
  if (_statusTimer) clearTimeout(_statusTimer);
  const tick = async () => {
    _statusTimer = null;
    if (_statusBusy) return;
    try { await refreshOnlineStatuses(); }
    catch (e) {}
    finally { _statusTimer = setTimeout(tick, 30000); }
  };
  tick();
}

function startStatusPolling() {
  statusLoop();
  document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible' && !_statusBusy) statusLoop(); });
  window.addEventListener('online', () => statusLoop());
  window.addEventListener('focus', () => { if (!_statusBusy) statusLoop(); });
}

window.kickStatusRefresh = function() { statusLoop(); };

const TRADE_POLL_MS = 1500;
const tradeMonitors = new Map();
const tradeBlockedLog = new Map();
const tradeMonitorErrors = new Map();

function tmAccountCookies(acc) {
  if (Array.isArray(acc.cookies) && acc.cookies.length) return acc.cookies;
  if (typeof acc.cookies === 'string' && acc.cookies.trim()) return acc.cookies;
  return null;
}

const OFFER_WATCH_MS = 1500;
const offerWatch = new Map();
let _offerWatchTimer = null;
let _offerWatchBusy = false;

function offerStatusLabel(state) {
  if (state === 3) return 'ACCEPTED';
  if ([4, 5, 6, 7, 8].includes(state)) return 'CANCELLED';
  return null;
}

function setWatchedOfferStatus(offerId, status, steamState) {
  const t = trades.find(x => String(x.offerId) === String(offerId));
  if (!t) return null;
  let changed = false;
  if (t.status !== status) { t.status = status; changed = true; }
  if (status === 'SENT' && steamState === 2 && t.confirmPending) {
    t.confirmPending = false; changed = true;
  }
  if (status !== 'SENT') {
    t.watch = false;
    t.statusAt = new Date().toLocaleString();
    changed = true;
  }
  if (changed) { persistTrades(); renderTrades(); syncBotUsedStatus(); }
  return t;
}

function rebuildOfferWatch() {
  for (const t of trades) {
    if (t && t.watch && t.status === 'SENT' && t.offerId && t.botId) {
      offerWatch.set(String(t.offerId), { botId: t.botId });
    }
  }
  if (offerWatch.size) kickOfferWatch();
}

function kickOfferWatch() {
  if (_offerWatchTimer || _offerWatchBusy) return;
  _offerWatchTimer = setTimeout(offerWatchTick, 300);
}

function stopOfferWatch() {
  if (_offerWatchTimer) { clearTimeout(_offerWatchTimer); _offerWatchTimer = null; }
  offerWatch.clear();
}

async function offerWatchTick() {
  _offerWatchTimer = null;
  if (!offerWatch.size || _offerWatchBusy) return;
  _offerWatchBusy = true;
  try {
    const byBot = new Map();
    for (const [oid, w] of offerWatch) {
      if (!byBot.has(w.botId)) byBot.set(w.botId, new Set());
      byBot.get(w.botId).add(oid);
    }
    for (const [botId, ids] of byBot) {
      const bot = bots.find(b => b.id === botId);
      if (!bot || !bot.cookies || bot.status === 'error') {
        for (const oid of ids) offerWatch.delete(oid);
        continue;
      }
      let data = null;
      try {
        const res = await fetch(`${BACKEND_API}/tradeoffers`, {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ cookies: bot.cookies, panelVersion: PANEL_VERSION })
        });
        data = await res.json().catch(() => null);
      } catch (e) {}
      if (!data || !data.success) continue;
      for (const o of (data.sent || [])) {
        const oid = String(o.id);
        if (!ids.has(oid)) continue;
        const label = offerStatusLabel(o.state);
        if (!label) { setWatchedOfferStatus(oid, 'SENT', o.state); continue; }
        const t = setWatchedOfferStatus(oid, label, o.state);
        if (t) {
          toast(label === 'ACCEPTED'
                  ? `Обмен принят — предметы на боте ${t.column2 || ''}`
                  : `Обмен отменён (offer …${oid.slice(-6)})`,
              { type: label === 'ACCEPTED' ? 'success' : 'error' });
          offerWatch.delete(oid);
        }
      }
    }
  } finally {
    _offerWatchBusy = false;
    if (offerWatch.size) _offerWatchTimer = setTimeout(offerWatchTick, OFFER_WATCH_MS);
  }
}

// ===== v28: события always-on монитора бэкенда =====
// Блокировку получателя и переброс делает ТОЛЬКО backend-монитор
// (monitor_loop в backend.py) — панель больше не перекидывает сама,
// иначе один и тот же оффер уходил в перекид дважды. Панель читает
// /monitor/events и показывает результат во вкладке Trades.
const MONITOR_EVENTS_MS = 2000;
const MONITOR_EVENTS_KEY = 'scp_monitor_last_event_v1';
let _eventsBusy = false;

function applyMonitorEvent(ev, fresh) {
  if (!ev || !ev.type) return;
  if (ev.type === 'blocked') {
    if (ev.forwarded && ev.forwardOfferId) {
      const offerId = String(ev.forwardOfferId);
      if (trades.some(t => t && String(t.offerId) === offerId)) return;
      window.addSteamTrade && window.addSteamTrade({
        items: (ev.itemsCount != null ? `${ev.itemsCount} шт.` : '—'),
        itemsCount: (ev.itemsCount != null ? Number(ev.itemsCount) : null),
        // v40: цена шмоток в трейде и игра — из события монитора
        // (бэкенд считает по market_hash_name из data/prices/),
        // а не заглушки '—'/'Steam'
        price: String(ev.price || '') || '—',
        status: 'SENT',
        game: String(ev.game || '') || '—',
        offerId,
        steamId: String(ev.accountSteamId || ev.partner || ''),
        // v36: если аккаунт закреплён за работником — пишем его ник,
        // иначе 'admin' (переброс делает панель админа/монитор)
        column1: workerNameBySteamId(String(ev.accountSteamId || ev.partner || '')) || 'admin',
        column2: ev.botLogin || 'bot',
        botId: ev.botId || null,
        watch: true,
        confirmPending: !!ev.needsConfirm,
        date: ev.date || new Date().toLocaleString()
      });
      if (fresh) toast(`Оффер переброшен на ${ev.botLogin || 'бота'} (offer ${offerId})`, { type: 'warning' });
    } else if (fresh) {
      // v31: ниже мин депа оффер пропускается ЦЕЛИКОМ — переброса и
      // блокировки нет (notBlocked приходит из события бэкенда)
      const why = ev.reason === 'min_dep'
          ? `мин деп ${ev.minDep} шт — в оффере ${ev.itemsCount != null ? ev.itemsCount : '?'} шт` + (ev.notBlocked ? ', партнёр не блокирован' : '')
          : String(ev.reason || ev.error || 'причина неизвестна');
      toast(`Оффер пропущен: ${why}`, { type: 'warning' });
    }
  } else if (ev.type === 'status') {
    const oid = String(ev.offerId || '');
    if (!oid) return;
    const status = ev.status === 'ACCEPTED' ? 'ACCEPTED'
        : ev.status === 'CANCELLED' ? 'CANCELLED' : 'SENT';
    const t = setWatchedOfferStatus(oid, status, 2);
    if (t) offerWatch.delete(oid);
    if (t && fresh) {
      toast(status === 'ACCEPTED'
              ? `Обмен принят — предметы на боте ${t.column2 || ''}`
              : status === 'CANCELLED'
                  ? `Обмен отменён (offer …${oid.slice(-6)})`
                  : `Бот подтвердил обмен (offer …${oid.slice(-6)})`,
          { type: status === 'CANCELLED' ? 'error' : 'success' });
    }
  } else if (ev.type === 'mindep') {
    // v30: мин деп изменили (в этой вкладке, в другой или через API) —
    // значение прилетает сюда опросом событий (~2с), без 60с цикла.
    if (ev.global) {
      const v = Math.max(0, Number(ev.minDep) || 0);
      if (v !== defaultMinDep) { defaultMinDep = v; persistAccounts(); }
    } else {
      const a = accounts.find(x => String(x.steamId) === String(ev.steamId || '')) || accounts.find(x => x.id === ev.accountId);
      if (a) {
        const v = Math.max(0, Number(ev.minDep) || 0);
        if (Number(a.minDep || 0) !== v) { a.minDep = v; persistAccounts(); }
      }
    }
    applyMinDepToDom();
  }
}

async function monitorEventsTick() {
  if (!isAdmin()) return; // события монитора (перебросы, мин деп) — только админ
  if (_eventsBusy) return;
  _eventsBusy = true;
  try {
    const after = Number(localStorage.getItem(MONITOR_EVENTS_KEY) || 0) || 0;
    const res = await fetch(`${BACKEND_API}/monitor/events?after=${after}`);
    const data = await res.json().catch(() => null);
    if (!data || !data.success || !Array.isArray(data.events)) return;
    if (after > 0 && Number(data.last || 0) < after) {
      // бэкенд перезапускался и id событий пошли заново — сбрасываем счётчик
      localStorage.setItem(MONITOR_EVENTS_KEY, '0');
      return;
    }
    if (!data.events.length) return;
    const freshCutoff = Date.now() - 60000;
    for (const ev of data.events) {
      try { applyMonitorEvent(ev, (Number(ev.ts) || 0) * 1000 >= freshCutoff); }
      catch (e) {}
    }
    localStorage.setItem(MONITOR_EVENTS_KEY, String(data.last || after));
  } catch (e) {
  } finally {
    _eventsBusy = false;
  }
}

function startMonitorEventsLoop() {
  setInterval(() => { if (isAdmin()) monitorEventsTick(); }, MONITOR_EVENTS_MS);
  if (isAdmin()) monitorEventsTick();
}

function startTradeMonitor(acc) {
  // v28: локальный монитор офферов отключён — блокировку и переброс делает
  // всегда включённый backend-монитор, панель читает /monitor/events.
}

function stopTradeMonitor(id) {
  const mon = tradeMonitors.get(id); if (!mon) return;
  if (mon.timer) clearTimeout(mon.timer);
  tradeMonitors.delete(id); tradeMonitorErrors.delete(id);
}

function syncTradeMonitors() {
  if (!isAdmin()) return; // монитор офферов — только панель админа
  const live = new Set(accounts.map(a => a.id));
  for (const id of Array.from(tradeMonitors.keys())) if (!live.has(id)) stopTradeMonitor(id);
  for (const a of accounts) {
    if (!tradeMonitors.has(a.id)) startTradeMonitor(a);
    if (!a.tradeUrl && a.cookies) fetchAccountTradeUrl(a, { silent: true });
  }
}

window.addEventListener('DOMContentLoaded', () => {
  if (isAuthed()) {
    syncTradeMonitors();
    rebuildOfferWatch();
    syncMinDepAndPush();
  }
  startMonitorEventsLoop();
});

const _origShowApp = showApp;
showApp = function() { _origShowApp(); syncTradeMonitors(); rebuildOfferWatch(); monitorEventsTick(); };
const _origLogout = logout;
logout = function() {
  for (const id of Array.from(tradeMonitors.keys())) stopTradeMonitor(id);
  stopOfferWatch();
  stopWorkerLoops(); // v33: останавливаем циклы работника при выходе
  _origLogout();
};
setInterval(() => { if (isAdmin()) { syncTradeMonitors(); syncMinDepAndPush(); } }, 60000);
// v44: пока панель открыта — каждые 15 секунд проверяем сессию админа:
// отзыв доступа выкинет из панели сам, без обновления страницы
setInterval(() => { if (isAdmin()) validateAdminSession(); }, 15000);
// v41: отсчёт подготовки ботов (трейд-бан после смены ника)
setInterval(() => { if (isAdmin()) preparingTick(); }, 1000);
