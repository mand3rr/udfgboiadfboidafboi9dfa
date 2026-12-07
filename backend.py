# -*- coding: utf-8 -*-
"""
backend.py — исправленная версия на базе оригинала пользователя.

ЛОКАЛЬНЫЙ API СОВМЕСТИМ: прежние роуты, форматы запросов/ответов, куки-экспорт —
ровно как в исходном файле. Изменены только обращения к Steam:

1) Вместо вызова Node-скрипта get_web_cookies.js (терял часть кук и не
   связывал sessionid с реальной сессией) — тот же флоу на чистом Python,
   один-в-один как в node-steam-session (DoctorMcKay, MIT):
     POST login.steampowered.com/jwt/finalizelogin
          multipart: nonce=<refresh_token>, sessionid=<наш sid>, redir=...
       → JSON {steamID, transfer_info: [{url, params}, ...]}
     POST каждый transfer (multipart: steamID + params) → Set-Cookie
   Куки самого finalize-ответа (steamRefresh_steam) тоже собираются.

2) Причина «Missing or invalid form session key» при смене ника:
   sessionid в Cookie-заголовке обязан совпадать с sessionid в теле формы.
   Раньше sessionid генерировался отдельно от кук. Теперь ЕДИНЫЙ sessionid
   генерируется при finalizelogin, попадает в куки всех доменов и он же
   шлётся в теле POST.

3) НОВЫЕ РОУТЫ (формат форм — 1-в-1 из node-steamcommunity 3.50.3,
   values подтверждены рабочим steam-autoreg):
     POST /friend-action  {cookies, action: add|accept|remove|block|unblock,
                            steamid: <SteamID64 цели>}
     POST /friends        {cookies}            → список друзей/заявок/блока
     POST /privacy        {cookies}            → текущие настройки приватности
     POST /update-privacy {cookies, settings}   → изменить приватность
   Значения приватности: 1=private, 2=friendsonly, 3=public
   (строки-имена тоже принимаются); comments: private/friendsonly/anyone.

Роуты панель вызывает с телом JSON {"cookies": [...экспорт...], ...} —
тот же формат, что уже отправляете в /update-profile.

Зависимости: pip install requests curl_cffi
"""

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
import requests
from curl_cffi import requests as cffi_requests
from http.server import BaseHTTPRequestHandler, HTTPServer

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, 'data')
os.makedirs(DATA_DIR, exist_ok=True)
CREDS_FILE = os.path.join(DATA_DIR, 'creds.txt')

last_cred = {}
qr_sessions = {}

QR_START = 'https://api.steampowered.com/IAuthenticationService/BeginAuthSessionViaQR/v1/?format=json'

HEADERS = {
    'Content-Type': 'application/json',
    'Accept': 'application/json',
    'Origin': 'https://store.steampowered.com',
    'Referer': 'https://store.steampowered.com/',
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
}

FINALIZE_URL = 'https://login.steampowered.com/jwt/finalizelogin'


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


# ---------------------------------------------------------------------------
# Steam: обмен refresh_token → веб-куки (замена get_web_cookies.js).
# Флоу 1-в-1 как node-steam-session LoginSession.getWebCookies().
# ---------------------------------------------------------------------------

def _parse_cookie_string(c):
    """'имя=значение; path=/; domain=.host; secure; httponly' → dict."""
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
    """Замена Node-скрипта get_web_cookies.js — тот же контракт возврата:
    {'sessionid': ..., 'cookies': [{domain,name,path,value,...}, ...], 'steamid': ...}

    ЕДИНЫЙ sessionid: генерируется здесь, идёт в finalizelogin-форму,
    попадает в куки всех доменов (свои sessionid из Set-Cookie отбрасываем) —
    это то, что требовал Steam для form session key.
    """
    sessionid = secrets.token_hex(12)
    try:
        # --- Шаг 1: finalizelogin → transfer_info -----------------------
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

        # Куки самого finalize-ответа (login.steampowered.com: steamRefresh_steam).
        cookie_strings = [
            f'{name}={value}; path=/; domain=login.steampowered.com; secure; httponly'
            for name, value in dict(r.cookies).items()
        ]

        # --- Шаг 2: прогон transfer_info → Set-Cookie --------------------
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
            for attempt in range(5):  # 5 попыток, пауза 0.5с — как node-steam-session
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
                    # FIX: чужие sessionid из transfer-ответов отбрасываем —
                    # Steam привязывает их к своему домену и к JWT; единый
                    # sessionid добавим сами (шаг 3). Чужой sessionid на чужом
                    # домене ломает привязку steamLoginSecure↔sessionid ( McKay:
                    # "Filter out any sessionid cookies we might have").
                    for c in jar:
                        if c.name == 'sessionid':
                            continue
                        # domain куки: если Set-Cookie не задал Domain, cookiejar
                        # помечает хостом — используем его как в get_web_cookies.js.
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

        # --- Шаг 3: ЕДИНЫЙ sessionid на каждый домен ---------------------
        domains = set()
        for c in cookie_strings:
            m = re.search(r'domain=([^;]+)', c)
            if m:
                domains.add(m.group(1).strip().lstrip('.'))
        for d in sorted(domains - {'login.steampowered.com'}):
            cookie_strings.append(f'sessionid={sessionid}; path=/; domain={d}; secure')

        # --- Шаг 4: парсинг в формат исходного кода ----------------------
        out = [_parse_cookie_string(c) for c in cookie_strings]

        print(f"[finalize] Got {len(out)} cookies via Python (READ/WRITE access)")
        return {'sessionid': sessionid, 'cookies': out, 'steamid': steamid}

    except Exception as e:
        print(f"[finalize] failed: {e}")
        return {'sessionid': sessionid, 'cookies': [], 'steamid': steamid}


# Единственная (было три дубля) версия экспорта кук в формат браузера.
# FIX: steamLoginSecure НЕ дублируется на чужие домены — у Steam у каждого
# домена свой JWT (aud: web:store / web:community / web:help / ...), кука с
# чужим aud не работает. Реальные значения уже лежат в cookies на своих
# доменах (их выдаёт transfer-цепочка finalizelogin) — здесь только формат.
def prepare_cookies_for_export(cookies):
    out = []
    exp_date = int(time.time()) + 31536000
    # Дублируем только безопасные куки: sessionid (единый, см. finalize_login),
    # steamCountry (гео-флаг, не авторизационный) и browserid.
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
                print(f"[qr] success steamid={sid} nick={prof.get('nick')} cookies={len(export_cookies)}")
                return
        except Exception as e:
            print(f"[qr] poll error: {e}")


class Handler(BaseHTTPRequestHandler):
    def _cors(self):
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'POST, OPTIONS, GET')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')

    def do_OPTIONS(self):
        self.send_response(200)
        self._cors()
        self.end_headers()

    def serve_file(self, rel_path, ctype):
        path = os.path.join(BASE_DIR, rel_path)
        try:
            with open(path, 'rb') as f:
                data = f.read()
            self.send_response(200)
            self.send_header('Content-Type', ctype)
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except Exception:
            self.reply(404, {'error': f'{rel_path} not found'})

    def do_GET(self):
        path_only = self.path.split('?')[0]

        if path_only in ('/', '/index.html'):
            self.serve_file('../panel/index.html', 'text/html')
            return
        elif path_only == '/app.js':
            self.serve_file('../panel/app.js', 'application/javascript')
            return
        elif path_only == '/style.css':
            self.serve_file('../panel/style.css', 'text/css')
            return
        elif path_only == '/omori.png':
            self.serve_file('../panel/omori.png', 'image/png')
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
                self.reply(200, {'status': 'pending'})
            else:
                self.reply(200, {
                    'status': entry['status'],
                    'steamid': entry.get('steamid'),
                    'nick': entry.get('nick'),
                    'avatar': entry.get('avatar'),
                    'cookies': entry.get('cookies')
                })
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
        elif path_only == '/update-profile':          # FIX: роут, которого не было
            self.handle_update_profile(data)
        elif path_only == '/friend-action':
            self.handle_friend_action(data)
        elif path_only == '/friends':
            self.handle_friends(data)
        elif path_only == '/privacy':
            self.handle_privacy(data)
        elif path_only == '/update-privacy':
            self.handle_update_privacy(data)
        else:
            self.reply(404, {'error': 'not found'})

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

    # FIX: новый обработчик — update профиля Steam.
    # Ключ к багу "Missing or invalid form session key":
    #   Steam требует sessionid И в cookie, И в form-body, плюс валидный steamLoginSecure.
    def handle_update_profile(self, data):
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
        summary = (data.get('summary') or '').strip()

        # Собираем Cookie-словарь. FIX: у Steam у каждого домена СВОЙ
        # steamLoginSecure (aud web:community / web:store / ...), поэтому для
        # редижектора profiles/<id>/edit нужен именно community-токен.
        # Приоритет: точный домен steamcommunity.com > .steamcommunity.com >
        # остальные steam-домены (значения дублей совпадают по sessionid).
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

        # steamLoginSecure = "<steamid64>%7C%7C<jwt>"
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

        # FIX: sessionid первым в Cookie-заголовке и он же — в теле POST.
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
            # 1) GET edit-страницы — проверяем валидность sessionid до POST.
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
                # Steam молча редиректит на login при протухших куках
                self.reply(401, {'success': False, 'error': 'redirected to login — cookies invalid, re-login'})
                return

            # 2) POST. FIX «Ключ сеанса связи неверен или отсутствует»:
            # Steam требует точные имена полей формы — sessionID (D!)
            # и personaName (camelCase), иначе CSRF-проверка срабатывает
            # как success:2 "Missing or invalid form session key".
            # Проверено на живом Steam: persona_name/sessionid -> success:2,
            # personaName/sessionID -> success:1. json:1 не влияет.
            post_data = {
                'sessionID': sessionid,
                'type': 'profileSave',
                'json': '1',
                'personaName': nickname,
                'summary': summary,
            }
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

            # 3) Steam может вернуть HTML при CSRF-фейле — парсим аккуратно.
            try:
                result = resp.json()
            except Exception:
                if 'Missing or invalid form session key' in resp.text:
                    self.reply(400, {'success': False, 'error': 'Missing or invalid form session key (cookie/body mismatch)'})
                else:
                    self.reply(502, {'success': False, 'error': f'non-JSON response: {resp.text[:200]}'})
                return

            if result.get('success') == 1:
                self.reply(200, {'success': True})
            else:
                self.reply(400, {'success': False, 'error': result.get('errmsg') or result.get('message') or 'unknown'})

        except Exception as e:
            self.reply(500, {'success': False, 'error': str(e)})

    # ------------------------------------------------------------------
    # Общий помощник: собрать куки для steamcommunity.com из экспорта.
    # Возвращает (cookie_header, sessionid, steamid) или (None, err...).
    # ------------------------------------------------------------------
    @staticmethod
    def _community_context(cookies):
        """Куки → (Cookie-header, sessionid, steamid64).

        steamLoginSecure = "<steamid64>%7C%7C<jwt>" — steamid извлекаем
        из значения. Для steamcommunity.com обязателен community-токен
        (aud web:community), поэтому приоритет выбора — домен community.
        """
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
                # точный домен steamcommunity.com > .steamcommunity.com > прочие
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

        # sessionid первым в Cookie-заголовке — и он же пойдёт в тело POST.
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

    # ------------------------------------------------------------------
    # POST /friend-action — друзья по SteamID (node-steamcommunity 3.50.3):
    #   add     → POST /actions/AddFriendAjax  {accept_invite:0, sessionID, steamid}
    #   accept  → POST /actions/AddFriendAjax  {accept_invite:1, sessionID, steamid}
    #   remove  → POST /actions/RemoveFriendAjax {sessionID, steamid}
    #   block   → POST /actions/BlockUserAjax   {sessionID, steamid}
    #   unblock → POST /profiles/<мой sid>/friends/blocked/
    #             {action:'unignore', 'friends[<sid>]': 1}
    # ------------------------------------------------------------------
    def handle_friend_action(self, data):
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
                # как node-steamcommunity addFriend: accept_invite=0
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
                result, err = self._parse_steam_json(resp)
                if err:
                    self.reply(err[0], err[1])
                    return
                # AddFriendAjax: success=1, при ожидании подтверждения
                # waited_for_confirmation=1 (лимит друзей) — тоже успех.
                ok = result.get('success') == 1
                payload = {'success': True, 'steamid': target}
                if result.get('waited_for_confirmation'):
                    payload['waited_for_confirmation'] = True
                if ok:
                    self.reply(200, payload)
                else:
                    self.reply(400, {'success': False,
                                     'error': result.get('error') or f'success={result.get("success")}'})
                return

            if action == 'accept':
                # acceptFriendRequest: тот же AddFriendAjax c accept_invite=1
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
                result, err = self._parse_steam_json(resp)
                if err:
                    self.reply(err[0], err[1])
                    return
                # ответ {success:1} без json-ошибок; fail бывает success:2|21
                ok = result.get('success') == 1
                if ok:
                    self.reply(200, {'success': True, 'steamid': target})
                else:
                    self.reply(400, {'success': False,
                                     'error': result.get('error') or f'success={result.get("success")}'})
                return

            if action == 'remove':
                # removeFriend: RemoveFriendAjax, ответ {success:1}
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
                result, err = self._parse_steam_json(resp)
                if err:
                    self.reply(err[0], err[1])
                    return
                ok = result.get('success') == 1
                if ok:
                    self.reply(200, {'success': True, 'steamid': target})
                else:
                    self.reply(400, {'success': False,
                                     'error': result.get('error') or f'success={result.get("success")}'})
                return

            if action == 'block':
                # blockCommunication: BlockUserAjax, ответ {success:1}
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
                result, err = self._parse_steam_json(resp)
                if err:
                    self.reply(err[0], err[1])
                    return
                ok = result.get('success') == 1
                if ok:
                    self.reply(200, {'success': True, 'steamid': target})
                else:
                    self.reply(400, {'success': False,
                                     'error': result.get('error') or f'success={result.get("success")}'})
                return

            # action == 'unblock': POST /profiles/<мой>/friends/blocked/
            # form: {action: 'unignore', 'friends[<target>]': 1}
            # (node-steamcommunity unblockCommunication; ответ — HTML, редирект
            #  на ту же страницу при успехе)
            resp = cffi_requests.post(
                f'https://steamcommunity.com/profiles/{my_steamid}/friends/blocked/',
                data={'action': 'unignore', f'friends[{target}]': '1'},
                headers={**headers,
                         'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
                         'Referer': f'https://steamcommunity.com/profiles/{my_steamid}/friends/blocked/'},
                impersonate='chrome',
                timeout=20,
            )
            if resp.status_code in (200, 302):
                # после unignore Steam возвращает страницу blocked-списка заново;
                # при невалидных куках — молча редиректит на профиль без входа
                if 'Missing or invalid form session key' in resp.text:
                    self.reply(400, {'success': False,
                                     'error': 'Missing or invalid form session key (cookie/body mismatch)'})
                elif 'g_steamID = false' in resp.text:
                    self._not_logged_in(self.reply)
                else:
                    self.reply(200, {'success': True, 'steamid': target})
            else:
                self.reply(resp.status_code, {'success': False,
                                              'error': f'HTTP {resp.status_code}'})

        except Exception as e:
            self.reply(500, {'success': False, 'error': str(e)})

    @staticmethod
    def _parse_steam_json(resp):
        """Ответ Steam (JSON или HTML при редиректе на login) → (dict, None) | (None, (code, obj)).

        ВАЖНО: Steam на action-эндпоинтах при невалидных куках отвечает
        телом `false` (JSON boolean) с HTTP 400 — это «not logged in».
        """
        try:
            parsed = resp.json()
        except Exception:
            parsed = None
        if parsed is not None and not isinstance(parsed, dict):
            # `false`/`true`/число вместо объекта — куки не приняты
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
            # Steam вернул HTML: почти всегда — редирект на логин (куки протухли)
            return None, (401, {'success': False,
                                'error': 'not logged in — cookies invalid/expired, re-login'})
        return None, (502, {'success': False,
                            'error': f'non-JSON response: {text[:200]}'})

    # ------------------------------------------------------------------
    # POST /friends — список друзей/заявок/блоклиста.
    # GET https://steamcommunity.com/textfilter/ajaxgetfriendslist (json).
    # efriendrelationship: 2=RequestRecipient 3=Friend 4=RequestInitiator
    #                       5=Ignored 6=IgnoredFriend (node-steamcommunity enum)
    # ------------------------------------------------------------------
    def handle_friends(self, data):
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
                # success=21 = Not Logged In (куки протухли)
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

    # ------------------------------------------------------------------
    # POST /privacy — текущие настройки приватности профиля.
    # GET /profiles/<sid>/edit/settings → #profile_edit_config
    # с data-profile-edit JSON (node-steamcommunity profileSettings).
    # ------------------------------------------------------------------
    def handle_privacy(self, data):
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
            # редирект на логин при протухших куках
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
        """Извлечь data-profile-edit JSON из #profile_edit_config.

        Формат (node-steamcommunity 3.50.3):
          {"Privacy": {"PrivacySettings": {PrivacyProfile, PrivacyInventory,
           PrivacyInventoryGifts, PrivacyOwnedGames, PrivacyPlaytime,
           PrivacyFriendsList}, "eCommentPermission": <int>}, ...}
        """
        m = re.search(
            r'id="profile_edit_config"[^>]*data-profile-edit="([^"]*)"',
            html,
        )
        if not m:
            # альтернативный порядок атрибутов
            m = re.search(
                r'data-profile-edit="([^"]*)"[^>]*id="profile_edit_config"', html)
        # Валидность: значение должно быть похоже на JSON (либо entity-код).
        # [^"]* обрезается на первой неэнкодированной кавычке — тогда m2
        # вернул бы мусор вроде '{', и нужен fallback ниже.
        if m and not (m.group(1).startswith('{') and m.group(1).rstrip().endswith('}')
                      or m.group(1).startswith('{&quot;')):
            m = None
        if not m and 'data-profile-edit=' not in html:
            return None
        if not m:
            # data-атрибут с НЕэнкодированными кавычками внутри значения:
            # [^"]* обрезается на первой кавычке JSON. Вырезаем всё между
            # data-profile-edit=" и закрывающим " атрибута.
            m = re.search(
                r'data-profile-edit="(\{.*\})"\s*(?:id="profile_edit_config|>)',
                html)
        if not m:
            return None
        raw = m.group(1)
        # HTML-entity-энкодинг внутри data-атрибута: &quot; → "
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

    # ------------------------------------------------------------------
    # POST /update-privacy — изменить приватность.
    # POST /profiles/<sid>/ajaxsetprivacy/ multipart:
    #   sessionid, Privacy: <json-строка>, eCommentPermission
    # (node-steamcommunity profileSettings; steam-autoreg — рабочая форма).
    # settings: {profile: 1|2|3|'private'|'friendsonly'|'public', ...,
    #            comments: 'private'|'friendsonly'|'anyone'|int}
    # ------------------------------------------------------------------
    def handle_update_privacy(self, data):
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

        # 1) читаем ТЕКУЩИЕ настройки — Steam перезаписывает весь блок сразу,
        #    неподанные поля сбрасываются. Поэтому: взять текущие значения,
        #    наложить запрошенные изменения, отправить всё.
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
            # восстанавливаем числовой вид PrivacySettings из строк-имён:
            # имена полей надо вернуть к PrivacyProfile/... (маппинг ниже)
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
            comments = current['comments']
            comment_map = {'private': 2, 'friendsonly': 0, 'anyone': 1}
            comments = comment_map.get(comments, comments)

            # маппинг полей запроса → полей PrivacySettings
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
                    comments = comment_map.get(val, val) if isinstance(val, str) else val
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

            # 2) POST ajaxsetprivacy — multipart (как node-steamcommunity:
            #    "it's multipart because lolvalve")
            files = {
                'sessionid': (None, sessionid),
                'Privacy': (None, json.dumps(ps)),
                'eCommentPermission': (None, str(comments)),
            }
            resp = cffi_requests.post(
                f'https://steamcommunity.com/profiles/{steamid}/ajaxsetprivacy/',
                files=files,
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
                # Steam возвращает обновлённый блок Privacy — отдаём его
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
        print(f"[backend] {self.address_string()} - {fmt % args}")


if __name__ == '__main__':
    print('backend on http://localhost:8082')
    ThreadedHTTPServer(('127.0.0.1', 8082), Handler).serve_forever()
