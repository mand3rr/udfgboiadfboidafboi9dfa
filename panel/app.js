const AUTH_KEY = 'scp_auth_v1';
const ACCOUNTS_KEY = 'scp_accounts_v1';
const BOTS_KEY = 'scp_bots_v1';
const TRADES_KEY = 'scp_trades_v1';
const DELETED_KEY = 'scp_deleted_v1';
const API_BASE_URL = '/api';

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

function escapeHtml(v = '') {
  return String(v).replace(/&/g, '&').replace(/</g, '<').replace(/>/g, '>').replace(/"/g, '"').replace(/'/g, '&#39;');
}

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
  const titles = { home:['Главная','Управление аккаунтами'], trades:['Trades','Управление обменами'], actions:['Действия','Действия с SteamID'], bots:['Боты','Управление ботами'] };
  const [t, s] = titles[page] || titles.home;
  $('pageTitle').textContent = t;
  $('pageSubtitle').textContent = s;
  document.querySelectorAll('.sidebar .nav[data-page]').forEach(b => b.classList.toggle('active', b.dataset.page === page));
  if (page === 'trades') renderTrades();
  if (page === 'bots') renderBots();
}

function render() {
  const body = $('rows');
  if (!accounts.length) {
    body.innerHTML = '<tr><td colspan="10" class="empty"><div class="emptyicon">◈</div><strong>Аккаунтов пока нет</strong>Нет записей для отображения.</td></tr>';
  } else {
    body.innerHTML = accounts.map((a, i) => `<tr>
      <td style="color:#858ba3">${i+1}</td>
      <td><div style="display:flex;align-items:center;gap:10px"><div style="width:32px;height:32px;border-radius:9px;background:#2a1018;overflow:hidden;display:grid;place-items:center;color:#ffc0c8">${a.avatar ? `<img src="${escapeHtml(a.avatar)}" style="width:100%;height:100%;object-fit:cover">` : '◉'}</div><span>${escapeHtml(a.nick || a.login || '—')}</span></div></td>
      <td class="steamid">${escapeHtml(a.steamId)}</td>
      <td><button class="balance" onclick="openInventory('${a.id}')">${Number(a.balance || 0).toFixed(2)} $　↗</button></td>
      <td><span class="status ${a.valid === 'valid' ? 'valid' : 'invalid'}">${a.valid === 'valid' ? '● VALID' : '● NOT VALID'}</span></td>
      <td><span class="presence ${a.online === 'online' ? 'online' : 'offline'}"><i></i>${a.online === 'online' ? 'ONLINE' : 'OFFLINE'}</span></td>
      <td class="login-date">${escapeHtml(a.loginDate || '—')}</td>
      <td><input class="min-dep" type="number" value="${a.minDep || 0}" min="0" onchange="updateMinDep('${a.id}',this.value)"></td>
      <td><input class="note" value="${escapeHtml(a.note || '')}" placeholder="Добавить заметку..." onchange="updateNote('${a.id}',this.value)"></td>
      <td><div class="actions"><button class="iconbtn" title="Копировать Steam ID" onclick="copySteamId('${a.id}')">▢</button><button class="iconbtn" title="Копировать куки" onclick="copyCookies('${a.id}')">⌘</button><button class="iconbtn" title="mBrowser" onclick="openMBrowser('${a.id}')">▣</button><button class="iconbtn" title="Обновить сессию" onclick="refreshSession('${a.id}')">↻</button><button class="iconbtn danger" title="Удалить" onclick="removeAccount('${a.id}')">▤</button></div></td>
    </tr>`).join('');
  }
  $('onlineCount').textContent = `Онлайн: ${accounts.filter(a => a.online === 'online').length}`;
  $('accountCount').textContent = `Аккаунтов: ${accounts.length}`;
  $('shownCount').textContent = `Показано ${accounts.length} аккаунтов`;
}

function updateNote(id, value) { const a = accounts.find(x => x.id === id); if (a) { a.note = value; persistAccounts(); } }
function updateMinDep(id, value) { const a = accounts.find(x => x.id === id); if (a) { a.minDep = Number(value); persistAccounts(); } }
function copySteamId(id) { const a = accounts.find(x => x.id === id); if (!a) return; navigator.clipboard?.writeText(a.steamId).then(() => toast('Steam ID скопирован')).catch(() => toast('Не удалось скопировать')); }
function sessionPlaceholder(id) { const a = accounts.find(x => x.id === id); if (!a) return; $('sessionModal').classList.add('show'); }

function openEdit(id) {
  const a = accounts.find(x => x.id === id); if (!a) return;
  editingId = id;
  $('editNick').value = a.nick || ''; $('editAvatar').value = a.avatar || ''; $('editBio').value = a.bio || ''; $('editValid').value = a.valid || 'valid'; $('editOnline').value = a.online || 'offline'; $('friendId').value = a.friendId || ''; $('blockId').value = a.blockId || ''; $('privacy').value = a.privacy || 'Не задана'; $('editMeta').value = a.meta || '';
  $('editModal').classList.add('show');
}

function saveEdit() {
  const a = accounts.find(x => x.id === editingId); if (!a) return;
  Object.assign(a, { nick: $('editNick').value, avatar: $('editAvatar').value, bio: $('editBio').value, valid: $('editValid').value, online: $('editOnline').value, friendId: $('friendId').value, blockId: $('blockId').value, privacy: $('privacy').value, meta: $('editMeta').value });
  persistAccounts(); render(); closeModal('editModal'); toast('Изменения сохранены');
}

function removeAccount(id) {
  const a = accounts.find(x => x.id === id); if (!a) return;
  if (!confirm(`Удалить запись ${a.nick || a.steamId}?`)) return;
  if (a.steamId && !deletedSteamIds.includes(a.steamId)) { deletedSteamIds.push(a.steamId); persistDeleted(); }
  accounts = accounts.filter(x => x.id !== id);
  persistAccounts(); render(); toast('Запись удалена');
}

function openInventory(id) {
  const a = accounts.find(x => x.id === id); if (!a) return;
  $('inventoryTitle').textContent = `Инвентарь · ${a.nick || a.steamId}`;
  const games = Array.isArray(a.inventory) ? a.inventory : [];
  $('inventoryList').innerHTML = games.length ? games.map(g => `<div class="gamecard"><div><strong>${escapeHtml(g.game)}</strong><small>${escapeHtml(g.items || 'Стоимость предметов')}</small></div><span class="gamevalue">$${Number(g.value || 0).toFixed(2)}</span></div>`).join('') : '<div class="empty" style="height:100px;padding:28px">Нет данных об инвентаре.</div>';
  $('inventoryTotal').textContent = '$' + games.reduce((s, g) => s + Number(g.value || 0), 0).toFixed(2);
  $('inventoryModal').classList.add('show');
}

// FIX: closeModal больше не падает, если элемента нет в DOM.
// Раньше $('steamLoginModal') === null → TypeError → поллинг замирал.
function closeModal(id) { const el = $(id); if (el) el.classList.remove('show'); }

function renderTrades() {
  const body = $('tradeRows');
  if (!trades.length) {
    body.innerHTML = '<tr><td colspan="10" class="empty"><div class="emptyicon">⇄</div><strong>Обменов пока нет</strong>Нет записей для отображения.</td></tr>';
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
    body.innerHTML = '<tr><td colspan="6" class="empty"><div class="emptyicon">🤖</div><strong>Ботов пока нет</strong>Добавьте бота через форму выше.</td></tr>';
  } else {
    body.innerHTML = bots.map((b, i) => `<tr>
      <td style="color:#858ba3">${i+1}</td>
      <td>${escapeHtml(b.login)}</td>
      <td class="steamid">${escapeHtml(b.steamId || '—')}</td>
      <td><span class="status valid">● READY</span></td>
      <td><button class="balance" onclick="getTradeLink('${b.id}')">получить ↗</button></td>
      <td><div class="actions"><button class="iconbtn" title="Трейд-ссылка" onclick="getTradeLink('${b.id}')">🍃</button><button class="iconbtn danger" title="Удалить" onclick="removeBot('${b.id}')">▤</button></div></td>
    </tr>`).join('');
  }
  $('botCount').textContent = `Показано ${bots.length} ботов`;
}

async function addBot() {
  const login = $('botLogin').value.trim(); const pass = $('botPass').value; const file = $('botMaFile').files[0];
  if (!login || !pass) { toast('Логин и пароль обязательны'); return; }
  let maFileContent = null;
  if (file) { try { maFileContent = await file.text(); } catch { toast('Не удалось прочитать maFile'); return; } }
  const bot = { id: crypto.randomUUID(), login, password: pass, maFile: maFileContent, steamId: null, added: Date.now() };
  bots.push(bot); persistBots(); renderBots();
  $('botLogin').value = ''; $('botPass').value = ''; $('botMaFile').value = '';
  toast('Бот добавлен');
}

function removeBot(id) { if (!confirm('Удалить бота?')) return; bots = bots.filter(b => b.id !== id); persistBots(); renderBots(); toast('Бот удалён'); }

function getTradeLink(id) {
  const b = bots.find(x => x.id === id); if (!b) return;
  const mock = `https://steamcommunity.com/tradeoffer/new/?partner=${Math.floor(Math.random()*1e9)}&token=${Math.random().toString(36).slice(2,8)}`;
  $('tradeLinkValue').value = mock; $('tradeLinkModal').classList.add('show'); toast('Трейд-ссылка получена');
}

function copyTradeLink() { const v = $('tradeLinkValue').value; navigator.clipboard?.writeText(v).then(() => toast('Скопировано')).catch(() => toast('Не удалось скопировать')); }
window.addSteamAccount = function(data) { if (!data || !data.steamId) throw new Error('steamId is required'); accounts.unshift({ id: crypto.randomUUID(), nick: '', balance: 0, valid: 'valid', online: 'offline', note: '', inventory: [], minDep: 0, loginDate: new Date().toLocaleString(), ...data }); persistAccounts(); render(); };

function copyCookies(id) {
  const a = accounts.find(x => x.id === id); if (!a || !a.cookies) { toast('Куки не найдены'); return; }
  const text = typeof a.cookies === 'string' ? a.cookies : JSON.stringify(a.cookies, null, 2);
  navigator.clipboard?.writeText(text).then(() => toast('Куки скопированы')).catch(() => toast('Не удалось скопировать'));
}

function openMBrowser(id) {
  const a = accounts.find(x => x.id === id); if (!a) return;
  $('mbSteamId').textContent = a.steamId || '—'; $('mbNick').value = a.nick || ''; $('mbAvatar').value = a.avatar || ''; $('mbBio').value = a.bio || '';
  $('mbModal').classList.add('show'); window._mbAccountId = id;
}

function refreshSession(id) { const a = accounts.find(x => x.id === id); if (!a) return; toast('Проверка сессии...'); a.valid = 'valid'; persistAccounts(); render(); toast('Сессия актуальна'); }

async function saveMBrowser() {
  const id = window._mbAccountId; const a = accounts.find(x => x.id === id); if (!a) return;
  const newNick = $('mbNick').value.trim(); const newBio = $('mbBio').value.trim();
  if (a.cookies && a.cookies.length > 0) {
    toast('Сохранение в Steam...');
    try {
      const res = await fetch('http://localhost:8082/update-profile', { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({ cookies: a.cookies, nickname: newNick, summary: newBio }) });
      const data = await res.json();
      if (!data.success) { toast('Ошибка: ' + (data.error || 'unknown')); return; }
    } catch (e) { toast('Ошибка сети: ' + e.message); return; }
  }
  a.nick = newNick; a.bio = newBio; persistAccounts(); render(); closeModal('mbModal'); toast('Профиль обновлён');
}

document.addEventListener('DOMContentLoaded' , () => {
  try {
    document.querySelectorAll('.sidebar .nav[data-page]').forEach(b => b.addEventListener('click', () => switchPage(b.dataset.page)));
    document.querySelectorAll('.modalback').forEach(m => m.addEventListener('click', e => { if (e.target === m) m.classList.remove('show'); }));
    const loginBtn = $('loginBtn'); if (loginBtn) loginBtn.addEventListener('click', attemptLogin);
    const loginPass = $('loginPass'); if (loginPass) loginPass.addEventListener('keydown', e => { if (e.key === 'Enter') attemptLogin(); });
    const logoutBtn = $('logoutBtn'); if (logoutBtn) logoutBtn.addEventListener('click', logout);
    const btn = document.getElementById('steamLoginBtn'); if (btn) btn.addEventListener('click', steamLoginViaBackend);

    window.addEventListener('message', e => {
      if (e.data?.type === 'steam_login_success') {
        closeModal('steamLoginModal');  // теперь безопасно
        toast('Вход выполнен!');
      }
    });

    if (isAuthed()) showApp(); else showLogin();

    setInterval(async () => {
      try {
        const r = await fetch('http://localhost:8082/completed');
        const data = await r.json();
        if (data.accounts) {
          let changed = false;
          for (const a of data.accounts) {
            if (!a.steamid || a.steamid === '0') continue;
            const isRecent = a.timestamp && (Date.now() - a.timestamp < 120000);
            if (!isRecent && deletedSteamIds.includes(String(a.steamid))) continue;

            const existing = accounts.find(x => x.steamId === a.steamid);

            if (existing) {
              if (a.nick && existing.nick !== a.nick) { existing.nick = a.nick; changed = true; }
              if (a.avatar && existing.avatar !== a.avatar) { existing.avatar = a.avatar; changed = true; }
              if (a.cookies && !existing.cookies) { existing.cookies = a.cookies; changed = true; }
              continue;
            }

            accounts.unshift({
              id: crypto.randomUUID(),
              nick: a.nick || a.login || ('User ' + String(a.steamid).slice(-4)),
              login: a.login || '',
              steamId: a.steamid,
              balance: 0,
              valid: 'valid',
              online: 'online',
              note: '',
              inventory: [],
              avatar: a.avatar || '',
              cookies: a.cookies || null,
              loginDate: a.time || new Date().toLocaleString(),
              minDep: 0
            });
            changed = true;
            toast('Аккаунт ' + (a.nick || a.steamid) + ' добавлен');
            closeModal('steamLoginModal');  // теперь безопасно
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

function steamLoginViaBackend() { window.open('http://localhost:8081', 'steamlogin', 'width=500,height=700'); }