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
import subprocess
from http.server import BaseHTTPRequestHandler, HTTPServer

import requests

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

# домены, на которые Steam сам дублирует куки (sessionid, steamLoginSecure и др.)
COOKIE_DUPLICATE_DOMAINS = [
    '.steampowered.com', '.steamcommunity.com',
    'steamcommunity.com', 'store.steampowered.com',
    'login.steampowered.com', 'help.steampowered.com',
    'checkout.steampowered.com',
]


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


# ─── единая функция экспорта (убраны 3 дубля) ──────────────────────────────
def prepare_cookies_for_export(cookies):
    out = []
    exp_date = int(time.time()) + 31536000
    seen = set()

    for c in cookies:
        key = (c['name'], c['domain'])
        if key not in seen:
            out.append({
                "domain": c['domain'],
                "expirationDate": exp_date,
                "hostOnly": True,
                "httpOnly": True,
                "name": c['name'],
                "path": c.get('path', '/'),
                "sameSite": "no_restriction",
                "secure": True,
                "session": False,
                "storeId": "0",
                "value": c['value'],
            })
            seen.add(key)

        # эти куки Steam дублирует на все домены — повторяем за ним
        if c['name'] in ('sessionid', 'steamCountry', 'browserid', 'steamLoginSecure'):
            for dom in COOKIE_DUPLICATE_DOMAINS:
                dkey = (c['name'], dom)
                if dkey not in seen:
                    out.append({
                        "domain": dom,
                        "expirationDate": exp_date,
                        "hostOnly": True,
                        "httpOnly": True,
                        "name": c['name'],
                        "path": c.get('path', '/'),
                        "sameSite": "no_restriction",
                        "secure": True,
                        "session": False,
                        "storeId": "0",
                        "value": c['value'],
                    })
                    seen.add(dkey)
    return out


# ─── finalize_login: используем sessionid из Node, а не свой ───────────────
def finalize_login(refresh_token, steamid):
    fallback_sessionid = secrets.token_hex(12)
    try:
        result = subprocess.run(
            ['node', 'get_web_cookies.js', refresh_token],
            capture_output=True, text=True, timeout=20,
            cwd=os.path.dirname(os.path.abspath(__file__))
        )

        if result.returncode != 0:
            print(f"[finalize] node error: {result.stderr}")
            return {'sessionid': fallback_sessionid, 'cookies': [], 'steamid': steamid}

        cookies_array = json.loads(result.stdout)

        out = []
        for c in cookies_array:
            parts = c.split(';')
            name_val = parts[0].split('=', 1)
            name = name_val[0].strip()
            value = name_val[1].strip() if len(name_val) > 1 else ''

            domain = 'steamcommunity.com'
            path = '/'
            for p in parts[1:]:
                p = p.strip()
                if p.lower().startswith('domain='):
                    domain = p[7:]
                    if domain.startswith('.'):
                        domain = domain[1:]
                elif p.lower().startswith('path='):
                    path = p[5:]

            out.append({
                'domain': domain,
                'name': name,
                'path': path,
                'value': value,
                'secure': True,
                'httpOnly': True,
                'sameSite': 'no_restriction',
                'session': False,
            })

        # FIX: sessionid должен быть тем же, к которому привязана сессия на сервере Steam
        node_sessionid = next((c['value'] for c in out if c['name'] == 'sessionid'), None)
        if node_sessionid:
            sessionid = node_sessionid
            print(f"[finalize] sessionid from node: {sessionid[:8]}...")
        else:
            sessionid = fallback_sessionid
            print(f"[finalize] WARNING: node returned no sessionid, using fallback")
            for dom in COOKIE_DUPLICATE_DOMAINS:
                out.append({
                    'domain': dom.lstrip('.'), 'name': 'sessionid', 'path': '/',
                    'value': sessionid, 'secure': True,
                    'httpOnly': True, 'sameSite': 'no_restriction', 'session': False,
                })

        print(f"[finalize] Got {len(out)} cookies via Node.js")
        return {'sessionid': sessionid, 'cookies': out, 'steamid': steamid}

    except Exception as e:
        print(f"[finalize] node failed: {e}")
        return {'sessionid': fallback_sessionid, 'cookies': [], 'steamid': steamid}


# ─── главный фикс: эндпоинт обновления профиля ─────────────────────────────
def steam_update_profile(cookies, nickname, summary):
    """
    Шлёт POST на /profiles/{steamid}/edit с корректным sessionid,
    совпадающим с кукой. Возвращает dict {success, error, raw}.
    """
    if not isinstance(cookies, list) or not cookies:
        return {'success': False, 'error': 'no cookies provided'}

    # Схлопываем куки по имени, приоритет — steamcommunity.com
    merged = {}
    for c in cookies:
        if not isinstance(c, dict):
            continue
        name = c.get('name')
        if not name:
            continue
        if name not in merged or 'steamcommunity' in c.get('domain', ''):
            merged[name] = c.get('value', '')

    sessionid = merged.get('sessionid')
    if not sessionid:
        return {'success': False, 'error': 'sessionid missing in cookies'}

    steam_login_secure = merged.get('steamLoginSecure', '')
    if '||' not in steam_login_secure:
        return {'success': False, 'error': 'steamLoginSecure missing or malformed'}
    steamid = steam_login_secure.split('||')[0]
    if not steamid.isdigit():
        return {'success': False, 'error': 'could not extract steamid'}

    cookie_header = '; '.join([f"{k}={v}" for k, v in merged.items()])

    headers = {
        'Cookie': cookie_header,
        'User-Agent': HEADERS['User-Agent'],
        'Accept': 'application/json, text/javascript, */*; q=0.01',
        'Accept-Language': 'en-US,en;q=0.9',
        'Referer': f'https://steamcommunity.com/profiles/{steamid}/edit',
        'Origin': 'https://steamcommunity.com',
        'X-Requested-With': 'XMLHttpRequest',
        'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
    }

    # КРИТИЧЕСКИЙ момент: sessionid в форме === sessionid в куке
    form_data = {
        'sessionid': sessionid,
        'personaName': nickname or '',
        'real_name': '',
        'summary': summary or '',
        'country': '',
        'state': '',
        'city': '',
        'customURL': '',
        'type': '1',
        'json': '1',
    }

    try:
        r = requests.post(
            f'https://steamcommunity.com/profiles/{steamid}/edit',
            data=form_data,
            headers=headers,
            timeout=20,
        )
    except Exception as e:
        return {'success': False, 'error': f'request failed: {e}'}

    print(f"[update-profile] steamid={steamid} status={r.status_code} body={r.text[:200]!r}")

    try:
        result = r.json()
    except Exception:
        return {'success': False, 'error': 'non-json response from steam',
                'status': r.status_code, 'raw': r.text[:300]}

    if result.get('success') in (1, True):
        return {'success': True, 'data': result}

    return {'success': False,
            'error': result.get('error') or result.get('message') or 'unknown',
            'data': result}


def fetch_profile(steamid, cookies=None):
    if not steamid or steamid == '0':
        return {'nick': '', 'avatar': ''}

    headers = {
        'User-Agent': HEADERS['User-Agent'],
        'Accept-Language': 'en-US,en;q=0.9',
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
    max_attempts = 60
    attempt = 0
    while entry.get('status') == 'pending' and attempt < max_attempts:
        time.sleep(entry.get('interval', 5))
        attempt += 1
        try:
            r = requests.post(
                'https://api.steampowered.com/IAuthenticationService/PollAuthSessionStatus/v1/?format=json',
                data={'client_id': key, 'request_id': request_id},
                headers={
                    'Origin': 'https://store.steampowered.com',
                    'Referer': 'https://store.steampowered.com/',
                    'User-Agent': HEADERS['User-Agent'],
                },
                timeout=20,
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
                sessionid = fin.get('sessionid')
                export_cookies = prepare_cookies_for_export(real_cookies)

                prof = fetch_profile(sid, real_cookies)

                entry['status'] = 'ok'
                entry['cookies'] = export_cookies
                entry['steamid'] = sid
                entry['nick'] = prof.get('nick', '')
                entry['avatar'] = prof.get('avatar', '')
                entry['sessionid'] = sessionid

                last_cred = {
                    'type': 'qr',
                    'steamid': sid,
                    'nick': prof.get('nick', ''),
                    'avatar': prof.get('avatar', ''),
                    'cookies': export_cookies,
                    'sessionid': sessionid,
                    'time': datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                    'timestamp': int(time.time() * 1000),
                }
                with open(CREDS_FILE, 'a', encoding='utf-8') as f:
                    f.write(json.dumps(last_cred, ensure_ascii=False) + '\n')
                print(f"[qr] success steamid={sid} sessionid={sessionid[:8]}... cookies={len(export_cookies)}")
                qr_sessions.pop(key, None)
                return
        except Exception as e:
            print(f"[qr] poll error: {e}")

    if entry.get('status') == 'pending':
        entry['status'] = 'timeout'
        print(f"[qr] session {key} timed out")
    qr_sessions.pop(key, None)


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
                    'cookies': entry.get('cookies'),
                    'sessionid': entry.get('sessionid'),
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
        elif path_only == '/update-profile':
            self.handle_update_profile(data)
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
                    'client_count': 1,
                },
                'website_id': 'Community',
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
        if cid in qr_sessions:
            self.reply(409, {'error': 'session already exists'})
            return

        qr_sessions[cid] = {
            'request_id': rid,
            'interval': r.get('interval', 5),
            'status': 'pending',
        }
        threading.Thread(target=poll_qr, args=(cid, rid), daemon=True).start()
        self.reply(200, {
            'client_id': cid,
            'challenge_url': r.get('challenge_url'),
            'interval': r.get('interval', 5),
        })

    def handle_update_profile(self, data):
        cookies = data.get('cookies') or []
        nickname = (data.get('nickname') or '').strip()
        summary = (data.get('summary') or '').strip()

        if not nickname and not summary:
            self.reply(400, {'success': False, 'error': 'nothing to update'})
            return

        result = steam_update_profile(cookies, nickname, summary)
        self.reply(200, result)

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