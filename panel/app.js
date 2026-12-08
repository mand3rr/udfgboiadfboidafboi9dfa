const AUTH_KEY = 'scp_auth_v1';
const ACCOUNTS_KEY = 'scp_accounts_v1';
const BOTS_KEY = 'scp_bots_v1';
const TRADES_KEY = 'scp_trades_v1';
const DELETED_KEY = 'scp_deleted_v1';
const API_BASE_URL = '/api';

// FIX: адрес backend-сервера (backend.py слушает порт 8082) вынесен в константу —
// раньше был захардкожен в каждом fetch.
const BACKEND_API = 'http://localhost:8082';

console.log('[scp] app.js v20 loaded (SVG-иконки в графе «Действия»: печенька для куки, планета для mBrowser)');

// --- SVG-иконки для кнопок (графа «Действия» + боты) --------------------
// Все на currentColor — цвет подхватывается из CSS .iconbtn (не зависит
// от style.css на машине пользователя). Формы из Lucide v1.89 (ISC-лицензия),
// планета собрана вручную (у Lucide её нет): круг + наклонённое кольцо.
const ICONS = {
  // Печенье: круг с надкусанным краем и крошками-чипсами
  cookie: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M11.496 2c.324-.016.558.292.529.615a4 4 0 0 0 4.235 4.368.713.713 0 0 1 .758.757 4 4 0 0 0 4.366 4.237c.323-.03.63.204.614.527a10 10 0 0 1-2.915 6.566A1 1 0 1 1 4.93 4.918 10 10 0 0 1 11.496 2"/><path d="M11 17h.01"/><path d="M12 12h.01"/><path d="M16 16h.01"/><path d="M16 3h.01"/><path d="M21 4h.01"/><path d="M21 8h.01"/><path d="M7 14h.01"/><path d="M9 8h.01"/></svg>',
  // Планета с кольцом: mBrowser
  planet: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="5.5"/><path d="M20.8 7.6c1.5 1 2.2 2 1.9 2.9-.5 1.7-4.7 2.2-10.4 1.4C6.6 11.1 2.8 9.3 3.3 7.6c.3-.9 1.4-1.4 3-1.7"/><path d="M5.6 6.2C4.7 5.4 4.3 4.7 4.5 4c.5-1.4 4.6-1.5 9.5-.4 3.4.8 6 2 6.6 3"/></svg>',
  // Копирование Steam ID: жетон с ID
  copyId: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="4" width="16" height="16" rx="2.5"/><path d="M8 9.5h8M8 12.5h5M8 15.5h8"/></svg>',
  // Копирование (трейд-ссылка): две стопки
  copy: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><rect x="8" y="8" width="12" height="12" rx="2.5"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/></svg>',
  // Обновление сессии: круговая стрелка
  refresh: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8"/><path d="M21 3v5h-5"/><path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16"/><path d="M8 16H3v5"/></svg>',
  // Удаление: корзина
  trash: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M10 11v6"/><path d="M14 11v6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6"/><path d="M3 6h18"/><path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/></svg>'
};

// Версия панели: отправляется с каждым /tradeoffers-запросом монитора.
// Бэкенд печатает её в терминал при первом опросе — если в браузере
// исполняется старая версия app.js, это будет видно сразу в логе.
const PANEL_VERSION = 20;

const CREDENTIALS = { user: 'admin', pass: 'admin' };

const backend = {
  listAccounts: () => fetch(`${API_BASE_URL}/accounts`),
  updateAccount: (id, payload) => fetch(`${API_BASE_URL}/accounts/${encodeURIComponent(id)}`, {method:'PATCH', headers:{'Content-Type':'application/json'}, body:JSON.stringify(payload)}),
  deleteAccount: id => fetch(`${API_BASE_URL}/accounts/${encodeURIComponent(id)}`, {method:'DELETE'}),
  inventory: id => fetch(`${API_BASE_URL}/accounts/${encodeURIComponent(id)}/inventory`)
};

let accounts = [];
let bots = [];
let trades = [];
let deletedSteamIds = [];
let editingId = null;

const $ = id => document.getElementById(id);

function isAuthed() { return sessionStorage.getItem(AUTH_KEY) === '1'; }
function setAuthed(v) { if (v) sessionStorage.setItem(AUTH_KEY, '1'); else sessionStorage.removeItem(AUTH_KEY); }

function showApp() {
  $('loginScreen').style.display = 'none';
  $('app').style.display = 'flex';
  loadData(); render(); renderTrades(); renderBots();
}

function showLogin() {
  $('app').style.display = 'none';
  $('loginScreen').style.display = 'flex';
  $('loginError').textContent = '';
  $('loginUser').value = '';
  $('loginPass').value = '';
}

function attemptLogin() {
  const u = ($('loginUser').value || '').trim().toLowerCase();
  const p = ($('loginPass').value || '').trim();
  if (u === CREDENTIALS.user && p === CREDENTIALS.pass) {
    setAuthed(true); showApp();
  } else {
    $('loginError').textContent = 'Неверный логин или пароль';
  }
}

function logout() { setAuthed(false); showLogin(); }

function loadData() {
  try { accounts = JSON.parse(localStorage.getItem(ACCOUNTS_KEY) || '[]'); } catch { accounts = []; }
  try { bots = JSON.parse(localStorage.getItem(BOTS_KEY) || '[]'); } catch { bots = []; }
  try { trades = JSON.parse(localStorage.getItem(TRADES_KEY) || '[]'); } catch { trades = []; }
  try { deletedSteamIds = JSON.parse(localStorage.getItem(DELETED_KEY) || '[]'); } catch { deletedSteamIds = []; }
}

function persistAccounts() { localStorage.setItem(ACCOUNTS_KEY, JSON.stringify(accounts)); }
function persistBots() { localStorage.setItem(BOTS_KEY, JSON.stringify(bots)); }
function persistTrades() { localStorage.setItem(TRADES_KEY, JSON.stringify(trades)); }
function persistDeleted() { localStorage.setItem(DELETED_KEY, JSON.stringify(deletedSteamIds)); }

// FIX: экранирование было no-op (каждый символ заменялся на самого себя) —
// никнейм с < > & ломал разметку таблицы. Теперь настоящие HTML-сущности.
function escapeHtml(v = '') {
  return String(v).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

// Анимация «крутится» для кнопки «Обновить сессию» (↻) на время запроса
// к /check-session. Стиль инъектим из JS, чтобы не зависеть от style.css.
(() => {
  const s = document.createElement('style');
  s.textContent = '.iconbtn.spin{animation:scp-rotate 0.9s linear infinite}'
      + '@keyframes scp-rotate{from{transform:rotate(0)}to{transform:rotate(360deg)}}';
  document.head.appendChild(s);
})();

// FIX: toast теперь не падает, если #toast отсутствует в DOM.
function toast(msg) {
  const t = $('toast');
  if (!t) return;
  t.textContent = msg; t.classList.add('show');
  setTimeout(() => t.classList.remove('show'), 2200);
}

function switchPage(page) {
  const pages = {home:'homePage', trades:'tradesPage', actions:'actionsPage', bots:'botsPage'};
  Object.values(pages).forEach(id => $(id).style.display = 'none');
  $(pages[page] || 'homePage').style.display = 'block';
  const titles = { home:'Главная', trades:'Trades', actions:'Действия', bots:'Боты' };
  $('pageTitle').textContent = titles[page] || titles.home;
  document.querySelectorAll('.sidebar .nav[data-page]').forEach(b => b.classList.toggle('active', b.dataset.page === page));
  if (page === 'trades') renderTrades();
  if (page === 'bots') renderBots();
}

function render() {
  const body = $('rows');
  if (!accounts.length) {
    body.innerHTML = '<tr><td colspan="10" class="empty"><div class="emptyicon">◈</div><strong>Аккаунтов пока нет</strong>Добавьте первый через вкладку «Боты».</td></tr>';
  } else {
    body.innerHTML = accounts.map((a, i) => `<tr>
      <td style="color:#858ba3">${i+1}</td>
      <td><div style="display:flex;align-items:center;gap:10px"><a href="https://steamcommunity.com/profiles/${escapeHtml(a.steamId)}" target="_blank" rel="noopener" title="Открыть профиль Steam" style="display:flex;align-items:center;gap:10px;text-decoration:none;color:inherit;cursor:pointer"><div style="width:32px;height:32px;border-radius:9px;background:#2a1018;overflow:hidden;display:grid;place-items:center;color:#ffc0c8">${a.avatar ? `<img src="${escapeHtml(a.avatar)}" style="width:100%;height:100%;object-fit:cover">` : '◉'}</div><span>${escapeHtml(a.nick || a.login || '—')}</span></a></div></td>
      <td class="steamid">${escapeHtml(a.steamId)}</td>
      <td><button class="balance" onclick="openInventory('${a.id}')">${Number(a.balance || 0).toFixed(2)} $　↗</button></td>
      <td><span class="status ${a.valid === 'valid' ? 'valid' : 'invalid'}">${a.valid === 'valid' ? '● VALID' : '● NOT VALID'}</span></td>
      <td>${presenceHtml(a)}</td>
      <td class="login-date">${escapeHtml(a.loginDate || '—')}</td>
      <td><input class="min-dep" type="number" value="${a.minDep || 0}" min="0" onchange="updateMinDep('${a.id}',this.value)"></td>
      <td><input class="note" value="${escapeHtml(a.note || '')}" placeholder="Добавить заметку..." onchange="updateNote('${a.id}',this.value)"></td>
      <td><div class="actions"><button class="iconbtn" title="Копировать Steam ID" onclick="copySteamId('${a.id}')">${ICONS.copyId}</button><button class="iconbtn" title="Копировать куки" onclick="copyCookies('${a.id}')">${ICONS.cookie}</button><button class="iconbtn" title="mBrowser" onclick="openMBrowser('${a.id}')">${ICONS.planet}</button><button class="iconbtn" title="Обновить сессию" onclick="refreshSession('${a.id}', this)">${ICONS.refresh}</button><button class="iconbtn danger" title="Удалить" onclick="removeAccount('${a.id}')">${ICONS.trash}</button></div></td>
    </tr>`).join('');
  }
  $('onlineCount').textContent = `Онлайн: ${accounts.filter(a => a.online && a.online !== 'offline').length}`;
  $('accountCount').textContent = `Аккаунтов: ${accounts.length}`;
  $('shownCount').textContent = `Показано ${accounts.length} аккаунтов`;
}

// Графа «В сети» — HTML по состоянию из чекера (a.state + a.game):
// online → зелёный ONLINE; away → жёлтый AWAY; ingame → зелёный В ИГРЕ
// + название игры в скобках; offline → серый OFFLINE. Состояние живёт
// в a.online ('online'|'away'|'ingame'|'offline'), игра — в a.game.
function presenceHtml(a) {
  const st = a.online || 'offline';
  const base = 'display:inline-flex;align-items:center;gap:7px;font-size:11px;font-weight:700;letter-spacing:.4px';
  if (st === 'ingame') {
    const g = a.game ? ` (${escapeHtml(a.game)})` : '';
    return `<span style="${base};color:#6ff08f"><i style="width:7px;height:7px;border-radius:50%;background:#6ff08f;box-shadow:0 0 6px #6ff08f"></i>В ИГРЕ${g}</span>`;
  }
  if (st === 'online') {
    return `<span style="${base};color:#6ff08f"><i style="width:7px;height:7px;border-radius:50%;background:#6ff08f;box-shadow:0 0 6px #6ff08f"></i>ONLINE</span>`;
  }
  if (st === 'away') {
    return `<span style="${base};color:#e8c46f"><i style="width:7px;height:7px;border-radius:50%;background:#e8c46f;box-shadow:0 0 6px #e8c46f"></i>AWAY</span>`;
  }
  return `<span style="${base};color:#858ba3"><i style="width:7px;height:7px;border-radius:50%;background:#5a5f74"></i>OFFLINE</span>`;
}

function updateNote(id, value) { const a = accounts.find(x => x.id === id); if (a) { a.note = value; persistAccounts(); } }
function updateMinDep(id, value) { const a = accounts.find(x => x.id === id); if (a) { a.minDep = Number(value); persistAccounts(); } }
function copySteamId(id) { const a = accounts.find(x => x.id === id); if (!a) return; navigator.clipboard?.writeText(a.steamId).then(() => toast('Steam ID скопирован')).catch(() => toast('Не удалось скопировать')); }

function openEdit(id) {
  const a = accounts.find(x => x.id === id); if (!a) return;
  editingId = id;
  $('editNick').value = a.nick || ''; $('editAvatar').value = a.avatar || ''; $('editBio').value = a.bio || ''; $('editValid').value = a.valid || 'valid'; $('friendId').value = a.friendId || ''; $('blockId').value = a.blockId || ''; $('privacy').value = a.privacy || 'Не задана'; $('editMeta').value = a.meta || '';
  $('editModal').classList.add('show');
}

function saveEdit() {
  const a = accounts.find(x => x.id === editingId); if (!a) return;
  Object.assign(a, { nick: $('editNick').value, avatar: $('editAvatar').value, bio: $('editBio').value, valid: $('editValid').value, friendId: $('friendId').value, blockId: $('blockId').value, privacy: $('privacy').value, meta: $('editMeta').value });
  persistAccounts(); render(); closeModal('editModal'); toast('Изменения сохранены');
}

function removeAccount(id) {
  const a = accounts.find(x => x.id === id); if (!a) return;
  if (!confirm(`Удалить запись ${a.nick || a.steamId}?`)) return;
  if (a.steamId && !deletedSteamIds.includes(a.steamId)) { deletedSteamIds.push(a.steamId); persistDeleted(); }
  accounts = accounts.filter(x => x.id !== id);
  if (typeof stopTradeMonitor === 'function') stopTradeMonitor(id); // монитор трейдов глушим тоже
  persistAccounts(); render(); toast('Запись удалена');
}

// --- Инвентарь через LOLZTEAM Market API (роут backend /inventory) ---
// Данные: a.inventory = [{game, value, itemCount, tradableCount,
// untradableCount, tradableValue, error?}] — цены в USD,
// a.balance = общая стоимость инвентаря ($), a.inventoryUpdatedAt — ts.
const INV_STALE_MS = 30 * 60 * 1000; // через 30 мин при открытии — автообновление
const invLoading = new Set();        // steamid, которые парсятся прямо сейчас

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
  persistAccounts();
  render();
  // если модалка этого аккаунта открыта — обновляем её содержимое
  if (window._invAccountId && window._invAccountId === acc.id) {
    renderInventoryModal(acc);
  }
}

async function fetchInventory(steamid, opts = {}) {
  if (!steamid || steamid === '0' || invLoading.has(steamid)) return null;
  invLoading.add(steamid);
  if (opts.showToast) toast('Парсинг инвентаря (LOLZTEAM): CS2, Dota 2, Rust...');
  try {
    const res = await fetch(`${BACKEND_API}/inventory`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ steamid, force: !!opts.force })
    });
    const data = await res.json().catch(() => ({}));
    if (!data.success) {
      if (opts.showToast) toast('Ошибка инвентаря: ' + (data.error || `HTTP ${res.status}`));
      return null;
    }
    const acc = accounts.find(x => x.steamId === steamid);
    if (acc) applyInventoryData(acc, data);
    if (opts.showToast) toast(`Инвентарь: ${money(data.total.value)} · трейдбл ${money(data.total.tradableValue)}`);
    return data;
  } catch (e) {
    if (opts.showToast) toast('Ошибка сети: ' + e.message);
    return null;
  } finally {
    invLoading.delete(steamid);
  }
}

function renderInventoryModal(a) {
  const games = Array.isArray(a.inventory) ? a.inventory : [];
  const hasData = games.length > 0;
  $('inventoryList').innerHTML = hasData ? games.map(g => `
    <div class="gamecard">
      <div>
        <strong>${escapeHtml(g.game)}</strong>
        <small>Трейдбл: <b style="color:#7ee0a3">${Number(g.tradableCount || 0)}</b> шт · ${money(g.tradableValue)}&nbsp;&nbsp;·&nbsp;&nbsp;Антрейдбл: <b style="color:#ffb36b">${Number(g.untradableCount || 0)}</b> шт</small>
        ${g.error ? `<div style="font-size:11px;color:#ff8f9c;margin-top:2px">LOLZ: ${escapeHtml(g.error)}</div>` : ''}
      </div>
      <span class="gamevalue">${money(g.value)}</span>
    </div>`).join('') : '<div class="empty" style="height:100px;padding:28px">Нет данных об инвентаре.</div>';

  const t = inventoryTotals(games);
  $('inventoryTotal').textContent = money(t.value);
  const s = $('invSummary');
  if (s) s.innerHTML = hasData ? `
    <div style="display:flex;justify-content:space-between;font-size:12.5px;color:#b09098">
      <span>Трейдбл предметы</span><b style="color:#7ee0a3">${t.tradableCount} шт · ${money(t.tradableValue)}</b>
    </div>
    <div style="display:flex;justify-content:space-between;font-size:12.5px;color:#b09098">
      <span>Антрейдбл предметы</span><b style="color:#ffb36b">${t.untradableCount} шт</b>
    </div>` : '';
  const upd = $('inventoryUpdated');
  if (upd) upd.textContent = a.inventoryUpdatedAt
      ? 'Цены: LOLZ Market · обновлено ' + new Date(a.inventoryUpdatedAt).toLocaleString()
      : 'Цены: LOLZ Market (api.lzt.market) · CS2 / Dota 2 / Rust';
}

function openInventory(id) {
  const a = accounts.find(x => x.id === id); if (!a) return;
  window._invAccountId = id;
  $('inventoryTitle').textContent = `Инвентарь · ${a.nick || a.steamId}`;
  renderInventoryModal(a);
  $('inventoryModal').classList.add('show');
  // данных нет / устарели (>30 мин) — тянем свежие с LOLZTEAM
  const stale = !a.inventoryUpdatedAt || Date.now() - a.inventoryUpdatedAt > INV_STALE_MS;
  if (!Array.isArray(a.inventory) || !a.inventory.length || stale) {
    fetchInventory(a.steamId, { force: stale, showToast: !a.inventory || !a.inventory.length });
  }
}

function refreshInventoryModal() {
  const a = accounts.find(x => x.id === window._invAccountId); if (!a) return;
  if (!a.steamId || a.steamId === '0') { toast('У аккаунта нет Steam ID'); return; }
  fetchInventory(a.steamId, { force: true, showToast: true });
}

function closeModal(id) { const el = $(id); if (el) el.classList.remove('show'); }

function renderTrades() {
  const body = $('tradeRows');
  if (!trades.length) {
    body.innerHTML = '<tr><td colspan="10" class="empty"><div class="emptyicon">⇄</div><strong>Обменов пока нет</strong>Здесь появится история обменов.</td></tr>';
  } else {
    body.innerHTML = trades.map((t, i) => `<tr>
      <td style="color:#858ba3">${i+1}</td>
      <td>${escapeHtml(t.items || '—')}</td>
      <td class="trade-price">${escapeHtml(t.price || '—')}</td>
      <td><span class="trade-status ${t.status === 'Завершён' ? 'completed' : t.status === 'Ожидание' ? 'pending' : t.status === 'Отменён' ? 'cancelled' : ''}">${escapeHtml(t.status || '—')}</span></td>
      <td>${escapeHtml(t.game || '—')}</td>
      <td class="steamid">${escapeHtml(t.offerId || '—')}</td>
      <td class="steamid">${escapeHtml(t.steamId || '—')}</td>
      <td>${escapeHtml(t.column1 || '—')}</td>
      <td>${escapeHtml(t.column2 || '—')}</td>
      <td>${escapeHtml(t.date || '—')}</td>
    </tr>`).join('');
  }
  $('tradeCount').textContent = `Показано ${trades.length} обменов`;
}

window.addSteamTrade = function(data) { trades.push(data || {}); persistTrades(); renderTrades(); };

function getActionSteamId() { return $('actionSteamId').value.trim() || '76561198094436639'; }
function actionRequestPin() { toast(`Запрос закрепления · ${getActionSteamId()}`); }
function actionCheckOfferSwap() { toast(`Проверка сессии в подмене офферов · ${getActionSteamId()}`); }
function actionCheckAutologinMaFile() { toast(`Проверка сессии в мафайлах автологин · ${getActionSteamId()}`); }
function actionCheckMaFileGenerated() { toast(`Проверка генерации мафайла · ${getActionSteamId()}`); }
function actionCheckAuthorizations() { toast(`Проверка в авторизациях · ${getActionSteamId()}`); }

function renderBots() {
  const body = $('botRows');
  if (!bots.length) {
    body.innerHTML = '<tr><td colspan="6" class="empty"><div class="emptyicon">🤖</div><strong>Ботов пока нет</strong>Заполните форму выше.</td></tr>';
  } else {
    body.innerHTML = bots.map((b, i) => {
      // статус: логинится / готов / ошибка
      const busy = b.status === 'logging-in';
      const err = b.status === 'error';
      const statusHtml = busy
          ? '<span class="status" style="color:#e0b34d">● ЛОГИН…</span>'
          : err
              ? `<span class="status invalid" title="${escapeHtml(b.error || '')}">● ОШИБКА</span>`
              : '<span class="status valid">● READY</span>';
      const steamidHtml = b.steamId
          ? `<span class="steamid" style="cursor:pointer" title="Клик — скопировать SteamID" onclick="copyBotSteamId('${b.id}')">${escapeHtml(b.steamId)}</span>`
          : (busy ? '—' : '<span style="color:#6b5a70">ожидание</span>');
      let tradeHtml;
      if (b.tradeUrl) {
        tradeHtml = `<div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap">
          <code style="font-size:11px;color:#8fd19e;max-width:220px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${escapeHtml(b.tradeUrl)}">${escapeHtml(b.tradeUrl)}</code>
          <button class="iconbtn" title="Скопировать трейд-ссылку" onclick="copyBotTradeUrl('${b.id}')">${ICONS.copy}</button>
        </div>`;
      } else if (err) {
        tradeHtml = '<span style="color:#6b5a70">—</span>';
      } else {
        tradeHtml = `<button class="balance" onclick="getBotTradeLink('${b.id}')" ${busy ? 'disabled' : ''}>${busy ? 'ждём…' : 'получить ↗'}</button>`;
      }
      return `<tr>
      <td style="color:#858ba3">${i+1}</td>
      <td>${escapeHtml(b.login)}${err ? `<div style="font-size:10px;color:#e36d6d;max-width:200px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap" title="${escapeHtml(b.error || '')}">${escapeHtml(b.error || '')}</div>` : ''}</td>
      <td>${steamidHtml}</td>
      <td>${statusHtml}</td>
      <td>${tradeHtml}</td>
      <td><div class="actions"><button class="iconbtn danger" title="Удалить" onclick="removeBot('${b.id}')">${ICONS.trash}</button></div></td>
    </tr>`;
    }).join('');
  }
  $('botCount').textContent = `Показано ${bots.length} ботов`;
}

async function addBot() {
  const login = $('botLogin').value.trim(); const pass = $('botPass').value; const file = $('botMaFile').files[0];
  if (!login || !pass) { toast('Логин и пароль обязательны'); return; }
  let maFileContent = null;
  if (file) { try { maFileContent = await file.text(); } catch { toast('Не удалось прочитать maFile'); return; } }
  const bot = { id: crypto.randomUUID(), login, password: pass, maFile: maFileContent, steamId: null, tradeUrl: null, status: 'logging-in', error: null, added: Date.now() };
  bots.push(bot); persistBots(); renderBots();
  $('botLogin').value = ''; $('botPass').value = ''; $('botMaFile').value = '';
  updateMaFileLabel(null);

  // Реальный логин бота: POST /bot-login → логин+пароль+maFile →
  // шифрование пароля (RSA-OAEP+AES), BeginAuthSession (прото),
  // TOTP из shared_secret, Poll → refresh_token → куки бота.
  try {
    const res = await fetch(`${BACKEND_API}/bot-login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ login, password: pass, maFile: maFileContent })
    });
    const data = await res.json().catch(() => ({}));
    if (!data.success) {
      bot.status = 'error';
      bot.error = data.error || `HTTP ${res.status}`;
      toast(`Бот не залогинился: ${bot.error}`);
    } else {
      bot.status = 'ready';
      bot.steamId = data.steamid || null;
      bot.cookies = data.cookies || null;
      bot.nick = data.nick || '';
      bot.avatar = data.avatar || '';
      toast(`Бот ${login} залогинен${bot.steamId ? ` (${bot.steamId})` : ''}`);
      // сразу после логина получаем трейд-ссылку (privacy-страница с куками бота)
      if (bot.steamId && bot.cookies) getBotTradeLink(bot.id, { silent: true });
    }
  } catch (e) {
    bot.status = 'error';
    bot.error = String(e);
    toast(`Бэкенд недоступен: ${e}`);
  }
  persistBots(); renderBots();
}

// Трейд-ссылка бота: POST /bot-trade-link → GET privacy-страницы
// steamcommunity.com/profiles/<id>/tradeoffers/privacy с куками бота.
async function getBotTradeLink(id, opts = {}) {
  const b = bots.find(x => x.id === id); if (!b) return;
  if (!b.steamId || !b.cookies) {
    toast('Сначала дождитесь логина бота (SteamID появится в таблице)');
    return;
  }
  try {
    const res = await fetch(`${BACKEND_API}/bot-trade-link`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ steamid: b.steamId, cookies: b.cookies })
    });
    const data = await res.json().catch(() => ({}));
    if (!data.success) {
      if (!opts.silent) toast(`Не вышло: ${data.error || `HTTP ${res.status}`}`);
      return;
    }
    b.tradeUrl = data.trade_url;
    persistBots(); renderBots();
    if (!opts.silent) toast('Трейд-ссылка получена');
  } catch (e) {
    if (!opts.silent) toast(`Бэкенд недоступен: ${e}`);
  }
}

function copyBotTradeUrl(id) {
  const b = bots.find(x => x.id === id); if (!b || !b.tradeUrl) { toast('Ссылка ещё не получена'); return; }
  navigator.clipboard?.writeText(b.tradeUrl).then(() => toast('Трейд-ссылка скопирована')).catch(() => toast('Не удалось скопировать'));
}

function copyBotSteamId(id) {
  const b = bots.find(x => x.id === id); if (!b || !b.steamId) { toast('SteamID ещё нет'); return; }
  navigator.clipboard?.writeText(b.steamId).then(() => toast('SteamID скопирован')).catch(() => toast('Не удалось скопировать'));
}

// «Кнопка выбора файла» maFile: <label> в цвет панели (тёмная, как поля
// формы), сам <input type=file> скрыт. При выборе показываем имя файла,
// при сбросе (добавили бота) — снова «Выберите файл…».
function updateMaFileLabel(file) {
  const el = $('botMaFileLabel'); if (!el) return;
  el.textContent = file ? file.name : 'Выберите файл…';
  el.style.color = file ? '#e8c7d4' : '#c9b6c2';
}
document.addEventListener('DOMContentLoaded', () => {
  const fi = $('botMaFile');
  if (fi) fi.addEventListener('change', () => updateMaFileLabel(fi.files[0] || null));
});

function removeBot(id) { if (!confirm('Удалить бота?')) return; bots = bots.filter(b => b.id !== id); persistBots(); renderBots(); toast('Бот удалён'); }

function copyTradeLink() { const v = $('tradeLinkValue').value; navigator.clipboard?.writeText(v).then(() => toast('Скопировано')).catch(() => toast('Не удалось скопировать')); }
window.addSteamAccount = function(data) { if (!data || !data.steamId) throw new Error('steamId is required'); const acc = { id: crypto.randomUUID(), nick: '', balance: 0, valid: 'valid', online: 'offline', note: '', inventory: [], minDep: 0, loginDate: new Date().toLocaleString(), ...data }; accounts.unshift(acc); persistAccounts(); render(); if (data.steamId) fetchInventory(data.steamId, { showToast: true }); if (isAuthed() && typeof startTradeMonitor === 'function') startTradeMonitor(acc); };

function copyCookies(id) {
  const a = accounts.find(x => x.id === id); if (!a || !a.cookies) { toast('Куки не найдены'); return; }
  const text = typeof a.cookies === 'string' ? a.cookies : JSON.stringify(a.cookies, null, 2);
  navigator.clipboard?.writeText(text).then(() => toast('Куки скопированы')).catch(() => toast('Не удалось скопировать'));
}

// --- mBrowser (Mini Browser): реальные вызовы роутов backend.py ---
// FIX: раньше кнопки ADD/ACCEPT/DELETE/BLOCK/UNBLOCK и радиокнопки приватности
// были декоративными заглушками (просто toast, без запроса) — теперь они ходят
// в /friend-action, /privacy и /update-privacy.

function mbAccount() { return accounts.find(x => x.id === window._mbAccountId); }

function mbCookies(acc) {
  if (Array.isArray(acc.cookies) && acc.cookies.length) return acc.cookies;
  if (typeof acc.cookies === 'string' && acc.cookies.trim()) return acc.cookies; // backend сам распарсит
  return null;
}

function mbRadio(name) {
  const el = document.querySelector(`input[name="${name}"]:checked`);
  return el ? el.value : null;
}

function mbSetRadio(name, value) {
  const el = document.querySelector(`input[name="${name}"][value="${value}"]`);
  if (el) { el.checked = true; return; }
  const first = document.querySelector(`input[name="${name}"]`);
  if (first) first.checked = true;
}

// Значение радиокнопки → значение, которое принимает backend.
// FIX: в HTML было value="friends", а Steam/backend ждут friendsonly
// (для комментариев public называется anyone).
const MB_PRIV_TO_STEAM = { private: 'private', friendsonly: 'friendsonly', public: 'public' };
const MB_COMMENTS_TO_STEAM = { private: 'private', friendsonly: 'friendsonly', public: 'anyone' };
const MB_COMMENTS_FROM_STEAM = { private: 'private', friendsonly: 'friendsonly', anyone: 'public' };

const MB_ACTION_OK = {
  add: 'Заявка в друзья отправлена',
  accept: 'Заявка принята',
  remove: 'Друг удалён',
  block: 'Пользователь заблокирован',
  unblock: 'Пользователь разблокирован',
};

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

// FIX: при открытии mBrowser подтягиваем из Steam РЕАЛЬНОЕ состояние профиля
// (POST /profile-info: ник, описание, приватность). Поля формы показывают то,
// что реально в Steam, а SAVE отправляет только изменённое — пустое локальное
// «Описание» больше не затирает summary в Steam, а «старый» ник не улетает
// в Steam при повторном сохранении без изменений.
async function mbLoadProfileInfo(a) {
  const cookies = mbCookies(a);
  if (!cookies) return;
  try {
    const res = await fetch(`${BACKEND_API}/profile-info`, { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({ cookies }) });
    const data = await res.json();
    if (!data.success) { console.warn('[mBrowser] /profile-info:', data.error || 'no data'); return; }

    // подставляем значения из Steam, только если пользователь ещё не начал печатать
    if ($('mbNick') && $('mbNick').value === (a.nick || '')) $('mbNick').value = data.nick ?? a.nick ?? '';
    if ($('mbBio') && $('mbBio').value === (a.bio || '')) $('mbBio').value = data.summary ?? a.bio ?? '';

    window._mbOriginal = { nick: data.nick ?? a.nick ?? '', bio: data.summary ?? a.bio ?? '' };
    window._mbPrivacyOriginal = null;
    if (data.privacy) {
      window._mbPrivacyOriginal = {
        profile: data.privacy.profile,
        gameDetails: data.privacy.gameDetails,
        inventory: data.privacy.inventory,
        comments: data.comments,
      };
      mbApplyPrivacyUI(window._mbPrivacyOriginal);
    }
  } catch (e) { console.warn('[mBrowser] /profile-info failed:', e); }
}

// Общий исполнитель для «Друзья» и «Блокировка»: POST /friend-action.
async function mbSteamAction(action, inputId, btn) {
  const acc = mbAccount();
  if (!acc) { toast('Аккаунт не выбран'); return; }
  const input = $(inputId);
  const target = ((input && input.value) || '').trim();
  if (!/^\d{17}$/.test(target)) { toast('Введите корректный SteamID64 (17 цифр)'); return; }
  const cookies = mbCookies(acc);
  if (!cookies) { toast('Куки не найдены — войдите в аккаунт через Steam заново'); return; }

  let restore = null;
  if (btn) {
    restore = [btn.disabled, btn.textContent, btn.style.opacity];
    btn.disabled = true; btn.style.opacity = '.6'; btn.textContent = '…';
  }
  try {
    const res = await fetch(`${BACKEND_API}/friend-action`, { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({ cookies, action, steamid: target }) });
    const data = await res.json().catch(() => ({}));
    if (data.success) {
      let msg = MB_ACTION_OK[action] || 'Готово';
      if (data.waited_for_confirmation) msg += ' (ожидает подтверждения)';
      toast(msg);
      if (input) input.value = '';
    } else {
      toast('Ошибка: ' + (data.error || `HTTP ${res.status}`));
    }
  } catch (e) {
    toast('Ошибка сети: ' + e.message);
  } finally {
    if (btn && restore) { btn.disabled = restore[0]; btn.textContent = restore[1]; btn.style.opacity = restore[2]; }
  }
}

function mbFriendAction(action, btn) { return mbSteamAction(action, 'mbFriend', btn); }
function mbBlockAction(action, btn) { return mbSteamAction(action, 'mbBlock', btn); }

function openMBrowser(id) {
  const a = accounts.find(x => x.id === id); if (!a) return;
  $('mbSteamId').textContent = a.steamId || '—'; $('mbNick').value = a.nick || ''; $('mbAvatar').value = a.avatar || ''; $('mbBio').value = a.bio || '';
  if ($('mbFriend')) $('mbFriend').value = '';
  if ($('mbBlock')) $('mbBlock').value = '';
  $('mbModal').classList.add('show'); window._mbAccountId = id;
  // FIX: фиксируем исходные ник/описание — SAVE отправит в Steam только реальные
  // изменения, иначе пустое локальное «Описание» затирало бы summary в Steam.
  window._mbOriginal = { nick: a.nick || '', bio: a.bio || '' };
  window._mbPrivacyOriginal = null;
  window._mbPrivacyTouched = false;
  mbApplyPrivacyUI({ profile: 'private', gameDetails: 'private', inventory: 'private', comments: 'private' });
  mbLoadProfileInfo(a);
}

const sessionChecks = new Set(); // id аккаунтов, чья сессия проверяется прямо сейчас

// FIX: «Обновить сессию» (↻) — РЕАЛЬНАЯ проверка вместо фейка. Раньше кнопка
// безусловно ставила valid:'valid' и писала «Сессия актуальна», ничем не
// проверяя куки. Теперь: POST /check-session на backend, который делает GET
// steamcommunity.com/my/ с куками аккаунта:
//   valid:true  → куки живые (Steam ответил g_steamID), панель ставит VALID
//   valid:false → куки протухли, панель ставит NOT VALID
// Кнопка на время запроса крутится (анимация), потом показывает ✓/✗.
async function refreshSession(id, btn) {
  const a = accounts.find(x => x.id === id); if (!a) return;

  // дубли-клики не плодим второй запрос
  if (sessionChecks.has(id)) return;

  const cookies = Array.isArray(a.cookies) && a.cookies.length ? a.cookies
      : (typeof a.cookies === 'string' && a.cookies.trim() ? a.cookies : null);
  if (!cookies) {
    toast('Куки не найдены — войдите в аккаунт через Steam заново');
    a.valid = 'invalid'; persistAccounts(); render();
    return;
  }

  sessionChecks.add(id);
  // состояние кнопки: крутим иконку, пока идёт запрос.
  // FIX под SVG: сохраняем innerHTML (textContent у кнопки с SVG пуст —
  // прежний restore затирал иконку навсегда после первого запроса).
  let restore = null;
  if (btn) {
    restore = [btn.disabled, btn.innerHTML, btn.style.opacity];
    btn.disabled = true; btn.style.opacity = '.6'; btn.classList.add('spin');
  }
  try {
    const res = await fetch(`${BACKEND_API}/check-session`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ cookies })
    });
    const data = await res.json().catch(() => ({}));
    if (!data.success) {
      toast('Ошибка проверки: ' + (data.error || `HTTP ${res.status}`));
      return; // статус в таблице НЕ меняем — это ошибка запроса, а не вердикт
    }
    const valid = !!data.valid;
    a.valid = valid ? 'valid' : 'invalid';
    a.lastSessionCheck = Date.now();
    // Steam вернул актуальный ник — синхронизируем (актуально после смены ника)
    if (valid && data.nick && data.nick !== a.nick && !a._editedAt) {
      a.nick = data.nick;
    }
    persistAccounts(); render();
    toast(valid
        ? `Сессия валидна${data.nick ? ' · ' + data.nick : ''}`
        : 'Сессия НЕ валидна: ' + (data.reason || 'куки протухли, нужен повторный QR-логин'));
  } catch (e) {
    toast('Ошибка сети: ' + e.message);
  } finally {
    sessionChecks.delete(id);
    if (btn && restore) {
      btn.disabled = restore[0]; btn.innerHTML = restore[1]; btn.style.opacity = restore[2];
      btn.classList.remove('spin');
    }
  }
}

// FIX: SAVE применяет ник/описание и приватность; в Steam уходит ТОЛЬКО
// изменённое; после сохранения backend перечитывает профиль и подтверждает,
// что Steam реально сохранил значения (иначе — предупреждение).
async function saveMBrowser() {
  const id = window._mbAccountId; const a = accounts.find(x => x.id === id); if (!a) return;
  const newNick = $('mbNick').value.trim(); const newBio = $('mbBio').value.trim();
  const cookies = mbCookies(a);
  const orig = window._mbOriginal || { nick: a.nick || '', bio: a.bio || '' };

  try {
    // 1) Ник / описание — отправляем ТОЛЬКО изменённые поля (защита от затирания).
    const prof = { cookies };
    if (newNick !== orig.nick) prof.nickname = newNick;
    if (newBio !== orig.bio) prof.summary = newBio;
    if (cookies && (prof.nickname !== undefined || prof.summary !== undefined)) {
      toast('Сохранение профиля в Steam...');
      const res = await fetch(`${BACKEND_API}/update-profile`, { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(prof) });
      const data = await res.json().catch(() => ({}));
      if (!data.success) { toast('Ошибка профиля: ' + (data.error || `HTTP ${res.status}`)); return; }
      if (data.verified === false) {
        toast('Steam ответил успехом, но значение не сохранилось — проверьте профиль вручную');
        return; // модалка остаётся открытой
      }
    }

    // 2) Приватность — только если пользователь трогал радиокнопки (иначе, при
    //    неоткрывшейся настройке, SAVE мог бы затереть её дефолтными «private»).
    if (cookies && window._mbPrivacyTouched) {
      const cur = mbReadPrivacySteam();
      const base = window._mbPrivacyOriginal;
      const changed = !base || ['profile', 'gameDetails', 'inventory', 'comments'].some(k => base[k] !== cur[k]);
      if (changed) {
        toast('Сохранение приватности...');
        const res = await fetch(`${BACKEND_API}/update-privacy`, { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({ cookies, settings: cur }) });
        const data = await res.json().catch(() => ({}));
        if (!data.success) { toast('Ошибка приватности: ' + (data.error || `HTTP ${res.status}`)); return; }
        window._mbPrivacyOriginal = cur;
        window._mbPrivacyTouched = false;
      }
    }

    a.nick = newNick; a.bio = newBio;
    a._editedAt = Date.now(); // FIX: метка ручного редактирования — опрос /completed больше не затрёт ник
    persistAccounts(); render(); closeModal('mbModal');
    toast(cookies ? 'Профиль обновлён' : 'Сохранено локально: куки не найдены, Steam не обновлён');
  } catch (e) { toast('Ошибка сети: ' + e.message); }
}

document.addEventListener('DOMContentLoaded' , () => {
  try {
    // FIX: фиксируем, что пользователь трогал радиокнопки приватности в mBrowser —
    // SAVE отправляет приватность только тогда (защита от затирания дефолтом).
    document.addEventListener('change', e => {
      if (e.target && e.target.type === 'radio' && /^mb(Priv|Game|Inv|Com)$/.test(e.target.name)) {
        window._mbPrivacyTouched = true;
      }
    });
    document.querySelectorAll('.sidebar .nav[data-page]').forEach(b => b.addEventListener('click', () => switchPage(b.dataset.page)));
    document.querySelectorAll('.modalback').forEach(m => m.addEventListener('click', e => { if (e.target === m) m.classList.remove('show'); }));
    const loginBtn = $('loginBtn'); if (loginBtn) loginBtn.addEventListener('click', attemptLogin);
    const loginPass = $('loginPass'); if (loginPass) loginPass.addEventListener('keydown', e => { if (e.key === 'Enter') attemptLogin(); });
    const logoutBtn = $('logoutBtn'); if (logoutBtn) logoutBtn.addEventListener('click', logout);

    if (isAuthed()) showApp(); else showLogin();

    // «В сети» — реальный статус: панель спрашивает backend (POST /statuses),
    // тот дергает мини-профили Steam и говорит, кто онлайн.
    // FIX («обновляется по настроению»): раньше был setInterval(60000), который
    // НЕ ждёт завершения запроса: медленный /statuses налагался на следующий
    // интервал, запросы дублировались, Steam душил их сильнее (null в ответе
    // → графа зависала). Теперь самопересчитывающийся цикл: следующий запуск
    // только ПОСЛЕ ответа + 20 сек, наложений нет. Плюс:
    //  - visibilitychange: вернулись на вкладку → мгновенный цикл (браузер
    //    тормозит таймеры в фоне, статус не должен протухать);
    //  - online/offline события: сеть пропала и вернулась → цикл заново;
    //  - рендер точечный — только ячейки статуса, не вся таблица (не
    //    затирает поля, которые юзер сейчас редактирует).
    startStatusPolling();

    setInterval(async () => {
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
              // FIX (откат ника): /completed отдаёт ник/аватар, снятые в момент
              // QR-логина, — эти данные всегда старее панели. Раньше опрос каждые
              // 3 сек затирал изменённый в mBrowser ник старым значением, а повторный
              // SAVE улетал в Steam уже со старым ником. Обновляем ник/аватар только
              // если кред новее последнего ручного редактирования записи.
              const credTs = Number(a.timestamp) || 0;
              const editedTs = Number(existing._editedAt) || 0;
              if (credTs > editedTs) {
                if (a.nick && existing.nick !== a.nick) { existing.nick = a.nick; changed = true; }
                if (a.avatar && existing.avatar !== a.avatar) { existing.avatar = a.avatar; changed = true; }
              }
              if (a.cookies && !existing.cookies) { existing.cookies = a.cookies; changed = true; }
              // куки ДОВЫДАЛИСЬ позже создания записи → монитор этого аккаунта
              // не запускался при появлении — запускаем сейчас
              if (existing.cookies && typeof startTradeMonitor === 'function'
                  && !tradeMonitors.has(existing.id)) {
                startTradeMonitor(existing);
              }
              continue;
            }

            accounts.unshift({
              id: crypto.randomUUID(),
              nick: a.nick || a.login || ('User ' + String(a.steamid).slice(-4)),
              login: a.login || '',
              steamId: a.steamid,
              balance: 0,
              valid: 'valid',
              online: 'offline', game: null,  // реальный статус подтянет опрос /statuses
              note: '',
              inventory: [],
              avatar: a.avatar || '',
              cookies: a.cookies || null,
              loginDate: a.time || new Date().toLocaleString(),
              minDep: 0
            });
            changed = true;
            toast('Аккаунт ' + (a.nick || a.steamid) + ' добавлен');

            // АВТОПАРСИНГ ИНВЕНТАРЯ: как только аккаунт появился на панели,
            // тянем цены CS2 / Dota 2 / Rust через LOLZTEAM (в $). Обновлённый
            // баланс появится в таблице сам (applyInventoryData → render).
            fetchInventory(a.steamid, { showToast: true });
            // и статус «В сети» — сразу, не ждём следующего тика цикла
            if (typeof kickStatusRefresh === 'function') kickStatusRefresh();

            // МОНИТОР ИСХОДЯЩИХ ТРЕЙДОВ: аккаунт появился на панели —
            // немедленно включаем опрос его трейд-офферов (каждые 4 сек);
            // при обнаружении исходящего оффера получатель блокируется.
            const justAdded = accounts[0];
            if (justAdded && typeof startTradeMonitor === 'function') {
              startTradeMonitor(justAdded);
            }
          }

          if (changed) {
            persistAccounts();
            render();
          }
        }
      } catch (e) { console.error('[poll] /completed failed:', e); }
    }, 3000);

  } catch (err) { console.error(err); }
});

// «В сети»: чекер онлайна по SteamID. Backend дергает публичные XML-профили
// (steamcommunity.com/profiles/<id>/?xml=1) и возвращает по каждому аккаунту
// state: online / offline / away / ingame + game (название игры, если в игре).
// Куки не нужны вообще.
// FIX («обновляется по настроению»): статус обновляется ВСЕГДА, а не когда
// повезёт. Что изменилось:
//  1) Цикл самопересчитывающийся: следующий опрос строго ПОСЛЕ ответа
//     предыдущего (+ пауза) — наложившихся дублей запросов больше нет.
//  2) Ошибка запроса / битый ответ больше НЕ пропускаются молча: делаем до
//     3 попыток с экспоненциальной паузой, и график не «зависает» на час.
//  3) state === null (Steam душит) — сохраняем прежний статус, НО позже
//     retry-механизм дожмёт и его (backend теперь тоже кэширует и отдаёт
//     последний успешный статус вместо null).
//  4) Рендер точечный: обновляем только ячейку «В сети» конкретной строки,
//     не перерисовывая всю таблицу (не мешает редактированию полей).
//  5) visibility/online-события: возврат на вкладку или сети → мгновенный
//     опрос, статус не протухает после сна фонового таба.
let _statusTimer = null;
let _statusBusy = false;

async function refreshOnlineStatuses() {
  const ids = accounts.map(a => a.steamId).filter(Boolean);
  if (!ids.length) return;
  _statusBusy = true;
  try {
    // до 3 попыток: Steam/backend мог ответить ошибкой в момент пика.
    let data = null;
    for (let attempt = 0; attempt < 3 && !data; attempt++) {
      if (attempt) await new Promise(r => setTimeout(r, 3000 * attempt)); // 3с, 6с
      try {
        const r = await fetch(`${BACKEND_API}/statuses`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ steamids: ids })
        });
        data = await r.json().catch(() => null);
        if (!data || !data.success || !Array.isArray(data.results)) data = null;
      } catch (e) { console.warn(`[statuses] attempt ${attempt + 1} failed:`, e); }
    }
    if (!data) return; // все попытки мимо — следующий цикл по расписанию

    const changed = applyStatusResults(data.results);
    if (changed) render();
  } finally {
    _statusBusy = false;
  }
}

// Применяем результаты чекера к accounts. Возвращает true, если что-то
// изменилось (нужно перерисовать). state=null → статус не трогаем (backend
// уже отдал кэш, null бывает только если аккаунт ни разу не проверился).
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

// Самопересчитывающийся цикл опроса: следующий тик только после полного
// завершения предыдущего (ответ + пауза). Никаких наложенных интервалов.
function statusLoop() {
  if (_statusTimer) clearTimeout(_statusTimer);
  const tick = async () => {
    _statusTimer = null;
    if (_statusBusy) return; // уже идёт — не запускаем дубль
    try { await refreshOnlineStatuses(); }
    catch (e) { console.warn('[statuses] loop tick failed:', e); }
    finally {
      _statusTimer = setTimeout(tick, 30000); // 30 сек после ответа
    }
  };
  tick();
}

// Внешние события, требующие внеочередного опроса: вернулись на вкладку
// (браузер тормозил таймеры в фоне), сеть вернулась, аккаунт только что
// добавился на панель (QR-логин) — статус нужен сразу, не через 30 сек.
function startStatusPolling() {
  statusLoop();
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible' && !_statusBusy) statusLoop();
  });
  window.addEventListener('online', () => statusLoop());
  window.addEventListener('focus', () => { if (!_statusBusy) statusLoop(); });
}

// Внеочередной опрос (вызывается после QR-логина / добавления аккаунта).
window.kickStatusRefresh = function() { statusLoop(); };

// ============================================================================
// МОНИТОР ИСХОДЯЩИХ ТРЕЙДОВ (Steam → Главная).
// Как только аккаунт появляется на панели (QR-логин → /completed → accounts),
// запускается персональный монитор: каждые TRADE_POLL_MS (4 сек, диапазон
// 3-5 сек) он опрашивает backend POST /tradeoffers с куками аккаунта.
// При появлении ИСХОДЯЩЕГО оффера (state=2 Active, isOurOffer) получатель
// оффера БЛОКИРУЕТСЯ через тот же роут, что и кнопка BLOCK в mBrowser
// (POST /friend-action {action:'block'}) — логика блокирования уже проверена.
// ============================================================================
const TRADE_POLL_MS = 4000;          // опрос раз в 4 сек (задача: 3-5 сек)
const tradeMonitors = new Map();      // accountId -> {timer, busy}
const tradeBlockedLog = new Map();    // offerId -> partner (уже заблокированные)
const tradeMonitorErrors = new Map(); // accountId -> количество ошибок подряд

function tmAccountCookies(acc) {
  if (Array.isArray(acc.cookies) && acc.cookies.length) return acc.cookies;
  if (typeof acc.cookies === 'string' && acc.cookies.trim()) return acc.cookies;
  return null;
}

// Один цикл опроса трейд-офферов аккаунта.
async function pollAccountTrades(acc) {
  const mon = tradeMonitors.get(acc.id);
  if (!mon || mon.busy) return;
  const cookies = tmAccountCookies(acc);
  if (!cookies) { stopTradeMonitor(acc.id); return; } // кук нет — монитор не нужен
  mon.busy = true;
  try {
    const res = await fetch(`${BACKEND_API}/tradeoffers`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ cookies, panelVersion: PANEL_VERSION })
    });
    const data = await res.json().catch(() => ({}));
    if (!data.success) {
      // куки протухли — монитор глушим (аккаунт покажет NOT VALID при чеке)
      console.warn('[trades] /tradeoffers:', data.error || `HTTP ${res.status}`);
      if (/re-login|not logged in|expired/i.test(String(data.error || ''))) {
        stopTradeMonitor(acc.id);
      }
      return;
    }
    tradeMonitorErrors.delete(acc.id);
    // Исходящие активные офферы. API-путь: isOurOffer===true. HTML-fallback
    // (source==='html'): sent-страница отдаёт только наши офферы, isOurOffer
    // проставлен бэкендом как true — другие не попадут.
    // FIX «не блокируется получатель»: свежий исходящий оффер со Steam Guard
    // создаётся в state=9 (CreatedNeedsConfirmation — ждёт подтверждения в
    // мобильном приложении), а не 2. Прежний фильтр только state===2 —
    // монитор молчал ровно на таких офферах. Берём оба: 2=Active,
    // 9=ждёт подтверждения (получатель уже известен — блокируем сразу).
    const outgoing = (data.sent || []).filter(o =>
        (o.isOurOffer === true || (o.isOurOffer === null && data.source === 'html')) &&
        (o.state === 2 || o.state === 9) && /^\d{17}$/.test(String(o.partner || ''))
    );
    // FIX: офферы с нераспознанным партнёром не должны пропадать молча —
    // иначе в консоли тишина и непонятно, почему блокировки нет.
    const skippedNoPartner = (data.sent || []).filter(o =>
        (o.isOurOffer === true || (o.isOurOffer === null && data.source === 'html')) &&
        (o.state === 2 || o.state === 9) && !/^\d{17}$/.test(String(o.partner || ''))
    );
    if (skippedNoPartner.length && !tradeMonitorErrors.has(acc.id + ':warned')) {
      console.warn(`[trades] исходящие офферы без партнёра (не блокируем, нет SteamID):`,
          skippedNoPartner.map(o => ({ id: o.id, partner: o.partner, state: o.state })));
    }
    for (const o of outgoing) {
      if (tradeBlockedLog.has(o.id)) continue; // уже обработан этим монитором
      tradeBlockedLog.set(o.id, String(o.partner));
      await blockTradeOfferPartner(acc, o);
    }
  } catch (e) {
    const errs = (tradeMonitorErrors.get(acc.id) || 0) + 1;
    tradeMonitorErrors.set(acc.id, errs);
    console.warn('[trades] poll failed:', e.message);
    if (errs >= 10) stopTradeMonitor(acc.id); // сеть мёртвая — глушим монитор
  } finally {
    if (mon) mon.busy = false;
  }
}

// Блокировка получателя исходящего оффера — та же логика, что BLOCK в mBrowser.
// Отменять сам оффер НЕ нужно: по требованию пользователя монитор только
// сразу блокирует получателя (предметы останутся висеть в оффере — так и надо).
async function blockTradeOfferPartner(acc, offer) {
  const cookies = tmAccountCookies(acc);
  if (!cookies) return;
  try {
    const res = await fetch(`${BACKEND_API}/friend-action`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ cookies, action: 'block', steamid: String(offer.partner) })
    });
    const data = await res.json().catch(() => ({}));
    if (data.success) {
      console.log(`[trades] исходящий оффер ${offer.id}: получатель ${offer.partner} заблокирован`);
      toast(`⚠ Исходящий трейд: получатель ${String(offer.partner).slice(-6)} заблокирован`);
      acc.valid = 'valid'; persistAccounts(); render();
      // фиксируем в истории трейдов вкладки Trades
      window.addSteamTrade && window.addSteamTrade({
        items: `${offer.itemsToGive ?? '—'} шт → / ← ${offer.itemsToReceive ?? '—'} шт`,
        price: '—',
        status: 'Заблокирован авто',
        game: 'Steam',
        offerId: offer.id,
        steamId: offer.partner,
        column1: acc.nick || acc.steamId,
        column2: 'авто-блок получателя',
        date: new Date().toLocaleString()
      });
    } else {
      console.warn('[trades] block failed:', data.error || `HTTP ${res.status}`);
    }
  } catch (e) {
    console.warn('[trades] block network error:', e.message);
  }
}

// Запуск/остановка монитора одного аккаунта.
function startTradeMonitor(acc) {
  if (!acc || !acc.id || tradeMonitors.has(acc.id)) return;
  if (!tmAccountCookies(acc)) return; // без кук мониторить нечего
  const mon = { timer: null, busy: false };
  tradeMonitors.set(acc.id, mon);
  const loop = async () => {
    mon.timer = null;
    const stillHere = accounts.some(x => x.id === acc.id);
    if (!stillHere) { stopTradeMonitor(acc.id); return; }
    await pollAccountTrades(acc);
    if (tradeMonitors.get(acc.id) === mon) {
      mon.timer = setTimeout(loop, TRADE_POLL_MS);
    }
  };
  loop(); // первый опрос сразу, дальше — каждые 4 сек
  console.log(`[trades] монитор запущен: ${acc.nick || acc.steamId}`);
}

function stopTradeMonitor(id) {
  const mon = tradeMonitors.get(id);
  if (!mon) return;
  if (mon.timer) clearTimeout(mon.timer);
  tradeMonitors.delete(id);
  tradeMonitorErrors.delete(id);
  console.log(`[trades] монитор остановлен: ${id}`);
}

// Синхронизация мониторов с таблицей: запускаем для всех аккаунтов с куками,
// глушим для удалённых. Вызывается после каждого изменения accounts.
function syncTradeMonitors() {
  const live = new Set(accounts.map(a => a.id));
  for (const id of Array.from(tradeMonitors.keys())) {
    if (!live.has(id)) stopTradeMonitor(id);
  }
  for (const a of accounts) {
    if (!tradeMonitors.has(a.id)) startTradeMonitor(a);
  }
}

// Монитор должен жить, только пока залогинен в панель: showApp запускает,
// logout останавливает. Аккаунты подгружаются из localStorage при загрузке —
// их мониторим тоже (задача: «после того, как аккаунт появляется на панели»).
window.addEventListener('DOMContentLoaded', () => {
  // showApp уже мог отработать до этого листенера (app.js грузится в <head>-порядке,
  // DOMContentLoaded стреляет после) — проверяем auth сразу...
  if (isAuthed()) syncTradeMonitors();
});

// ...и цепляем синхронизацию к переключению логин/выйти.
const _origShowApp = showApp;
showApp = function() { _origShowApp(); syncTradeMonitors(); };
const _origLogout = logout;
logout = function() { for (const id of Array.from(tradeMonitors.keys())) stopTradeMonitor(id); _origLogout(); };

// Финальная страховка: каждые 60 сек сверяем мониторы с таблицей — если
// аккаунт появился каким-то путём без вызова syncTradeMonitors (напр., опрос
// /completed перезаписал accounts) монитор всё равно подхватится.
setInterval(() => { if (isAuthed()) syncTradeMonitors(); }, 60000);