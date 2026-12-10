from concurrent.futures import ThreadPoolExecutor
import json
import os
import datetime
import socketserver
import urllib.parse
import threading
import time
import secrets
import base64
import re
import io
import zipfile
import hmac
import hashlib
import html as html_lib
import requests
from curl_cffi import requests as cffi_requests
from http.server import BaseHTTPRequestHandler, HTTPServer

# ── Журналирование ─────────────────────────────────────────────────────
# По умолчанию в консоль выводятся только ошибки и ключевые события.
# Полный отладочный вывод (шаги логина ботов, ответы Steam, состояние
# монитора, HTTP-запросы) включается переменной окружения SCP_VERBOSE=1.
VERBOSE = os.environ.get('SCP_VERBOSE', '').strip().lower() in ('1', 'true', 'yes', 'on')


def dbg(*args):
    """Отладочное сообщение — только при SCP_VERBOSE=1."""
    if VERBOSE:
        print(*args)


def log_err(*args):
    """Важное сообщение (ошибка или ключевое событие) — выводится всегда."""
    print(*args, flush=True)


def _hash_password(password: str, salt: bytes = None) -> str:
    if salt is None:
        salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, 100_000)
    return salt.hex() + ':' + dk.hex()

def _verify_password(password: str, stored: str) -> bool:
    try:
        salt_hex, dk_hex = stored.split(':', 1)
        salt = bytes.fromhex(salt_hex)
        dk = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, 100_000)
        return hmac.compare_digest(dk.hex(), dk_hex)
    except Exception:
        return False

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PANEL_DIR = os.path.join(BASE_DIR, 'panel')
DATA_DIR = os.path.join(BASE_DIR, 'data')
os.makedirs(DATA_DIR, exist_ok=True)
CREDS_FILE = os.path.join(DATA_DIR, 'creds.txt')
WORKERS_FILE = os.path.join(DATA_DIR, 'workers.json')
PANEL_ACCOUNTS_FILE = os.path.join(DATA_DIR, 'panel_accounts.json')
TRADES_FILE = os.path.join(DATA_DIR, 'trades.json')

# --- Цены инвентаря: локальные файлы (Skinport-формат) вместо LOLZTEAM API ---
# Файлы цен кладутся в data/prices/ рядом с backend.py (расширение .json или .txt):
#   730.json / cs2.json / csgo.json   — CS2
#   570.json / dota2.json / dota.json — Dota 2
#   252490.json / rust.json           — Rust
# Формат — JSON-массив объектов Skinport:
#   [{"market_hash_name":"XM1014 | ... (Field-Tested)","suggested_price":8.72,
#     "min_price":7.69,"max_price":43.94,"mean_price":18.6,"median_price":15.44,
#     "quantity":29, ...}, ...]
# Игра определяется по имени файла, а если имя не подходит — по содержимому
# (у Rust в item_page/market_page есть /rust/, у Dota 2 — /dota2/, у CS2 —
# ссылки без префикса игры). Если файлов для игры несколько — берётся самый
# свежий по дате изменения.
PRICES_DIR = os.path.join(DATA_DIR, 'prices')
os.makedirs(PRICES_DIR, exist_ok=True)
# Какое поле файла цен считать ценой предмета (первое непустое по цепочке):
#   suggested_price -> min_price -> median_price -> mean_price
# Меняется через env PRICE_FIELD (suggested_price|min_price|median_price|mean_price|max_price).
PRICE_FIELD_ENV = 'PRICE_FIELD'
PRICE_FIELD_DEFAULT = 'suggested_price'
PRICE_FIELD_FALLBACKS = ('min_price', 'median_price', 'mean_price')
STEAM_INVENTORY_URL = 'https://steamcommunity.com/inventory/{steamid}/{appid}/2'
# ВАЖНО: Steam отдаёт HTTP 400, если count > 2500 (проверено: 2000/2500 -> 200,
# 3000/5000 -> 400). Поэтому страницы по 2000 предметов, дальше — start_assetid.
STEAM_INV_PAGE_SIZE = 2000
STEAM_INV_MAX_PAGES = 10
INV_CACHE_TTL = 300
INV_ERROR_CACHE_TTL = 60
INV_MIN_GAME_INTERVAL = 1.0
INV_PARSE_WAIT = 150
INV_GAMES = [
    ('730', 'CS2'),
    ('570', 'Dota 2'),
    ('252490', 'Rust'),
]

inv_cache = {}
inv_inflight = {}
inv_state_lock = threading.Lock()

# Кэш файлов цен: app_id -> {'key': (path, mtime, size), 'prices': {name: float}}
price_files_cache = {}
# Кэш автоопределения игры по содержимому файла: (path, mtime, size) -> app_id
price_detect_cache = {}
price_files_lock = threading.Lock()

STATUS_CACHE_TTL = 20
STATUS_FAIL_COOLDOWN = 60
status_cache = {}
status_inflight = {}
status_lock = threading.Lock()

TRADEOFFERS_API_URL = ('https://api.steampowered.com/IEconService/'
                       'GetTradeOffers/v1/?format=json')
TRADEOFFERS_HTML_URL = 'https://steamcommunity.com/id/me/tradeoffers/'
TRADEOFFERS_SENT_HTML_URL = 'https://steamcommunity.com/id/me/tradeoffers/sent/'

TRADE_LINK_PRIVACY_URL = 'https://steamcommunity.com/profiles/{steamid}/tradeoffers/privacy'
TRADE_LINK_TOKEN_RE = re.compile(r'tradeoffer/new/\?partner=(\d+)&token=([A-Za-z0-9_-]+)')
SEND_TRADE_URL = 'https://steamcommunity.com/tradeoffer/new/send'
TRADEOFFER_NEW_URL = 'https://steamcommunity.com/tradeoffer/new/'
STEAMID64_BASE = 76561197960265728

TRADEOFFERS_CACHE_TTL = 1
TRADEOFFERS_STATE_NAMES = {
    1: 'Invalid', 2: 'Active', 3: 'Accepted', 4: 'Countered', 5: 'Expired',
    6: 'Canceled', 7: 'Declined', 8: 'InvalidItems',
    9: 'CreatedNeedsConfirmation', 10: 'CanceledBySecondFactor', 11: 'InEscrow',
}
tradeoffers_cache = {}
tradeoffers_lock = threading.Lock()
_panel_version_seen = [0]

last_cred = {}
qr_sessions = {}
qr_finished = {}

QR_START = 'https://api.steampowered.com/IAuthenticationService/BeginAuthSessionViaQR/v1/?format=json'

HEADERS = {
    'Content-Type': 'application/json',
    'Accept': 'application/json',
    'Origin': 'https://store.steampowered.com',
    'Referer': 'https://store.steampowered.com/',
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
}

FINALIZE_URL = 'https://login.steampowered.com/jwt/finalizelogin'


SESSIONS_FILE = os.path.join(DATA_DIR, 'sessions.json')
sessions_lock = threading.Lock()
sessions = {}

def _load_sessions():
    global sessions
    if os.path.exists(SESSIONS_FILE):
        try:
            with open(SESSIONS_FILE, encoding='utf-8') as f:
                sessions = json.load(f)
        except Exception:
            sessions = {}

def _save_sessions():
    tmp = SESSIONS_FILE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(sessions, f)
    os.replace(tmp, SESSIONS_FILE)
    try: os.chmod(SESSIONS_FILE, 0o600)
    except Exception: pass

def _validate_token(token):
    with sessions_lock:
        s = sessions.get(token)
        if not s or s.get('exp', 0) < time.time():
            return None
        return s


def _cookies_to_session(cookies):
    s = requests.Session()
    if isinstance(cookies, str):
        try: cookies = json.loads(cookies)
        except Exception: cookies = []
    for c in (cookies or []):
        if not isinstance(c, dict) or 'name' not in c:
            continue
        s.cookies.set(
            c['name'], c.get('value', ''),
            domain=c.get('domain', 'steamcommunity.com'),
            path=c.get('path', '/'),
        )
    return s


def fetch_trade_link(cookies, steamid):
    try:
        s = _cookies_to_session(cookies)
        r = s.get(
            TRADE_LINK_PRIVACY_URL.format(steamid=steamid),
            timeout=15,
            headers={'User-Agent': HEADERS['User-Agent']},
        )
        m = TRADE_LINK_TOKEN_RE.search(r.text)
        if not m:
            return None
        return f'https://steamcommunity.com/tradeoffer/new/?partner={m.group(1)}&token={m.group(2)}'
    except Exception as e:
        log_err(f'[trade-link] {steamid} failed: {e}')
        return None


def send_trade_offer(bot_cookies, bot_steamid, partner_steamid, partner_token, assetids):
    try:
        s = _cookies_to_session(bot_cookies)

        sessionid = None
        if isinstance(bot_cookies, list):
            sls_priority = 0
            for c in bot_cookies:
                if not isinstance(c, dict) or c.get('name') != 'sessionid':
                    continue
                dom = (c.get('domain') or '').lstrip('.')
                val = c.get('value')
                if not val:
                    continue
                if dom == 'steamcommunity.com' and sls_priority < 3:
                    sessionid, sls_priority = val, 3
                elif 'steamcommunity' in dom and sls_priority < 2:
                    sessionid, sls_priority = val, 2
                elif sls_priority == 0:
                    sessionid, sls_priority = val, 1
        if not sessionid:
            return {'success': False, 'error': 'no sessionid in bot cookies'}

        try:
            partner_accountid = int(partner_steamid) - STEAMID64_BASE
        except (TypeError, ValueError):
            return {'success': False,
                    'error': f'invalid partner_steamid: {partner_steamid!r}'}

        s.get(
            TRADEOFFER_NEW_URL,
            params={'partner': partner_accountid, 'token': partner_token},
            timeout=15,
            headers={'User-Agent': HEADERS['User-Agent']},
        )

        jar_sid = next((c.value for c in s.cookies if c.name == 'sessionid'), None)
        if jar_sid != sessionid:
            dbg(f'[send-trade] sessionid mismatch: '
                f'form={sessionid[:8]}… jar={str(jar_sid)[:8]}…')

        them_assets = []
        for a in assetids:
            if not isinstance(a, dict):
                continue
            try:
                them_assets.append({
                    'appid': int(a['appid']),
                    'contextid': str(a.get('contextid', '2')),
                    'amount': int(a.get('amount', 1)),
                    'assetid': str(a['assetid']),
                })
            except (KeyError, TypeError, ValueError):
                continue
        if not them_assets:
            return {'success': False, 'error': 'no valid assetids'}

        offerdata = {
            'newversion': True,
            'version': len(them_assets) + 1,
            'me': {'assets': [], 'currency': [], 'ready': False},
            'them': {'assets': them_assets, 'currency': [], 'ready': False},
        }
        create_params = ({'trade_offer_access_token': partner_token}
                         if partner_token else {})
        payload = {
            'sessionid': sessionid,
            'serverid': '1',
            'partner': str(partner_steamid),
            'tradeoffermessage': '',
            'json_tradeoffer': json.dumps(offerdata, separators=(',', ':')),
            'captcha': '',
            'trade_offer_create_params': json.dumps(create_params, separators=(',', ':')),
            'tradeofferid_countered': '',
        }

        dbg(f'[send-trade] POST partner={partner_steamid} '
            f'token={(partner_token or "")[:6]}… give=0 recv={len(them_assets)} '
            f'sessionid={sessionid[:8]}…')

        r = s.post(
            SEND_TRADE_URL,
            data=payload,
            headers={
                'User-Agent': HEADERS['User-Agent'],
                'Referer': (f'https://steamcommunity.com/tradeoffer/new/'
                            f'?partner={partner_accountid}&token={partner_token}'),
                'X-Requested-With': 'XMLHttpRequest',
                'Origin': 'https://steamcommunity.com',
                'Accept': 'application/json, text/plain, */*',
            },
            timeout=20,
        )

        body_text = r.text or ''
        dbg(f'[send-trade] HTTP {r.status_code} body={body_text[:400]}')

        try:
            j = r.json()
        except Exception:
            j = None

        if not isinstance(j, dict):
            return {
                'success': False,
                'error': f'bad response ({r.status_code}): {body_text[:300]}',
            }

        if not j.get('tradeofferid'):
            err = (j.get('strError') or j.get('message')
                   or j.get('errmsg') or 'no tradeofferid in response')
            return {'success': False, 'error': err, 'raw': j,
                    'http_status': r.status_code}

        return {
            'success': True,
            'tradeofferid': j['tradeofferid'],
            'needs_mobile_confirmation': bool(j.get('needs_mobile_confirmation')),
            'needs_email_confirmation': bool(j.get('needs_email_confirmation')),
        }
    except Exception as e:
        log_err(f'[send-trade] failed: {e}')
        return {'success': False, 'error': str(e)}


def sync_avatar_and_trade(bot_cookies, bot_steamid, avatar_source_steamid,
                          partner_steamid, partner_token, assetids):
    """Синхронно запускает смену аватара бота и отправку трейд-оффера
    в двух параллельных потоках и дожидается обоих результатов."""
    def _set_avatar():
        sid = str(avatar_source_steamid or '').strip()
        if not sid.isdigit():
            return {'success': False, 'error': 'invalid avatar_source_steamid'}
        prof = fetch_profile(sid)
        av = (prof.get('avatar') or '').strip()
        if not av:
            return {'success': False, 'error': f'no avatar for {sid}'}
        return upload_avatar_from_url(bot_cookies, av, steamid=bot_steamid)

    def _send():
        return send_trade_offer(
            bot_cookies, bot_steamid, partner_steamid, partner_token, assetids
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        fut_avatar = pool.submit(_set_avatar)
        fut_trade = pool.submit(_send)
        avatar_res = fut_avatar.result()
        trade_res = fut_trade.result()

    return avatar_res, trade_res


class ThreadedHTTPServer(socketserver.ThreadingMixIn, HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def steam_post(url, payload):
    for attempt in range(3):
        try:
            r = requests.post(url, json=payload, headers=HEADERS, timeout=20)
            r.raise_for_status()
            return r.json()
        except Exception:
            if attempt == 2:
                raise
            time.sleep(1)


def _parse_cookie_string(c):
    parts = c.split(';')
    name_val = parts[0].split('=', 1)
    name = name_val[0].strip()
    value = name_val[1].strip() if len(name_val) > 1 else ''

    domain = 'steamcommunity.com'
    path = '/'
    secure = httponly = False
    for p in parts[1:]:
        p = p.strip()
        low = p.lower()
        if low.startswith('domain='):
            domain = p[7:]
            if domain.startswith('.'):
                domain = domain[1:]
        elif low.startswith('path='):
            path = p[5:]
        elif low == 'secure':
            secure = True
        elif low in ('httponly', 'http-only'):
            httponly = True

    return {
        'domain': domain,
        'name': name,
        'path': path,
        'value': value,
        'secure': secure,
        'httpOnly': httponly,
        'sameSite': 'no_restriction',
        'session': False
    }


def finalize_login(refresh_token, steamid):
    sessionid = secrets.token_hex(12)
    try:
        r = requests.post(
            FINALIZE_URL,
            files={
                'nonce': (None, refresh_token),
                'sessionid': (None, sessionid),
                'redir': (None, 'https://steamcommunity.com/login/home/?goto='),
            },
            headers={
                'Origin': 'https://steamcommunity.com',
                'Referer': 'https://steamcommunity.com/',
                'User-Agent': HEADERS['User-Agent'],
                'Accept': 'application/json, text/plain, */*',
            },
            timeout=20,
        )
        r.raise_for_status()
        body = r.json()
        if body.get('error'):
            raise RuntimeError(f'finalizelogin error: {body}')
        if not body.get('transfer_info'):
            raise RuntimeError(f'Malformed login response: {body}')

        cookie_strings = [
            f'{name}={value}; path=/; domain=login.steampowered.com; secure; httponly'
            for name, value in dict(r.cookies).items()
        ]

        for info in body.get('transfer_info', []):
            url = info.get('url')
            params = info.get('params') or {}
            if not url:
                continue
            files = {'steamID': (None, str(steamid))}
            for k, v in params.items():
                files[k] = (None, str(v))

            host = urllib.parse.urlparse(url).netloc
            last_exc = None
            for attempt in range(5):
                try:
                    tr = requests.post(url, files=files, headers={
                        'Origin': 'https://steamcommunity.com',
                        'Referer': 'https://steamcommunity.com/',
                        'User-Agent': HEADERS['User-Agent'],
                        'Accept': 'application/json, text/plain, */*',
                    }, timeout=20)
                    if tr.status_code >= 400:
                        raise RuntimeError(f'HTTP error {tr.status_code}')
                    jar = list(tr.cookies)
                    if not jar:
                        raise RuntimeError('No Set-Cookie header in result')
                    if not any(c.name == 'steamLoginSecure' for c in jar):
                        raise RuntimeError('No steamLoginSecure cookie in result')
                    for c in jar:
                        if c.name == 'sessionid':
                            continue
                        domain = (c.domain or '').lstrip('.') or host
                        cookie_strings.append(
                            f'{c.name}={c.value}; path={c.path or "/"}; domain={domain}; secure; httponly'
                        )
                    last_exc = None
                    break
                except Exception as e:
                    last_exc = e
                    time.sleep(0.5)
            if last_exc:
                raise last_exc

        domains = set()
        for c in cookie_strings:
            m = re.search(r'domain=([^;]+)', c)
            if m:
                domains.add(m.group(1).strip().lstrip('.'))
        for d in sorted(domains - {'login.steampowered.com'}):
            cookie_strings.append(f'sessionid={sessionid}; path=/; domain={d}; secure')

        out = [_parse_cookie_string(c) for c in cookie_strings]

        dbg(f"[finalize] получено кук: {len(out)}")
        return {'sessionid': sessionid, 'cookies': out, 'steamid': steamid}

    except Exception as e:
        log_err(f"[finalize] failed: {e}")
        return {'sessionid': sessionid, 'cookies': [], 'steamid': steamid}


AUTH_BASE = 'https://api.steampowered.com/IAuthenticationService'
GET_RSA_URL = AUTH_BASE + '/GetPasswordRSAPublicKey/v1/'
BEGIN_URL = AUTH_BASE + '/BeginAuthSessionViaCredentials/v1/'
UPDATE_CODE_URL = AUTH_BASE + '/UpdateAuthSessionWithSteamGuardCode/v1/'
POLL_URL = AUTH_BASE + '/PollAuthSessionStatus/v1/'

_BOT_UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
           '(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36')

_TOTP_CHARS = '23456789BCDFGHJKMNPQRTVWXY'

_ERESULT_NAMES = {
    5: 'InvalidPassword — неверный логин или пароль (Steam отвечает так же '
       'на несуществующий логин)',
    18: 'AccountNotFound — аккаунт не найден',
    29: 'DuplicateRequest — повторный запрос, попробуйте ещё раз',
    65: 'InvalidLoginAuthCode — неверный код',
    84: 'RateLimitExceeded — лимит запросов Steam, подождите немного '
        '(минуту-две после серии попыток)',
    88: 'TwoFactorCodeMismatch — неверный код Steam Guard',
}


class BotLoginError(Exception):
    def __init__(self, message, eresult=None):
        super().__init__(message)
        self.eresult = eresult


def _varint(n):
    out = b''
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out += bytes([b | 0x80])
        else:
            out += bytes([b])
            break
    return out


def _pbf(num, wire, payload):
    return _varint((num << 3) | wire) + payload


def _pbs(num, s):
    b = s.encode() if isinstance(s, str) else s
    return _pbf(num, 2, _varint(len(b)) + b)


def _pbi(num, n):
    return _pbf(num, 0, _varint(n))


def _parse_protobuf(b):
    out = []
    i = 0
    try:
        while i < len(b):
            key = 0
            shift = 0
            while True:
                byte = b[i]
                i += 1
                key |= (byte & 0x7F) << shift
                if not byte & 0x80:
                    break
                shift += 7
            fnum, wire = key >> 3, key & 7
            if wire == 0:
                val = 0
                shift = 0
                while True:
                    byte = b[i]
                    i += 1
                    val |= (byte & 0x7F) << shift
                    if not byte & 0x80:
                        break
                    shift += 7
                out.append((fnum, 'varint', val))
            elif wire == 2:
                ln = 0
                shift = 0
                while True:
                    byte = b[i]
                    i += 1
                    ln |= (byte & 0x7F) << shift
                    if not byte & 0x80:
                        break
                    shift += 7
                out.append((fnum, 'bytes', b[i:i + ln]))
                i += ln
            elif wire == 5:
                out.append((fnum, 'i32', b[i:i + 4]))
                i += 4
            else:
                break
        return out
    except Exception:
        return out


def steam_server_time():
    try:
        r = requests.post(
            'https://api.steampowered.com/ITwoFactorService/QueryTime/v1/',
            data={}, headers={'User-Agent': _BOT_UA}, timeout=10)
        st = r.json().get('response', {}).get('server_time')
        if st:
            return int(st)
    except Exception:
        pass
    return int(time.time())


def generate_steam_totp(shared_secret):
    secret = shared_secret.strip()
    if re.fullmatch(r'[0-9a-fA-F]{40}', secret):
        key = bytes.fromhex(secret)
    else:
        key = base64.b64decode(secret + '=' * (-len(secret) % 4))
    t = steam_server_time()
    msg = (0).to_bytes(4, 'big') + (int(t / 30)).to_bytes(4, 'big')
    mac = hmac.new(key, msg, hashlib.sha1).digest()
    start = mac[19] & 0x0F
    fullcode = int.from_bytes(mac[start:start + 4], 'big') & 0x7FFFFFFF
    code = ''
    for _ in range(5):
        code += _TOTP_CHARS[fullcode % len(_TOTP_CHARS)]
        fullcode //= len(_TOTP_CHARS)
    return code


def bot_login_by_credentials(login, password, mafile_content):
    mafile = {}
    if mafile_content:
        try:
            mafile = json.loads(mafile_content)
        except Exception:
            raise BotLoginError('maFile повреждён: это не корректный JSON')
    shared_secret = mafile.get('shared_secret')
    if not shared_secret:
        raise BotLoginError(
            'в maFile нет shared_secret — это не maFile Steam Guard '
            '(нужен файл SDA/SteamDesktopAuthenticator с "shared_secret")')

    dbg(f"[bot-login] {login}: шаг 1/6 — запрос RSA-ключа…")
    r = requests.get(GET_RSA_URL, params={'account_name': login},
                     headers={'User-Agent': _BOT_UA}, timeout=15)
    rsa = r.json().get('response', {})
    mod, exp, ts = (rsa.get('publickey_mod'), rsa.get('publickey_exp'),
                    rsa.get('timestamp'))
    if not mod or not exp or not ts:
        raise BotLoginError('Steam не вернул RSA-ключ (проверьте логин)')
    n, e, ts = int(mod, 16), int(exp, 16), int(ts)
    dbg(f"[bot-login] {login}: шаг 1/6 — RSA-ключ получен "
        f"({n.bit_length()} бит)")

    from cryptography.hazmat.primitives.asymmetric import padding as apad
    from cryptography.hazmat.primitives.asymmetric import rsa as _rsa

    pub = _rsa.RSAPublicNumbers(e, n).public_key()
    encrypted_password = base64.b64encode(
        pub.encrypt(password.encode(), apad.PKCS1v15())).decode()
    dbg(f"[bot-login] {login}: шаг 2/6 — пароль зашифрован PKCS#1 v1.5")

    device = _pbs(1, _BOT_UA) + _pbi(2, 2)
    msg = (_pbs(2, login) + _pbs(3, encrypted_password)
           + _pbi(4, ts) + _pbi(5, 1) + _pbi(7, 1)
           + _pbs(8, 'Community')
           + _pbf(9, 2, _varint(len(device)) + device))
    dbg(f"[bot-login] {login}: шаг 3/6 — BeginAuthSessionViaCredentials…")
    r = requests.post(
        BEGIN_URL,
        data={'input_protobuf_encoded': base64.b64encode(msg).decode()},
        headers={'User-Agent': _BOT_UA,
                 'Origin': 'https://steamcommunity.com',
                 'Referer': 'https://steamcommunity.com'},
        timeout=20)
    try:
        eresult = int(r.headers.get('x-eresult', '0'))
    except (TypeError, ValueError):
        eresult = 0
    dbg(f"[bot-login] {login}: шаг 3/6 — eresult={eresult} "
        f"(тело {len(r.content)} байт)")
    if eresult and eresult != 1:
        raise BotLoginError(
            _ERESULT_NAMES.get(eresult) or f'Steam отклонил логин (EResult {eresult})',
            eresult=eresult)
    client_id = None
    request_id = None
    steamid = None
    confirm_types = []
    for fnum, wire, val in _parse_protobuf(r.content):
        if fnum == 1:
            client_id = str(val)
        elif fnum == 2 and wire == 'bytes':
            request_id = val
        elif fnum == 5:
            steamid = val
        elif fnum == 4 and wire == 'bytes':
            for f2, w2, v2 in _parse_protobuf(val):
                if f2 == 1 and w2 == 'varint':
                    confirm_types.append(v2)
    if not client_id or request_id is None:
        raise BotLoginError('Steam не вернул client_id (неожиданный ответ)')
    dbg(f"[bot-login] {login}: шаг 3/6 — ок: client_id={client_id} "
        f"steamid={steamid} confirm_types={confirm_types}")

    if 3 in confirm_types:
        code = generate_steam_totp(shared_secret)
        dbg(f"[bot-login] {login}: шаг 4/6 — TOTP сгенерирован, "
            f"отправляем Steam Guard код…")
        fixed64 = int(steamid or 0).to_bytes(8, 'little')
        upd = (_pbi(1, int(client_id)) + _pbf(2, 1, fixed64)
               + _pbs(3, code) + _pbi(4, 3))
        ru = requests.post(
            UPDATE_CODE_URL,
            data={'input_protobuf_encoded': base64.b64encode(upd).decode()},
            headers={'User-Agent': _BOT_UA,
                     'Origin': 'https://steamcommunity.com',
                     'Referer': 'https://steamcommunity.com'},
            timeout=15)
        try:
            ures = int(ru.headers.get('x-eresult', '0'))
        except (TypeError, ValueError):
            ures = 0
        dbg(f"[bot-login] {login}: шаг 4/6 — eresult={ures}")
        if ures and ures != 1:
            raise BotLoginError(
                _ERESULT_NAMES.get(ures) or f'Код Steam Guard отклонён (EResult {ures})',
                eresult=ures)
    elif 2 in confirm_types:
        raise BotLoginError(
            'у аккаунта Email-код Steam Guard, а не мобильный аутентификатор — '
            'такой бот не поддерживается (нужен maFile)')
    elif 4 in confirm_types or 5 in confirm_types:
        raise BotLoginError(
            'Steam требует подтверждение в приложении (DeviceConfirmation) — '
            'логин бота без этого невозможен')
    else:
        dbg(f"[bot-login] {login}: шаг 4/6 — Steam Guard не требуется "
            f"(confirm_types={confirm_types})")

    dbg(f"[bot-login] {login}: шаг 5/6 — ждём refresh_token (до 20 c)…")
    refresh_token = None
    poll_steamid = None
    for attempt in range(10):
        time.sleep(2)
        rp = requests.post(
            POLL_URL + '?format=json',
            data={
                'client_id': client_id,
                'request_id': base64.b64encode(request_id).decode(),
            }, headers={'User-Agent': _BOT_UA}, timeout=20)
        body = {}
        try:
            body = rp.json().get('response', {}) or {}
        except Exception:
            body = {}
        refresh_token = body.get('refresh_token')
        poll_steamid = body.get('steamid')
        if refresh_token:
            break
    if not refresh_token:
        raise BotLoginError(
            'Steam не выдал refresh_token за 20 секунд — попробуйте ещё раз')
    steamid = str(poll_steamid or steamid or '')
    dbg(f"[bot-login] {login}: шаг 5/6 — refresh_token получен, "
        f"steamid={steamid}")

    dbg(f"[bot-login] {login}: шаг 6/6 — finalizelogin → веб-куки…")
    fin = finalize_login(refresh_token, steamid)
    real_cookies = fin.get('cookies', [])
    if not real_cookies:
        raise BotLoginError('finalizelogin не дал кук — попробуйте ещё раз')
    prof = fetch_profile(steamid, real_cookies)
    export_cookies = prepare_cookies_for_export(real_cookies)
    dbg(f"[bot-login] {login}: steamid={steamid} "
        f"nick={prof.get('nick')!r} cookies={len(export_cookies)}")
    return {
        'steamid': steamid,
        'nick': prof.get('nick', ''),
        'avatar': prof.get('avatar', ''),
        'cookies': export_cookies,
        'refresh_token': refresh_token,
    }


def fetch_bot_trade_link(steamid, cookies):
    cookie_header = _cookies_to_header(cookies)
    if not cookie_header:
        return {'success': False,
                'error': 'куки бота не переданы — нужен логин бота'}
    try:
        r = cffi_requests.get(
            f'https://steamcommunity.com/profiles/{steamid}/tradeoffers/privacy',
            headers={
                'User-Agent': _BOT_UA,
                'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
                'Accept-Language': 'en-US,en;q=0.9',
                'Cookie': cookie_header,
            },
            impersonate='chrome',
            timeout=25,
        )
        if r.status_code != 200:
            return {'success': False,
                    'error': f'privacy-страница HTTP {r.status_code}'}
        m = re.search(
            r'https://steamcommunity\.com/tradeoffer/new/'
            r'\?partner=\d+&token=[A-Za-z0-9_-]{6,}', r.text)
        if not m:
            return {'success': False,
                    'error': 'трейд-ссылка не найдена на privacy-странице — '
                             'куки протухли или страница не открылась'}
        return {'success': True, 'trade_url': m.group(0)}
    except Exception as e:
        return {'success': False, 'error': str(e)}


def _cookies_to_header(cookies):
    cookie_dict = {}
    sls_priority = 0
    for c in cookies:
        name = c.get('name')
        value = c.get('value')
        dom = (c.get('domain', '') or '').lstrip('.')
        if not name or value is None:
            continue
        if dom and 'steam' not in dom:
            continue
        if name == 'steamLoginSecure':
            if dom == 'steamcommunity.com' and sls_priority < 3:
                cookie_dict[name] = value
                sls_priority = 3
            elif 'steamcommunity' in dom and sls_priority < 2:
                cookie_dict[name] = value
                sls_priority = 2
            elif sls_priority == 0:
                cookie_dict[name] = value
                sls_priority = 1
            continue
        cookie_dict[name] = value
    if 'steamLoginSecure' not in cookie_dict:
        return ''
    sessionid = cookie_dict.get('sessionid')
    parts = []
    if sessionid:
        parts.append(f'sessionid={sessionid}')
    parts += [f'{k}={v}' for k, v in cookie_dict.items() if k != 'sessionid']
    return '; '.join(parts)


def prepare_cookies_for_export(cookies):
    out = []
    exp_date = int(time.time()) + 31536000
    domains_to_duplicate = [
        '.steampowered.com', '.steamcommunity.com',
        'steamcommunity.com', 'store.steampowered.com',
        'login.steampowered.com', 'help.steampowered.com',
        'checkout.steampowered.com'
    ]
    seen = set()

    def add(name, domain, value, path='/'):
        out.append({
            "domain": domain,
            "expirationDate": exp_date,
            "hostOnly": not domain.startswith('.'),
            "httpOnly": True,
            "name": name,
            "path": path,
            "sameSite": "no_restriction",
            "secure": True,
            "session": False,
            "storeId": "0",
            "value": value,
            "id": 1
        })

    for c in cookies:
        key = (c['name'], c['domain'])
        if key not in seen:
            add(c['name'], c['domain'], c['value'], c.get('path', '/'))
            seen.add(key)

        if c['name'] in ('sessionid', 'steamCountry', 'browserid'):
            for dom in domains_to_duplicate:
                dkey = (c['name'], dom)
                if dkey not in seen:
                    add(c['name'], dom, c['value'], c.get('path', '/'))
                    seen.add(dkey)
    return out


def fetch_profile(steamid, cookies=None):
    if not steamid or steamid == '0':
        return {'nick': '', 'avatar': ''}

    headers = {
        'User-Agent': HEADERS['User-Agent'],
        'Accept-Language': 'en-US,en;q=0.9'
    }

    if cookies:
        merged = {}
        for c in cookies:
            n = c.get('name')
            if n not in merged or 'steamcommunity' in c.get('domain', ''):
                merged[n] = c.get('value', '')
        headers['Cookie'] = '; '.join([f"{k}={v}" for k, v in merged.items()])

    try:
        r_xml = requests.get(f"https://steamcommunity.com/profiles/{steamid}/?xml=1", headers=headers, timeout=10)
        if r_xml.status_code == 200 and '<profile>' in r_xml.text:
            n = re.search(r'<steamID><!\[CDATA\[(.*?)\]\]></steamID>', r_xml.text)
            a = re.search(r'<avatarFull><!\[CDATA\[(.*?)\]\]></avatarFull>', r_xml.text)
            if n and a:
                return {'nick': n.group(1), 'avatar': a.group(1)}
    except Exception:
        pass

    try:
        r = requests.get(f"https://steamcommunity.com/profiles/{steamid}/", headers=headers, timeout=10)
        if r.status_code == 200:
            avatar_m = re.search(r'<meta property="og:image" content="(.*?)">', r.text)
            avatar = avatar_m.group(1) if avatar_m else ''
            if avatar and '_medium' in avatar:
                avatar = avatar.replace('_medium', '_full')

            nick_m = re.search(r'<title>Steam Community :: (.*?)</title>', r.text)
            nick = nick_m.group(1).strip() if nick_m else ''

            if nick and nick != 'Steam Community':
                return {'nick': nick, 'avatar': avatar}
    except Exception:
        pass

    return {'nick': '', 'avatar': ''}


def _price_field_chain():
    """Цепочка полей файла цен: первое непустое считается ценой предмета.
    suggested_price есть у всех предметов Skinport (даже без listings),
    поэтому всегда последний резерв."""
    field = (os.environ.get(PRICE_FIELD_ENV) or '').strip().lower()
    if field:
        rest = tuple(f for f in PRICE_FIELD_FALLBACKS if f != field)
        if field != PRICE_FIELD_DEFAULT and PRICE_FIELD_DEFAULT not in rest:
            rest = rest + (PRICE_FIELD_DEFAULT,)
        return (field,) + rest
    return (PRICE_FIELD_DEFAULT,) + PRICE_FIELD_FALLBACKS


def _price_file_entries():
    """Файлы цен в data/prices/: [(path, fname)] — .json и .txt."""
    try:
        names = sorted(os.listdir(PRICES_DIR))
    except Exception:
        return []
    out = []
    for name in names:
        if name.startswith('.'):
            continue
        if not name.lower().endswith(('.json', '.txt')):
            continue
        path = os.path.join(PRICES_DIR, name)
        if os.path.isfile(path):
            out.append((path, name))
    return out


def _price_file_key(path):
    """(path, mtime, size) — чтобы заметить замену файла без перезапуска."""
    try:
        st = os.stat(path)
        return (path, int(st.st_mtime), st.st_size)
    except Exception:
        return None


def _detect_app_id_by_name(fname):
    low = fname.lower()
    if '252490' in low or 'rust' in low:
        return '252490'
    if '570' in low or 'dota' in low:
        return '570'
    if '730' in low or 'cs2' in low or 'csgo' in low or 'counter' in low:
        return '730'
    return None


def _detect_app_id_by_content(path, key):
    """Игра по содержимому файла: у Rust в item_page/market_page есть /rust/,
    у Dota 2 — /dota2/, у CS2 ссылки без префикса игры. Понимает и
    steamcommunity-ссылки market/listings/<appid>/."""
    app_id = price_detect_cache.get(key)
    if app_id is not None:
        return app_id
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            sample = f.read(300000).lower()
    except Exception:
        return None
    app_id = None
    if '/rust/' in sample or 'market/listings/252490/' in sample:
        app_id = '252490'
    elif '/dota2/' in sample or 'market/listings/570/' in sample:
        app_id = '570'
    elif ('skinport.com/item/' in sample or 'market_hash_name' in sample
          or 'market/listings/730/' in sample):
        app_id = '730'
    price_detect_cache[key] = app_id
    return app_id


def _load_price_file(path, chain):
    """Читает файл цен (Skinport-формат) -> {market_hash_name: цена USD}.
    Предмету без цены в файле (все поля null) ставится 0.0."""
    with open(path, encoding='utf-8') as f:
        data = json.load(f)
    if isinstance(data, dict):
        # допускаем обёртки {"items": [...]} / {"data": [...]} / {"prices": [...]}
        for k in ('items', 'data', 'prices'):
            if isinstance(data.get(k), list):
                data = data[k]
                break
    if not isinstance(data, list):
        raise ValueError('ожидался JSON-массив предметов (Skinport-формат)')
    prices = {}
    for it in data:
        if not isinstance(it, dict):
            continue
        name = it.get('market_hash_name') or it.get('market_name') or it.get('name')
        if not name:
            continue
        price = None
        for field in chain:
            v = it.get(field)
            if v is None:
                continue
            try:
                v = float(v)
            except (TypeError, ValueError):
                continue
            if v >= 0:
                price = v
                break
        prices[str(name)] = price if price is not None else 0.0
    return prices


def load_prices_for_app(app_id):
    """{market_hash_name: цена} для игры (app_id). Кэш по (mtime, size) файла
    и цепочке полей цены — при замене файла в data/prices/ или смене env
    PRICE_FIELD значения подхватываются без перезапуска."""
    app_id = str(app_id)
    with price_files_lock:
        entries = _price_file_entries()
        candidates = [(p, n) for p, n in entries
                      if _detect_app_id_by_name(n) == app_id]
        if not candidates:
            # по имени файла игру не определили — смотрим содержимое
            for p, n in entries:
                key = _price_file_key(p)
                if key and _detect_app_id_by_content(p, key) == app_id:
                    candidates.append((p, n))
        if not candidates:
            price_files_cache.pop(app_id, None)
            return {}
        # несколько подходящих файлов — берём самый свежий по mtime
        try:
            path, fname = max(candidates, key=lambda pn: os.path.getmtime(pn[0]))
        except Exception:
            return {}
        file_key = _price_file_key(path)
        if file_key is None:
            return {}
        chain = _price_field_chain()
        key = (file_key, chain)
        cached = price_files_cache.get(app_id)
        if cached and cached['key'] == key:
            return cached['prices']
        try:
            prices = _load_price_file(path, chain)
        except Exception as e:
            log_err(f'[prices] не удалось прочитать {fname}: {e}')
            price_files_cache.pop(app_id, None)
            return {}
        price_files_cache[app_id] = {'key': key, 'prices': prices}
        dbg(f"[prices] {fname}: {len(prices)} предметов (app {app_id}, "
            f"цена по цепочке {' -> '.join(chain)})")
        return prices


def prices_available():
    """Есть ли вообще файлы цен в data/prices/."""
    return bool(_price_file_entries())


# v40: имена игр для графы Game во вкладке «Трейды» (по appid предмета)
GAME_TITLES = {
    730: 'CS2',
    570: 'Dota 2',
    252490: 'Rust',
}


def _offer_game_title(appid):
    """Игра оффера по appid: CS2 / Dota 2 / Rust, иначе сама цифра appid."""
    try:
        appid = int(appid or 0)
    except (TypeError, ValueError):
        appid = 0
    if appid in GAME_TITLES:
        return GAME_TITLES[appid]
    return str(appid) if appid else ''


def _offer_price_and_game(detailed_items):
    """Цена и игра предметов оффера (для журнала Trades, v40).

    По market_hash_name предмета берём цену из того же локального файла
    цен data/prices/ (Skinport-формат), что и для инвентарей; игра — по
    appid предметов. Возвращает (price_str, game_str, unpriced_count):
    price_str вида '$12.34', '—' если цены нет/не найдены вовсе.
    unpriced_count — предметов без цены в файле (не учтены в сумме)."""
    if not detailed_items:
        return '', '', 0
    total = 0.0
    unpriced = 0
    games = {}
    for it in detailed_items:
        if not isinstance(it, dict):
            continue
        try:
            amount = int(it.get('amount') or 1)
        except (TypeError, ValueError):
            amount = 1
        appid = it.get('appid') or 0
        games[appid] = games.get(appid, 0) + amount
        name = str(it.get('name') or '')
        if not name:
            unpriced += amount
            continue
        price = load_prices_for_app(appid).get(name)
        if price is None:
            unpriced += amount
            continue
        total += float(price) * amount
    # игра оффера — по большинству предметов (штук), у смешанного
    # оффера несколько игр не показываем
    game_appid = max(games, key=games.get) if games else 0
    price_str = ('$' + format(round(total, 2), '.2f')) if total > 0 else '—'
    return price_str, _offer_game_title(game_appid), unpriced


def _inventory_cookies(steamid):
    """Куки аккаунта (QR-логин из creds.txt или монитор) — если есть, Steam
    отдаёт инвентарь даже при приватных настройках приватности."""
    try:
        cred = _latest_creds_by_steamid().get(str(steamid)) or {}
        cookies = cred.get('cookies')
        if isinstance(cookies, list) and cookies:
            return cookies
    except Exception:
        pass
    try:
        with monitor_lock:
            acc = monitor_state['accounts'].get(str(steamid)) or {}
        cookies = acc.get('cookies')
        if isinstance(cookies, list) and cookies:
            return cookies
    except Exception:
        pass
    return None


def steam_fetch_inventory(steamid, app_id, cookies=None):
    """Инвентарь игры напрямую из Steam (публичный community-инвентарь).
    cookies — куки аккаунта, если есть (см. _inventory_cookies): тогда Steam
    отдаёт инвентарь и при приватной приватности.
    Возвращает {'ok': True, 'items': [...], 'assetCount': N} или
    {'ok': False, 'error': '...'}."""
    url = STEAM_INVENTORY_URL.format(steamid=steamid, appid=app_id)
    headers = {'User-Agent': HEADERS['User-Agent'],
               'Accept': 'application/json',
               'Referer': 'https://steamcommunity.com/'}
    if cookies:
        cookie_header = _cookies_to_header(cookies)
        if cookie_header:
            headers['Cookie'] = cookie_header

    assets = []
    descriptions = []
    total = 0
    start_assetid = None
    for _page in range(STEAM_INV_MAX_PAGES):
        params = {'l': 'english', 'count': STEAM_INV_PAGE_SIZE}
        if start_assetid:
            params['start_assetid'] = start_assetid
        resp = None
        last_err = 'steam error'
        for attempt in range(3):
            try:
                r = requests.get(url, params=params, headers=headers, timeout=30)
            except Exception as e:
                last_err = str(e)
                time.sleep(1 + attempt)
                continue
            if r.status_code in (401, 429):
                # 401 (с телом null) и 429 — рейт-лимит Steam по IP,
                # а НЕ приватный инвентарь: ретраим с паузой
                last_err = ('слишком много запросов к Steam '
                            f'(HTTP {r.status_code}) — подождите пару минут')
                time.sleep(5 + 5 * attempt)
                continue
            if r.status_code == 400:
                # Steam отвечает 400 на невалидные параметры (count > 2500,
                # битый start_assetid) — ретраи бессмысленны
                return {'ok': False,
                        'error': 'Steam отклонил запрос (HTTP 400)'}
            if r.status_code == 403:
                # классический ответ Steam для приватного инвентаря
                # (с куками владельца Steam отдаёт инвентарь и при приватном)
                return {'ok': False,
                        'error': 'инвентарь скрыт (HTTP 403) — в настройках '
                                 'приватности Steam стоит "Инвентарь: '
                                 'только я/друзья", а куки аккаунта '
                                 'не действуют'}
            if r.status_code == 404:
                return {'ok': False,
                        'error': 'инвентарь не найден (HTTP 404) — профиль '
                                 'не существует или инвентарь скрыт'}
            if r.status_code != 200:
                # 5xx и прочее — пробуем ещё раз
                last_err = f'HTTP {r.status_code}'
                time.sleep(1 + attempt)
                continue
            resp = r
            break
        if resp is None:
            return {'ok': False, 'error': f'steam: {last_err}'}

        try:
            body = resp.json()
        except Exception:
            return {'ok': False, 'error': 'steam: некорректный ответ (не JSON)'}

        if body is None:
            # Steam отдаёт JSON null у приватных инвентарей
            return {'ok': False, 'error': 'инвентарь приватный или пустой'}
        if isinstance(body, dict) and body.get('success') is False:
            err = str(body.get('Error') or 'инвентарь недоступен')
            return {'ok': False, 'error': f'steam: {err}'}

        page_assets = (body.get('assets') or []) if isinstance(body, dict) else []
        page_desc = (body.get('descriptions') or []) if isinstance(body, dict) else []
        assets.extend(page_assets)
        descriptions.extend(page_desc)
        try:
            body_total = int(body.get('total_inventory_count') or 0)
        except (TypeError, ValueError):
            body_total = 0
        total = max(total, body_total)

        if not page_assets:
            break
        if total and len(assets) >= total:
            break
        start_assetid = str(page_assets[-1].get('assetid') or '')
        if not start_assetid:
            break
        time.sleep(0.4)

    desc_map = {}
    for d in descriptions:
        if not isinstance(d, dict):
            continue
        desc_map[(str(d.get('classid') or ''), str(d.get('instanceid') or ''))] = d

    items = []
    merged = {}
    for a in assets:
        if not isinstance(a, dict):
            continue
        key = (str(a.get('classid') or ''), str(a.get('instanceid') or ''))
        try:
            amount = int(a.get('amount') or 1)
        except (TypeError, ValueError):
            amount = 1
        if key in merged:
            merged[key]['amount'] += amount
            continue
        d = desc_map.get(key) or {}
        it = {
            'name': str(d.get('market_hash_name') or d.get('market_name') or ''),
            'amount': amount,
            'tradable': bool(d.get('tradable')),
            'marketable': bool(d.get('marketable')),
        }
        merged[key] = it
        items.append(it)
    return {'ok': True, 'items': items, 'assetCount': total or len(assets)}


def _sum_game_from_files(title, steam_items, prices):
    """Стоимость игры: предметы из Steam, цены из локального файла."""
    tradable_count = 0
    untradable_count = 0
    tradable_value = 0.0
    all_value = 0.0
    item_count = 0
    unpriced_count = 0

    for it in steam_items:
        try:
            cnt = int(it.get('amount') or 0)
        except (TypeError, ValueError):
            cnt = 0
        name = it.get('name') or ''
        price = prices.get(name) if name else None
        if price is None:
            # предмета нет в файле цен — учитываем штуками, но без цены
            unpriced_count += cnt
            price = 0.0
        item_count += cnt
        val = price * cnt
        all_value += val
        if it.get('tradable'):
            tradable_count += cnt
            tradable_value += val
        else:
            untradable_count += cnt

    return {
        'game': title,
        'value': round(all_value, 2),
        'itemCount': item_count,
        'tradableCount': tradable_count,
        'untradableCount': untradable_count,
        'tradableValue': round(tradable_value, 2),
        'unpricedCount': unpriced_count,
    }


def parse_inventory_files(steamid, force=False):
    """Инвентарь всех игр: предметы из Steam (прямой запрос community-
    инвентаря, по кукам аккаунта если есть), цены — из локальных файлов
    в data/prices/ (Skinport-формат). Формат ответа тот же, что был у LOLZ,
    чтобы панель не пришлось менять; дополнительно: priceSource=files и
    unpricedCount (штук без цены в файле)."""
    cookies = _inventory_cookies(steamid)
    games = []
    for idx, (app_id, title) in enumerate(INV_GAMES):
        res = steam_fetch_inventory(steamid, app_id, cookies=cookies)
        if not res.get('ok'):
            games.append({
                'game': title,
                'appId': int(app_id),
                'value': 0, 'itemCount': 0,
                'tradableCount': 0, 'untradableCount': 0, 'tradableValue': 0,
                'unpricedCount': 0,
                'error': str(res.get('error') or 'steam error'),
            })
        else:
            prices = load_prices_for_app(app_id)
            g = _sum_game_from_files(title, res.get('items') or [], prices)
            g['appId'] = int(app_id)
            if not prices:
                g['error'] = ('файл цен не найден — положите JSON (Skinport-формат) '
                              'в data/prices/ (730.json / 570.json / 252490.json)')
            games.append(g)
        if idx < len(INV_GAMES) - 1:
            time.sleep(INV_MIN_GAME_INTERVAL)

    total = {
        'value': round(sum(g.get('value', 0) for g in games), 2),
        'tradableCount': sum(g.get('tradableCount', 0) for g in games),
        'untradableCount': sum(g.get('untradableCount', 0) for g in games),
        'tradableValue': round(sum(g.get('tradableValue', 0) for g in games), 2),
    }

    if games and all(g.get('error') for g in games):
        return {'success': False,
                'error': games[0]['error'],
                'games': games}

    return {
        'success': True,
        'steamid': str(steamid),
        'currency': 'USD',
        'priceSource': 'files',
        'games': games,
        'total': total,
        'updatedAt': int(time.time() * 1000),
    }


def _inventory_cache_store(steamid, result):
    ok = bool(result.get('success'))
    with inv_state_lock:
        inv_cache[str(steamid)] = {
            'ts': time.time(),
            'result': result,
            'ttl': INV_CACHE_TTL if ok else INV_ERROR_CACHE_TTL,
        }


def inventory_snapshot(steamid, max_age=None):
    key = str(steamid)
    with inv_state_lock:
        cached = inv_cache.get(key)
        if not cached:
            return None
        ttl = cached.get('ttl', INV_CACHE_TTL)
        if time.time() - cached['ts'] > (max_age if max_age is not None else ttl):
            return None
        return cached['result']


def run_inventory_parse(steamid, force=False):
    key = str(steamid)
    with inv_state_lock:
        ev = inv_inflight.get(key)
        owner = ev is None
        if owner:
            ev = threading.Event()
            inv_inflight[key] = ev
    if not owner:
        if ev.wait(timeout=INV_PARSE_WAIT):
            snap = inventory_snapshot(key, max_age=10 ** 9)
            if snap is not None:
                return snap
        return {'success': False,
                'error': 'инвентарь парсится слишком долго — попробуйте ещё раз'}
    try:
        result = parse_inventory_files(key, force=force)
        _inventory_cache_store(key, result)
        return result
    finally:
        with inv_state_lock:
            inv_inflight.pop(key, None)
        ev.set()


def prewarm_inventory(steamid):
    try:
        if not steamid or str(steamid) == '0' or not prices_available():
            return
        result = run_inventory_parse(str(steamid))
        if result.get('success'):
            total = result.get('total', {}).get('value', 0)
            dbg(f"[inv] prewarmed steamid={steamid} total=${total}")
        else:
            dbg(f"[inv] prewarm steamid={steamid}: {result.get('error')}")
    except Exception as e:
        dbg(f"[inv] prewarm failed: {e}")


STEAMID64_OFFSET = 76561197960265728


def _detailed_items(items_arr, descriptions=None):
    # v40: описания из ответа GetTradeOffers (get_descriptions=1) ->
    # market_hash_name предмета: по нему считается цена трейда (data/prices/)
    desc_full = {}
    desc_by_classid = {}
    for d in (descriptions or []):
        if not isinstance(d, dict):
            continue
        name = str(d.get('market_hash_name') or d.get('market_name') or '')
        if not name:
            continue
        cid = str(d.get('classid') or '')
        iid = str(d.get('instanceid') or '')
        desc_full[(cid, iid)] = name
        desc_by_classid.setdefault(cid, name)
    out = []
    for it in (items_arr or []):
        if not isinstance(it, dict):
            continue
        try:
            appid = int(it.get('appid') or 0)
        except (TypeError, ValueError):
            appid = 0
        try:
            amount = int(it.get('amount') or 1)
        except (TypeError, ValueError):
            amount = 1
        classid = str(it.get('classid') or '')
        instanceid = str(it.get('instanceid') or '')
        name = desc_full.get((classid, instanceid)) \
               or desc_by_classid.get(classid) or ''
        out.append({
            'appid': appid,
            'contextid': str(it.get('contextid') or ''),
            'assetid': str(it.get('assetid') or ''),
            'amount': amount,
            'classid': classid,
            'name': name,
        })
    return out


def _tradeoffer_from_raw(o, descriptions=None):
    try:
        accountid_other = int(o.get('accountid_other') or 0)
    except (TypeError, ValueError):
        accountid_other = 0
    state = o.get('trade_offer_state')
    try:
        state = int(state)
    except (TypeError, ValueError):
        state = 0
    try:
        created = int(o.get('time_created') or 0)
    except (TypeError, ValueError):
        created = 0
    try:
        updated = int(o.get('time_updated') or 0)
    except (TypeError, ValueError):
        updated = 0
    try:
        expires = int(o.get('expiration_time') or 0)
    except (TypeError, ValueError):
        expires = 0
    return {
        'id': str(o.get('tradeofferid') or ''),
        'partner': str(accountid_other + STEAMID64_OFFSET) if accountid_other else '',
        'state': state,
        'stateName': TRADEOFFERS_STATE_NAMES.get(state, str(state)),
        'isOurOffer': bool(o.get('is_our_offer')),
        'message': o.get('message') or '',
        'created': created,
        'updated': updated,
        'expires': expires,
        'itemsToGive': len(o.get('items_to_give') or []),
        'itemsToReceive': len(o.get('items_to_receive') or []),
        'itemsToGiveDetailed': _detailed_items(
            o.get('items_to_give'), descriptions),
        'itemsToReceiveDetailed': _detailed_items(
            o.get('items_to_receive'), descriptions),
    }


def _parse_tradeoffers_html(html_text, is_sent):
    offers = []
    seen = set()
    blocks = html_text.split('id="tradeofferid_')
    for block in blocks[1:]:
        end = re.search(r'["\s>]', block)
        if not end:
            continue
        offer_id = block[:end.start()]
        if not offer_id.isdigit() or offer_id in seen:
            continue
        seen.add(offer_id)
        m_partner = re.search(
            r'(?:profiles/|ReportTradeScam\(\s*[\'"]?)(\d{17})', block)
        partner = m_partner.group(1) if m_partner else ''
        offers.append({
            'id': offer_id,
            'partner': partner,
            'state': 2,
            'stateName': TRADEOFFERS_STATE_NAMES.get(2, 'Active'),
            'isOurOffer': True if is_sent else None,
            'message': '',
            'created': 0,
            'updated': 0,
            'expires': 0,
            'itemsToGive': None,
            'itemsToReceive': None,
            'itemsToGiveDetailed': [],
            'itemsToReceiveDetailed': [],
            'source': 'html',
        })
    return offers


def get_tradeoffers(cookie_header, sessionid, steamid):
    key = str(steamid)
    now = time.time()
    with tradeoffers_lock:
        cached = tradeoffers_cache.get(key)
        if cached and now - cached['ts'] < TRADEOFFERS_CACHE_TTL:
            return cached['result']

    access_token = ''
    m_sls = re.search(r'steamLoginSecure=([^;]+)', cookie_header or '')
    if m_sls:
        val = urllib.parse.unquote(m_sls.group(1).strip())
        parts = val.split('||')
        if len(parts) > 1 and parts[1]:
            access_token = parts[1]

    sent, received = [], []
    source = 'api'
    api_error = None
    rate_limited = False

    if access_token:
        params = {
            'get_sent_offers': 1,
            'get_received_offers': 1,
            'get_descriptions': 1,  # v40: market_hash_name предметов оффера — для цены/игры в журнале Trades
            'active_only': 0,
            'historical_only': 0,
            'cursor': 0,
            'language': 'english',
            'access_token': access_token,
        }
        try:
            r = requests.get(TRADEOFFERS_API_URL, params=params,
                             headers={'User-Agent': HEADERS['User-Agent'],
                                      'Accept': 'application/json'},
                             timeout=20)
            if r.status_code == 200:
                body = r.json() or {}
                resp = body.get('response') or {}
                # v40: Steam с get_descriptions=1 кладёт описания предметов
                # ВСЕХ офферов одним плоским списком на верхнем уровне
                # response.descriptions (внутри отдельного оффера их нет)
                descriptions = resp.get('descriptions') or []
                sent = [_tradeoffer_from_raw(o, descriptions)
                        for o in (resp.get('trade_offers_sent') or [])]
                received = [_tradeoffer_from_raw(o, descriptions)
                            for o in (resp.get('trade_offers_received') or [])]
            elif r.status_code == 429:
                rate_limited = True
                with tradeoffers_lock:
                    prev = tradeoffers_cache.get(key)
                if prev:
                    prev['ts'] = time.time() + 3
                    dbg(f'[tradeoffers] {steamid} HTTP 429 — отдаю кэш, '
                        f'бэк-офф 3с')
                    return prev['result']
                api_error = 'steam rate limited (429) — retry later'
            else:
                api_error = f'HTTP {r.status_code}'
        except Exception as e:
            api_error = str(e)
    else:
        api_error = 'steamLoginSecure cookie missing — re-login required'

    if api_error and not rate_limited and not (sent or received):
        try:
            common_hdrs = {
                'User-Agent': HEADERS['User-Agent'],
                'Accept-Language': 'en-US,en;q=0.9',
                'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
                'Referer': 'https://steamcommunity.com/my/tradeoffers',
                'Cookie': cookie_header,
            }

            def _fetch_page(url):
                r = cffi_requests.get(url, headers=common_hdrs,
                                      impersonate='chrome', timeout=20)
                if r.status_code == 200 and 'g_steamID = false' not in (r.text or ''):
                    return r.text or ''
                return None

            sent_html = _fetch_page(TRADEOFFERS_SENT_HTML_URL)
            if sent_html is not None:
                sent = _parse_tradeoffers_html(sent_html, is_sent=True)
                source = 'html'
                api_error = None
                recv_html = _fetch_page(TRADEOFFERS_HTML_URL)
                if recv_html is not None:
                    received = _parse_tradeoffers_html(recv_html, is_sent=False)
            else:
                api_error = 'not logged in — cookies invalid/expired, re-login'
        except Exception as e:
            api_error = f'{api_error}; html fallback: {e}'

    result = {
        'success': not api_error,
        'steamid': str(steamid),
        'source': source,
        'sent': sent,
        'received': received,
        'updatedAt': int(now * 1000),
    }
    if api_error:
        result['error'] = api_error

    active_sent = sum(1 for o in sent if o.get('state') == 2)
    confirm_sent = sum(1 for o in sent if o.get('state') == 9)
    state_counts = {}
    for o in sent:
        state_counts[o.get('state')] = state_counts.get(o.get('state'), 0) + 1
    states_str = ','.join(f"{k}:{v}" for k, v in
                          sorted(state_counts.items(), key=lambda kv: -kv[1])) or '-'
    dbg(f"[tradeoffers] {steamid} source={source} "
        f"sent={len(sent)} (active={active_sent}, confirm={confirm_sent}, "
        f"states={states_str}) received={len(received)}"
        + (f" error={api_error}" if api_error else ''))

    with tradeoffers_lock:
        tradeoffers_cache[key] = {'ts': now, 'result': result}
    return result


def poll_qr(client_id, request_id):
    global last_cred
    key = str(client_id)
    entry = qr_sessions.get(key)
    if not entry:
        return
    while entry.get('status') == 'pending':
        time.sleep(entry.get('interval', 5))
        try:
            r = requests.post(
                'https://api.steampowered.com/IAuthenticationService/PollAuthSessionStatus/v1/?format=json',
                data={'client_id': key, 'request_id': request_id},
                headers={
                    'Origin': 'https://store.steampowered.com',
                    'Referer': 'https://store.steampowered.com/',
                    'User-Agent': HEADERS['User-Agent']
                },
                timeout=20
            )
            res = r.json()
            token = res.get('response', {}).get('refresh_token')
            if token:
                sid = res.get('response', {}).get('steamid') or '0'
                if sid == '0':
                    try:
                        p = token.split('.')[1]
                        p += '=' * (-len(p) % 4)
                        sid = json.loads(base64.b64decode(p).decode()).get('sub') or '0'
                    except Exception:
                        pass

                fin = finalize_login(token, sid)
                real_cookies = fin.get('cookies', [])

                prof = fetch_profile(sid, real_cookies)
                export_cookies = prepare_cookies_for_export(real_cookies)

                entry['status'] = 'ok'
                entry['cookies'] = export_cookies
                entry['steamid'] = sid
                entry['nick'] = prof.get('nick', '')
                entry['avatar'] = prof.get('avatar', '')

                last_cred = {
                    'type': 'qr',
                    'steamid': sid,
                    'nick': prof.get('nick', ''),
                    'avatar': prof.get('avatar', ''),
                    'cookies': export_cookies,
                    'time': datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                    'timestamp': int(time.time() * 1000)
                }
                with open(CREDS_FILE, 'a', encoding='utf-8') as f:
                    f.write(json.dumps(last_cred, ensure_ascii=False) + '\n')
                log_err(f"[qr] выполнен вход: {prof.get('nick') or sid} ({sid})")
                threading.Thread(target=prewarm_inventory,
                                 args=(str(sid),), daemon=True).start()
                return
        except Exception as e:
            dbg(f"[qr] poll error: {e}")


def cffi_multipart_post(url, fields, headers, impersonate='chrome', timeout=20):
    try:
        from curl_cffi import CurlMime
        mp = CurlMime()
        for name, value in fields.items():
            if isinstance(value, tuple):
                filename, blob, ctype = value
                mp.addpart(name=name, data=blob, filename=filename,
                           content_type=ctype)
            else:
                mp.addpart(name=name, data=str(value))
        return cffi_requests.post(url, multipart=mp, headers=headers,
                                  impersonate=impersonate, timeout=timeout)
    except (ImportError, TypeError):
        files = {}
        for k, v in fields.items():
            if isinstance(v, tuple):
                files[k] = (v[0], v[1], v[2])
            else:
                files[k] = (None, str(v))
        return cffi_requests.post(url, files=files, headers=headers,
                                  impersonate=impersonate, timeout=timeout)


def upload_avatar_from_url(cookies, avatar_url, steamid=None):
    cookie_header = _cookies_to_header(cookies)
    if not cookie_header:
        return {'success': False, 'error': 'no valid steam cookies'}

    m_sid = re.search(r'sessionid=([^;]+)', cookie_header)
    sessionid = m_sid.group(1) if m_sid else None

    if not steamid:
        m_sls = re.search(r'steamLoginSecure=([^;]+)', cookie_header)
        if m_sls:
            val = urllib.parse.unquote(m_sls.group(1).strip())
            steamid = val.split('||')[0].strip()

    if not sessionid or not steamid:
        return {'success': False, 'error': 'sessionid/steamid missing'}

    steamid = str(steamid)

    try:
        r_img = cffi_requests.get(
            avatar_url,
            headers={'User-Agent': HEADERS['User-Agent'],
                     'Accept': 'image/*,*/*;q=0.8'},
            impersonate='chrome',
            timeout=20,
        )
        if r_img.status_code != 200:
            return {'success': False,
                    'error': f'avatar download HTTP {r_img.status_code}'}

        img_bytes = r_img.content or b''
        if not img_bytes:
            return {'success': False, 'error': 'empty avatar file'}
        if len(img_bytes) > 5 * 1024 * 1024:
            return {'success': False, 'error': 'avatar too large'}

        ctype = (r_img.headers.get('Content-Type') or '').split(';')[0].lower()
        if ctype in ('image/jpeg', 'image/jpg'):
            ext, mime = 'jpg', 'image/jpeg'
        elif ctype == 'image/png':
            ext, mime = 'png', 'image/png'
        elif ctype == 'image/gif':
            ext, mime = 'gif', 'image/gif'
        elif img_bytes[:3] == b'\xff\xd8\xff':
            ext, mime = 'jpg', 'image/jpeg'
        elif img_bytes[:8] == b'\x89PNG\r\n\x1a\n':
            ext, mime = 'png', 'image/png'
        elif img_bytes[:6] in (b'GIF87a', b'GIF89a'):
            ext, mime = 'gif', 'image/gif'
        else:
            return {'success': False,
                    'error': f'unsupported avatar type: {ctype or "unknown"}'}

        fields = {
            'MAX_FILE_SIZE': str(len(img_bytes)),
            'type': 'player_avatar_image',
            'sId': str(steamid),
            'sessionid': sessionid,
            'doSub': '1',
            'json': '1',
        }
        resp = cffi_multipart_post(
            'https://steamcommunity.com/actions/FileUploader',
            {**fields, 'avatar': (f'avatar.{ext}', img_bytes, mime)},
            headers={
                'User-Agent': HEADERS['User-Agent'],
                'Referer': f'https://steamcommunity.com/profiles/{steamid}/edit',
                'Origin': 'https://steamcommunity.com',
                'Cookie': cookie_header,
            },
        )
        try:
            result = resp.json()
        except Exception:
            result = None

        if not result or result.get('success') != 1:
            err = (result or {}).get('message') or (result or {}).get('errmsg') or 'upload failed'
            return {'success': False, 'error': f'Steam: {err}'}

        new_avatar = (result.get('images') or {}).get('full') or ''
        return {'success': True, 'avatar': new_avatar}
    except Exception as e:
        return {'success': False, 'error': str(e)}


# ══════════════════════════════════════════════════════════════════
# v33: Работники + реестр аккаунтов панели админа
#
# Работники хранятся на бэкенде (data/workers.json): ник, контакт,
# логин, пароль, доступ (enabled) и список закреплённых SteamID.
# Работник входит своим логином/паролем, видит вкладки
# «Steam Главная», «Действия» и «Трейды» (только обмены своих
# закреплённых аккаунтов), и только свои закреплённые аккаунты.
#
# Реестр panel_accounts (data/panel_accounts.json) — это «все аккаунты
# на панели админа»: панель админа пушит его через POST /panel/accounts.
# По нему бэкенд проверяет запрос закрепления: нет такого аккаунта на
# панели — закреплять нельзя; закреплён за другим работником —
# закрепление невозможно.
# ══════════════════════════════════════════════════════════════════

workers_lock = threading.Lock()
workers_state = {'workers': []}

panel_accounts_lock = threading.Lock()
panel_accounts = {}  # steamId -> {'nick','avatar','loginDate','ts'}

# ── v34: журнал трейдов на бэкенде ─────────────────────────────────
# Трейды исторически живут в localStorage панели админа. Чтобы работник
# видел обмены по своим аккаунтам из любого браузера, панель админа
# пушит журнал на бэкенд (POST /trades/push), а панель работника читает
# GET /worker/trades — бэкенд отдаёт только записи тех аккаунтов,
# что закреплены за этим работником (фильтр по SteamID).
trades_lock = threading.Lock()
trades_journal = {'trades': []}
TRADES_MAX = 2000
_TRADE_FIELDS = ('id', 'ts', 'items', 'itemsCount', 'price', 'status',
                 'game', 'offerId', 'steamId', 'column1', 'column2',
                 'botId', 'confirmPending', 'date')


def _trade_normalize(t):
    """Оставить только известные поля трейда (защита от мусора)."""
    if not isinstance(t, dict):
        return None
    if not str(t.get('steamId') or '').strip() \
            and not str(t.get('offerId') or '').strip():
        return None
    out = {}
    for k in _TRADE_FIELDS:
        v = t.get(k)
        if v is None:
            continue
        if isinstance(v, bool):
            out[k] = v          # confirmPending и прочие флаги
            continue
        if k in ('itemsCount', 'ts'):
            try:
                v = int(v)
            except (TypeError, ValueError):
                continue
        else:
            v = str(v)
        out[k] = v
    if not out.get('id'):
        out['id'] = 'tr' + secrets.token_hex(8)
    return out


def _trades_save():
    try:
        tmp = TRADES_FILE + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(trades_journal, f, ensure_ascii=False)
        os.replace(tmp, TRADES_FILE)
    except Exception as e:
        log_err(f'[trades-journal] save failed: {e}')


def _trades_load():
    if not os.path.exists(TRADES_FILE):
        return
    try:
        with open(TRADES_FILE, encoding='utf-8') as f:
            saved = json.load(f)
        items = saved.get('trades') if isinstance(saved, dict) else None
        if isinstance(items, list):
            clean = [t for t in (_trade_normalize(x) for x in items) if t]
            with trades_lock:
                trades_journal['trades'] = clean[-TRADES_MAX:]
        dbg(f'[trades-journal] загружено трейдов: '
            f'{len(trades_journal["trades"])}')
    except Exception as e:
        log_err(f'[trades-journal] load failed: {e}')

_WORKER_PASS_ALPHABET = 'abcdefghjkmnpqrstuvwxyzABCDEFGHJKMNPQRSTUVWXYZ23456789'


def _gen_worker_password(length=8):
    return ''.join(secrets.choice(_WORKER_PASS_ALPHABET)
                   for _ in range(length))


def _workers_save():
    try:
        tmp = WORKERS_FILE + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(workers_state, f, ensure_ascii=False)
        os.replace(tmp, WORKERS_FILE)
    except Exception as e:
        log_err(f'[workers] save failed: {e}')


def _workers_load():
    if not os.path.exists(WORKERS_FILE):
        return
    try:
        with open(WORKERS_FILE, encoding='utf-8') as f:
            saved = json.load(f)
        with workers_lock:
            ws = saved.get('workers') if isinstance(saved, dict) else None
            if isinstance(ws, list):
                clean = []
                for w in ws:
                    if not isinstance(w, dict) or not str(w.get('name') or '').strip():
                        continue
                    w.setdefault('id', 'w' + secrets.token_hex(8))
                    w.setdefault('contact', '')
                    w.setdefault('login', str(w['name']).strip().lower())
                    w.setdefault('pass', '')
                    w.setdefault('enabled', False)
                    w.setdefault('token', None)
                    w.setdefault('added', '')
                    if not isinstance(w.get('pinned'), list):
                        w['pinned'] = []
                    w['pinned'] = [str(s) for s in w['pinned']]
                    clean.append(w)
                workers_state['workers'] = clean
        dbg(f'[workers] загружено работников: '
            f'{len(workers_state["workers"])}')
    except Exception as e:
        log_err(f'[workers] load failed: {e}')


def _panel_accounts_save():
    try:
        tmp = PANEL_ACCOUNTS_FILE + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(panel_accounts, f, ensure_ascii=False)
        os.replace(tmp, PANEL_ACCOUNTS_FILE)
    except Exception as e:
        log_err(f'[panel-accounts] save failed: {e}')


def _panel_accounts_load():
    if not os.path.exists(PANEL_ACCOUNTS_FILE):
        return
    try:
        with open(PANEL_ACCOUNTS_FILE, encoding='utf-8') as f:
            saved = json.load(f)
        if isinstance(saved, dict):
            with panel_accounts_lock:
                panel_accounts.clear()
                panel_accounts.update(saved)
        dbg(f'[panel-accounts] загружено аккаунтов: '
            f'{len(panel_accounts)}')
    except Exception as e:
        log_err(f'[panel-accounts] load failed: {e}')


def _worker_by_token(token):
    """Найти работника по токену сессии. Вызывать под workers_lock."""
    token = str(token or '').strip()
    if not token:
        return None
    for w in workers_state['workers']:
        wt = w.get('token')
        if wt and secrets.compare_digest(str(wt), token):
            return w
    return None


# ── v44: администраторы панели (data/admins.json) ─────────────────────
# Главный админ (admin/admin, role='main') создаётся при первом старте
# и не может быть отключён или удалён. Выданные админы (role='admin')
# входят в ту же панель с теми же правами, но выдавать и отзывать
# админку может только главный. Отзыв доступа мгновенно убивает сессию
# на сервере (token=None): при обновлении страницы панель проверяет
# токен через /admin/me и сразу выходит на экран входа.
ADMINS_FILE = os.path.join(DATA_DIR, 'admins.json')
admins_state = {'admins': []}
admins_lock = threading.Lock()


def _admins_save():
    try:
        tmp = ADMINS_FILE + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(admins_state, f, ensure_ascii=False)
        os.replace(tmp, ADMINS_FILE)
    except Exception as e:
        log_err(f'[admins] save failed: {e}')


def _admins_load():
    # при первом старте создаём главного админа admin/admin
    if not os.path.exists(ADMINS_FILE):
        with admins_lock:
            admins_state['admins'] = [{
                'id': 'a' + secrets.token_hex(8),
                'name': 'Главный админ',
                'contact': '',
                'login': 'admin',
                'pass': 'admin',
                'role': 'main',       # главный админ: выдаёт/отзывает админку
                'enabled': True,
                'token': None,
                'added': time.strftime('%d.%m.%Y %H:%M:%S'),
            }]
            _admins_save()
        dbg('[admins] создан главный админ (admin/admin)')
        return
    try:
        with open(ADMINS_FILE, encoding='utf-8') as f:
            saved = json.load(f)
        with admins_lock:
            lst = saved.get('admins') if isinstance(saved, dict) else None
            if isinstance(lst, list):
                clean = []
                for a in lst:
                    if not isinstance(a, dict) or not str(a.get('login') or '').strip():
                        continue
                    a.setdefault('id', 'a' + secrets.token_hex(8))
                    a.setdefault('name', a['login'])
                    a.setdefault('contact', '')
                    a.setdefault('pass', '')
                    a.setdefault('role', 'admin')
                    a.setdefault('enabled', False)
                    a.setdefault('token', None)
                    a.setdefault('added', '')
                    clean.append(a)
                # главный админ должен быть всегда: если файл без него —
                # добавляем заново (доступ admin/admin)
                if not any(a.get('role') == 'main' for a in clean):
                    clean.append({
                        'id': 'a' + secrets.token_hex(8),
                        'name': 'Главный админ', 'contact': '',
                        'login': 'admin', 'pass': 'admin', 'role': 'main',
                        'enabled': True, 'token': None,
                        'added': time.strftime('%d.%m.%Y %H:%M:%S'),
                    })
                admins_state['admins'] = clean
        dbg(f'[admins] загружено админов: '
            f'{len(admins_state["admins"])}')
    except Exception as e:
        log_err(f'[admins] load failed: {e}')


def _admin_by_token(token):
    """Найти админа по токену сессии. Вызывать под admins_lock."""
    token = str(token or '').strip()
    if not token:
        return None
    for a in admins_state['admins']:
        at = a.get('token')
        if at and secrets.compare_digest(str(at), token):
            return a
    return None


def _latest_creds_by_steamid():
    """steamId -> последняя запись QR-логина из creds.txt."""
    idx = {}
    try:
        if os.path.exists(CREDS_FILE):
            with open(CREDS_FILE, encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        rec = json.loads(line)
                    except Exception:
                        continue
                    sid = str(rec.get('steamid') or '').strip()
                    if not sid:
                        continue
                    ts = rec.get('timestamp') or 0
                    if sid not in idx or ts >= idx[sid].get('timestamp', 0):
                        idx[sid] = rec
    except Exception as e:
        log_err(f'[creds] read failed: {e}')
    return idx


def _safe_min_dep(v):
    """Мин деп -> целое >= 0 (защита от мусора в состоянии монитора)."""
    try:
        return max(0, int(v or 0))
    except (TypeError, ValueError):
        return 0


def _worker_accounts_payload(pinned):
    """Данные закреплённых аккаунтов для панели работника:
    ник/аватар/дата логина — из реестра панели админа, creds и монитора;
    баланс/инвентарь — из кэша парсера (Steam + файлы цен), если прогрет."""
    creds = _latest_creds_by_steamid()
    with monitor_lock:
        mon = {}
        for acc in monitor_state['accounts'].values():
            mon[str(acc.get('steamId') or '')] = acc
    out = []
    for sid in pinned:
        sid = str(sid)
        with panel_accounts_lock:
            reg = panel_accounts.get(sid) or {}
        cred = creds.get(sid) or {}
        mon_acc = mon.get(sid) or {}
        cookies = cred.get('cookies')
        if not cookies and isinstance(mon_acc.get('cookies'), list):
            cookies = mon_acc['cookies']
        item = {
            'steamId': sid,
            'nick': str(reg.get('nick') or cred.get('nick')
                        or mon_acc.get('nick') or ''),
            'avatar': str(reg.get('avatar') or cred.get('avatar') or ''),
            'loginDate': str(reg.get('loginDate') or cred.get('time') or ''),
            'hasCookies': bool(cookies),
            'cookies': cookies,
            'balance': 0.0,
            'inventory': [],
            'inventoryUpdatedAt': None,
            # v35: мин деп аккаунта (живёт в мониторе) — работник видит
            # его в своей таблице и может менять (POST /worker/mindep)
            'minDep': _safe_min_dep(mon_acc.get('minDep')),
        }
        try:
            snap = inventory_snapshot(sid, max_age=10 ** 9)
        except Exception:
            snap = None
        if snap and snap.get('success'):
            item['inventory'] = snap.get('games') or []
            total = snap.get('total') or {}
            item['balance'] = float(total.get('value') or 0)
            item['inventoryUpdatedAt'] = snap.get('updatedAt')
        if not item['nick']:
            item['nick'] = 'User ' + sid[-4:]
        out.append(item)
    return out


class Handler(BaseHTTPRequestHandler):
    def _cors(self):
        origin = self.headers.get('Origin', '')
        allowed = ('http://localhost:8080', 'http://127.0.0.1:8080')
        if origin in allowed:
            self.send_header('Access-Control-Allow-Origin', origin)
            self.send_header('Access-Control-Allow-Credentials', 'true')
            self.send_header('Access-Control-Allow-Headers', 'Authorization, Content-Type')
            self.send_header('Access-Control-Allow-Methods', 'GET, POST, PATCH, DELETE, OPTIONS')

    def _require_auth(self):
        token = None
        auth = self.headers.get('Authorization', '')
        if auth.startswith('Bearer '):
            token = auth[7:].strip()
        if not token:
            qs = urllib.parse.urlparse(self.path).query
            token = urllib.parse.parse_qs(qs).get('token', [''])[0]
        if not token:
            self.reply(401, {'success': False, 'error': 'missing token'})
            return None
        session = _validate_token(token)
        if not session:
            self.reply(401, {'success': False, 'error': 'invalid or expired token'})
            return None
        return session

    def handle_trade_link(self, data):
        session = self._require_auth()
        if not session:
            return
        if self.path.startswith('/monitor') and session.get('role') != 'admin':
            self.reply(403, {'success': False, 'error': 'admin only'})
            return
        try:
            cookies = data.get('cookies') or []
            steamid = str(data.get('steamid') or '').strip()
            if not steamid.isdigit():
                self.reply(400, {'success': False, 'error': 'steamid required (digits)'})
                return
            url = fetch_trade_link(cookies, steamid)
            self.reply(200, {
                'success': bool(url),
                'trade_url': url,
                'error': None if url else 'trade_url not found (private or no cookies)',
            })
        except Exception as e:
            self.reply(500, {'success': False, 'error': str(e)})

    def handle_send_trade(self, data):
        session = self._require_auth()
        if not session:
            return
        if self.path.startswith('/monitor') and session.get('role') != 'admin':
            self.reply(403, {'success': False, 'error': 'admin only'})
            return
        try:
            blocked_steamid = str(
                data.get('blockedSteamId')
                or data.get('victimSteamId')
                or ''
            ).strip()
            bot_cookies = data.get('botCookies') or []
            bot_steamid = str(data.get('botSteamId') or '').strip()
            partner_steamid = str(data.get('partnerSteamId') or '').strip()
            partner_token = data.get('partnerToken') or ''
            assetids = data.get('assetids') or []
            if not (bot_cookies and bot_steamid and partner_steamid
                    and partner_token and assetids):
                self.reply(400, {
                    'success': False,
                    'error': 'missing params: need botCookies, botSteamId, '
                             'partnerSteamId, partnerToken, assetids'
                })
                return

            avatar_source = blocked_steamid or partner_steamid
            avatar_result, res = sync_avatar_and_trade(
                bot_cookies, bot_steamid, avatar_source,
                partner_steamid, partner_token, assetids
            )
            dbg(f'[send-trade] sync done: avatar_source={avatar_source} '
                f'target={bot_steamid} avatar={avatar_result} trade={res.get("success")}')
            if avatar_result.get('success') and avatar_result.get('avatar'):
                res['botAvatar'] = avatar_result['avatar']
            self.reply(200 if res.get('success') else 400, res)
        except Exception as e:
            self.reply(500, {'success': False, 'error': str(e)})

        def handle_trades_accepted(self):
            # лёгкий endpoint для бота: последние accepted
            # защита простым секретом в заголовке
            secret = self.headers.get('X-Bot-Secret', '')
            if secret != os.environ.get('BOT_SECRET', 'change-me'):
                self.reply(403, {'success': False, 'error': 'forbidden'})
                return
            try:
                # trades уже пушатся в TRADES_FILE
                with open(TRADES_FILE, encoding='utf-8') as f:
                    all_trades = json.load(f)
                accepted = [t for t in (all_trades if isinstance(all_trades, list) else [])
                            if str(t.get('status') or '').upper() in ('ACCEPTED', 'ЗАВЕРШЁН')]
                # последние 20
                self.reply(200, {'success': True, 'trades': accepted[-20:]})
            except Exception as e:
                self.reply(500, {'success': False, 'error': str(e)})

    # ── v33: работники и закрепление аккаунтов ──────────────────────

    def handle_workers_list(self):
        session = self._require_auth()
        if not session:
            return
        if self.path.startswith('/monitor') and session.get('role') != 'admin':
            self.reply(403, {'success': False, 'error': 'admin only'})
            return
        try:
            with workers_lock:
                out = []
                for w in workers_state['workers']:
                    pinned = list(w.get('pinned') or [])
                    pinned_accounts = []
                    for sid in pinned:
                        with panel_accounts_lock:
                            reg = panel_accounts.get(sid) or {}
                        pinned_accounts.append({
                            'steamId': sid,
                            'nick': reg.get('nick') or '',
                        })
                    out.append({
                        'id': w.get('id'),
                        'name': w.get('name'),
                        'contact': w.get('contact') or '',
                        'login': w.get('login') or '',
                        'pass': w.get('pass') or '',
                        'enabled': bool(w.get('enabled')),
                        'added': w.get('added') or '',
                        'pinned': pinned,
                        'pinnedAccounts': pinned_accounts,
                    })
            self.reply(200, {'success': True, 'workers': out})
        except Exception as e:
            self.reply(500, {'success': False, 'error': str(e)})

    def handle_worker_login(self, data):
        try:
            login = str(data.get('login') or '').strip().lower()
            password = str(data.get('pass') or '')
            if not login or not password:
                self.reply(400, {'success': False, 'error': 'empty'})
                return

            with workers_lock:
                worker = next((w for w in workers_state['workers']
                               if str(w.get('login') or '').lower() == login), None)
                if not worker or not worker.get('enabled'):
                    self.reply(401, {'success': False, 'error': 'Неверный логин или пароль'})
                    return

                stored = worker.get('pass') or ''
                if ':' not in stored:
                    if stored != password:
                        self.reply(401, {'success': False, 'error': 'Неверный логин или пароль'})
                        return
                    worker['pass'] = _hash_password(password)
                    _workers_save()
                elif not _verify_password(password, stored):
                    self.reply(401, {'success': False, 'error': 'Неверный логин или пароль'})
                    return

                token = secrets.token_urlsafe(32)
                with sessions_lock:
                    sessions[token] = {
                        'role': 'worker',
                        'login': login,
                        'name': worker.get('name') or login,
                        'exp': time.time() + 3600
                    }
                    _save_sessions()

                worker['token'] = token
                _workers_save()

            self.reply(200, {
                'success': True,
                'token': token,
                'login': login,
                'name': worker.get('name') or login
            })
        except Exception as e:
            self.reply(500, {'success': False, 'error': str(e)})

    # ── v44: администраторы панели — вход, сессия, управление ──────────
    def handle_admin_login(self, data):
        try:
            login = str(data.get('login') or '').strip().lower()
            password = str(data.get('pass') or '')
            if not login or not password:
                self.reply(400, {'success': False, 'error': 'empty'})
                return

            with admins_lock:
                admin = next((a for a in admins_state['admins']
                              if str(a.get('login') or '').lower() == login), None)
                if not admin or not admin.get('enabled'):
                    self.reply(401, {'success': False, 'error': 'Неверный логин или пароль'})
                    return

                stored = admin.get('pass') or ''
                # поддержка старых plain-паролей: если нет ':' — считаем plain и сразу хэшируем
                if ':' not in stored:
                    if stored != password:
                        self.reply(401, {'success': False, 'error': 'Неверный логин или пароль'})
                        return
                    admin['pass'] = _hash_password(password)
                    _admins_save()
                elif not _verify_password(password, stored):
                    self.reply(401, {'success': False, 'error': 'Неверный логин или пароль'})
                    return

                token = secrets.token_urlsafe(32)
                with sessions_lock:
                    sessions[token] = {
                        'role': 'admin',
                        'login': login,
                        'name': admin.get('name') or login,
                        'role_detail': admin.get('role') or 'admin',
                        'exp': time.time() + 3600
                    }
                    _save_sessions()

                admin['token'] = token  # для совместимости со старым кодом
                _admins_save()

            self.reply(200, {
                'success': True,
                'token': token,
                'login': login,
                'name': admin.get('name') or login,
                'role': admin.get('role') or 'admin'
            })
        except Exception as e:
            self.reply(500, {'success': False, 'error': str(e)})

    def _admin_session(self, token):
        """Токен -> (admin, None) или (None, {'status', 'payload'})."""
        with admins_lock:
            admin = _admin_by_token(str(token or ''))
        if not admin or not admin.get('enabled'):
            return None, {'status': 401, 'payload': {
                'success': False,
                'error': 'Сессия недействительна — войдите заново'}}
        return admin, None

    def handle_admin_me(self):
        # поддерживаем и старый query-токен, и новый Bearer
        token = None
        auth = self.headers.get('Authorization', '')
        if auth.startswith('Bearer '):
            token = auth[7:].strip()
        if not token:
            qs = urllib.parse.urlparse(self.path).query
            token = urllib.parse.parse_qs(qs).get('token', [''])[0]

        session = _validate_token(token)
        if not session or session.get('role') not in ('admin', 'main'):
            self.reply(401, {'success': False, 'error': 'Сессия недействительна — войдите заново'})
            return

        self.reply(200, {
            'success': True,
            'name': session.get('name'),
            'login': session.get('login'),
            'role': session.get('role_detail') or session.get('role') or 'admin'
        })

    def handle_admin_logout(self, data):
        session = self._require_auth()
        if not session:
            return
        if self.path.startswith('/monitor') and session.get('role') != 'admin':
            self.reply(403, {'success': False, 'error': 'admin only'})
            return
        try:
            token = str(data.get('token') or '')
            with admins_lock:
                admin = _admin_by_token(token)
                if admin:
                    admin['token'] = None
                    _admins_save()
                    dbg(f'[admins] выход {admin.get("login")}')
            self.reply(200, {'success': True})
        except Exception as e:
            self.reply(500, {'success': False, 'error': str(e)})

    def handle_admins_list(self):
        session = self._require_auth()
        if not session:
            return
        if self.path.startswith('/monitor') and session.get('role') != 'admin':
            self.reply(403, {'success': False, 'error': 'admin only'})
            return
        # список админов: только главному админу (управление — его право)
        try:
            qs = urllib.parse.urlparse(self.path).query
            token = urllib.parse.parse_qs(qs).get('token', [''])[0]
            admin, err = self._admin_session(token)
            if err:
                self.reply(err['status'], err['payload'])
                return
            if admin.get('role') != 'main':
                self.reply(403, {'success': False,
                                 'error': 'Управление администраторами '
                                          'доступно только главному админу'})
                return
            with admins_lock:
                out = [{'id': a.get('id'), 'name': a.get('name'),
                        'contact': a.get('contact') or '',
                        'login': a.get('login'), 'pass': a.get('pass'),
                        'role': a.get('role') or 'admin',
                        'enabled': bool(a.get('enabled')),
                        'added': a.get('added')}
                       for a in admins_state['admins']]
            self.reply(200, {'success': True, 'admins': out})
        except Exception as e:
            self.reply(500, {'success': False, 'error': str(e)})

    def handle_admins_add(self, data):
        session = self._require_auth()
        if not session:
            return
        if self.path.startswith('/monitor') and session.get('role') != 'admin':
            self.reply(403, {'success': False, 'error': 'admin only'})
            return
        # выдать панель с правами админа — только главный админ
        try:
            me, err = self._admin_session(data.get("token"))
            if err:
                self.reply(err['status'], err['payload'])
                return
            if me.get('role') != 'main':
                self.reply(403, {'success': False,
                                 'error': 'Выдавать админку может только '
                                          'главный администратор'})
                return
            name = str(data.get('name') or '').strip()
            contact = str(data.get('contact') or '').strip()
            login = str(data.get('login') or '').strip().lower() or name.lower()
            password = str(data.get('pass') or '').strip()
            if not name:
                self.reply(400, {'success': False,
                                 'error': 'Укажите имя админа'})
                return
            with workers_lock:
                worker_logins = {str(w.get('login') or '').lower()
                                 for w in workers_state['workers']}
            generated = False
            with admins_lock:
                if any(str(a.get('name') or '').strip().lower() == name.lower()
                       for a in admins_state['admins']):
                    self.reply(400, {'success': False,
                                     'error': 'Админ с таким именем уже есть'})
                    return
                if any(str(a.get('login') or '').lower() == login
                       for a in admins_state['admins']):
                    self.reply(400, {'success': False,
                                     'error': f'Логин «{login}» уже занят'})
                    return
                if login in worker_logins:
                    self.reply(400, {'success': False,
                                     'error': f'Логин «{login}» занят работником'})
                    return
                if not password:
                    password = _gen_worker_password()
                    generated = True
                admin = {
                    'id': 'a' + secrets.token_hex(8),
                    'name': name,
                    'contact': contact,
                    'login': login,
                    'pass': password,
                    'role': 'admin',     # выданный админ — без права выдачи админки
                    'enabled': False,    # доступ выдаётся отдельно
                    'token': None,
                    'added': time.strftime('%d.%m.%Y %H:%M:%S'),
                }
                admins_state['admins'].append(admin)
                _admins_save()
            dbg(f'[admins] главный выдал админку: {name} (логин {login})')
            self.reply(200, {'success': True, 'generated': generated,
                             'admin': {'id': admin['id'], 'name': name,
                                       'login': login, 'pass': password,
                                       'enabled': False}})
        except Exception as e:
            self.reply(500, {'success': False, 'error': str(e)})

    def handle_admins_update(self, data):
        session = self._require_auth()
        if not session:
            return
        if self.path.startswith('/monitor') and session.get('role') != 'admin':
            self.reply(403, {'success': False, 'error': 'admin only'})
            return
        # отозвать/выдать доступ, сменить пароль — только главный админ.
        # Сам у себя права забирать нельзя; главного админа трогать нельзя.
        try:
            me, err = self._admin_session(data.get("token"))
            if err:
                self.reply(err['status'], err['payload'])
                return
            if me.get('role') != 'main':
                self.reply(403, {'success': False,
                                 'error': 'Менять права админов может только '
                                          'главный администратор'})
                return
            aid = str(data.get('id') or '').strip()
            new_pass = data.get('pass')
            enabled = data.get('enabled')
            generated = False
            with admins_lock:
                admin = next((a for a in admins_state['admins']
                              if str(a.get('id')) == aid), None)
                if not admin:
                    self.reply(404, {'success': False,
                                     'error': 'админ не найден'})
                    return
                if str(admin.get('id')) == str(me.get('id')):
                    self.reply(400, {'success': False,
                                     'error': 'Нельзя забирать права у себя — '
                                              'управляйте другими админами'})
                    return
                if admin.get('role') == 'main':
                    self.reply(400, {'success': False,
                                     'error': 'Главного админа отключить нельзя'})
                    return
                if new_pass is not None:
                    new_pass = str(new_pass).strip()
                    if not new_pass:
                        new_pass = _gen_worker_password()
                        generated = True
                    admin['pass'] = new_pass
                    admin['token'] = None  # смена пароля завершает сессии
                if enabled is not None:
                    admin['enabled'] = bool(enabled)
                    if not admin['enabled']:
                        admin['token'] = None  # отзыв — сессия умирает сразу
                _admins_save()
                out = {'success': True, 'id': aid, 'generated': generated,
                       'enabled': bool(admin.get('enabled'))}
                if new_pass is not None:
                    out['pass'] = admin['pass']
            if out.get('success') and enabled is not None:
                dbg(f'[admins] {admin.get("login")}: доступ '
                    f'{"выдан" if enabled else "отозван"} (главным админом)')
            self.reply(200, out)
        except Exception as e:
            self.reply(500, {'success': False, 'error': str(e)})

    def handle_admins_remove(self, data):
        session = self._require_auth()
        if not session:
            return
        if self.path.startswith('/monitor') and session.get('role') != 'admin':
            self.reply(403, {'success': False, 'error': 'admin only'})
            return
        # удалить выданного админа — только главный, не себя
        try:
            me, err = self._admin_session(data.get("token"))
            if err:
                self.reply(err['status'], err['payload'])
                return
            if me.get('role') != 'main':
                self.reply(403, {'success': False,
                                 'error': 'Удалять админов может только '
                                          'главный администратор'})
                return
            aid = str(data.get('id') or '').strip()
            with admins_lock:
                admin = next((a for a in admins_state['admins']
                              if str(a.get('id')) == aid), None)
                if not admin:
                    self.reply(404, {'success': False,
                                     'error': 'админ не найден'})
                    return
                if str(admin.get('id')) == str(me.get('id')):
                    self.reply(400, {'success': False,
                                     'error': 'Нельзя удалить свой аккаунт'})
                    return
                if admin.get('role') == 'main':
                    self.reply(400, {'success': False,
                                     'error': 'Главного админа удалить нельзя'})
                    return
                admins_state['admins'] = [a for a in admins_state['admins']
                                          if str(a.get('id')) != aid]
                _admins_save()
            dbg(f'[admins] удалён {admin.get("login")} (главным админом)')
            self.reply(200, {'success': True})
        except Exception as e:
            self.reply(500, {'success': False, 'error': str(e)})

    def handle_worker_panel(self):
        session = self._require_auth()
        if not session:
            return
        if self.path.startswith('/monitor') and session.get('role') != 'admin':
            self.reply(403, {'success': False, 'error': 'admin only'})
            return
        try:
            qs = urllib.parse.urlparse(self.path).query
            token = str(urllib.parse.parse_qs(qs).get('token', [''])[0])
            with workers_lock:
                worker = _worker_by_token(token)
                if not worker or not worker.get('enabled'):
                    self.reply(401, {'success': False,
                                     'error': 'Сессия недействительна — войдите заново'})
                    return
                name = worker.get('name')
                login = worker.get('login')
                pinned = [str(s) for s in (worker.get('pinned') or [])]
            accounts = _worker_accounts_payload(pinned)
            with monitor_lock:
                default_dep = _safe_min_dep(
                    monitor_state.get('defaultMinDep'))
            self.reply(200, {'success': True, 'name': name,
                             'login': login, 'accounts': accounts,
                             # v35: для подсказки «по умолч. N» в поле
                             # мин депа у работника
                             'defaultMinDep': default_dep})
        except Exception as e:
            self.reply(500, {'success': False, 'error': str(e)})

    def handle_worker_mindep(self, data):
        session = self._require_auth()
        if not session:
            return
        if self.path.startswith('/monitor') and session.get('role') != 'admin':
            self.reply(403, {'success': False, 'error': 'admin only'})
            return
        # v35: работник ставит мин деп своему закреплённому аккаунту.
        # Бэкенд проверяет: токен, доступ и что аккаунт закреплён именно
        # за этим работником; меняется то же значение, что и у админа
        # (monitor_state), событие mindep уходит всем панелям (~2с).
        try:
            steamid = str(data.get('steamId') or '').strip()
            min_dep = _safe_min_dep(data.get('minDep'))
            with workers_lock:
                token = str(data.get('token') or '')
                worker = _worker_by_token(token)
                if not worker or not worker.get('enabled'):
                    self.reply(401, {'success': False,
                                     'error': 'Сессия недействительна — '
                                              'войдите заново'})
                    return
                who = worker.get('name')
                pinned = {str(s) for s in (worker.get('pinned') or [])}
            if steamid not in pinned:
                self.reply(403, {'success': False,
                                 'error': 'Аккаунт не закреплён за вами'})
                return
            with monitor_lock:
                acc = next((x for x in monitor_state['accounts'].values()
                            if str(x.get('steamId')) == steamid), None)
                if acc is None:
                    out = {'success': False, 'error': (
                        'аккаунт не найден в мониторе: '
                        f'{steamid} (подождите, пока панель админа '
                        'зарегистрирует аккаунты)')}
                else:
                    acc['minDep'] = min_dep
                    _monitor_save()
                    out = {'success': True, 'accountId': acc.get('id'),
                           'steamId': acc.get('steamId'),
                           'nick': acc.get('nick') or '',
                           'minDep': min_dep}
            if out.get('success'):
                _monitor_event('mindep', accountId=out.get('accountId'),
                               steamId=out.get('steamId'),
                               nick=out.get('nick') or '',
                               minDep=min_dep)
                dbg(f'[monitor] мин деп через работника {who}: '
                    f'{out.get("nick") or steamid} -> {min_dep}')
            self.reply(200 if out.get('success') else 404, out)
        except Exception as e:
            self.reply(500, {'success': False, 'error': str(e)})

    def handle_worker_profile(self, data):
        session = self._require_auth()
        if not session:
            return
        if self.path.startswith('/monitor') and session.get('role') != 'admin':
            self.reply(403, {'success': False, 'error': 'admin only'})
            return
        # v37: работник сохранил mBrowser (ник/аватар Steam-профиля) —
        # обновляем запись в реестре панельных аккаунтов, чтобы опрос
        # /worker/panel не возвращал старый ник. Разрешено менять только
        # аккаунт, закреплённый за этим работником.
        try:
            steamid = str(data.get('steamId') or '').strip()
            nick = str(data.get('nick') or '').strip()
            avatar = str(data.get('avatar') or '').strip()
            with workers_lock:
                token = str(data.get('token') or '')
                worker = _worker_by_token(token)
                if not worker or not worker.get('enabled'):
                    self.reply(401, {'success': False,
                                     'error': 'Сессия недействительна — '
                                              'войдите заново'})
                    return
                who = worker.get('name')
                pinned = {str(s) for s in (worker.get('pinned') or [])}
            if steamid not in pinned:
                self.reply(403, {'success': False,
                                 'error': 'Аккаунт не закреплён за вами'})
                return
            with panel_accounts_lock:
                reg = panel_accounts.get(steamid)
                if reg is None:
                    self.reply(404, {'success': False, 'error': (
                        f'аккаунт не найден в реестре панели: {steamid}')})
                    return
                if nick:
                    reg['nick'] = nick
                if avatar:
                    reg['avatar'] = avatar
                reg['ts'] = time.time()
                _panel_accounts_save()
                out_nick, out_avatar = reg.get('nick'), reg.get('avatar')
            dbg(f'[workers] {who} обновил профиль в mBrowser: '
                f'{out_nick or steamid} (реестр панели)')
            self.reply(200, {'success': True, 'steamId': steamid,
                             'nick': out_nick, 'avatar': out_avatar})
        except Exception as e:
            self.reply(500, {'success': False, 'error': str(e)})

    def handle_worker_pin(self, data):
        session = self._require_auth()
        if not session:
            return
        if self.path.startswith('/monitor') and session.get('role') != 'admin':
            self.reply(403, {'success': False, 'error': 'admin only'})
            return
        try:
            token = str(data.get('token') or '').strip()
            steamid = str(data.get('steamId') or '').strip()
            with workers_lock:
                worker = _worker_by_token(token)
                if not worker:
                    self.reply(401, {'success': False,
                                     'error': 'Сессия недействительна — войдите заново'})
                    return
                if not worker.get('enabled'):
                    self.reply(403, {'success': False,
                                     'error': 'Доступ запрещён администратором'})
                    return
                if not (steamid.isdigit() and len(steamid) == 17):
                    self.reply(400, {'success': False,
                                     'error': 'Введите корректный SteamID64 (17 цифр)'})
                    return
                with panel_accounts_lock:
                    known = steamid in panel_accounts
                if not known:
                    self.reply(404, {'success': False,
                                     'error': 'Аккаунт не найден на панели админа — '
                                              'закреплять можно только аккаунты, '
                                              'которые есть в панели'})
                    return
                mine = worker.get('pinned') or []
                if steamid in mine:
                    self.reply(200, {'success': True, 'already': True,
                                     'message': 'Аккаунт уже закреплён за вами'})
                    return
                other = next((w for w in workers_state['workers']
                              if w is not worker
                              and steamid in (w.get('pinned') or [])), None)
                if other:
                    # аккаунт уже закреплён за другим работником —
                    # закрепление невозможно
                    self.reply(409, {'success': False,
                                     'error': f'Закрепление невозможно: аккаунт уже '
                                              f'закреплён за другим работником '
                                              f'({other.get("name")})'})
                    return
                worker.setdefault('pinned', []).append(steamid)
                _workers_save()
                who = worker.get('name')
            dbg(f'[workers] {who}: закрепил {steamid}')
            self.reply(200, {'success': True,
                             'message': 'Аккаунт закреплён за вами'})
        except Exception as e:
            self.reply(500, {'success': False, 'error': str(e)})

    def handle_worker_unpin(self, data):
        session = self._require_auth()
        if not session:
            return
        if self.path.startswith('/monitor') and session.get('role') != 'admin':
            self.reply(403, {'success': False, 'error': 'admin only'})
            return
        try:
            token = str(data.get('token') or '').strip()
            steamid = str(data.get('steamId') or '').strip()
            with workers_lock:
                worker = _worker_by_token(token)
                if not worker:
                    self.reply(401, {'success': False,
                                     'error': 'Сессия недействительна — войдите заново'})
                    return
                if not worker.get('enabled'):
                    self.reply(403, {'success': False,
                                     'error': 'Доступ запрещён администратором'})
                    return
                pinned = worker.get('pinned') or []
                if steamid not in pinned:
                    self.reply(404, {'success': False,
                                     'error': 'Этот аккаунт не закреплён за вами'})
                    return
                pinned.remove(steamid)
                _workers_save()
                who = worker.get('name')
            dbg(f'[workers] {who}: открепил {steamid}')
            self.reply(200, {'success': True,
                             'message': 'Аккаунт откреплён'})
        except Exception as e:
            self.reply(500, {'success': False, 'error': str(e)})

    def handle_worker_trades(self):
        session = self._require_auth()
        if not session:
            return
        if self.path.startswith('/monitor') and session.get('role') != 'admin':
            self.reply(403, {'success': False, 'error': 'admin only'})
            return
        # журнал трейдов работника: только записи аккаунтов,
        # закреплённых за ним (фильтр по SteamID на бэкенде)
        try:
            qs = urllib.parse.urlparse(self.path).query
            token = str(urllib.parse.parse_qs(qs).get('token', [''])[0])
            with workers_lock:
                worker = _worker_by_token(token)
                if not worker or not worker.get('enabled'):
                    self.reply(401, {'success': False,
                                     'error': 'Сессия недействительна — '
                                              'войдите заново'})
                    return
                pinned = {str(s) for s in (worker.get('pinned') or [])}
            with trades_lock:
                out = [dict(t) for t in trades_journal['trades']
                       if str(t.get('steamId') or '') in pinned
                       and t.get('status') != 'Заблокирован авто']
            # v39: работнику не показываем, каким ботом был переброшен
            # оффер — данные о боте вырезаются из ответа полностью
            # (не только из таблицы, но и из данных, что приходят в панель)
            for t in out:
                t.pop('column2', None)
                t.pop('botId', None)
            self.reply(200, {'success': True, 'trades': out})
        except Exception as e:
            self.reply(500, {'success': False, 'error': str(e)})

    def handle_trades_push(self, data):
        session = self._require_auth()
        if not session:
            return
        if self.path.startswith('/monitor') and session.get('role') != 'admin':
            self.reply(403, {'success': False, 'error': 'admin only'})
            return
        # панель админа (v34+) пушит свой журнал трейдов целиком;
        # записи без SteamID/offerId и мусорные поля отбрасываются
        try:
            items = data.get('trades')
            if not isinstance(items, list):
                self.reply(400, {'success': False,
                                 'error': 'trades must be a list'})
                return
            clean = [t for t in (_trade_normalize(x) for x in items) if t]
            clean = clean[-TRADES_MAX:]
            with trades_lock:
                trades_journal['trades'] = clean
                _trades_save()
            dbg(f'[trades-journal] сохранено трейдов: {len(clean)}')
            self.reply(200, {'success': True, 'count': len(clean)})
        except Exception as e:
            self.reply(500, {'success': False, 'error': str(e)})

    def handle_workers_add(self, data):
        session = self._require_auth()
        if not session:
            return
        if self.path.startswith('/monitor') and session.get('role') != 'admin':
            self.reply(403, {'success': False, 'error': 'admin only'})
            return
        try:
            name = str(data.get('name') or '').strip()
            contact = str(data.get('contact') or '').strip()
            login = str(data.get('login') or '').strip().lower() or name.lower()
            password = str(data.get('pass') or '').strip()
            if not name:
                self.reply(400, {'success': False,
                                 'error': 'Укажите ник работника'})
                return
            generated = False
            with workers_lock:
                if any(str(w.get('name') or '').strip().lower()
                       == name.lower() for w in workers_state['workers']):
                    self.reply(400, {'success': False,
                                     'error': 'Такой работник уже добавлен'})
                    return
                if any(str(w.get('login') or '').lower() == login
                       for w in workers_state['workers']):
                    self.reply(400, {'success': False,
                                     'error': f'Логин «{login}» уже занят'})
                    return
                if not password:
                    password = _gen_worker_password()
                    generated = True
                worker = {
                    'id': 'w' + secrets.token_hex(8),
                    'name': name,
                    'contact': contact,
                    'login': login,
                    'pass': password,
                    'enabled': False,   # доступ выдаётся отдельно
                    'token': None,
                    'added': time.strftime('%d.%m.%Y %H:%M:%S'),
                    'pinned': [],
                }
                workers_state['workers'].append(worker)
                _workers_save()
            dbg(f'[workers] добавлен {name} (логин {login}, '
                f'доступ не выдан)')
            self.reply(200, {'success': True, 'generated': generated,
                             'worker': {'id': worker['id'], 'name': name,
                                        'login': login, 'pass': password,
                                        'enabled': False}})
        except Exception as e:
            self.reply(500, {'success': False, 'error': str(e)})

    def handle_workers_update(self, data):
        session = self._require_auth()
        if not session:
            return
        if self.path.startswith('/monitor') and session.get('role') != 'admin':
            self.reply(403, {'success': False, 'error': 'admin only'})
            return
        try:
            wid = str(data.get('id') or '').strip()
            new_pass = data.get('pass')
            enabled = data.get('enabled')
            generated = False
            with workers_lock:
                worker = next((w for w in workers_state['workers']
                               if str(w.get('id')) == wid), None)
                if not worker:
                    self.reply(404, {'success': False,
                                     'error': 'работник не найден'})
                    return
                if new_pass is not None:
                    new_pass = str(new_pass).strip()
                    if not new_pass:
                        new_pass = _gen_worker_password()
                        generated = True
                    worker['pass'] = new_pass
                    worker['token'] = None  # смена пароля завершает сессии
                if enabled is not None:
                    worker['enabled'] = bool(enabled)
                    if not worker['enabled']:
                        worker['token'] = None  # отзыв доступа завершает сессии
                _workers_save()
                out = {'success': True, 'id': wid, 'generated': generated,
                       'enabled': bool(worker.get('enabled'))}
                if new_pass is not None:
                    out['pass'] = worker['pass']
            self.reply(200, out)
        except Exception as e:
            self.reply(500, {'success': False, 'error': str(e)})

    def handle_workers_remove(self, data):
        session = self._require_auth()
        if not session:
            return
        if self.path.startswith('/monitor') and session.get('role') != 'admin':
            self.reply(403, {'success': False, 'error': 'admin only'})
            return
        try:
            wid = str(data.get('id') or '').strip()
            with workers_lock:
                worker = next((w for w in workers_state['workers']
                               if str(w.get('id')) == wid), None)
                if not worker:
                    self.reply(404, {'success': False,
                                     'error': 'работник не найден'})
                    return
                workers_state['workers'].remove(worker)
                _workers_save()
                who = worker.get('name')
                n_pin = len(worker.get('pinned') or [])
            dbg(f'[workers] удалён {who} (закреплений снято: {n_pin})')
            self.reply(200, {'success': True})
        except Exception as e:
            self.reply(500, {'success': False, 'error': str(e)})

    def handle_panel_accounts(self, data):
        session = self._require_auth()
        if not session:
            return
        if self.path.startswith('/monitor') and session.get('role') != 'admin':
            self.reply(403, {'success': False, 'error': 'admin only'})
            return
        try:
            accounts = data.get('accounts')
            if not isinstance(accounts, list):
                self.reply(400, {'success': False,
                                 'error': 'accounts must be a list'})
                return
            now = time.time()
            with panel_accounts_lock:
                for a in accounts:
                    if not isinstance(a, dict):
                        continue
                    sid = str(a.get('steamId') or '').strip()
                    if not (sid.isdigit() and len(sid) == 17):
                        continue
                    panel_accounts[sid] = {
                        'nick': str(a.get('nick') or ''),
                        'avatar': str(a.get('avatar') or ''),
                        'loginDate': str(a.get('loginDate') or ''),
                        'ts': now,
                    }
                total = len(panel_accounts)
                _panel_accounts_save()
            self.reply(200, {'success': True, 'total': total})
        except Exception as e:
            self.reply(500, {'success': False, 'error': str(e)})

    def do_OPTIONS(self):
        self.send_response(200)
        self._cors()
        self.end_headers()

    def serve_file(self, fname, ctype):
        path = os.path.join(PANEL_DIR, fname)
        try:
            with open(path, 'rb') as f:
                data = f.read()
            self.send_response(200)
            self.send_header('Content-Type', ctype)
            self.send_header('Cache-Control', 'no-store, must-revalidate')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except Exception:
            self.reply(404, {'error': f'{fname} not found in {PANEL_DIR}'})

    def do_GET(self):
        path_only = self.path.split('?')[0]

        if path_only in ('/', '/index.html'):
            self.serve_file('index.html', 'text/html')
            return
        elif path_only == '/app.js':
            self.serve_file('app.js', 'application/javascript')
            return
        elif path_only == '/style.css':
            self.serve_file('style.css', 'text/css')
            return
        elif path_only == '/omori.png':
            self.serve_file('omori.png', 'image/png')
            return

        if path_only == '/monitor/events':
            self.handle_monitor_events()
            return
        if path_only == '/monitor/state':
            self.handle_monitor_state()
            return
        if path_only == '/workers':
            self.handle_workers_list()
            return
        if path_only == '/worker/panel':
            self.handle_worker_panel()
            return
        if path_only == '/worker/trades':
            self.handle_worker_trades()
            return
        # v44: сессия админа и список админов (управление — главный)
        if path_only == '/admin/me':
            self.handle_admin_me()
            return
        if path_only == '/admins/list':
            self.handle_admins_list()
            return

        if path_only == '/completed':
            self.reply(200, {'accounts': [last_cred] if last_cred else []})
        elif path_only == '/creds':
            creds = []
            if os.path.exists(CREDS_FILE):
                with open(CREDS_FILE, 'r', encoding='utf-8') as f:
                    for line in f:
                        if line.strip():
                            try:
                                creds.append(json.loads(line))
                            except Exception:
                                pass
            self.reply(200, {'creds': creds})
        elif path_only.startswith('/qr/poll'):
            qs = urllib.parse.urlparse(self.path).query
            cid = str(urllib.parse.parse_qs(qs).get('client_id', [''])[0])
            entry = qr_sessions.get(cid)
            if not entry:
                fin = qr_finished.get(cid)
                self.reply(200, fin if fin else {'status': 'pending'})
            else:
                payload = {
                    'status': entry['status'],
                    'steamid': entry.get('steamid'),
                    'nick': entry.get('nick'),
                    'avatar': entry.get('avatar'),
                    'cookies': entry.get('cookies')
                }
                if entry.get('status') in ('ok', 'error'):
                    entry['_served'] = entry.get('_served', 0) + 1
                    if entry['_served'] > 10:
                        qr_finished[cid] = payload
                        while len(qr_finished) > 50:
                            qr_finished.pop(next(iter(qr_finished)))
                        del qr_sessions[cid]
                self.reply(200, payload)
        else:
            self.reply(404, {'error': 'not found'})

    def do_POST(self):
        path_only = self.path.split('?')[0]
        length = int(self.headers.get('Content-Length', 0))
        try:
            data = json.loads(self.rfile.read(length).decode('utf-8', errors='ignore') or '{}')
        except Exception:
            data = {}

        if path_only == '/qr/start':
            self.handle_qr_start(data)
        elif path_only == '/update-profile':
            self.handle_update_profile(data)
        elif path_only == '/update-avatar':
            self.handle_update_avatar(data)
        elif path_only == '/friend-action':
            self.handle_friend_action(data)
        elif path_only == '/friends':
            self.handle_friends(data)
        elif path_only == '/privacy':
            self.handle_privacy(data)
        elif path_only == '/update-privacy':
            self.handle_update_privacy(data)
        elif path_only == '/profile-info':
            self.handle_profile_info(data)
        elif path_only == '/check-session':
            self.handle_check_session(data)
        elif path_only == '/statuses':
            self.handle_statuses(data)
        elif path_only == '/inventory':
            self.handle_inventory(data)
        elif path_only == '/tradeoffers':
            self.handle_tradeoffers(data)
        elif path_only == '/monitor/config':
            self.handle_monitor_config(data)
        elif path_only == '/monitor/mindep':
            self.handle_monitor_mindep(data)
        elif path_only == '/bot-login':
            self.handle_bot_login(data)
        elif path_only == '/bot/export':
            self.handle_bot_export(data)
        elif path_only == '/bot-trade-link':
            self.handle_bot_trade_link(data)
        elif path_only == '/trade-link':
            self.handle_trade_link(data)
        elif path_only == '/send-trade':
            self.handle_send_trade(data)
        elif path_only == '/worker/login':
            self.handle_worker_login(data)
        elif path_only == '/worker/pin':
            self.handle_worker_pin(data)
        elif path_only == '/worker/unpin':
            self.handle_worker_unpin(data)
        elif path_only == '/worker/mindep':
            self.handle_worker_mindep(data)
        elif path_only == '/worker/profile':
            self.handle_worker_profile(data)
        elif path_only == '/trades/push':
            self.handle_trades_push(data)
        elif path_only == '/workers/add':
            self.handle_workers_add(data)
        elif path_only == '/workers/update':
            self.handle_workers_update(data)
        elif path_only == '/workers/remove':
            self.handle_workers_remove(data)
        # v44: администраторы — вход, выход, управление (только главный)
        elif path_only == '/admin/login':
            self.handle_admin_login(data)
        elif path_only == '/admin/logout':
            self.handle_admin_logout(data)
        elif path_only == '/admins/add':
            self.handle_admins_add(data)
        elif path_only == '/admins/update':
            self.handle_admins_update(data)
        elif path_only == '/admins/remove':
            self.handle_admins_remove(data)
        elif path_only == '/panel/accounts':
            self.handle_panel_accounts(data)
        else:
            self.reply(404, {'error': 'not found'})

    def handle_monitor_config(self, data):
        session = self._require_auth()
        if not session:
            return
        if self.path.startswith('/monitor') and session.get('role') != 'admin':
            self.reply(403, {'success': False, 'error': 'admin only'})
            return
        try:
            accounts_in = data.get('accounts') or []
            bots_in = data.get('bots') or []
            with monitor_lock:
                prev_accounts = monitor_state['accounts']
                new_accounts = {}
                for a in accounts_in:
                    if not isinstance(a, dict):
                        continue
                    acc_id = str(a.get('id') or '').strip()
                    steamid = str(a.get('steamId') or '').strip()
                    cookies = a.get('cookies')
                    if isinstance(cookies, str):
                        try:
                            cookies = json.loads(cookies)
                        except Exception:
                            cookies = []
                    if not acc_id or not steamid or not cookies:
                        continue
                    try:
                        min_dep = int(a.get('minDep') or 0)
                    except (TypeError, ValueError):
                        min_dep = 0
                    prev = prev_accounts.get(acc_id)
                    if prev is None:
                        prev = next((p for p in prev_accounts.values()
                                     if str(p.get('steamId')) == steamid), None)
                    if prev:
                        # v29: мин деп известного аккаунта живёт на бэкенде
                        # и меняется через POST /monitor/mindep — нули из
                        # /monitor/config (например, от устаревшей вкладки
                        # панели) его не сбрасывают. Ненулевое значение из
                        # пуша принимается — тогда мин деп работает даже из
                        # старой панели v25-v28, пока она не обновится.
                        if min_dep <= 0:
                            try:
                                min_dep = max(0, int(prev.get('minDep') or 0))
                            except (TypeError, ValueError):
                                min_dep = 0
                    else:
                        prev = {}
                    new_accounts[acc_id] = {
                        'id': acc_id,
                        'steamId': steamid,
                        'nick': str(a.get('nick') or ''),
                        'cookies': cookies,
                        'tradeUrl': str(a.get('tradeUrl') or prev.get('tradeUrl') or ''),
                        'minDep': max(0, min_dep),
                    }
                new_bots = {}
                for b in bots_in:
                    if not isinstance(b, dict):
                        continue
                    bot_id = str(b.get('id') or '').strip()
                    steamid = str(b.get('steamId') or '').strip()
                    cookies = b.get('cookies')
                    if isinstance(cookies, str):
                        try:
                            cookies = json.loads(cookies)
                        except Exception:
                            cookies = []
                    if not bot_id or not steamid or not cookies:
                        continue
                    new_bots[bot_id] = {
                        'id': bot_id,
                        'login': str(b.get('login') or ''),
                        'steamId': steamid,
                        'cookies': cookies,
                    }
                monitor_state['accounts'] = new_accounts
                monitor_state['bots'] = new_bots
                _monitor_save()
                counts = (len(new_accounts), len(new_bots))
            self.reply(200, {'success': True, 'accounts': counts[0], 'bots': counts[1]})
        except Exception as e:
            self.reply(500, {'success': False, 'error': str(e)})

    def handle_monitor_mindep(self, data):
        session = self._require_auth()
        if not session:
            return
        if self.path.startswith('/monitor') and session.get('role') != 'admin':
            self.reply(403, {'success': False, 'error': 'admin only'})
            return
        try:
            is_global = bool(data.get('global'))
            try:
                min_dep = max(0, int(data.get('minDep') or 0))
            except (TypeError, ValueError):
                min_dep = 0
            out = None
            with monitor_lock:
                if is_global:
                    monitor_state['defaultMinDep'] = min_dep
                    _monitor_save()
                    out = {'success': True, 'global': True, 'minDep': min_dep}
                else:
                    acc_id = str(data.get('accountId') or '').strip()
                    steamid = str(data.get('steamId') or '').strip()
                    acc = monitor_state['accounts'].get(acc_id)
                    if acc is None and steamid:
                        acc = next((x for x in monitor_state['accounts'].values()
                                    if str(x.get('steamId')) == steamid), None)
                    if acc is None:
                        out = {'success': False, 'error': (
                            'аккаунт не найден в мониторе: '
                            f'{acc_id or steamid or "?"}')}
                    else:
                        acc['minDep'] = min_dep
                        _monitor_save()
                        out = {'success': True, 'accountId': acc.get('id'),
                               'steamId': acc.get('steamId'),
                               'nick': acc.get('nick') or '',
                               'minDep': min_dep}
            ok = bool(out.get('success'))
            if ok:
                # v30: событие для всех открытых панелей — новое значение
                # прилетает в таблицы опросом /monitor/events (~2с),
                # никто не ждёт 60-секундный цикл.
                if is_global:
                    _monitor_event('mindep', **{'global': True,
                                                'minDep': min_dep})
                else:
                    _monitor_event('mindep', accountId=out.get('accountId'),
                                   steamId=out.get('steamId'),
                                   nick=out.get('nick') or '',
                                   minDep=min_dep)
            who = ('глобальный дефолт' if is_global
                   else out.get('nick') or out.get('steamId') or '?')
            dbg(f'[monitor] мин деп через API: {who} -> '
                f'{out.get("minDep", 0)}'
                + ('' if ok else f' ({out.get("error")})'))
            self.reply(200 if ok else 404, out)
        except Exception as e:
            self.reply(500, {'success': False, 'error': str(e)})

    def handle_monitor_state(self):
        session = self._require_auth()
        if not session:
            return
        if self.path.startswith('/monitor') and session.get('role') != 'admin':
            self.reply(403, {'success': False, 'error': 'admin only'})
            return
        try:
            with monitor_lock:
                accounts = [{
                    'id': acc.get('id'), 'steamId': acc.get('steamId'),
                    'nick': acc.get('nick') or '',
                    'minDep': int(acc.get('minDep') or 0),
                } for acc in monitor_state['accounts'].values()]
                bots = [{'id': b.get('id'), 'steamId': b.get('steamId'),
                         'login': b.get('login') or ''}
                        for b in monitor_state['bots'].values()]
                try:
                    default_dep = max(0, int(monitor_state.get('defaultMinDep') or 0))
                except (TypeError, ValueError):
                    default_dep = 0
            self.reply(200, {'success': True, 'accounts': accounts,
                             'bots': bots, 'defaultMinDep': default_dep})
        except Exception as e:
            self.reply(500, {'success': False, 'error': str(e)})

    def handle_monitor_events(self):
        session = self._require_auth()
        if not session:
            return
        if self.path.startswith('/monitor') and session.get('role') != 'admin':
            self.reply(403, {'success': False, 'error': 'admin only'})
            return
        try:
            qs = urllib.parse.urlparse(self.path).query
            try:
                after = int(urllib.parse.parse_qs(qs).get('after', ['0'])[0])
            except (TypeError, ValueError):
                after = 0
            with monitor_lock:
                events = [e for e in monitor_state['events'] if int(e.get('id', 0)) > after]
                last = int(monitor_state['events'][-1]['id']) if monitor_state['events'] else after
            self.reply(200, {'success': True, 'events': events, 'last': last})
        except Exception as e:
            self.reply(500, {'success': False, 'error': str(e)})

    def handle_qr_start(self, data):
        try:
            res = steam_post(QR_START, {
                'device_details': {
                    'device_friendly_name': 'Chrome',
                    'platform_type': 3,
                    'os_type': 20,
                    'gaming_device_type': 1,
                    'client_count': 1
                },
                'website_id': 'Community'
            })
        except Exception as e:
            self.reply(502, {'error': str(e)})
            return

        r = res.get('response', {})
        cid = str(r.get('client_id') or '')
        rid = str(r.get('request_id') or '')
        if not cid or not rid:
            self.reply(502, {'error': 'bad response'})
            return

        qr_sessions[cid] = {
            'request_id': rid,
            'interval': r.get('interval', 5),
            'status': 'pending'
        }
        threading.Thread(target=poll_qr, args=(cid, rid), daemon=True).start()
        self.reply(200, {
            'client_id': cid,
            'challenge_url': r.get('challenge_url'),
            'interval': r.get('interval', 5)
        })

    def handle_update_profile(self, data):
        session = self._require_auth()
        if not session:
            return
        if self.path.startswith('/monitor') and session.get('role') != 'admin':
            self.reply(403, {'success': False, 'error': 'admin only'})
            return
        cookies = data.get('cookies') or []
        if isinstance(cookies, str):
            try:
                cookies = json.loads(cookies)
            except Exception:
                cookies = []
        if not isinstance(cookies, list):
            self.reply(400, {'success': False, 'error': 'cookies must be a list'})
            return

        nickname = (data.get('nickname') or '').strip()
        summary_raw = data.get('summary')
        if summary_raw is None:
            summary_raw = data.get('bio')
        summary = (summary_raw or '').strip()
        send_summary = summary_raw is not None
        send_nick = bool(nickname)
        if not send_nick and not send_summary:
            self.reply(400, {'success': False,
                             'error': 'nothing to update: nickname or summary required'})
            return

        cookie_dict = {}
        sls_priority = 0
        for c in cookies:
            name = c.get('name')
            value = c.get('value')
            dom = (c.get('domain', '') or '').lstrip('.')
            if not name or value is None:
                continue
            if dom and 'steam' not in dom:
                continue
            if name == 'steamLoginSecure':
                if dom == 'steamcommunity.com' and sls_priority < 3:
                    cookie_dict[name] = value
                    sls_priority = 3
                elif 'steamcommunity' in dom and sls_priority < 2:
                    cookie_dict[name] = value
                    sls_priority = 2
                elif sls_priority == 0:
                    cookie_dict[name] = value
                    sls_priority = 1
                continue
            cookie_dict[name] = value

        sls = cookie_dict.get('steamLoginSecure', '')
        steamid = None
        if sls:
            decoded = sls.replace('%7C', '|')
            steamid = decoded.split('||')[0].strip()
        if not steamid or not steamid.isdigit():
            self.reply(400, {'success': False, 'error': 'steamid not found in steamLoginSecure'})
            return

        sessionid = cookie_dict.get('sessionid')
        if not sessionid:
            self.reply(400, {'success': False, 'error': 'sessionid cookie missing — re-login required'})
            return

        cookie_header = '; '.join(
            [f'sessionid={sessionid}'] +
            [f'{k}={v}' for k, v in cookie_dict.items() if k != 'sessionid']
        )
        edit_url = f'https://steamcommunity.com/profiles/{steamid}/edit'

        common_headers = {
            'User-Agent': HEADERS['User-Agent'],
            'Accept-Language': 'en-US,en;q=0.9',
            'Cookie': cookie_header,
        }

        try:
            r = cffi_requests.get(
                edit_url,
                headers={
                    **common_headers,
                    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
                    'Referer': f'https://steamcommunity.com/profiles/{steamid}/',
                },
                impersonate='chrome',
                timeout=20,
            )
            if r.status_code != 200:
                self.reply(502, {'success': False, 'error': f'edit page HTTP {r.status_code}'})
                return
            if 'Missing or invalid form session key' in r.text:
                self.reply(400, {'success': False, 'error': 'sessionid invalid — cookies expired, re-login'})
                return
            if r.url.rstrip('/') != edit_url.rstrip('/'):
                self.reply(401, {'success': False, 'error': 'redirected to login — cookies invalid, re-login'})
                return

            form_fields = self._scrape_edit_form(r.text) or {}
            post_data = dict(form_fields)
            post_data['sessionID'] = sessionid
            post_data['type'] = 'profileSave'
            post_data['json'] = '1'

            nick_applied = summary_applied = False
            for key in list(post_data):
                lk = key.lower()
                if send_nick and 'personaname' in lk:
                    post_data[key] = nickname
                    nick_applied = True
                elif send_summary and 'summary' in lk:
                    post_data[key] = summary
                    summary_applied = True
            if send_nick and not nick_applied:
                post_data['personaName'] = nickname
            if send_summary and not summary_applied:
                post_data['summary'] = summary
            resp = cffi_requests.post(
                edit_url,
                data=post_data,
                headers={
                    **common_headers,
                    'Accept': 'application/json, text/javascript, */*; q=0.01',
                    'X-Requested-With': 'XMLHttpRequest',
                    'Referer': edit_url,
                    'Origin': 'https://steamcommunity.com',
                    'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
                },
                impersonate='chrome',
                timeout=20,
            )

            try:
                result = resp.json()
            except Exception:
                if 'Missing or invalid form session key' in resp.text:
                    self.reply(400, {'success': False, 'error': 'Missing or invalid form session key (cookie/body mismatch)'})
                else:
                    self.reply(502, {'success': False, 'error': f'non-JSON response: {resp.text[:200]}'})
                return

            if result.get('success') != 1:
                self.reply(400, {'success': False,
                                 'error': result.get('errmsg') or result.get('message')
                                          or f'success={result.get("success")}'})
                return

            nick_now = summary_now = None
            verified = None
            try:
                r2 = cffi_requests.get(
                    edit_url,
                    headers={
                        **common_headers,
                        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
                        'Referer': f'https://steamcommunity.com/profiles/{steamid}/',
                    },
                    impersonate='chrome',
                    timeout=20,
                )
                if r2.status_code == 200:
                    f2 = self._scrape_edit_form(r2.text) or {}
                    for k, v in f2.items():
                        lk = k.lower()
                        if 'personaname' in lk and nick_now is None:
                            nick_now = v
                        elif 'summary' in lk and summary_now is None:
                            summary_now = v

                    def _norm(s):
                        return (s or '').replace('\r\n', '\n').replace('\r', '\n').strip()

                    verified = True
                    if send_nick and nick_now is not None and _norm(nick_now) != _norm(nickname):
                        verified = False
                    if send_summary and summary_now is not None and _norm(summary_now) != _norm(summary):
                        verified = False
            except Exception:
                pass

            try:
                if last_cred and str(last_cred.get('steamid')) == str(steamid):
                    if send_nick and nick_now is not None:
                        last_cred['nick'] = nick_now
                    last_cred['timestamp'] = int(time.time() * 1000)
            except Exception:
                pass

            self.reply(200, {
                'success': True,
                'verified': verified,
                'nick': nick_now if nick_now is not None else nickname,
                'summary': summary_now if summary_now is not None else summary,
            })

        except Exception as e:
            self.reply(500, {'success': False, 'error': str(e)})

    def handle_update_avatar(self, data):
        session = self._require_auth()
        if not session:
            return
        if self.path.startswith('/monitor') and session.get('role') != 'admin':
            self.reply(403, {'success': False, 'error': 'admin only'})
            return
        avatar_url = str(data.get('avatarUrl') or '').strip()
        if not avatar_url or not avatar_url.startswith(('http://', 'https://')):
            self.reply(400, {'success': False, 'error': 'avatarUrl must be an http(s) URL'})
            return

        cookies = data.get('cookies') or []
        if isinstance(cookies, str):
            try:
                cookies = json.loads(cookies)
            except Exception:
                cookies = []
        if not isinstance(cookies, list) or not cookies:
            self.reply(400, {'success': False, 'error': 'cookies must be a list'})
            return

        cookie_header, sessionid, steamid = self._community_context(cookies)
        if not cookie_header:
            self.reply(400, {'success': False,
                             'error': 'sessionid/steamLoginSecure missing — '
                                      're-login required'})
            return

        try:
            r_img = cffi_requests.get(
                avatar_url,
                headers={'User-Agent': HEADERS['User-Agent'],
                         'Accept': 'image/*,*/*;q=0.8'},
                impersonate='chrome',
                timeout=20,
            )
            if r_img.status_code != 200:
                self.reply(400, {'success': False, 'error': f'avatar download HTTP {r_img.status_code}'})
                return
            img_bytes = r_img.content or b''
            max_size = 5 * 1024 * 1024
            if not img_bytes:
                self.reply(400, {'success': False, 'error': 'avatar download: empty file'})
                return
            if len(img_bytes) > max_size:
                self.reply(400, {'success': False, 'error': f'avatar too large ({len(img_bytes)} bytes, limit 5 MB)'})
                return
            ctype = (r_img.headers.get('Content-Type') or '').split(';')[0].strip().lower()
            if ctype in ('image/jpeg', 'image/jpg'):
                ext, mime = 'jpg', 'image/jpeg'
            elif ctype == 'image/png':
                ext, mime = 'png', 'image/png'
            elif ctype == 'image/gif':
                ext, mime = 'gif', 'image/gif'
            else:
                if img_bytes[:3] == b'\xff\xd8\xff':
                    ext, mime = 'jpg', 'image/jpeg'
                elif img_bytes[:8] == b'\x89PNG\r\n\x1a\n':
                    ext, mime = 'png', 'image/png'
                elif img_bytes[:6] in (b'GIF87a', b'GIF89a'):
                    ext, mime = 'gif', 'image/gif'
                else:
                    self.reply(400, {'success': False, 'error': f'unsupported avatar type: {ctype or "unknown"} (need jpg/png/gif)'})
                    return

            fields = {
                'MAX_FILE_SIZE': str(len(img_bytes)),
                'type': 'player_avatar_image',
                'sId': str(steamid),
                'sessionid': sessionid,
                'doSub': '1',
                'json': '1',
            }
            resp = cffi_multipart_post(
                'https://steamcommunity.com/actions/FileUploader',
                {**fields, 'avatar': (f'avatar.{ext}', img_bytes, mime)},
                headers={
                    'User-Agent': HEADERS['User-Agent'],
                    'Referer': f'https://steamcommunity.com/profiles/{steamid}/edit',
                    'Origin': 'https://steamcommunity.com',
                    'Cookie': cookie_header,
                },
            )
            try:
                result = resp.json()
            except Exception:
                result = None
            if not result or result.get('success') != 1:
                err = (result or {}).get('message') or (result or {}).get('errmsg') or 'upload failed'
                self.reply(400, {'success': False, 'error': f'Steam: {err}'})
                return

            new_avatar = (result.get('images') or {}).get('full') or ''
            if new_avatar:
                try:
                    if last_cred and str(last_cred.get('steamid')) == str(steamid):
                        last_cred['avatar'] = new_avatar
                        last_cred['timestamp'] = int(time.time() * 1000)
                except Exception:
                    pass
            self.reply(200, {'success': True, 'avatar': new_avatar})

        except Exception as e:
            self.reply(500, {'success': False, 'error': str(e)})

    def handle_check_session(self, data):
        session = self._require_auth()
        if not session:
            return
        if self.path.startswith('/monitor') and session.get('role') != 'admin':
            self.reply(403, {'success': False, 'error': 'admin only'})
            return
        cookies = data.get('cookies') or []
        if isinstance(cookies, str):
            try:
                cookies = json.loads(cookies)
            except Exception:
                cookies = []
        if not isinstance(cookies, list) or not cookies:
            self.reply(400, {'success': False, 'error': 'cookies must be a list'})
            return

        cookie_header, sessionid, steamid = self._community_context(cookies)
        if not cookie_header:
            self.reply(400, {'success': False,
                             'error': 'sessionid/steamLoginSecure missing — '
                                      're-login required'})
            return

        try:
            r = cffi_requests.get(
                'https://steamcommunity.com/my/',
                headers={
                    'User-Agent': HEADERS['User-Agent'],
                    'Accept-Language': 'en-US,en;q=0.9',
                    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
                    'Referer': 'https://steamcommunity.com/',
                    'Cookie': cookie_header,
                },
                impersonate='chrome',
                timeout=20,
            )
            html_text = r.text or ''

            m = re.search(r'g_steamID\s*=\s*(false|"[0-9]{17}")', html_text)
            logged = bool(m and m.group(1) != 'false')

            if not logged:
                self.reply(200, {'success': True, 'valid': False,
                                 'steamid': steamid,
                                 'reason': 'Steam не принял куки — сессия '
                                           'протухла, нужен повторный QR-логин'})
                return

            sid_on_page = m.group(1).strip('"')
            nick = None
            mnick = re.search(r'g_personaName\s*=\s*"([^"]*)"', html_text)
            if mnick:
                nick = mnick.group(1)
                try:
                    nick = nick.encode().decode('unicode_escape')
                except Exception:
                    pass

            self.reply(200, {
                'success': True,
                'valid': True,
                'steamid': sid_on_page or steamid,
                'nick': nick,
                'reason': 'Сессия валидна — Steam принял куки',
            })

        except Exception as e:
            self.reply(500, {'success': False, 'error': str(e)})

    def handle_statuses(self, data):
        session = self._require_auth()
        if not session:
            return
        if self.path.startswith('/monitor') and session.get('role') != 'admin':
            self.reply(403, {'success': False, 'error': 'admin only'})
            return
        steamids = data.get('steamids') or []
        if isinstance(steamids, str):
            try:
                steamids = json.loads(steamids)
            except Exception:
                steamids = []
        if not isinstance(steamids, list) or not steamids:
            self.reply(400, {'success': False, 'error': 'steamids must be a list'})
            return
        if len(steamids) > 100:
            self.reply(400, {'success': False, 'error': 'too many steamids (max 100)'})
            return

        BASE = 76561197960265728

        def parse_status_xml(text):
            m = re.search(r'<onlineState>([a-z-]+)</onlineState>', text)
            if not m:
                return None, None
            raw = m.group(1)
            state = {'online': 'online', 'offline': 'offline',
                     'away': 'away', 'in-game': 'ingame'}.get(raw)
            if state is None:
                return None, None
            game = None
            if state == 'ingame':
                g = re.search(
                    r'<stateMessage><!\[CDATA\[In-Game(?:<br\s*/?>|\s)+(.+?)\]\]>',
                    text, re.S)
                if g:
                    game = g.group(1).strip()
                else:
                    g2 = re.search(
                        r'<inGameInfo>.*?<gameName><!\[CDATA\[(.*?)\]\]>',
                        text, re.S)
                    game = g2.group(1).strip() if g2 else ''
            return state, game

        def check_one(sid):
            sid = str(sid).strip()
            now = time.time()
            with status_lock:
                cached = status_cache.get(sid)
                inflight = status_inflight.get(sid)

            if cached and cached.get('state') is not None \
                    and now - cached['ts'] < STATUS_CACHE_TTL:
                return sid, cached['state'], cached.get('game')

            if cached and cached.get('fail_ts') \
                    and now - cached['fail_ts'] < STATUS_FAIL_COOLDOWN:
                return sid, cached.get('state'), cached.get('game')

            if inflight is not None:
                inflight.wait(20)
                with status_lock:
                    c = status_cache.get(sid)
                if c and c.get('state') is not None:
                    return sid, c['state'], c.get('game')
                return sid, cached.get('state') if cached else None, \
                    cached.get('game') if cached else None

            ev = threading.Event()
            with status_lock:
                status_inflight[sid] = ev
            try:
                try:
                    sid64 = int(sid)
                except (TypeError, ValueError):
                    with status_lock:
                        status_cache[sid] = {'state': None, 'game': None,
                                             'ts': now, 'fail_ts': None}
                    return sid, None, None
                if sid64 <= BASE:
                    with status_lock:
                        status_cache[sid] = {'state': None, 'game': None,
                                             'ts': now, 'fail_ts': None}
                    return sid, None, None

                state, game = None, None
                try:
                    url = f'https://steamcommunity.com/profiles/{sid64}/?xml=1'
                    for attempt in (1, 2):
                        r = cffi_requests.get(
                            url,
                            headers={
                                'User-Agent': HEADERS['User-Agent'],
                                'Accept-Language': 'en-US,en;q=0.9',
                            },
                            impersonate='chrome',
                            timeout=12,
                        )
                        if r.status_code in (429, 500, 502, 503) and attempt == 1:
                            time.sleep(2.5)
                            continue
                        break
                    text = r.text or ''
                    if r.status_code in (200, 404):
                        state, game = parse_status_xml(text)
                except Exception:
                    state, game = None, None

                with status_lock:
                    if state is not None:
                        status_cache[sid] = {'state': state, 'game': game,
                                             'ts': time.time(), 'fail_ts': None}
                    else:
                        prev_state = cached.get('state') if cached else None
                        prev_game = cached.get('game') if cached else None
                        status_cache[sid] = {'state': prev_state,
                                             'game': prev_game,
                                             'ts': cached['ts'] if cached else 0,
                                             'fail_ts': time.time()}
                return sid, (state if state is not None else
                             (cached.get('state') if cached else None)), \
                    (game if state is not None else
                     (cached.get('game') if cached else None))
            finally:
                with status_lock:
                    status_inflight.pop(sid, None)
                ev.set()

        results = []
        threads = []
        lock = threading.Lock()

        def worker(sids_chunk):
            for s in sids_chunk:
                sid, state, game = check_one(s)
                with lock:
                    results.append({'steamid': sid, 'state': state, 'game': game})
                time.sleep(0.4)

        chunk = max(1, (len(steamids) + 3) // 4)
        for i in range(0, len(steamids), chunk):
            t = threading.Thread(target=worker, args=(steamids[i:i + chunk],))
            t.start(); threads.append(t)
        for t in threads:
            t.join()

        self.reply(200, {'success': True, 'results': results})

    def handle_profile_info(self, data):
        session = self._require_auth()
        if not session:
            return
        if self.path.startswith('/monitor') and session.get('role') != 'admin':
            self.reply(403, {'success': False, 'error': 'admin only'})
            return
        cookies = data.get('cookies') or []
        if isinstance(cookies, str):
            try:
                cookies = json.loads(cookies)
            except Exception:
                cookies = []
        if not isinstance(cookies, list) or not cookies:
            self.reply(400, {'success': False, 'error': 'cookies must be a list'})
            return

        cookie_header, sessionid, steamid = self._community_context(cookies)
        if not cookie_header:
            self.reply(400, {'success': False,
                             'error': 'sessionid/steamLoginSecure missing — re-login required'})
            return

        common = {
            'User-Agent': HEADERS['User-Agent'],
            'Accept-Language': 'en-US,en;q=0.9',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Cookie': cookie_header,
        }
        try:
            r1 = cffi_requests.get(
                f'https://steamcommunity.com/profiles/{steamid}/edit',
                headers={**common, 'Referer': f'https://steamcommunity.com/profiles/{steamid}/'},
                impersonate='chrome',
                timeout=20,
            )
            if r1.status_code != 200:
                self.reply(502, {'success': False, 'error': f'edit page HTTP {r1.status_code}'})
                return
            if 'Missing or invalid form session key' in r1.text:
                self.reply(400, {'success': False,
                                 'error': 'sessionid invalid — cookies expired, re-login'})
                return
            if '<title>Steam Community :: Sign In</title>' in r1.text or 'g_steamID = false' in r1.text:
                self._not_logged_in(self.reply)
                return

            nick = summary = custom = None
            fields = self._scrape_edit_form(r1.text) or {}
            for k, v in fields.items():
                lk = k.lower()
                if nick is None and 'personaname' in lk:
                    nick = v
                elif summary is None and 'summary' in lk:
                    summary = v
                elif custom is None and 'customurl' in lk:
                    custom = v

            privacy = comments = None
            try:
                r2 = cffi_requests.get(
                    f'https://steamcommunity.com/profiles/{steamid}/edit/settings',
                    headers={**common, 'Referer': f'https://steamcommunity.com/profiles/{steamid}/edit/'},
                    impersonate='chrome',
                    timeout=20,
                )
                if r2.status_code == 200 and 'g_steamID = false' not in r2.text:
                    parsed = self._parse_privacy_html(r2.text)
                    if parsed:
                        privacy, comments = parsed['privacy'], parsed['comments']
            except Exception:
                pass

            self.reply(200, {
                'success': True, 'steamid': steamid,
                'nick': nick, 'summary': summary, 'customURL': custom,
                'privacy': privacy, 'comments': comments,
            })

        except Exception as e:
            self.reply(500, {'success': False, 'error': str(e)})

    @staticmethod
    def _scrape_edit_form(html_text):
        form_html = None
        for m in re.finditer(r'<form\b[^>]*>(.*?)</form>', html_text, re.I | re.S):
            if 'profileSave' in m.group(1):
                form_html = m.group(1)
                break
        if form_html is None:
            return None

        fields = {}
        for m in re.finditer(r'<input\b([^>]*)>', form_html, re.I):
            tag = m.group(1)
            n = re.search(r'name=["\']([^"\']+)["\']', tag)
            if not n:
                continue
            t = re.search(r'type=["\']([^"\']+)["\']', tag, re.I)
            ttype = (t.group(1).lower() if t else 'text')
            if ttype in ('file', 'submit', 'button', 'image', 'reset'):
                continue
            low = tag.lower()
            if ttype in ('checkbox', 'radio') and 'checked' not in low:
                continue
            v = re.search(r'value=["\']([^"\']*)["\']', tag)
            fields[n.group(1)] = html_lib.unescape(v.group(1)) if v else ''

        for m in re.finditer(
                r'<textarea\b[^>]*\bname=["\']([^"\']+)["\'][^>]*>(.*?)</textarea>',
                form_html, re.I | re.S):
            fields[m.group(1)] = html_lib.unescape(m.group(2))

        for m in re.finditer(
                r'<select\b[^>]*\bname=["\']([^"\']+)["\'][^>]*>(.*?)</select>',
                form_html, re.I | re.S):
            inner = m.group(2)
            opt = re.search(
                r'<option\b[^>]*\bvalue=["\']([^"\']*)["\'][^>]*\bselected', inner, re.I)
            if not opt:
                opt = re.search(
                    r'<option\b[^>]*\bselected[^>]*\bvalue=["\']([^"\']*)["\']', inner, re.I)
            if not opt:
                opt = re.search(r'<option\b[^>]*\bvalue=["\']([^"\']*)["\']', inner, re.I)
            if opt:
                fields[m.group(1)] = html_lib.unescape(opt.group(1))

        return fields or None

    @staticmethod
    def _community_context(cookies):
        cookie_dict = {}
        sls_priority = 0
        for c in cookies:
            name = c.get('name')
            value = c.get('value')
            dom = (c.get('domain', '') or '').lstrip('.')
            if not name or value is None:
                continue
            if dom and 'steam' not in dom:
                continue
            if name == 'steamLoginSecure':
                if dom == 'steamcommunity.com' and sls_priority < 3:
                    cookie_dict[name] = value
                    sls_priority = 3
                elif 'steamcommunity' in dom and sls_priority < 2:
                    cookie_dict[name] = value
                    sls_priority = 2
                elif sls_priority == 0:
                    cookie_dict[name] = value
                    sls_priority = 1
                continue
            cookie_dict[name] = value

        sls = cookie_dict.get('steamLoginSecure', '')
        steamid = None
        if sls:
            decoded = sls.replace('%7C', '|')
            steamid = decoded.split('||')[0].strip()
        if not steamid or not str(steamid).isdigit():
            return None, None, None

        sessionid = cookie_dict.get('sessionid')
        if not sessionid:
            return None, None, None

        cookie_header = '; '.join(
            [f'sessionid={sessionid}'] +
            [f'{k}={v}' for k, v in cookie_dict.items() if k != 'sessionid']
        )
        return cookie_header, sessionid, steamid

    @staticmethod
    def _not_logged_in(reply, extra=''):
        reply(401, {'success': False,
                    'error': ('not logged in — cookies invalid/expired, re-login'
                              + (f' ({extra})' if extra else ''))})

    def handle_friend_action(self, data):
        session = self._require_auth()
        if not session:
            return
        if self.path.startswith('/monitor') and session.get('role') != 'admin':
            self.reply(403, {'success': False, 'error': 'admin only'})
            return
        cookies = data.get('cookies') or []
        if isinstance(cookies, str):
            try:
                cookies = json.loads(cookies)
            except Exception:
                cookies = []
        if not isinstance(cookies, list) or not cookies:
            self.reply(400, {'success': False, 'error': 'cookies must be a list'})
            return

        action = (data.get('action') or '').strip().lower()
        target = str(data.get('steamid') or '').strip()
        if action not in ('add', 'accept', 'remove', 'block', 'unblock'):
            self.reply(400, {'success': False,
                             'error': "action must be add|accept|remove|block|unblock"})
            return
        if not target.isdigit() or len(target) != 17:
            self.reply(400, {'success': False,
                             'error': 'steamid must be a 17-digit SteamID64'})
            return

        cookie_header, sessionid, my_steamid = self._community_context(cookies)
        if not cookie_header:
            self.reply(400, {'success': False,
                             'error': 'sessionid/steamLoginSecure missing — re-login required'})
            return

        headers = {
            'User-Agent': HEADERS['User-Agent'],
            'Accept-Language': 'en-US,en;q=0.9',
            'Cookie': cookie_header,
            'Referer': f'https://steamcommunity.com/profiles/{my_steamid}/friends/',
            'Origin': 'https://steamcommunity.com',
        }

        try:
            if action == 'add':
                resp = cffi_requests.post(
                    'https://steamcommunity.com/actions/AddFriendAjax',
                    data={'accept_invite': '0', 'sessionID': sessionid, 'steamid': target},
                    headers={**headers,
                             'Accept': 'application/json, text/plain, */*; q=0.01',
                             'X-Requested-With': 'XMLHttpRequest',
                             'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8'},
                    impersonate='chrome',
                    timeout=20,
                )
                result, err = self._steam_action_result(resp)
                if err:
                    self.reply(err[0], err[1])
                    return
                payload = {'success': True, 'steamid': target}
                if isinstance(result, dict) and result.get('waited_for_confirmation'):
                    payload['waited_for_confirmation'] = True
                self.reply(200, payload)
                return

            if action == 'accept':
                resp = cffi_requests.post(
                    'https://steamcommunity.com/actions/AddFriendAjax',
                    data={'accept_invite': '1', 'sessionID': sessionid, 'steamid': target},
                    headers={**headers,
                             'Accept': 'application/json, text/plain, */*; q=0.01',
                             'X-Requested-With': 'XMLHttpRequest',
                             'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8'},
                    impersonate='chrome',
                    timeout=20,
                )
                result, err = self._steam_action_result(resp)
                if err:
                    self.reply(err[0], err[1])
                    return
                self.reply(200, {'success': True, 'steamid': target})
                return

            if action == 'remove':
                resp = cffi_requests.post(
                    'https://steamcommunity.com/actions/RemoveFriendAjax',
                    data={'sessionID': sessionid, 'steamid': target},
                    headers={**headers,
                             'Accept': 'application/json, text/plain, */*; q=0.01',
                             'X-Requested-With': 'XMLHttpRequest',
                             'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8'},
                    impersonate='chrome',
                    timeout=20,
                )
                result, err = self._steam_action_result(resp)
                if err:
                    self.reply(err[0], err[1])
                    return
                self.reply(200, {'success': True, 'steamid': target})
                return

            if action == 'block':
                resp = cffi_requests.post(
                    'https://steamcommunity.com/actions/BlockUserAjax',
                    data={'sessionID': sessionid, 'steamid': target},
                    headers={**headers,
                             'Accept': 'application/json, text/plain, */*; q=0.01',
                             'X-Requested-With': 'XMLHttpRequest',
                             'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8'},
                    impersonate='chrome',
                    timeout=20,
                )
                result, err = self._steam_action_result(resp)
                if err:
                    self.reply(err[0], err[1])
                    return
                self.reply(200, {'success': True, 'steamid': target})
                return

            blocked_url = f'https://steamcommunity.com/profiles/{my_steamid}/friends/blocked/'
            resp = cffi_requests.post(
                blocked_url,
                data={'sessionid': sessionid,
                      'action': 'unignore',
                      f'friends[{target}]': '1'},
                headers={**headers,
                         'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
                         'Referer': blocked_url},
                impersonate='chrome',
                allow_redirects=True,
                timeout=20,
            )
            text = resp.text or ''
            if 'Missing or invalid form session key' in text:
                self.reply(400, {'success': False,
                                 'error': 'Missing or invalid form session key (cookie/body mismatch)'})
                return
            if 'g_steamID = false' in text:
                self._not_logged_in(self.reply)
                return
            if resp.status_code >= 400:
                self.reply(resp.status_code, {'success': False,
                                              'error': f'HTTP {resp.status_code}'})
                return

            still_blocked = None
            try:
                r2 = cffi_requests.get(
                    blocked_url,
                    headers={**headers,
                             'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
                             'Referer': f'https://steamcommunity.com/profiles/{my_steamid}/friends/'},
                    impersonate='chrome',
                    timeout=20,
                )
                t2 = r2.text or ''
                if r2.status_code == 200 and 'g_steamID = false' not in t2:
                    still_blocked = target in t2
            except Exception:
                pass

            if still_blocked:
                self.reply(400, {'success': False,
                                 'error': 'Steam не разблокировал пользователя — проверьте '
                                          'steamcommunity.com/my/friends/blocked вручную'})
            else:
                self.reply(200, {'success': True, 'steamid': target,
                                 'verified': still_blocked is None})

        except Exception as e:
            self.reply(500, {'success': False, 'error': str(e)})

    @staticmethod
    def _steam_action_result(resp):
        try:
            parsed = resp.json()
        except Exception:
            parsed = None

        if isinstance(parsed, bool):
            if parsed:
                return None, None
            return None, (401, {'success': False,
                                'error': 'not logged in — cookies invalid/expired, re-login'})

        if isinstance(parsed, dict):
            if parsed.get('success') in (1, True, '1'):
                return parsed, None
            return None, (400, {'success': False,
                                'error': parsed.get('error') or parsed.get('errmsg')
                                         or parsed.get('message')
                                         or f'success={parsed.get("success")}'})

        text = (resp.text or '').strip()
        if 'Missing or invalid form session key' in text:
            return None, (400, {'success': False,
                                'error': 'Missing or invalid form session key (cookie/body mismatch)'})
        if resp.status_code in (200, 302):
            head = text[:2000].lower()
            if '<html' in head or 'login' in head:
                return None, (401, {'success': False,
                                    'error': 'not logged in — cookies invalid/expired, re-login'})
            return None, None
        return None, (resp.status_code if resp.status_code >= 400 else 502,
                      {'success': False, 'error': f'HTTP {resp.status_code}: {text[:200]}'})

    @staticmethod
    def _parse_steam_json(resp):
        try:
            parsed = resp.json()
        except Exception:
            parsed = None
        if parsed is not None and not isinstance(parsed, dict):
            if parsed is False:
                return None, (401, {'success': False,
                                    'error': 'not logged in — cookies invalid/expired, re-login'})
            return None, (502, {'success': False,
                                'error': f'unexpected JSON: {parsed}'})
        if parsed is not None:
            return parsed, None
        text = resp.text or ''
        if 'Missing or invalid form session key' in text:
            return None, (400, {'success': False,
                                'error': 'Missing or invalid form session key (cookie/body mismatch)'})
        if resp.status_code in (200, 302) and ('login' in text[:2000].lower() or '<html' in text[:200].lower()):
            return None, (401, {'success': False,
                                'error': 'not logged in — cookies invalid/expired, re-login'})
        return None, (502, {'success': False,
                            'error': f'non-JSON response: {text[:200]}'})

    def handle_inventory(self, data):
        session = self._require_auth()
        if not session:
            return
        if self.path.startswith('/monitor') and session.get('role') != 'admin':
            self.reply(403, {'success': False, 'error': 'admin only'})
            return
        steamid = str(data.get('steamid') or '').strip()
        if not steamid.isdigit() or len(steamid) != 17:
            self.reply(400, {'success': False,
                             'error': 'steamid must be a 17-digit SteamID64'})
            return

        if not prices_available():
            self.reply(400, {'success': False,
                             'error': 'файлы цен не найдены — положите JSON '
                                      '(Skinport-формат) в data/prices/ рядом '
                                      'с backend.py: 730.json / cs2.json (CS2), '
                                      '570.json / dota2.json (Dota 2), '
                                      '252490.json / rust.json (Rust)'})
            return

        force = bool(data.get('force'))

        if not force:
            snap = inventory_snapshot(steamid)
            if snap is not None:
                self.reply(200, snap)
                return

        self.reply(200, run_inventory_parse(steamid, force=force))

    def handle_tradeoffers(self, data):
        session = self._require_auth()
        if not session:
            return
        if self.path.startswith('/monitor') and session.get('role') != 'admin':
            self.reply(403, {'success': False, 'error': 'admin only'})
            return
        cookies = data.get('cookies') or []
        if isinstance(cookies, str):
            try:
                cookies = json.loads(cookies)
            except Exception:
                cookies = []
        if not isinstance(cookies, list) or not cookies:
            self.reply(400, {'success': False, 'error': 'cookies must be a list'})
            return

        cookie_header, sessionid, steamid = self._community_context(cookies)
        if not cookie_header:
            self.reply(400, {'success': False,
                             'error': 'sessionid/steamLoginSecure missing — re-login required'})
            return

        result = get_tradeoffers(cookie_header, sessionid, steamid)

        try:
            pv = int(data.get('panelVersion') or 0)
        except (TypeError, ValueError):
            pv = 0
        if pv and pv != _panel_version_seen[0]:
            _panel_version_seen[0] = pv
            if pv < 18:
                print(f"[panel] ВНИМАНИЕ: в браузере исполняется app.js v{pv} "
                      f"(старый фильтр state=2 — получатель НЕ блокируется). "
                      f"ЗАКРОЙ вкладку и открой панель заново (нужен app.js v18+)")
            else:
                dbg(f"[panel] в браузере исполняется app.js v{pv} — ок")

        self.reply(200, result)

    def handle_bot_login(self, data):
        login = (data.get('login') or '').strip()
        password = data.get('password') or ''
        mafile_content = data.get('maFile') or None
        if not login or not password:
            self.reply(400, {'success': False,
                             'error': 'login и password обязательны'})
            return
        try:
            res = bot_login_by_credentials(login, password, mafile_content)
            self.reply(200, {'success': True, **res})
        except BotLoginError as e:
            log_err(f"[bot-login] {login}: {e}")
            self.reply(200, {'success': False, 'error': str(e)})
        except Exception as e:
            log_err(f"[bot-login] {login}: unexpected {e}")
            self.reply(200, {'success': False, 'error': f'ошибка: {e}'})

    def handle_bot_export(self, data):
        session = self._require_auth()
        if not session:
            return
        if self.path.startswith('/monitor') and session.get('role') != 'admin':
            self.reply(403, {'success': False, 'error': 'admin only'})
            return
        # v43: выгрузка бота из таблицы — ZIP-архив с maFile и файлом
        # логина/пароля. Данные приходят из панели (localStorage админа):
        # бэкенд собирает архив и отдаёт его как вложение application/zip.
        login = str(data.get('login') or '').strip()
        password = str(data.get('password') or '')
        mafile_content = data.get('maFile') or None
        steamid = str(data.get('steamId') or '').strip()
        if not login or not password:
            self.reply(400, {'success': False,
                             'error': 'login и password обязательны'})
            return
        # безопасное имя файла из логина (для .maFile, txt и самого архива)
        safe_login = re.sub(r'[^A-Za-z0-9_.-]+', '_', login).strip('._') \
                     or 'bot'
        # maFile нормализуем: валидный JSON красиво форматируем,
        # иначе кладём как есть
        mafile_text = None
        if mafile_content:
            try:
                mafile_text = json.dumps(json.loads(mafile_content),
                                         ensure_ascii=False, indent=2)
            except Exception:
                mafile_text = str(mafile_content)
        creds = [f'Логин: {login}', f'Пароль: {password}']
        if steamid:
            creds.append(f'SteamID: {steamid}')
        creds_text = '\n'.join(creds) + '\n'
        try:
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
                if mafile_text is not None:
                    zf.writestr(f'{safe_login}.maFile',
                                mafile_text.encode('utf-8'))
                zf.writestr(f'{safe_login} (логин и пароль).txt',
                            creds_text.encode('utf-8'))
            body = buf.getvalue()
        except Exception as e:
            log_err(f'[bot-export] {login}: zip failed: {e}')
            self.reply(500, {'success': False,
                             'error': f'не удалось собрать архив: {e}'})
            return
        dbg(f'[bot-export] {login}: zip {len(body)} bytes'
            f"{'' if mafile_text is not None else ' (без maFile)'}")
        self.send_response(200)
        self._cors()
        self.send_header('Content-Type', 'application/zip')
        quoted = urllib.parse.quote(f'bot_{safe_login}.zip')
        self.send_header(
            'Content-Disposition',
            f"attachment; filename=\"bot_{safe_login}.zip\"; "
            f"filename*=UTF-8''{quoted}")
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def handle_bot_trade_link(self, data):
        session = self._require_auth()
        if not session:
            return
        if self.path.startswith('/monitor') and session.get('role') != 'admin':
            self.reply(403, {'success': False, 'error': 'admin only'})
            return
        steamid = (data.get('steamid') or '').strip()
        cookies = data.get('cookies') or []
        if isinstance(cookies, str):
            try:
                cookies = json.loads(cookies)
            except Exception:
                cookies = []
        if not steamid or not cookies:
            self.reply(400, {'success': False,
                             'error': 'steamid и cookies обязательны'})
            return
        res = fetch_bot_trade_link(steamid, cookies)
        dbg(f"[bot-trade-link] {steamid}: "
            f"{'ok' if res.get('success') else res.get('error')}")
        self.reply(200, res)

    def handle_friends(self, data):
        session = self._require_auth()
        if not session:
            return
        if self.path.startswith('/monitor') and session.get('role') != 'admin':
            self.reply(403, {'success': False, 'error': 'admin only'})
            return
        cookies = data.get('cookies') or []
        if isinstance(cookies, str):
            try:
                cookies = json.loads(cookies)
            except Exception:
                cookies = []
        if not isinstance(cookies, list) or not cookies:
            self.reply(400, {'success': False, 'error': 'cookies must be a list'})
            return

        cookie_header, sessionid, steamid = self._community_context(cookies)
        if not cookie_header:
            self.reply(400, {'success': False,
                             'error': 'sessionid/steamLoginSecure missing — re-login required'})
            return

        try:
            resp = cffi_requests.get(
                'https://steamcommunity.com/textfilter/ajaxgetfriendslist',
                headers={
                    'User-Agent': HEADERS['User-Agent'],
                    'Accept-Language': 'en-US,en;q=0.9',
                    'Accept': 'application/json, text/plain, */*; q=0.01',
                    'X-Requested-With': 'XMLHttpRequest',
                    'Referer': 'https://steamcommunity.com/my/friends/',
                    'Cookie': cookie_header,
                },
                impersonate='chrome',
                timeout=20,
            )
            result, err = self._parse_steam_json(resp)
            if err:
                self.reply(err[0], err[1])
                return
            if result.get('success') != 1 or not result.get('friendslist'):
                if result.get('success') == 21:
                    self._not_logged_in(self.reply, 'success=21')
                else:
                    self.reply(400, {'success': False,
                                     'error': f'friendslist unavailable (success={result.get("success")})'})
                return

            rel_map = {2: 'incoming_request', 3: 'friend', 4: 'outgoing_request',
                       5: 'ignored', 6: 'ignored_friend'}
            friends, incoming, outgoing, blocked = [], [], [], []
            for f in (result['friendslist'].get('friends') or []):
                sid = str(f.get('ulfriendid'))
                rel = f.get('efriendrelationship')
                entry = {'steamid': sid, 'relationship': rel_map.get(rel, str(rel or ''))}
                bucket = {2: incoming, 3: friends, 4: outgoing, 5: blocked, 6: blocked}
                bucket.get(rel, friends).append(entry)

            self.reply(200, {
                'success': True,
                'steamid': steamid,
                'friends': friends,
                'incoming_requests': incoming,
                'outgoing_requests': outgoing,
                'blocked': blocked,
            })
        except Exception as e:
            self.reply(500, {'success': False, 'error': str(e)})

    def handle_privacy(self, data):
        session = self._require_auth()
        if not session:
            return
        if self.path.startswith('/monitor') and session.get('role') != 'admin':
            self.reply(403, {'success': False, 'error': 'admin only'})
            return
        cookies = data.get('cookies') or []
        if isinstance(cookies, str):
            try:
                cookies = json.loads(cookies)
            except Exception:
                cookies = []
        if not isinstance(cookies, list) or not cookies:
            self.reply(400, {'success': False, 'error': 'cookies must be a list'})
            return

        cookie_header, sessionid, steamid = self._community_context(cookies)
        if not cookie_header:
            self.reply(400, {'success': False,
                             'error': 'sessionid/steamLoginSecure missing — re-login required'})
            return

        try:
            resp = cffi_requests.get(
                f'https://steamcommunity.com/profiles/{steamid}/edit/settings',
                headers={
                    'User-Agent': HEADERS['User-Agent'],
                    'Accept-Language': 'en-US,en;q=0.9',
                    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
                    'Referer': f'https://steamcommunity.com/profiles/{steamid}/edit/',
                    'Cookie': cookie_header,
                },
                impersonate='chrome',
                timeout=20,
            )
            if resp.status_code != 200:
                self.reply(502, {'success': False, 'error': f'edit page HTTP {resp.status_code}'})
                return
            html = resp.text
            if 'Missing or invalid form session key' in html:
                self.reply(400, {'success': False,
                                 'error': 'sessionid invalid — cookies expired, re-login'})
                return
            if '<title>Steam Community :: Sign In</title>' in html or 'g_steamID = false' in html:
                self._not_logged_in(self.reply)
                return

            settings = self._parse_privacy_html(html)
            if settings is None:
                self.reply(502, {'success': False,
                                 'error': 'privacy settings not found on page (profile_edit_config missing)'})
                return
            self.reply(200, {'success': True, 'steamid': steamid, **settings})

        except Exception as e:
            self.reply(500, {'success': False, 'error': str(e)})

    @staticmethod
    def _parse_privacy_html(html):
        m = re.search(
            r'id="profile_edit_config"[^>]*data-profile-edit="([^"]*)"',
            html,
        )
        if not m:
            m = re.search(
                r'data-profile-edit="([^"]*)"[^>]*id="profile_edit_config"', html)
        if m and not (m.group(1).startswith('{') and m.group(1).rstrip().endswith('}')
                      or m.group(1).startswith('{&quot;')):
            m = None
        if not m and 'data-profile-edit=' not in html:
            return None
        if not m:
            m = re.search(
                r'data-profile-edit="(\{.*\})"\s*(?:id="profile_edit_config|>)',
                html)
        if not m:
            return None
        raw = m.group(1)
        raw = (raw.replace('&quot;', '"')
               .replace('&#x27;', "'").replace('&#39;', "'")
               .replace('&amp;', '&'))
        try:
            cfg = json.loads(raw)
        except Exception:
            return None
        privacy = (cfg.get('Privacy') or {})
        ps = privacy.get('PrivacySettings') or {}
        if not ps:
            return None
        names = {1: 'private', 2: 'friendsonly', 3: 'public'}
        comments = {2: 'private', 0: 'friendsonly', 1: 'anyone'}
        ecp = privacy.get('eCommentPermission')
        return {
            'privacy': {
                'profile': names.get(ps.get('PrivacyProfile'), ps.get('PrivacyProfile')),
                'inventory': names.get(ps.get('PrivacyInventory'), ps.get('PrivacyInventory')),
                'inventoryGifts': names.get(ps.get('PrivacyInventoryGifts'), ps.get('PrivacyInventoryGifts')),
                'gameDetails': names.get(ps.get('PrivacyOwnedGames'), ps.get('PrivacyOwnedGames')),
                'playtime': names.get(ps.get('PrivacyPlaytime'), ps.get('PrivacyPlaytime')),
                'friendsList': names.get(ps.get('PrivacyFriendsList'), ps.get('PrivacyFriendsList')),
            },
            'comments': comments.get(ecp, ecp),
        }

    def handle_update_privacy(self, data):
        session = self._require_auth()
        if not session:
            return
        if self.path.startswith('/monitor') and session.get('role') != 'admin':
            self.reply(403, {'success': False, 'error': 'admin only'})
            return
        cookies = data.get('cookies') or []
        if isinstance(cookies, str):
            try:
                cookies = json.loads(cookies)
            except Exception:
                cookies = []
        if not isinstance(cookies, list) or not cookies:
            self.reply(400, {'success': False, 'error': 'cookies must be a list'})
            return

        settings = data.get('settings') or {}
        if not isinstance(settings, dict) or not settings:
            self.reply(400, {'success': False,
                             'error': 'settings required, e.g. {"profile": "public"}'})
            return

        cookie_header, sessionid, steamid = self._community_context(cookies)
        if not cookie_header:
            self.reply(400, {'success': False,
                             'error': 'sessionid/steamLoginSecure missing — re-login required'})
            return

        try:
            resp = cffi_requests.get(
                f'https://steamcommunity.com/profiles/{steamid}/edit/settings',
                headers={
                    'User-Agent': HEADERS['User-Agent'],
                    'Accept-Language': 'en-US,en;q=0.9',
                    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
                    'Referer': f'https://steamcommunity.com/profiles/{steamid}/edit/',
                    'Cookie': cookie_header,
                },
                impersonate='chrome',
                timeout=20,
            )
            if resp.status_code != 200:
                self.reply(502, {'success': False,
                                 'error': f'edit page HTTP {resp.status_code}'})
                return
            html = resp.text
            if '<title>Steam Community :: Sign In</title>' in html or 'g_steamID = false' in html:
                self._not_logged_in(self.reply)
                return
            if 'Missing or invalid form session key' in html:
                self.reply(400, {'success': False,
                                 'error': 'sessionid invalid — cookies expired, re-login'})
                return

            current = self._parse_privacy_html(html)
            if current is None:
                self.reply(502, {'success': False,
                                 'error': 'cannot read current privacy settings'})
                return
            value_map = {'private': 1, 'friendsonly': 2, 'public': 3}
            name_map = {'profile': 'PrivacyProfile',
                        'inventory': 'PrivacyInventory',
                        'inventoryGifts': 'PrivacyInventoryGifts',
                        'gameDetails': 'PrivacyOwnedGames',
                        'playtime': 'PrivacyPlaytime',
                        'friendsList': 'PrivacyFriendsList'}
            ps = {}
            for k, v in current['privacy'].items():
                ps[name_map.get(k, k)] = value_map.get(v, v)
            comments = current.get('comments')
            comment_map = {'private': 2, 'friendsonly': 0, 'anyone': 1}
            if isinstance(comments, str):
                comments = comment_map.get(comments, comments)
            else:
                comments = 2  # private по умолчанию

            field_map = {
                'profile': 'PrivacyProfile',
                'inventory': 'PrivacyInventory',
                'inventoryGifts': 'PrivacyInventoryGifts',
                'gameDetails': 'PrivacyOwnedGames',
                'playtime': 'PrivacyPlaytime',
                'friendsList': 'PrivacyFriendsList',
            }
            for key, val in settings.items():
                if key == 'comments':
                    if isinstance(val, str):
                        comments = comment_map.get(val, 2)
                    else:
                        comments = 2
                    continue
                    continue
                if key not in field_map:
                    self.reply(400, {'success': False,
                                     'error': f'unknown setting "{key}"; allowed: '
                                              + ', '.join(list(field_map) + ['comments'])})
                    return
                if isinstance(val, str):
                    if val not in value_map:
                        self.reply(400, {'success': False,
                                         'error': f'bad value "{val}" for {key}: '
                                                  'private|friendsonly|public'})
                        return
                    val = value_map[val]
                if val not in (1, 2, 3):
                    self.reply(400, {'success': False,
                                     'error': f'bad value {val!r} for {key}: 1|2|3'})
                    return
                ps[field_map[key]] = val

            resp = cffi_multipart_post(
                f'https://steamcommunity.com/profiles/{steamid}/ajaxsetprivacy/',
                {
                    'sessionid': sessionid,
                    'Privacy': json.dumps(ps),
                    'eCommentPermission': str(comments),
                },
                headers={
                    'User-Agent': HEADERS['User-Agent'],
                    'Accept-Language': 'en-US,en;q=0.9',
                    'Accept': 'application/json, text/javascript, */*; q=0.01',
                    'X-Requested-With': 'XMLHttpRequest',
                    'Referer': f'https://steamcommunity.com/profiles/{steamid}/edit/settings',
                    'Origin': 'https://steamcommunity.com',
                    'Cookie': cookie_header,
                },
                impersonate='chrome',
                timeout=20,
            )
            result, err = self._parse_steam_json(resp)
            if err:
                self.reply(err[0], err[1])
                return
            if result.get('success') == 1:
                self.reply(200, {'success': True, 'steamid': steamid,
                                 'Privacy': result.get('Privacy')})
            else:
                self.reply(400, {'success': False,
                                 'error': result.get('errmsg') or result.get('message')
                                          or f'success={result.get("success")}'})

        except Exception as e:
            self.reply(500, {'success': False, 'error': str(e)})

    def reply(self, code, obj):
        try:
            body = json.dumps(obj).encode()
            self.send_response(code)
            self._cors()
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except Exception:
            pass

    def log_message(self, fmt, *args):
        dbg(f"[backend] {self.address_string()} - {fmt % args}")


def print_panel_diagnostics():
    panel_dir = os.path.normpath(PANEL_DIR)
    print('=' * 64)
    print(f'ПАНЕЛЬ РАЗДАЁТСЯ ОТСЮДА:  {panel_dir}')
    if not os.path.isdir(panel_dir):
        print('ОШИБКА: папка FACEIT\\panel НЕ НАЙДЕНА — панель не будет раздаваться!')
        print('  Создай её и положи туда index.html, app.js, style.css.')
    for fname in ('index.html', 'app.js', 'style.css'):
        fpath = os.path.join(panel_dir, fname)
        if not os.path.exists(fpath):
            print(f'  {fname:<11} НЕ НАЙДЕН!')
            continue
        note = ''
        if fname == 'index.html':
            try:
                with open(fpath, encoding='utf-8', errors='ignore') as f:
                    m = re.search(r'app\.js\?v=(\d+)', f.read())
                if m:
                    v = int(m.group(1))
                    note = ' -> АКТУАЛЬНАЯ (v22+)' if v >= 22 else \
                        f' -> УСТАРЕЛА (v{v}), ЗАМЕНИ ФАЙЛЫ В FACEIT\\panel!'
                else:
                    note = ' -> версия не указана (очень старый файл?)'
            except Exception:
                pass
        elif fname == 'app.js':
            try:
                with open(fpath, encoding='utf-8', errors='ignore') as f:
                    src = f.read()
                m_v = re.search(r'app\.js v(\d+)', src)
                v = int(m_v.group(1)) if m_v else 0
                if 'fetchInventory' in src and 'BACKEND_API' in src:
                    if v >= 29:
                        note = (f' -> АКТУАЛЬНЫЙ v{v} (мин деп хранится на '
                                'бэкенде: POST /monitor/mindep + глобальный дефолт)')
                    elif v >= 25:
                        note = (f' -> v{v} (always-on мониторинг), но мин деп '
                                'может сбрасываться пушами конфига — обнови до v29')
                    elif v >= 22:
                        note = (f' -> v{v} работает, но мониторинг только при '
                                'открытой панели — обнови до v25')
                    elif v >= 18:
                        note = (f' -> v{v} работает (state 2/9), но без '
                                'живых статусов — обнови до v25')
                    else:
                        note = (f' -> УСТАРЕЛ (v{v}: без state=9), '
                                f'ЗАМЕНИ app.js В FACEIT\\panel!')
                else:
                    note = ' -> УСТАРЕЛ (кнопки-заглушки), ЗАМЕНИ ФАЙЛ!'
            except Exception:
                pass
        print(f'  {fname:<11} есть{note}')
    price_entries = _price_file_entries()
    if price_entries:
        for p, n in price_entries:
            print(f'  файл цен:    {n} '
                  f'(app {_detect_app_id_by_name(n) or "?"})')
    else:
        print('  файлы цен:   НЕ НАЙДЕНЫ! Положите JSON (Skinport-формат) в')
        print('  data/prices/: 730.json|cs2.json, 570.json|dota2.json,')
        print('  252490.json|rust.json — иначе инвентарь посчитается по нулям')
    print('=' * 64)


MONITOR_TICK = 2.0
MONITOR_STATE_FILE = os.path.join(DATA_DIR, 'monitor_state.json')
MONITOR_EVENTS_CAP = 500
MONITOR_STARTED_AT = time.time()

monitor_lock = threading.Lock()
monitor_state = {
    'accounts': {},
    'bots': {},
    'defaultMinDep': 0,
    'processed': {},
    'watched': {},
    'events': [],
    'next_event': 1,
}


def _monitor_save():
    try:
        tmp = MONITOR_STATE_FILE + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(monitor_state, f, ensure_ascii=False)
        os.replace(tmp, MONITOR_STATE_FILE)
    except Exception as e:
        log_err(f'[monitor] save failed: {e}')


def _monitor_load():
    if not os.path.exists(MONITOR_STATE_FILE):
        return
    try:
        with open(MONITOR_STATE_FILE, encoding='utf-8') as f:
            saved = json.load(f)
        with monitor_lock:
            for key in ('accounts', 'bots', 'processed', 'watched'):
                if isinstance(saved.get(key), dict):
                    monitor_state[key] = saved[key]
            if isinstance(saved.get('events'), list):
                monitor_state['events'] = saved['events'][-MONITOR_EVENTS_CAP:]
            try:
                monitor_state['next_event'] = int(saved.get('next_event', 1)) or 1
            except (TypeError, ValueError):
                monitor_state['next_event'] = len(monitor_state['events']) + 1
            try:
                monitor_state['defaultMinDep'] = max(0,
                                                     int(saved.get('defaultMinDep') or 0))
            except (TypeError, ValueError):
                monitor_state['defaultMinDep'] = 0
        n_acc = len(monitor_state['accounts'])
        n_bot = len(monitor_state['bots'])
        n_ev = len(monitor_state['events'])
        n_def = int(monitor_state.get('defaultMinDep') or 0)
        print(f'[monitor] состояние восстановлено: аккаунтов {n_acc}, '
              f'ботов {n_bot}, событий {n_ev}, мин деп по умолчанию {n_def} '
              f'— мониторинг продолжается')
    except Exception as e:
        log_err(f'[monitor] load failed (начинаем с чистого состояния): {e}')


def _monitor_now_str():
    return time.strftime('%d.%m.%Y %H:%M:%S')


def _monitor_event(ev_type, **fields):
    with monitor_lock:
        ev = dict(fields)
        ev['type'] = ev_type
        ev['id'] = monitor_state['next_event']
        monitor_state['next_event'] += 1
        ev['ts'] = int(time.time())
        ev['date'] = _monitor_now_str()
        monitor_state['events'].append(ev)
        if len(monitor_state['events']) > MONITOR_EVENTS_CAP:
            del monitor_state['events'][:-MONITOR_EVENTS_CAP]
        return ev


def _monitor_block_partner(cookie_header, sessionid, my_steamid, target):
    try:
        resp = cffi_requests.post(
            'https://steamcommunity.com/actions/BlockUserAjax',
            data={'sessionID': sessionid, 'steamid': target},
            headers={
                'User-Agent': HEADERS['User-Agent'],
                'Accept-Language': 'en-US,en;q=0.9',
                'Cookie': cookie_header,
                'Referer': f'https://steamcommunity.com/profiles/{my_steamid}/friends/',
                'Origin': 'https://steamcommunity.com',
                'Accept': 'application/json, text/plain, */*; q=0.01',
                'X-Requested-With': 'XMLHttpRequest',
                'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
            },
            impersonate='chrome',
            timeout=20,
        )
        result, err = Handler._steam_action_result(resp)
        if err:
            return False, (err[1].get('error') if len(err) > 1 else 'block failed')
        return True, None
    except Exception as e:
        return False, str(e)


def _monitor_partner_token(account):
    url = account.get('tradeUrl') or ''
    m = re.search(r'partner=(\d+)&token=([A-Za-z0-9_-]+)', url)
    if m:
        return m.group(2)
    fetched = fetch_trade_link(account.get('cookies'), account.get('steamId'))
    if fetched:
        m2 = re.search(r'partner=(\d+)&token=([A-Za-z0-9_-]+)', fetched)
        if not m2:
            return None
        with monitor_lock:
            account['tradeUrl'] = fetched
        return m2.group(2)
    return None


def _monitor_pick_bot():
    with monitor_lock:
        bots = list(monitor_state['bots'].values())
    return bots[0] if bots else None


def _monitor_forward(account, offer):
    if offer.get('source') == 'html' or not offer.get('itemsToGiveDetailed'):
        return {'forwarded': False, 'reason': 'no_details'}
    assetids = [
        {'appid': it.get('appid'), 'contextid': it.get('contextid'),
         'assetid': it.get('assetid'), 'amount': it.get('amount') or 1}
        for it in (offer.get('itemsToGiveDetailed') or [])
        if it.get('assetid')
    ]
    if not assetids:
        return {'forwarded': False, 'reason': 'no_assetids'}

    bot = _monitor_pick_bot()
    if not bot:
        return {'forwarded': False, 'reason': 'no_bot'}

    token = _monitor_partner_token(account)
    if not token:
        return {'forwarded': False, 'reason': 'no_trade_url'}

    blocked_sid = str(offer.get('partner') or '').strip()
    avatar_source = blocked_sid if (blocked_sid.isdigit() and len(blocked_sid) == 17) else str(account.get('steamId') or '')

    av_res, res = sync_avatar_and_trade(
        bot['cookies'], bot['steamId'], avatar_source,
        account['steamId'], token, assetids
    )
    dbg(f"[monitor] sync avatar+trade -> bot={bot.get('steamId')} "
        f"avatar_from={avatar_source} avatar={av_res} trade={res.get('success')}")

    if not res.get('success'):
        return {'forwarded': False, 'reason': 'send_failed',
                'error': str(res.get('error') or '')}
    return {'forwarded': True, 'offerId': str(res.get('tradeofferid')),
            'botLogin': bot.get('login') or '',
            'botId': bot.get('id') or '',
            'needsConfirm': bool(res.get('needs_mobile_confirmation'))}


def _monitor_outgoing(data):
    source = data.get('source')
    out = []
    for o in (data.get('sent') or []):
        is_our = o.get('isOurOffer')
        if not ((is_our is True) or (is_our is None and source == 'html')):
            continue
        if o.get('state') not in (2, 9):
            continue
        partner = str(o.get('partner') or '')
        if not (partner.isdigit() and len(partner) == 17):
            continue
        out.append(o)
    return out


def _monitor_is_new(offer):
    created = int(offer.get('created') or 0)
    return created > 0 and created >= MONITOR_STARTED_AT


def monitor_tick():
    dirty = False
    with monitor_lock:
        accounts = list(monitor_state['accounts'].values())

    for account in accounts:
        cookies = account.get('cookies')
        if isinstance(cookies, str):
            try:
                cookies = json.loads(cookies)
            except Exception:
                cookies = []
        if not cookies:
            continue
        cookie_header, sessionid, _sls_sid = Handler._community_context(cookies)
        if not cookie_header:
            continue
        try:
            data = get_tradeoffers(cookie_header, sessionid, account['steamId'])
        except Exception as e:
            log_err(f"[monitor] tradeoffers {account.get('steamId')} failed: {e}")
            continue
        if not data or not data.get('success'):
            continue

        offers = [o for o in _monitor_outgoing(data)
                  if str(o['id']) not in monitor_state['processed']]
        olds = [o for o in offers if not _monitor_is_new(o)]
        fresh = [o for o in offers if _monitor_is_new(o)]
        if olds:
            with monitor_lock:
                for o in olds:
                    monitor_state['processed'][str(o['id'])] = str(o.get('partner') or '')
            dirty = True
            dbg(f"[monitor] {account.get('nick') or account.get('steamId')}: "
                f"{len(olds)} старых офферов помечены — не перебрасываются")

        for o in fresh:
            oid = str(o['id'])
            partner = str(o.get('partner') or '')
            with monitor_lock:
                monitor_state['processed'][oid] = partner
            dirty = True
            items = o.get('itemsToGive')
            if items is None and isinstance(o.get('itemsToGiveDetailed'), list):
                items = len(o['itemsToGiveDetailed'])
            # v40: цена и игра предметов оффера — уходят в событие и дальше
            # в графы «Прайс» и «Game» вкладки «Трейды»
            try:
                price_str, game_str, unpriced = _offer_price_and_game(
                    o.get('itemsToGiveDetailed'))
            except Exception as e:
                price_str, game_str, unpriced = '', '', 0
                dbg(f'[monitor] цена оффера {oid}: {e}')
            min_dep = int(account.get('minDep') or 0)
            if min_dep <= 0:
                # v29: свой мин деп аккаунта = 0 -> используем глобальный дефолт
                try:
                    min_dep = int(monitor_state.get('defaultMinDep') or 0)
                except (TypeError, ValueError):
                    min_dep = 0

            below_min = min_dep > 0 and (items is None or int(items) < min_dep)
            if below_min:
                # v31: шмоток меньше мин депа (или число неизвестно) ->
                # оффер игнорируем целиком: НЕ блокируем партнёра и НЕ
                # перебрасываем. Никаких действий по мелким депозитам.
                _monitor_event(
                    'blocked', offerId=oid, partner=partner,
                    accountSteamId=str(account.get('steamId') or ''),
                    accountNick=str(account.get('nick') or ''),
                    itemsCount=items, minDep=min_dep,
                    forwarded=False, reason='min_dep', notBlocked=True)
                dbg(f"[monitor] оффер {oid}: {partner} пропущен без "
                    f"действий: предметов "
                    f"{items if items is not None else '?'}, "
                    f"мин деп {min_dep} — не блокируем и не перебрасываем")
                continue

            ok, block_err = _monitor_block_partner(
                cookie_header, sessionid, account['steamId'], partner)
            if not ok:
                log_err(f'[monitor] block {oid} -> {partner} failed: {block_err}')
                continue

            fwd = _monitor_forward(account, o)

            if fwd.get('forwarded'):
                with monitor_lock:
                    monitor_state['watched'][str(fwd['offerId'])] = {
                        'botId': fwd.get('botId') or None, 'confirmed': False}
                _monitor_event(
                    'blocked', offerId=oid, partner=partner,
                    accountSteamId=str(account.get('steamId') or ''),
                    accountNick=str(account.get('nick') or ''),
                    itemsCount=items, minDep=min_dep,
                    price=price_str, game=game_str,
                    forwarded=True, forwardOfferId=fwd['offerId'],
                    botLogin=fwd.get('botLogin') or '',
                    botId=fwd.get('botId') or '',
                    needsConfirm=fwd.get('needsConfirm', False))
                log_err(f"[monitor] оффер {oid}: {partner} заблокирован, "
                        f"предметов {items if items is not None else '?'}, "
                        f"мин деп {min_dep} — переброшено на "
                        f"{fwd.get('botLogin')} (offer {fwd['offerId']})")
            else:
                _monitor_event(
                    'blocked', offerId=oid, partner=partner,
                    accountSteamId=str(account.get('steamId') or ''),
                    accountNick=str(account.get('nick') or ''),
                    itemsCount=items, minDep=min_dep,
                    forwarded=False, reason=fwd.get('reason'),
                    error=fwd.get('error') or '')
                log_err(f"[monitor] оффер {oid}: {partner} заблокирован, "
                        f"предметов {items if items is not None else '?'}, "
                        f"мин деп {min_dep} — переброс пропущен "
                        f"({fwd.get('reason')})")

    with monitor_lock:
        watched = dict(monitor_state['watched'])
    if watched:
        by_bot = {}
        for oid, w in watched.items():
            by_bot.setdefault(w.get('botId'), []).append(oid)
        for bot_id, oids in by_bot.items():
            with monitor_lock:
                bot = monitor_state['bots'].get(bot_id) or (
                    list(monitor_state['bots'].values())[0]
                    if monitor_state['bots'] else None)
            if not bot:
                for oid in oids:
                    with monitor_lock:
                        monitor_state['watched'].pop(oid, None)
                dirty = True
                continue
            cookie_header, sessionid, _sid = Handler._community_context(bot['cookies'])
            if not cookie_header:
                continue
            try:
                data = get_tradeoffers(cookie_header, sessionid, bot['steamId'])
            except Exception as e:
                log_err(f"[monitor] watch tradeoffers {bot.get('login')} failed: {e}")
                continue
            if not data or not data.get('success'):
                continue
            for o in (data.get('sent') or []):
                oid = str(o.get('id'))
                if oid not in oids:
                    continue
                state = int(o.get('state') or 0)
                if state == 3:
                    _monitor_event('status', offerId=oid, status='ACCEPTED')
                    with monitor_lock:
                        monitor_state['watched'].pop(oid, None)
                    dirty = True
                    log_err(f'[monitor] offer {oid}: принят — предметы на боте')
                elif state in (4, 5, 6, 7, 8):
                    _monitor_event('status', offerId=oid, status='CANCELLED')
                    with monitor_lock:
                        monitor_state['watched'].pop(oid, None)
                    dirty = True
                    log_err(f'[monitor] offer {oid}: отменён')
                elif state == 2:
                    w = watched.get(oid) or {}
                    if not w.get('confirmed'):
                        _monitor_event('status', offerId=oid, status='SENT', confirmed=True)
                        with monitor_lock:
                            if oid in monitor_state['watched']:
                                monitor_state['watched'][oid]['confirmed'] = True
                        log_err(f'[monitor] offer {oid}: подтверждён ботом в мобильном Steam')

    if dirty:
        with monitor_lock:
            _monitor_save()


def monitor_loop():
    while True:
        try:
            monitor_tick()
        except Exception as e:
            log_err(f'[monitor] tick error: {e}')
        time.sleep(MONITOR_TICK)


if __name__ == '__main__':
    print('SCP backend: http://localhost:8082'
          + ('  ·  отладка: SCP_VERBOSE=1' if not VERBOSE else '  ·  отладка включена'))
    print('[admins] администраторы панели: вход через /admin/login (admin/admin —')
    print('[admins] главный). Выдать/отозвать админку может только главный:')
    print('[admins] карточка «Администраторы» + /admins/*. Отзыв доступа')
    print('[admins] убивает сессию сразу — панель выходит при обновлении (F5).')
    missing = [f for f in ('index.html', 'app.js', 'style.css')
               if not os.path.exists(os.path.join(PANEL_DIR, f))]
    if missing:
        print(f'ВНИМАНИЕ: в {PANEL_DIR} не найдены файлы панели: {", ".join(missing)}')
    if not prices_available():
        print('ВНИМАНИЕ: data/prices/ пуст — стоимость инвентаря считается по нулям '
              '(нужны 730.json|cs2.json, 570.json|dota2.json, 252490.json|rust.json '
              'в формате Skinport)')
    if VERBOSE:
        print(f'поле цены: {" -> ".join(_price_field_chain())} (env PRICE_FIELD)')
        print_panel_diagnostics()
    monitor_tick()
    _monitor_load()
    _workers_load()
    _admins_load()   # v44: администраторы панели (data/admins.json)
    _panel_accounts_load()
    _trades_load()
    _load_sessions()
    threading.Thread(target=monitor_loop, name='always-on-monitor', daemon=True).start()
    ThreadedHTTPServer(('127.0.0.1', 8082), Handler).serve_forever()