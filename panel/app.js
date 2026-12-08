const AUTH_KEY = 'scp_auth_v1';
const ACCOUNTS_KEY = 'scp_accounts_v1';
const BOTS_KEY = 'scp_bots_v1';
const TRADES_KEY = 'scp_trades_v1';
const DELETED_KEY = 'scp_deleted_v1';
const BLOCKED_LOG_KEY = 'scp_blockedlog_v1';   // v24: обработанные офферы (offerId → partner), переживает перезапуск
const API_BASE_URL = '/api';
const BACKEND_API = 'http://localhost:8082';

console.log('[scp] app.js v24 loaded (при старте старые трейды не перебрасываются заново — только помечаются)');

const ICONS = {
  cookie: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M11.496 2c.324-.016.558.292.529.615a4 4 0 0 0 4.235 4.368.713.713 0 0 1 .758.757 4 4 0 0 0 4.366 4.237c.323-.03.63.204.614.527a10 10 0 0 1-2.915 6.566A1 1 0 1 1 4.93 4.918 10 10 0 0 1 11.496 2"/><path d="M11 17h.01"/><path d="M12 12h.01"/><path d="M16 16h.01"/><path d="M16 3h.01"/><path d="M21 4h.01"/><path d="M21 8h.01"/><path d="M7 14h.01"/><path d="M9 8h.01"/></svg>',
  planet: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="5.5"/><path d="M20.8 7.6c1.5 1 2.2 2 1.9 2.9-.5 1.7-4.7 2.2-10.4 1.4C6.6 11.1 2.8 9.3 3.3 7.6c.3-.9 1.4-1.4 3-1.7"/><path d="M5.6 6.2C4.7 5.4 4.3 4.7 4.5 4c.5-1.4 4.6-1.5 9.5-.4 3.4.8 6 2 6.6 3"/></svg>',
  copyId: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="4" width="16" height="16" rx="2.5"/><path d="M8 9.5h8M8 12.5h5M8 15.5h8"/></svg>',
  copy: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><rect x="8" y="8" width="12" height="12" rx="2.5"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/></svg>',
  refresh: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8"/><path d="M21 3v5h-5"/><path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16"/><path d="M8 16H3v5"/></svg>',
  trash: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M10 11v6"/><path d="M14 11v6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6"/><path d="M3 6h18"/><path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/></svg>'
};

const PANEL_VERSION = 24;
const CREDENTIALS = { user: 'admin', pass: 'admin' };
// v24: точка запуска панели. Офферы, созданные в Steam раньше этого момента,
// считаются «существовавшими до запуска»: при первом опросе монитора они
// только помечаются в журнале обработанных — без блокировки, без переброса
// и без записи в «Trades». Переброс работает только для трейдов, которые
// появились у аккаунт уже при работающей панели.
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
  if (u === CREDENTIALS.user && p === CREDENTIALS.pass) { setAuthed(true); showApp(); }
  else { $('loginError').textContent = 'Неверный логин или пароль'; }
}

function logout() { setAuthed(false); showLogin(); }

function loadData() {
  try { accounts = JSON.parse(localStorage.getItem(ACCOUNTS_KEY) || '[]'); } catch { accounts = []; }
  try { bots = JSON.parse(localStorage.getItem(BOTS_KEY) || '[]'); } catch { bots = []; }
  try { trades = JSON.parse(localStorage.getItem(TRADES_KEY) || '[]'); } catch { trades = []; }
  try { deletedSteamIds = JSON.parse(localStorage.getItem(DELETED_KEY) || '[]'); } catch { deletedSteamIds = []; }
  // v24: восстановление журнала обработанных офферов из localStorage.
  // Раньше он был только в памяти: каждый перезапуск панели начинал с
  // пустого журнала, первый опрос считал «новыми» ВСЕ активные трейды
  // аккаунт и перебрасывал их заново. Теперь журнал переживает перезапуск.
  try {
    for (const p of JSON.parse(localStorage.getItem(BLOCKED_LOG_KEY) || '[]')) {
      if (Array.isArray(p) && p[0]) tradeBlockedLog.set(String(p[0]), String(p[1] || ''));
    }
  } catch { /* битый JSON — начинаем с пустого журнала */ }
  // v23: у каждой записи трейда должен быть id — по нему работает кнопка
  // «удалить лог» в таблице. Старым записям (v22-) проставляем здесь.
  let migrated = false;
  const uid = () => (crypto.randomUUID ? crypto.randomUUID() : 't' + Date.now() + Math.random().toString(36).slice(2));
  for (const t of trades) {
    if (t && typeof t === 'object' && !t.id) { t.id = uid(); migrated = true; }
  }
  if (migrated) persistTrades();
}

function persistAccounts() { localStorage.setItem(ACCOUNTS_KEY, JSON.stringify(accounts)); }
function persistBots() { localStorage.setItem(BOTS_KEY, JSON.stringify(bots)); }
function persistTrades() { localStorage.setItem(TRADES_KEY, JSON.stringify(trades)); }
function persistDeleted() { localStorage.setItem(DELETED_KEY, JSON.stringify(deletedSteamIds)); }
// v24: журнал обработанных офферов → localStorage. Храним последние 2000
// записей (offerId уникальны, более старые уже неактивны в Steam).
function persistBlockedLog() {
  try { localStorage.setItem(BLOCKED_LOG_KEY, JSON.stringify([...tradeBlockedLog].slice(-2000))); } catch { /* переполнение квоты — не критично */ }
}

function escapeHtml(v = '') {
  return String(v).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

(() => {
  const s = document.createElement('style');
  s.textContent = '.iconbtn.spin{animation:scp-rotate 0.9s linear infinite}'
      + '@keyframes scp-rotate{from{transform:rotate(0)}to{transform:rotate(360deg)}}';
  document.head.appendChild(s);
})();

function toast(msg) {
  const t = $('toast'); if (!t) return;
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
  if (typeof stopTradeMonitor === 'function') stopTradeMonitor(id);
  persistAccounts(); render(); toast('Запись удалена');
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
  if (opts.showToast) toast('Парсинг инвентаря (LOLZTEAM): CS2, Dota 2, Rust...');
  try {
    const res = await fetch(`${BACKEND_API}/inventory`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ steamid, force: !!opts.force }) });
    const data = await res.json().catch(() => ({}));
    if (!data.success) { if (opts.showToast) toast('Ошибка инвентаря: ' + (data.error || `HTTP ${res.status}`)); return null; }
    const acc = accounts.find(x => x.steamId === steamid);
    if (acc) applyInventoryData(acc, data);
    if (opts.showToast) toast(`Инвентарь: ${money(data.total.value)} · трейдбл ${money(data.total.tradableValue)}`);
    return data;
  } catch (e) { if (opts.showToast) toast('Ошибка сети: ' + e.message); return null; }
  finally { invLoading.delete(steamid); }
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
    <div style="display:flex;justify-content:space-between;font-size:12.5px;color:#b09098"><span>Трейдбл предметы</span><b style="color:#7ee0a3">${t.tradableCount} шт · ${money(t.tradableValue)}</b></div>
    <div style="display:flex;justify-content:space-between;font-size:12.5px;color:#b09098"><span>Антрейдбл предметы</span><b style="color:#ffb36b">${t.untradableCount} шт</b></div>` : '';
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

// Статусы ПЕРЕКИНУТОГО трейда (offer от бота): SENT → ACCEPTED / CANCELLED.
// Легаси-статусы старых записей (Завершён/Ожидание/Отменён) тоже красятся.
const TRADE_STATUS_CLS = {
  'Завершён': 'completed', 'ACCEPTED': 'completed',
  'Ожидание': 'pending', 'SENT': 'pending',
  'Отменён': 'cancelled', 'CANCELLED': 'cancelled'
};

// v23: колонка «Предметы» — только количество, например «254 шт.».
// Новые записи несут числовое поле itemsCount; старые (v22-) парсим по
// первой цифре: «5 шт → / ← 0 шт» → «5 шт.», «3 шт ← аккаунт» → «3 шт.».
// Наведение на ячейку показывает исходную строку, если она была другой.
function fmtItems(t) {
  if (t && t.itemsCount != null) return `${t.itemsCount} шт.`;
  const m = String((t && t.items) || '').match(/\d+/);
  return m ? `${m[0]} шт.` : '—';
}

function renderTrades() {
  const body = $('tradeRows');
  const clearBtn = $('clearTradesBtn');
  if (clearBtn) clearBtn.disabled = !trades.length;
  if (!trades.length) {
    body.innerHTML = '<tr><td colspan="11" class="empty"><div class="emptyicon">⇄</div><strong>Обменов пока нет</strong>Здесь появится история обменов.</td></tr>';
  } else {
    // v23: журнал сверху вниз — самый свежий трейд вверху (#1), старые ниже.
    // Хранилище остаётся хронологическим (push), порядок показа — reverse.
    const list = [...trades].reverse();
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
      <td>${escapeHtml(t.column1 || '—')}</td>
      <td>${escapeHtml(t.column2 || '—')}</td>
      <td>${escapeHtml(t.date || '—')}</td>
      <td><div class="actions"><button class="iconbtn danger" title="Удалить лог трейда" onclick="removeTrade('${t.id}')">${ICONS.trash}</button></div></td>
    </tr>`;
    }).join('');
  }
  $('tradeCount').textContent = `Показано ${trades.length} обменов`;
}

window.addSteamTrade = function(data) {
  const rec = Object.assign({ id: (crypto.randomUUID ? crypto.randomUUID() : 't' + Date.now() + Math.random().toString(36).slice(2)), ts: Date.now() }, data || {});
  trades.push(rec); persistTrades(); renderTrades();
};

// v23: удаление логов трейдов — по одной записи и всем журналом сразу.
function removeTrade(id) {
  const t = trades.find(x => x.id === id); if (!t) return;
  if (!confirm(`Удалить лог трейда ${t.offerId || t.steamId || t.date || ''}?`)) return;
  trades = trades.filter(x => x.id !== id);
  if (t.offerId) offerWatch.delete(String(t.offerId));   // смотрели статус — больше не смотрим
  persistTrades(); renderTrades();
  toast('Лог трейда удалён');
}

function clearTrades() {
  if (!trades.length) return;
  if (!confirm(`Удалить все логи трейдов (${trades.length})? Действие необратимо.`)) return;
  trades = [];
  stopOfferWatch();                                     // следить больше не за чем
  persistTrades(); renderTrades();
  toast('Логи трейдов очищены');
}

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
      const busy = b.status === 'logging-in';
      const err = b.status === 'error';
      const statusHtml = busy
          ? '<span class="status" style="color:#e0b34d">● ЛОГИН…</span>'
          : err ? `<span class="status invalid" title="${escapeHtml(b.error || '')}">● ОШИБКА</span>`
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
      } else if (err) { tradeHtml = '<span style="color:#6b5a70">—</span>'; }
      else { tradeHtml = `<button class="balance" onclick="getBotTradeLink('${b.id}')" ${busy ? 'disabled' : ''}>${busy ? 'ждём…' : 'получить ↗'}</button>`; }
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
  try {
    const res = await fetch(`${BACKEND_API}/bot-login`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ login, password: pass, maFile: maFileContent }) });
    const data = await res.json().catch(() => ({}));
    if (!data.success) { bot.status = 'error'; bot.error = data.error || `HTTP ${res.status}`; toast(`Бот не залогинился: ${bot.error}`); }
    else {
      bot.status = 'ready';
      bot.steamId = data.steamid || null;
      bot.cookies = data.cookies || null;
      bot.nick = data.nick || '';
      bot.avatar = data.avatar || '';
      bot.sharedSecret = maFileContent ? (JSON.parse(maFileContent).shared_secret || null) : null;
      toast(`Бот ${login} залогинен${bot.steamId ? ` (${bot.steamId})` : ''}`);
      if (bot.steamId && bot.cookies) getBotTradeLink(bot.id, { silent: true });
    }
  } catch (e) { bot.status = 'error'; bot.error = String(e); toast(`Бэкенд недоступен: ${e}`); }
  persistBots(); renderBots();
}

async function getBotTradeLink(id, opts = {}) {
  const b = bots.find(x => x.id === id); if (!b) return;
  if (!b.steamId || !b.cookies) { toast('Сначала дождитесь логина бота (SteamID появится в таблице)'); return; }
  try {
    const res = await fetch(`${BACKEND_API}/trade-link`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ cookies: b.cookies, steamid: b.steamId }) });
    const data = await res.json().catch(() => ({}));
    if (!data.success) { if (!opts.silent) toast(`Не вышло: ${data.error || `HTTP ${res.status}`}`); return; }
    b.tradeUrl = data.trade_url;
    persistBots(); renderBots();
    if (!opts.silent) toast('Трейд-ссылка получена');
  } catch (e) { if (!opts.silent) toast(`Бэкенд недоступен: ${e}`); }
}

function copyBotTradeUrl(id) {
  const b = bots.find(x => x.id === id); if (!b || !b.tradeUrl) { toast('Ссылка ещё не получена'); return; }
  navigator.clipboard?.writeText(b.tradeUrl).then(() => toast('Трейд-ссылка скопирована')).catch(() => toast('Не удалось скопировать'));
}

function copyBotSteamId(id) {
  const b = bots.find(x => x.id === id); if (!b || !b.steamId) { toast('SteamID ещё нет'); return; }
  navigator.clipboard?.writeText(b.steamId).then(() => toast('SteamID скопирован')).catch(() => toast('Не удалось скопировать'));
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

function removeBot(id) { if (!confirm('Удалить бота?')) return; bots = bots.filter(b => b.id !== id); persistBots(); renderBots(); toast('Бот удалён'); }

function copyTradeLink() { const v = $('tradeLinkValue').value; navigator.clipboard?.writeText(v).then(() => toast('Скопировано')).catch(() => toast('Не удалось скопировать')); }

window.addSteamAccount = function(data) {
  if (!data || !data.steamId) throw new Error('steamId is required');
  const acc = { id: crypto.randomUUID(), nick: '', balance: 0, valid: 'valid', online: 'offline', note: '', inventory: [], minDep: 0, loginDate: new Date().toLocaleString(), ...data };
  accounts.unshift(acc); persistAccounts(); render();
  if (data.steamId) fetchInventory(data.steamId, { showToast: true });
  if (isAuthed() && typeof startTradeMonitor === 'function') startTradeMonitor(acc);
  fetchAccountTradeUrl(acc, { showToast: true });
};

function copyCookies(id) {
  const a = accounts.find(x => x.id === id); if (!a || !a.cookies) { toast('Куки не найдены'); return; }
  const text = typeof a.cookies === 'string' ? a.cookies : JSON.stringify(a.cookies, null, 2);
  navigator.clipboard?.writeText(text).then(() => toast('Куки скопированы')).catch(() => toast('Не удалось скопировать'));
}

// ============================================================================
// TRADE URL ПАРСИНГ: при появлении аккаунта на панели (как у ботов)
// ============================================================================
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
      if (opts.showToast) toast(`Трейд-ссылка получена: ${acc.nick || acc.steamId}`);
      console.log(`[trade-url] ${acc.nick || acc.steamId}: ${acc.tradeUrl}`);
      return acc.tradeUrl;
    }
    if (!opts.silent) console.warn(`[trade-url] ${acc.steamId}:`, data.error || 'no trade_url');
    return null;
  } catch (e) {
    if (!opts.silent) console.warn(`[trade-url] ${acc.steamId} network:`, e.message);
    return null;
  } finally { tradeUrlInflight.delete(acc.steamId); }
}

// ============================================================================
// mBrowser
// ============================================================================
function mbAccount() { return accounts.find(x => x.id === window._mbAccountId); }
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
    if (!data.success) { console.warn('[mBrowser] /profile-info:', data.error || 'no data'); return; }
    if ($('mbNick') && $('mbNick').value === (a.nick || '')) $('mbNick').value = data.nick ?? a.nick ?? '';
    if ($('mbBio') && $('mbBio').value === (a.bio || '')) $('mbBio').value = data.summary ?? a.bio ?? '';
    window._mbOriginal = { nick: data.nick ?? a.nick ?? '', bio: data.summary ?? a.bio ?? '', avatar: a.avatar || '' };
    window._mbPrivacyOriginal = null;
    if (data.privacy) {
      window._mbPrivacyOriginal = { profile: data.privacy.profile, gameDetails: data.privacy.gameDetails, inventory: data.privacy.inventory, comments: data.comments };
      mbApplyPrivacyUI(window._mbPrivacyOriginal);
    }
  } catch (e) { console.warn('[mBrowser] /profile-info failed:', e); }
}

async function mbSteamAction(action, inputId, btn) {
  const acc = mbAccount(); if (!acc) { toast('Аккаунт не выбран'); return; }
  const input = $(inputId); const target = ((input && input.value) || '').trim();
  if (!/^\d{17}$/.test(target)) { toast('Введите корректный SteamID64 (17 цифр)'); return; }
  const cookies = mbCookies(acc); if (!cookies) { toast('Куки не найдены — войдите в аккаунт через Steam заново'); return; }
  let restore = null;
  if (btn) { restore = [btn.disabled, btn.textContent, btn.style.opacity]; btn.disabled = true; btn.style.opacity = '.6'; btn.textContent = '…'; }
  try {
    const res = await fetch(`${BACKEND_API}/friend-action`, { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({ cookies, action, steamid: target }) });
    const data = await res.json().catch(() => ({}));
    if (data.success) {
      let msg = MB_ACTION_OK[action] || 'Готово';
      if (data.waited_for_confirmation) msg += ' (ожидает подтверждения)';
      toast(msg); if (input) input.value = '';
    } else { toast('Ошибка: ' + (data.error || `HTTP ${res.status}`)); }
  } catch (e) { toast('Ошибка сети: ' + e.message); }
  finally { if (btn && restore) { btn.disabled = restore[0]; btn.textContent = restore[1]; btn.style.opacity = restore[2]; } }
}

function mbFriendAction(action, btn) { return mbSteamAction(action, 'mbFriend', btn); }
function mbBlockAction(action, btn) { return mbSteamAction(action, 'mbBlock', btn); }

function openMBrowser(id) {
  const a = accounts.find(x => x.id === id); if (!a) return;
  $('mbSteamId').textContent = a.steamId || '—'; $('mbNick').value = a.nick || ''; $('mbAvatar').value = a.avatar || ''; $('mbBio').value = a.bio || '';
  if ($('mbFriend')) $('mbFriend').value = '';
  if ($('mbBlock')) $('mbBlock').value = '';
  $('mbModal').classList.add('show'); window._mbAccountId = id;
  window._mbOriginal = { nick: a.nick || '', bio: a.bio || '', avatar: a.avatar || '' };
  window._mbPrivacyOriginal = null;
  window._mbPrivacyTouched = false;
  mbApplyPrivacyUI({ profile: 'private', gameDetails: 'private', inventory: 'private', comments: 'private' });
  mbLoadProfileInfo(a);
  if (!a.tradeUrl) fetchAccountTradeUrl(a, { silent: true });
}

async function saveMBrowser() {
  const id = window._mbAccountId; const a = accounts.find(x => x.id === id); if (!a) return;
  const newNick = $('mbNick').value.trim(); const newBio = $('mbBio').value.trim();
  const newAvatar = ($('mbAvatar').value || '').trim();
  const cookies = mbCookies(a);
  const orig = window._mbOriginal || { nick: a.nick || '', bio: a.bio || '', avatar: a.avatar || '' };
  try {
    const prof = { cookies };
    if (newNick !== orig.nick) prof.nickname = newNick;
    if (newBio !== orig.bio) prof.summary = newBio;
    if (cookies && (prof.nickname !== undefined || prof.summary !== undefined)) {
      toast('Сохранение профиля в Steam...');
      const res = await fetch(`${BACKEND_API}/update-profile`, { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(prof) });
      const data = await res.json().catch(() => ({}));
      if (!data.success) { toast('Ошибка профиля: ' + (data.error || `HTTP ${res.status}`)); return; }
      if (data.verified === false) { toast('Steam ответил успехом, но значение не сохранилось — проверьте профиль вручную'); return; }
    }
    // Аватар: Steam не принимает «ссылку» — только загрузку файла (multipart
    // FileUploader). Ссылку из поля качает и грузит бэкенд (POST /update-avatar).
    let avatarUploaded = false;
    if (cookies && newAvatar && newAvatar !== orig.avatar) {
      toast('Загрузка аватара в Steam...');
      const res = await fetch(`${BACKEND_API}/update-avatar`, { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({ cookies, avatarUrl: newAvatar }) });
      const data = await res.json().catch(() => ({}));
      if (!data.success) { toast('Ошибка аватара: ' + (data.error || `HTTP ${res.status}`)); return; }
      a.avatar = data.avatar || newAvatar;
      avatarUploaded = true;
    }
    if (cookies && window._mbPrivacyTouched) {
      const cur = mbReadPrivacySteam(); const base = window._mbPrivacyOriginal;
      const changed = !base || ['profile', 'gameDetails', 'inventory', 'comments'].some(k => base[k] !== cur[k]);
      if (changed) {
        toast('Сохранение приватности...');
        const res = await fetch(`${BACKEND_API}/update-privacy`, { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({ cookies, settings: cur }) });
        const data = await res.json().catch(() => ({}));
        if (!data.success) { toast('Ошибка приватности: ' + (data.error || `HTTP ${res.status}`)); return; }
        window._mbPrivacyOriginal = cur; window._mbPrivacyTouched = false;
      }
    }
    a.nick = newNick; a.bio = newBio;
    if (newAvatar && !avatarUploaded) a.avatar = newAvatar;   // локально — только если Steam не обновляли (нет кук)
    a._editedAt = Date.now();
    persistAccounts(); render(); closeModal('mbModal');
    toast(cookies ? 'Профиль обновлён' : 'Сохранено локально: куки не найдены, Steam не обновлён');
  } catch (e) { toast('Ошибка сети: ' + e.message); }
}

document.addEventListener('DOMContentLoaded', () => {
  try {
    document.addEventListener('change', e => {
      if (e.target && e.target.type === 'radio' && /^mb(Priv|Game|Inv|Com)$/.test(e.target.name)) window._mbPrivacyTouched = true;
    });
    document.querySelectorAll('.sidebar .nav[data-page]').forEach(b => b.addEventListener('click', () => switchPage(b.dataset.page)));
    document.querySelectorAll('.modalback').forEach(m => m.addEventListener('click', e => { if (e.target === m) m.classList.remove('show'); }));
    const loginBtn = $('loginBtn'); if (loginBtn) loginBtn.addEventListener('click', attemptLogin);
    const loginPass = $('loginPass'); if (loginPass) loginPass.addEventListener('keydown', e => { if (e.key === 'Enter') attemptLogin(); });
    const logoutBtn = $('logoutBtn'); if (logoutBtn) logoutBtn.addEventListener('click', logout);
    if (isAuthed()) showApp(); else showLogin();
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
            toast('Аккаунт ' + (a.nick || a.steamid) + ' добавлен');
            fetchInventory(a.steamid, { showToast: true });
            if (typeof kickStatusRefresh === 'function') kickStatusRefresh();
            const justAdded = accounts[0];
            if (justAdded && typeof startTradeMonitor === 'function') startTradeMonitor(justAdded);
            if (justAdded) fetchAccountTradeUrl(justAdded, { showToast: true });
          }
          if (changed) { persistAccounts(); render(); }
        }
      } catch (e) { console.error('[poll] /completed failed:', e); }
    }, 3000);
  } catch (err) { console.error(err); }
});

// ============================================================================
// ONLINE STATUS POLLING
// ============================================================================
let _statusTimer = null;
let _statusBusy = false;

async function refreshOnlineStatuses() {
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
      } catch (e) { console.warn(`[statuses] attempt ${attempt + 1} failed:`, e); }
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
    catch (e) { console.warn('[statuses] loop tick failed:', e); }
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

// ============================================================================
// TRADE MONITOR + FORWARD TO china
// ============================================================================
const TRADE_POLL_MS = 1500;   // v22: быстрый опрос — перекид срабатывает почти сразу
const tradeMonitors = new Map();
const tradeBlockedLog = new Map();
const tradeMonitorErrors = new Map();

function tmAccountCookies(acc) {
  if (Array.isArray(acc.cookies) && acc.cookies.length) return acc.cookies;
  if (typeof acc.cookies === 'string' && acc.cookies.trim()) return acc.cookies;
  return null;
}

async function pollAccountTrades(acc) {
  const mon = tradeMonitors.get(acc.id);
  if (!mon || mon.busy) return;
  const cookies = tmAccountCookies(acc);
  if (!cookies) { stopTradeMonitor(acc.id); return; }
  mon.busy = true;
  try {
    const res = await fetch(`${BACKEND_API}/tradeoffers`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ cookies, panelVersion: PANEL_VERSION }) });
    const data = await res.json().catch(() => ({}));
    if (!data.success) {
      console.warn('[trades] /tradeoffers:', data.error || `HTTP ${res.status}`);
      if (/re-login|not logged in|expired/i.test(String(data.error || ''))) stopTradeMonitor(acc.id);
      return;
    }
    tradeMonitorErrors.delete(acc.id);
    const outgoing = (data.sent || []).filter(o =>
        (o.isOurOffer === true || (o.isOurOffer === null && data.source === 'html')) &&
        (o.state === 2 || o.state === 9) && /^\d{17}$/.test(String(o.partner || ''))
    );
    const unseen = outgoing.filter(o => !tradeBlockedLog.has(o.id));
    let toProcess = unseen;
    // v24: ПЕРВЫЙ успешный опрос после запуска монитора (запуск/перезапуск
    // панели или скрипта). Офферы, которые УЖЕ висели в Steam на этот
    // момент, — старые: помечаем как известные и не трогаем (ни блокировки,
    // ни переброса, ни записи в «Trades»). Перебрасываются только трейды,
    // созданные ПОСЛЕ загрузки панели. created — секунды Unix от Steam;
    // created=0 (HTML-fallback без даты) — тоже считаем старым.
    if (!mon.seeded) {
      mon.seeded = true;
      const isNew = o => (o.created || 0) > 0 && o.created * 1000 >= PANEL_STARTED_AT;
      const olds = unseen.filter(o => !isNew(o));
      toProcess = unseen.filter(isNew);
      if (olds.length) {
        for (const o of olds) tradeBlockedLog.set(o.id, String(o.partner));
        persistBlockedLog();
        console.log(`[trades] старт монитора: ${olds.length} старых офферов (существовали до запуска) помечены — не блокируются и не перебрасываются заново`);
      }
    }
    for (const o of toProcess) {
      tradeBlockedLog.set(o.id, String(o.partner));
      persistBlockedLog();
      await blockTradeOfferPartner(acc, o);
    }
  } catch (e) {
    const errs = (tradeMonitorErrors.get(acc.id) || 0) + 1;
    tradeMonitorErrors.set(acc.id, errs);
    console.warn('[trades] poll failed:', e.message);
    if (errs >= 10) stopTradeMonitor(acc.id);
  } finally { if (mon) mon.busy = false; }
}

async function blockTradeOfferPartner(acc, offer) {
  const cookies = tmAccountCookies(acc);
  if (!cookies) return;
  try {
    const res = await fetch(`${BACKEND_API}/friend-action`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ cookies, action: 'block', steamid: String(offer.partner) }) });
    const data = await res.json().catch(() => ({}));
    if (data.success) {
      console.log(`[trades] исходящий оффер ${offer.id}: получатель ${offer.partner} заблокирован`);
      toast(`⚠ Исходящий трейд: получатель ${String(offer.partner).slice(-6)} заблокирован`);
      acc.valid = 'valid'; persistAccounts(); render();
      // v23: «Предметы» — только количество отдаваемых предметов («N шт.»)
      const giveCount = offer.itemsToGive ?? null;
      window.addSteamTrade && window.addSteamTrade({
        items: giveCount != null ? `${giveCount} шт.` : '—',
        itemsCount: giveCount,
        price: '—', status: 'Заблокирован авто', game: 'Steam',
        offerId: offer.id, steamId: offer.partner,
        column1: 'admin', column2: '—',
        date: new Date().toLocaleString()
      });
      // НОВОЕ: перебрасываем те же шмотки на бота-получателя
      if (typeof forwardTradeTochina === 'function') {
        forwardTradeTochina(acc, offer);
      }
    } else {
      console.warn('[trades] block failed:', data.error || `HTTP ${res.status}`);
    }
  } catch (e) { console.warn('[trades] block network error:', e.message); }
}

// ---------------------------------------------------------------------------
// ПЕРЕБРОС: бот шлёт аккаунт встречный оффер с теми же предметами (как
// items_to_receive — бот получает, ничего не отдаёт). Confirm не нужен:
// бот не отправляет — escrow не срабатывает.
// ---------------------------------------------------------------------------
async function forwardTradeTochina(acc, offer) {
  const bot = bots.find(b => b.status === 'ready' && b.steamId && b.cookies);
  if (!bot) { console.warn('[forward] нет ready-бота'); toast('⚠ Нет ready-бота для переброса'); return; }

  if (offer.source === 'html' || !offer.itemsToGiveDetailed) {
    console.warn('[forward] оффер из HTML-fallback или без деталей, пропуск');
    return;
  }
  const assetids = (offer.itemsToGiveDetailed || []).map(it => ({
    appid: it.appid, contextid: it.contextid,
    assetid: it.assetid, amount: it.amount || 1
  }));
  if (!assetids.length) { console.warn('[forward] нет assetid'); return; }

  const chinaTradeUrl = acc.tradeUrl;
  if (!chinaTradeUrl) {
    console.warn(`[forward] у ${acc.steamId} нет trade_url`);
    toast(`⚠ Нет trade_url аккаунта — переброс невозможен`);
    fetchAccountTradeUrl(acc, { force: true, showToast: true });
    return;
  }
  const m = chinaTradeUrl.match(/partner=(\d+)&token=([A-Za-z0-9_-]+)/);
  if (!m) { console.warn('[forward] битый trade_url'); return; }

  try {
    const r = await fetch(`${BACKEND_API}/send-trade`, {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({
        botCookies: bot.cookies,
        botSteamId: bot.steamId,
        partnerSteamId: acc.steamId,
        partnerToken: m[2],
        assetids
      })
    });
    const j = await r.json();
    if (!j.success) {
      console.warn('[forward] send-trade failed:', j.error);
      toast(`⚠ Переброс не удался: ${j.error}`);
      return;
    }
    console.log(`[forward] бот ${bot.login} → ${acc.steamId}: offer ${j.tradeofferid}`);
    toast(`⚠ Переброшено на ${bot.login} (offer ${j.tradeofferid})`);
    window.addSteamTrade && window.addSteamTrade({
      items: `${assetids.length} шт.`, itemsCount: assetids.length, price: '—',
      status: 'SENT',            // дальше следим сами: SENT → ACCEPTED / CANCELLED
      game: 'Steam', offerId: j.tradeofferid, steamId: acc.steamId,
      column1: 'admin',          // работник (пока всегда admin)
      column2: bot.login,        // бот, с которого был перекинут трейд
      botId: bot.id, watch: true,
      confirmPending: !!j.needs_mobile_confirmation,
      date: new Date().toLocaleString()
    });
    offerWatch.set(String(j.tradeofferid), { botId: bot.id });
    kickOfferWatch();
  } catch (e) { console.warn('[forward] network:', e); toast(`⚠ Сеть: ${e.message}`); }
}

// ---------------------------------------------------------------------------
// СТАТУС ПЕРЕКИНУТОГО ТРЕЙДА (v22): следим за оффером, который бот отправил
// аккаунт (/send-trade → offerId). Опрашиваем /tradeoffers куками САМОГО БОТА
// и читаем state этого оффера (state отдаёт и завершённые офферы —
// active_only=0 в backend):
//   2 (Active) / 9 (NeedsConfirmation) / 10 / 11 → SENT     — отправлено
//   3 (Accepted)                                → ACCEPTED  — принят, шмотки на боте
//   4/5/6/7/8 (Countered/Expired/Canceled/…)    → CANCELLED — отменён
// Слежение хранится в записи трейда (watch:true) и переживает перезагрузку
// панели — после рестарта rebuildOfferWatch() поднимет его из localStorage.
// ---------------------------------------------------------------------------
const OFFER_WATCH_MS = 1500;
const offerWatch = new Map();   // offerId -> { botId }
let _offerWatchTimer = null;
let _offerWatchBusy = false;

function offerStatusLabel(state) {
  if (state === 3) return 'ACCEPTED';
  if ([4, 5, 6, 7, 8].includes(state)) return 'CANCELLED';
  return null;                  // 2/9/10/11 и неизвестные — ещё SENT
}

function setWatchedOfferStatus(offerId, status, steamState) {
  const t = trades.find(x => String(x.offerId) === String(offerId));
  if (!t) return null;
  let changed = false;
  if (t.status !== status) { t.status = status; changed = true; }
  if (status === 'SENT' && steamState === 2 && t.confirmPending) {
    t.confirmPending = false; changed = true;   // бот подтвердил в мобильном
  }
  if (status !== 'SENT') {
    t.watch = false;
    t.statusAt = new Date().toLocaleString();
    changed = true;
  }
  if (changed) { persistTrades(); renderTrades(); }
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
  _offerWatchTimer = setTimeout(offerWatchTick, 300);   // почти сразу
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
    // группируем отслеживаемые офферы по ботам — один опрос на бота за тик
    const byBot = new Map();                 // botId -> Set(offerId)
    for (const [oid, w] of offerWatch) {
      if (!byBot.has(w.botId)) byBot.set(w.botId, new Set());
      byBot.get(w.botId).add(oid);
    }
    for (const [botId, ids] of byBot) {
      const bot = bots.find(b => b.id === botId);
      if (!bot || !bot.cookies || bot.status === 'error') {
        for (const oid of ids) offerWatch.delete(oid);  // бота нет — не следим
        continue;
      }
      let data = null;
      try {
        const res = await fetch(`${BACKEND_API}/tradeoffers`, {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ cookies: bot.cookies, panelVersion: PANEL_VERSION })
        });
        data = await res.json().catch(() => null);
      } catch (e) { /* сеть — попробуем в следующий тик */ }
      if (!data || !data.success) continue;
      for (const o of (data.sent || [])) {
        const oid = String(o.id);
        if (!ids.has(oid)) continue;
        const label = offerStatusLabel(o.state);
        if (!label) { setWatchedOfferStatus(oid, 'SENT', o.state); continue; }
        const t = setWatchedOfferStatus(oid, label, o.state);
        if (t) {
          toast(label === 'ACCEPTED'
              ? `Перекид принят — шмотки на боте ${t.column2 || ''}`
              : `Перекид отменён (offer …${oid.slice(-6)})`);
          console.log(`[watch] offer ${oid} → ${label}`);
          offerWatch.delete(oid);
        }
      }
    }
  } finally {
    _offerWatchBusy = false;
    if (offerWatch.size) _offerWatchTimer = setTimeout(offerWatchTick, OFFER_WATCH_MS);
  }
}

function startTradeMonitor(acc) {
  if (!acc || !acc.id || tradeMonitors.has(acc.id)) return;
  if (!tmAccountCookies(acc)) return;
  const mon = { timer: null, busy: false };
  tradeMonitors.set(acc.id, mon);
  const loop = async () => {
    mon.timer = null;
    const stillHere = accounts.some(x => x.id === acc.id);
    if (!stillHere) { stopTradeMonitor(acc.id); return; }
    await pollAccountTrades(acc);
    if (tradeMonitors.get(acc.id) === mon) mon.timer = setTimeout(loop, TRADE_POLL_MS);
  };
  loop();
  console.log(`[trades] монитор запущен: ${acc.nick || acc.steamId}`);
}

function stopTradeMonitor(id) {
  const mon = tradeMonitors.get(id); if (!mon) return;
  if (mon.timer) clearTimeout(mon.timer);
  tradeMonitors.delete(id); tradeMonitorErrors.delete(id);
  console.log(`[trades] монитор остановлен: ${id}`);
}

function syncTradeMonitors() {
  const live = new Set(accounts.map(a => a.id));
  for (const id of Array.from(tradeMonitors.keys())) if (!live.has(id)) stopTradeMonitor(id);
  for (const a of accounts) {
    if (!tradeMonitors.has(a.id)) startTradeMonitor(a);
    if (!a.tradeUrl && a.cookies) fetchAccountTradeUrl(a, { silent: true });
  }
}

window.addEventListener('DOMContentLoaded', () => { if (isAuthed()) { syncTradeMonitors(); rebuildOfferWatch(); } });

const _origShowApp = showApp;
showApp = function() { _origShowApp(); syncTradeMonitors(); rebuildOfferWatch(); };
const _origLogout = logout;
logout = function() { for (const id of Array.from(tradeMonitors.keys())) stopTradeMonitor(id); stopOfferWatch(); _origLogout(); };
setInterval(() => { if (isAuthed()) syncTradeMonitors(); }, 60000);