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
     POST /profile-info   {cookies}            → текущие ник/описание/customURL
                                                + приватность (для mBrowser)
     POST /check-session  {cookies}            → РЕАЛЬНАЯ проверка валидности
                                                сессии: GET steamcommunity.com/my/
                                                с куками аккаунта; живая сессия
                                                → valid:true + текущий ник/steamid,
                                                протухшая → valid:false
     POST /statuses       {steamids: [...]}     → чекер онлайна аккаунтов по
                                                SteamID (без кук): для каждого
                                                GET /profiles/<id>/?xml=1 —
                                                публичный XML профиля Steam.
                                                onlineState: online / offline /
                                                away / in-game; название игры
                                                вырезаем из stateMessage
                                                («In-Game<br/><игра>»). Ответ:
                                                {success, results: [{steamid,
                                                state, game}]} — панель гоняет
                                                это каждые 60 сек для графы
                                                «В сети».
     POST /tradeoffers    {cookies}             → список трейд-офферов аккаунта
                                                (исходящие + входящие) через
                                                Steam Web API IEconService/
                                                GetTradeOffers/v1 БЕЗ API-ключа:
                                                access_token берём из JWT-части
                                                куки steamLoginSecure (тот же
                                                флоу, что node-steam-tradeoffer-
                                                manager McKay: setCookies →
                                                accessToken). Ответ:
                                                {success, steamid, sent: [...],
                                                 received: [...], updatedAt};
                                                каждый оффер: {id, partner,
                                                 state, stateName, isOurOffer,
                                                 created, updated, expires,
                                                 itemsToGive, itemsToReceive}
                                                partner — SteamID64 второй
                                                стороны. state: 2=Active,
                                                3=Accepted, 5=Expired,
                                                6=Canceled, 7=Declined,
                                                9=NeedsConfirmation. Нужен для
                                                монитора исходящих трейдов на
                                                панели (см. app.js,
                                                startTradeMonitors: при первом
                                                появлении аккаунта монитор
                                                опрашивает этот роут каждые
                                                3-5 сек и при обнаружении
                                                активного ИСХОДЯЩЕГО оффера
                                                сразу блокирует получателя
                                                через /friend-action block).
     HTML-fallback /tradeoffers: если API не принял access_token, качаем ДВЕ
     страницы: /id/me/tradeoffers/sent/ (исходящие — только там!) и
     /id/me/tradeoffers/ (входящие); парсинг по якорям id="tradeofferid_<
     цифры>" + SteamID64 партнёра из profiles/<id> / ReportTradeScam('<id>')
     (схема свере­на с рабочим кодом go-steam fetchWebTradeOffersPage).
   Значения приватности: 1=private, 2=friendsonly, 3=public
   (строки-имена тоже принимаются); comments: private/friendsonly/anyone.

Роуты панель вызывает с телом JSON {"cookies": [...экспорт...], ...} —
тот же формат, что уже отправляете в /update-profile.

4) НОВОЕ — ПАРСИНГ ИНВЕНТАРЯ ЧЕРЕЗ LOLZTEAM MARKET API (api.lzt.market):
     POST /inventory {steamid: <SteamID64>, force?: bool, token?: <токен>}
       → стоимость инвентаря CS2 / Dota 2 / Rust в ДОЛЛАРАХ США:
         games: [{game, value, tradableCount, untradableCount,
                  tradableValue, itemCount?, error?}],
         total: {value, tradableCount, untradableCount, tradableValue}
         (value — общая стоимость инвентаря, tradableCount — кол-во
          трейдабл предметов, untradableCount — антрейдабл,
          tradableValue — стоимость трейдабл предметов).
     Панель дёргает роут автоматически, как только аккаунт появился на
     панели (QR-логин → /completed), плюс по кнопке «Обновить цены».
     После успешного QR-логина backend сам «предпрогревает» кэш инвентаря
     в фоне (prewarm_lolz_inventory).
   Токен LOLZTEAM (scope "market", https://lzt.market/account/api):
     приоритет: поле "token" в теле запроса > переменная окружения
     LOLZTEAM_TOKEN > файл data/lolz_token.txt рядом с backend.py.
   Лимит API LOLZ: 20 запросов/мин (3с между запросами) — backend держит
   паузу сам; успешные результаты кэшируются 5 минут, ошибки — 1 минуту.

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
import hmac
import hashlib
import html as html_lib
import requests
from curl_cffi import requests as cffi_requests
from http.server import BaseHTTPRequestHandler, HTTPServer

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
# FIX (раздача панели): панель лежит в <FACEIT>\panel — ПОДПАПКА рядом с
# backend.py (C:\Users\celebrity\Desktop\FACEIT\panel). Раньше путь был
# ..\panel = Desktop\panel (уровнем ВЫШЕ проекта) — оттуда браузер получал
# старые index.html/app.js, которые никто не обновлял. Откат на старую
# папку НЕ предусмотрен: раздаём ТОЛЬКО из FACEIT\panel.
PANEL_DIR = os.path.join(BASE_DIR, 'panel')
DATA_DIR = os.path.join(BASE_DIR, 'data')
os.makedirs(DATA_DIR, exist_ok=True)
CREDS_FILE = os.path.join(DATA_DIR, 'creds.txt')

# ---------------------------------------------------------------------------
# LOLZTEAM Market API (api.lzt.market) — стоимость инвентаря Steam в USD.
# Эндпоинт: GET /steam-value?link={steamid}&app_id={730|570|252490}&currency=usd
#   app_id: 730 = CS2, 570 = Dota 2, 252490 = Rust.
#   Лимит LOLZ: 20 запросов/мин (3с между запросами) — соблюдаем глобально.
# Токен (scope "market", создаётся на https://lzt.market/account/api):
#   поле "token" в теле запроса > env LOLZTEAM_TOKEN > файл data/lolz_token.txt.
# ---------------------------------------------------------------------------
LOLZ_STEAM_VALUE_URL = 'https://api.lzt.market/steam-value'
# FIX («Ошибка инвентаря: HTTP 403 ... nginx»): WAF api.lzt.market режет
# запросы с браузерным User-Agent — в частности, точную строку
# "...Chrome/131.0.0.0 Safari/537.36" (дефолт множества ботов) nginx
# отклоняет ДО приложения и отдаёт HTML «403 Forbidden». Проверено живьём:
# с любым НЕбраузерным UA запрос доходит до API (невалидный токен →
# 401 JSON «Invalid or expired access token»). Поэтому для запросов к LOLZ
# шлём нейтральный небраузерный UA; браузерный UA из HEADERS оставляем
# для Steam-роутов — там он нужен.
LOLZ_USER_AGENT = 'scp-panel/1.0 (steam-inventory-parser; +https://lzt.market)'
LOLZ_TOKEN_FILE = os.path.join(DATA_DIR, 'lolz_token.txt')
LOLZ_CURRENCY = 'usd'          # цены возвращаем в долларах
LOLZ_INV_CACHE_TTL = 300       # сек — кэш успешного парсинга инвентаря
LOLZ_ERROR_CACHE_TTL = 60      # сек — кэш ошибки (приватный инвентарь и т.п.)
LOLZ_MIN_INTERVAL = 3.2        # сек между запросами к LOLZ (лимит 20/мин)
LOLZ_PARSE_WAIT = 150          # сек — сколько ждать уже идущий парсинг
LOLZ_GAMES = [                  # (app_id, название игры на панели)
    ('730', 'CS2'),
    ('570', 'Dota 2'),
    ('252490', 'Rust'),
]

lolz_inv_cache = {}             # steamid -> {'ts', 'result', 'ttl'}
lolz_inv_inflight = {}          # steamid -> threading.Event (парсинг идёт)
lolz_inv_state_lock = threading.Lock()
_lolz_last_call = [0.0]         # время последнего запроса к LOLZ (троттлинг)

# FIX («графа В сети обновляется по настроению»): кэш последних онлайн-
# статусов. Steam периодически душит XML-профили (429/500 — поймано живьём),
# и раньше в эти моменты /statuses отдавал state=null: панель пропускала
# аккаунт, и графа висела со старым значением до следующего цикла — «по
# настроению». Теперь при сбое отдаём ПОСЛЕДНИЙ УСПЕШНО измеренный статус:
# графа всегда заполнена, а заглушённый Steam не добивается повторными
# запросами (FAIL_COOLDOWN). TTL защищает от наложившихся запросов панели:
# свежий успех не перезапрашиваем — два одновременных /statuses получают
# один ответ вместо двух ударов по Steam.
STATUS_CACHE_TTL = 20           # сек — свежий успех не перезапрашиваем
STATUS_FAIL_COOLDOWN = 60       # сек — после сбоя Steam этот sid не дёргаем
status_cache = {}               # steamid64 -> {'state','game','ts','fail_ts'}
status_inflight = {}            # steamid64 -> Event (проверка уже летит)
status_lock = threading.Lock()

# ---------------------------------------------------------------------------
# Трейд-офферы аккаунта — Steam Web API IEconService/GetTradeOffers/v1.
# API-ключ НЕ нужен: вместо него access_token — JWT-часть куки steamLoginSecure
# (флоу node-steam-tradeoffer-manager McKay: setCookies достаёт accessToken из
# steamLoginSecure=7656...%7C%7C<jwt>.split('||')[1] и шлёт его в параметре
# access_token, поле key опускается). Наша панель делает QR-логин → finalize →
# куки с JWT — поэтому этот путь работает без WebAPI-ключа в принципе.
#
# НО: у свежезареганного аккаунта WebAPI-ключа нет вовсе, а access_token от
# web-сессии (aud web:community) IEconService может не принять → тогда
# fallback: GET HTML https://steamcommunity.com/id/me/tradeoffers/ с куками и
# парсинг страницы (исходящие офферы — блок «Sent Offers»/«Мои предложения»).
# ---------------------------------------------------------------------------
TRADEOFFERS_API_URL = ('https://api.steampowered.com/IEconService/'
                       'GetTradeOffers/v1/?format=json')
TRADEOFFERS_HTML_URL = 'https://steamcommunity.com/id/me/tradeoffers/'
TRADEOFFERS_SENT_HTML_URL = 'https://steamcommunity.com/id/me/tradeoffers/sent/'
# Небольшой кэш: панель опрашивает раз в 3-5 сек на каждый аккаунт —
# слишком частые хиты Steam не нужны, 2 сек дедупликации хватает с запасом.
TRADEOFFERS_CACHE_TTL = 2       # сек — кэш ответа API для дедупликации
TRADEOFFERS_STATE_NAMES = {
    1: 'Invalid', 2: 'Active', 3: 'Accepted', 4: 'Countered', 5: 'Expired',
    6: 'Canceled', 7: 'Declined', 8: 'InvalidItems',
    9: 'CreatedNeedsConfirmation', 10: 'CanceledBySecondFactor', 11: 'InEscrow',
}
tradeoffers_cache = {}          # steamid64 -> {'ts','result'}
tradeoffers_lock = threading.Lock()
# panelVersion handshake: последняя версия app.js, замеченная в запросах
# монитора (0 — ещё не видели). Печатаем один раз за запуск.
_panel_version_seen = [0]

last_cred = {}
qr_sessions = {}
# FIX: кэш завершённых QR-сессий. QR-страница порой не останавливает опрос
# /qr/poll после успеха — чтобы qr_sessions не росли бесконечно, терминальный
# статус отдаём ограниченное число раз, запись удаляем, ответ держим тут.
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


# ---------------------------------------------------------------------------
# ЛОГИН БОТОВ по логину/паролю + maFile (Steam Guard Mobile).
# Флоу 1-в-1 как node-steam-session (DoctorMcKay, MIT) startWithCredentials
# для платформы WebBrowser; все форматы проверены живыми запросами к
# api.steampowered.com:
#   GET  IAuthenticationService/GetPasswordRSAPublicKey/v1/?account_name=...
#        → {"response": {publickey_mod(hex), publickey_exp(hex), timestamp}}
#        Пароль шифруется ЧИСТЫМ RSA PKCS#1 v1.5 (jsbn pkcs1pad2 — McKay
#        encryptPassword); AES/OAEP не используется вообще.
#   POST IAuthenticationService/BeginAuthSessionViaCredentials/v1/
#        form: input_protobuf_encoded=<base64 protobuf> — прото ОБЯЗАТЕЛЕН
#        (form-urlencoded JSON-тела Steam rejects: «Please verify that all
#        required parameters are being sent»). Прото-схема
#        CAuthentication_BeginAuthSessionViaCredentials_Request:
#          1 account_name (string)  2 encrypted_password (string)
#          3 encryption_timestamp (uint64)  4 remember_login (bool)
#          6 persistence (enum)     7 website_id (string)
#          8 device_details {1 device_friendly_name, 2 platform_type,
#                            3 os_type, 4 gaming_device_type}
#        eresult — в заголовке x-eresult.
#   POST IAuthenticationService/UpdateAuthSessionWithSteamGuardCode/v1/
#        form-urlencoded {client_id, steamid, code, code_type} (НЕ прото).
#   POST IAuthenticationService/PollAuthSessionStatus/v1/
#        form-urlencoded {client_id, request_id} → JSON {refresh_token, steamid}.
#   POST ITwoFactorService/QueryTime/v1/ (пустая форма) → server_time.
# ---------------------------------------------------------------------------

AUTH_BASE = 'https://api.steampowered.com/IAuthenticationService'
GET_RSA_URL = AUTH_BASE + '/GetPasswordRSAPublicKey/v1/'
BEGIN_URL = AUTH_BASE + '/BeginAuthSessionViaCredentials/v1/'
UPDATE_CODE_URL = AUTH_BASE + '/UpdateAuthSessionWithSteamGuardCode/v1/'
POLL_URL = AUTH_BASE + '/PollAuthSessionStatus/v1/'

_BOT_UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
           '(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36')

_TOTP_CHARS = '23456789BCDFGHJKMNPQRTVWXY'  # 26 симв. (node-steam-totp)

_ERESULT_NAMES = {
    # 5 = и «неверный пароль», и «нет такого аккаунта» (анти-энумерация
    # Steam): проверено живым дифтестом — node-steam-session McKay на
    # несуществующем логине получает InvalidPassword, не AccountNotFound.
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
    """Ошибка логина бота с текстом для показа в панели."""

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
    """TLV-парсер protobuf → список (field_num, wire, value)."""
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
    """Серверное время Steam (TOTP-скью): ITwoFactorService/QueryTime."""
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
    """Код Steam Guard из shared_secret maFile (base64).

    Алгоритм 1-в-1 node-steam-totp (McKay): 8 байт [0..4 нули][uint32BE
    (t/30)], HMAC-SHA1, динамическое усечение (start = mac[19] & 0x0F,
    4 байта & 0x7FFFFFFF), 5 симв. через % 26 по алфавиту 26 символов.
    Проверено кросс-тестом с node-реализацией McKay (совпадение кодов).
    """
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
    """Полный логин бота: RSA+AES пароль → Begin(прото) → TOTP → Poll.

    Возвращает {'steamid', 'cookies', 'refresh_token', 'nick', 'avatar'}
    (cookies уже в export-формате браузера) или бросает BotLoginError.
    Куки-цепочка finalizelogin → transfer_info — уже готовый finalize_login().
    """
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

    # --- Шаг 1: RSA публичный ключ Steam -----------------------------------
    print(f"[bot-login] {login}: шаг 1/6 — запрос RSA-ключа…")
    r = requests.get(GET_RSA_URL, params={'account_name': login},
                     headers={'User-Agent': _BOT_UA}, timeout=15)
    rsa = r.json().get('response', {})
    mod, exp, ts = (rsa.get('publickey_mod'), rsa.get('publickey_exp'),
                    rsa.get('timestamp'))
    if not mod or not exp or not ts:
        raise BotLoginError('Steam не вернул RSA-ключ (проверьте логин)')
    n, e, ts = int(mod, 16), int(exp, 16), int(ts)
    print(f"[bot-login] {login}: шаг 1/6 — RSA-ключ получен "
          f"({n.bit_length()} бит)")

    # --- Шаг 2: шифрование пароля (McKay encryptPassword) -------------------
    # 1-в-1 node-steam-session AuthenticationClient.encryptPassword:
    # RSAKey.encrypt() из jsbn — это PKCS#1 v1.5 (pkcs1pad2):
    #   0x00 0x02 <random non-zero> 0x00 <utf-8 пароль> -> m^e mod n -> base64
    # Никакого AES и OAEP: OAEP+AES-blob Steam'ом дешифруется иначе ->
    # eresult 5 (InvalidPassword) — так и было сломано раньше.
    from cryptography.hazmat.primitives.asymmetric import padding as apad
    from cryptography.hazmat.primitives.asymmetric import rsa as _rsa

    pub = _rsa.RSAPublicNumbers(e, n).public_key()
    encrypted_password = base64.b64encode(
        pub.encrypt(password.encode(), apad.PKCS1v15())).decode()
    print(f"[bot-login] {login}: шаг 2/6 — пароль зашифрован PKCS#1 v1.5")

    # --- Шаг 3: BeginAuthSessionViaCredentials (прото!) ---------------------
    # Номера полей 1-в-1 из официального .proto McKay (protobuf-generated):
    #   2 account_name, 3 encrypted_password, 4 encryption_timestamp,
    #   5 remember_login, 7 persistence, 8 website_id, 9 device_details.
    # device_details McKay WebBrowser: device_friendly_name = User-Agent,
    # platform_type = 2 (WebBrowser); os_type/gaming_device_type НЕ ставятся.
    device = _pbs(1, _BOT_UA) + _pbi(2, 2)
    msg = (_pbs(2, login) + _pbs(3, encrypted_password)
           + _pbi(4, ts) + _pbi(5, 1) + _pbi(7, 1)
           + _pbs(8, 'Community')
           + _pbf(9, 2, _varint(len(device)) + device))
    print(f"[bot-login] {login}: шаг 3/6 — BeginAuthSessionViaCredentials…")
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
    print(f"[bot-login] {login}: шаг 3/6 — eresult={eresult} "
          f"(тело {len(r.content)} байт)")
    if eresult and eresult != 1:
        raise BotLoginError(
            _ERESULT_NAMES.get(eresult) or f'Steam отклонил логин (EResult {eresult})',
            eresult=eresult)
    client_id = None
    request_id = None
    steamid = None
    confirm_types = []
    # Схема ответа McKay: 1 client_id(uint64=varint), 2 request_id(bytes),
    # 4 allowed_confirmations{1 confirmation_type}, 5 steamid(uint64=varint).
    # Парсер с фактическими wire-типами из живых ответов Steam.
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
    print(f"[bot-login] {login}: шаг 3/6 — ок: client_id={client_id} "
          f"steamid={steamid} confirm_types={confirm_types}")

    # --- Шаг 4: Steam Guard DeviceCode → TOTP -------------------------------
    # allowed_confirmations: 2=EmailCode 3=DeviceCode 4=DeviceConfirmation
    #                         5=EmailConfirmation
    if 3 in confirm_types:
        code = generate_steam_totp(shared_secret)
        print(f"[bot-login] {login}: шаг 4/6 — TOTP сгенерирован, "
              f"отправляем Steam Guard код…")
        # McKay шлёт UpdateAuthSessionWithSteamGuardCode как protobuf
        # (input_protobuf_encoded, 1 client_id, 2 steamid(fixed64),
        # 3 code, 4 code_type) — как и BeginAuthSessionViaCredentials.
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
        print(f"[bot-login] {login}: шаг 4/6 — eresult={ures}")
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
        print(f"[bot-login] {login}: шаг 4/6 — Steam Guard не требуется "
              f"(confirm_types={confirm_types})")

    # --- Шаг 5: PollAuthSessionStatus → refresh_token ----------------------
    # Тот же формат, что и работающий QR-флоу poll_qr(): form-urlencoded
    # {client_id, request_id} + ?format=json (request_id — base64).
    print(f"[bot-login] {login}: шаг 5/6 — ждём refresh_token (до 20 c)…")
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
    print(f"[bot-login] {login}: шаг 5/6 — refresh_token получен, "
          f"steamid={steamid}")

    # --- Шаг 6: refresh_token → веб-куки (готовый finalize_login) ----------
    print(f"[bot-login] {login}: шаг 6/6 — finalizelogin → веб-куки…")
    fin = finalize_login(refresh_token, steamid)
    real_cookies = fin.get('cookies', [])
    if not real_cookies:
        raise BotLoginError('finalizelogin не дал кук — попробуйте ещё раз')
    prof = fetch_profile(steamid, real_cookies)
    export_cookies = prepare_cookies_for_export(real_cookies)
    print(f"[bot-login] {login}: steamid={steamid} "
          f"nick={prof.get('nick')!r} cookies={len(export_cookies)}")
    return {
        'steamid': steamid,
        'nick': prof.get('nick', ''),
        'avatar': prof.get('avatar', ''),
        'cookies': export_cookies,
        'refresh_token': refresh_token,
    }


def fetch_bot_trade_link(steamid, cookies):
    """Трейд-ссылка бота: GET /profiles/<id>/tradeoffers/privacy с куками.

    Steam кладёт ссылку на страницу в блоке account_trade_offer_url
    (инпут + copyonly-div): https://steamcommunity.com/tradeoffer/new/
    ?partner=<accountid>&token=<8 симв.>. Без кук страница отдаёт
    «Steam Community :: Error» — куки бота обязательны.
    """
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
    """Куки бота (export-формат) → Cookie-заголовок для steamcommunity.com."""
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


# ---------------------------------------------------------------------------
# LOLZTEAM Market API: стоимость инвентаря Steam (CS2 / Dota 2 / Rust).
# GET https://api.lzt.market/steam-value?link=<steamid64>&app_id=<id>&currency=usd
# Ответ: {data: {items: {"0": {classid, tradable, marketable, image_url,
#          title, price, count, type, market_hash_name}, ...},
#          steam_id, appId, appTitle, totalValue, itemCount,
#          marketableItemCount, currency, ...}}
# ---------------------------------------------------------------------------

def get_lolz_token(override=None):
    """Токен LOLZTEAM (scope "market"):
    тело запроса > переменная окружения LOLZTEAM_TOKEN > data/lolz_token.txt."""
    if override and str(override).strip():
        return str(override).strip()
    env = os.environ.get('LOLZTEAM_TOKEN', '')
    if env.strip():
        return env.strip()
    try:
        with open(LOLZ_TOKEN_FILE, encoding='utf-8') as f:
            t = f.read().strip()
            if t:
                return t
    except Exception:
        pass
    return ''


def lolz_throttle():
    """Выдерживаем паузу между запросами к LOLZ (лимит 20/мин, ~3с)."""
    while True:
        with lolz_inv_state_lock:
            now = time.time()
            wait = _lolz_last_call[0] + LOLZ_MIN_INTERVAL - now
            if wait <= 0:
                _lolz_last_call[0] = now
                return
        time.sleep(max(wait, 0.05))


def lolz_fetch_game(token, steamid, app_id, force=False):
    """GET /steam-value для одной игры (CS2 / Dota 2 / Rust)."""
    params = {'link': str(steamid), 'app_id': app_id, 'currency': LOLZ_CURRENCY}
    if force:
        params['ignore_cache'] = 'true'

    def _err_from(body, r):
        if isinstance(body, dict):
            errs = body.get('errors')
            if isinstance(errs, list) and errs:
                return str(errs[0])
            for k in ('detail', 'error', 'message'):
                if body.get(k):
                    return str(body.get(k))
        snippet = (r.text or '').strip().replace('\r', ' ').replace('\n', ' ')[:200]
        return f'HTTP {r.status_code}' + (f': {snippet}' if snippet else '')

    def _waf_blocked(r):
        """403 с HTML-страницей nginx = запрос срезал WAF (браузерный UA и
        т.п.), а не приложение: у API-ошибок LOLZ тело всегда JSON."""
        return r.status_code == 403 and 'application/json' not in (
            r.headers.get('Content-Type') or '').lower()

    headers = {
        'Authorization': f'Bearer {token}',
        'Accept': 'application/json',
        # FIX: НЕ браузерный UA — WAF api.lzt.market блокирует Chrome-UA
        # (см. комментарий у LOLZ_USER_AGENT).
        'User-Agent': LOLZ_USER_AGENT,
    }

    def _extract(r):
        try:
            return r.json()
        except Exception:
            return None

    last_err = 'lolz api error'
    for attempt in range(3):
        lolz_throttle()
        try:
            r = cffi_requests.get(LOLZ_STEAM_VALUE_URL, params=params,
                                  headers=headers, impersonate='chrome', timeout=30)
            body = _extract(r)
            # FIX: WAF-блок (403 + HTML nginx) — у cffi impersonate=chrome
            # может подменить UA на браузерный даже при своём заголовке.
            # Повторяем теми же заголовками, но БЕЗ impersonate (обычный
            # libcurl-фингерпринт) — такой запрос доходит гарантированно.
            if _waf_blocked(r) and attempt == 0:
                lolz_throttle()
                r = requests.get(LOLZ_STEAM_VALUE_URL, params=params,
                                 headers=headers, timeout=30)
                body = _extract(r)
            # тело не JSON (HTML-заглушка Cloudflare) — повторяем обычным requests
            if body is None:
                lolz_throttle()
                r = requests.get(LOLZ_STEAM_VALUE_URL, params=params,
                                 headers=headers, timeout=30)
                body = _extract(r)

            if r.status_code == 200 and isinstance(body, dict) \
                    and body.get('data') is not None:
                return {'ok': True, 'data': body.get('data') or {}}

            err = _err_from(body, r)
            if r.status_code == 429 and attempt < 2:
                last_err = err + ' (rate limit, retry)'
                time.sleep(3)
                continue
            return {'ok': False, 'error': err}
        except Exception as e:
            last_err = str(e)
            if attempt < 2:
                time.sleep(1)
    return {'ok': False, 'error': last_err}


def lolz_sum_game(data):
    """data одной игры из ответа LOLZ → суммы для панели.

    Считаем по каждому предмету: count — сколько штук, price — цена за штуку,
    tradable — трейдабл предмет или нет. totalValue (общую стоимость игры)
    берём у самой LOLZ, а если её нет — суммируем сами."""
    tradable_count = 0
    untradable_count = 0
    tradable_value = 0.0
    all_value = 0.0
    item_count = 0

    items = data.get('items') or {}
    if isinstance(items, dict):
        iterable = items.values()
    elif isinstance(items, list):
        iterable = items
    else:
        iterable = []
    for it in iterable:
        if not isinstance(it, dict):
            continue
        try:
            cnt = int(it.get('count') or 0)
        except (TypeError, ValueError):
            cnt = 0
        try:
            price = float(it.get('price') or 0)
        except (TypeError, ValueError):
            price = 0.0
        item_count += cnt
        all_value += price * cnt
        if it.get('tradable'):
            tradable_count += cnt
            tradable_value += price * cnt
        else:
            untradable_count += cnt

    value = data.get('totalValue')
    try:
        value = float(value) if value is not None else all_value
    except (TypeError, ValueError):
        value = all_value

    return {
        'value': round(value, 2),
        'itemCount': item_count,
        'tradableCount': tradable_count,
        'untradableCount': untradable_count,
        'tradableValue': round(tradable_value, 2),
    }


def lolz_parse_inventory(steamid, force=False, token_override=None):
    """Парсинг инвентаря (CS2, Dota 2, Rust) через LOLZTEAM для steamid64.

    Возвращает:
      {success, steamid, currency: 'USD',
       games: [{game, appId, value, itemCount, tradableCount,
                untradableCount, tradableValue, error?}],
       total: {value, tradableCount, untradableCount, tradableValue},
       updatedAt}"""
    token = get_lolz_token(token_override)
    if not token:
        return {'success': False,
                'error': 'LOLZTEAM token not found — создайте токен (scope "market") '
                         'на https://lzt.market/account/api и положите его в '
                         'data/lolz_token.txt (или env LOLZTEAM_TOKEN)'}

    games = []
    for app_id, title in LOLZ_GAMES:
        res = lolz_fetch_game(token, steamid, app_id, force=force)
        if not res.get('ok'):
            games.append({
                'game': title,
                'appId': int(app_id),
                'value': 0, 'itemCount': 0,
                'tradableCount': 0, 'untradableCount': 0, 'tradableValue': 0,
                'error': str(res.get('error') or 'lolz api error'),
            })
            continue
        g = lolz_sum_game(res['data'])
        g['game'] = title                      # короткое имя для панели
        g['appTitle'] = res['data'].get('appTitle') or title
        g['appId'] = int(app_id)
        games.append(g)

    total = {
        'value': round(sum(g.get('value', 0) for g in games), 2),
        'tradableCount': sum(g.get('tradableCount', 0) for g in games),
        'untradableCount': sum(g.get('untradableCount', 0) for g in games),
        'tradableValue': round(sum(g.get('tradableValue', 0) for g in games), 2),
    }

    # Все три игры упали (приватный инвентарь? невалидный токен?) — это ошибка
    if games and all(g.get('error') for g in games):
        return {'success': False,
                'error': games[0]['error'],
                'games': games}

    return {
        'success': True,
        'steamid': str(steamid),
        'currency': 'USD',
        'games': games,
        'total': total,
        'updatedAt': int(time.time() * 1000),
    }


def _lolz_cache_store(steamid, result):
    ok = bool(result.get('success'))
    with lolz_inv_state_lock:
        lolz_inv_cache[str(steamid)] = {
            'ts': time.time(),
            'result': result,
            'ttl': LOLZ_INV_CACHE_TTL if ok else LOLZ_ERROR_CACHE_TTL,
        }


def lolz_inventory_snapshot(steamid, max_age=None):
    """Свежий результат из кэша (или None)."""
    key = str(steamid)
    with lolz_inv_state_lock:
        cached = lolz_inv_cache.get(key)
        if not cached:
            return None
        ttl = cached.get('ttl', LOLZ_INV_CACHE_TTL)
        if time.time() - cached['ts'] > (max_age if max_age is not None else ttl):
            return None
        return cached['result']


def run_lolz_parse(steamid, force=False, token_override=None):
    """Парсинг инвентаря с дедупликацией.

    Если этот steamid уже парсится (например, фоновым прогревом после
    QR-логина) — ждём чужой результат вместо второго параллельного
    запроса (лимит LOLZ — 20 запросов в минуту)."""
    key = str(steamid)
    with lolz_inv_state_lock:
        ev = lolz_inv_inflight.get(key)
        owner = ev is None
        if owner:
            ev = threading.Event()
            lolz_inv_inflight[key] = ev
    if not owner:
        if ev.wait(timeout=LOLZ_PARSE_WAIT):
            snap = lolz_inventory_snapshot(key, max_age=10 ** 9)
            if snap is not None:
                return snap
        return {'success': False,
                'error': 'инвентарь парсится слишком долго — попробуйте ещё раз'}
    try:
        result = lolz_parse_inventory(key, force=force,
                                      token_override=token_override)
        _lolz_cache_store(key, result)
        return result
    finally:
        with lolz_inv_state_lock:
            lolz_inv_inflight.pop(key, None)
        ev.set()


def prewarm_lolz_inventory(steamid):
    """Фоновый прогрев: как только QR-логин завершён, парсим инвентарь
    (CS2 / Dota 2 / Rust через LOLZTEAM), чтобы к моменту, когда панель
    заберёт аккаунт из /completed, цены уже были в кэше."""
    try:
        if not steamid or str(steamid) == '0' or not get_lolz_token():
            return
        result = run_lolz_parse(str(steamid))
        if result.get('success'):
            total = result.get('total', {}).get('value', 0)
            print(f"[lolz] prewarmed steamid={steamid} total=${total}")
        else:
            print(f"[lolz] prewarm steamid={steamid}: {result.get('error')}")
    except Exception as e:
        print(f"[lolz] prewarm failed: {e}")


# ---------------------------------------------------------------------------
# Трейд-офферы: IEconService/GetTradeOffers/v1 с access_token из JWT-куки.
# Формат оффера в ответе Steam (см. helpers.createOfferFromData у McKay):
#   tradeofferid, accountid_other (SteamID32-компонент), trade_offer_state,
#   is_our_offer, time_created, time_updated, expiration_time, message,
#   items_to_give / items_to_receive (appid, contextid, assetid, classid...).
# accountid_other → SteamID64 = accountid_other + 76561197960265728
# (SteamID('[U:1:<accountid>]') в McKay-кодах — это ровно та арифметика).
# ---------------------------------------------------------------------------
STEAMID64_OFFSET = 76561197960265728


def _tradeoffer_from_raw(o):
    """Сырой оффер GetTradeOffers → компактный dict для панели."""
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
    }


def _parse_tradeoffers_html(html_text, is_sent):
    """Fallback: HTML страницы tradeoffers → офферы.

    Разметка реальной страницы (сверено с рабочим кодом go-steam
    fetchWebTradeOffersPage): каждый оффер — блок с якорем
    id="tradeofferid_<цифры>"; SteamID64 партнёра в блоке встречается в
    ссылке profiles/<id> и в вызове ReportTradeScam('<id>'). Поля времени и
    статуса в HTML не распарсить — они и не нужны монитору панели:
    исходящие на этой странице показаны активными (state=2).
    """
    offers = []
    seen = set()
    blocks = html_text.split('id="tradeofferid_')
    for block in blocks[1:]:
        # id — это символы до первой кавычки/пробела/скобки
        end = re.search(r'["\s>]', block)
        if not end:
            continue
        offer_id = block[:end.start()]
        if not offer_id.isdigit() or offer_id in seen:
            continue
        seen.add(offer_id)
        # партнёр: profiles/<steamid64> или ReportTradeScam('<steamid64>')
        m_partner = re.search(
            r'(?:profiles/|ReportTradeScam\(\s*[\'"]?)(\d{17})', block)
        partner = m_partner.group(1) if m_partner else ''
        offers.append({
            'id': offer_id,
            'partner': partner,
            'state': 2,               # на этих страницах лежат активные
            'stateName': TRADEOFFERS_STATE_NAMES.get(2, 'Active'),
            'isOurOffer': True if is_sent else None,  # sent-страница — точно наш
            'message': '',
            'created': 0,
            'updated': 0,
            'expires': 0,
            'itemsToGive': None,      # HTML-режим: счёт предметов не распарсен
            'itemsToReceive': None,
            'source': 'html',
        })
    return offers


def get_tradeoffers(cookie_header, sessionid, steamid):
    """Список трейд-офферов аккаунта.

    Основной путь: GET IEconService/GetTradeOffers/v1 c access_token (JWT из
    steamLoginSecure) — без WebAPI-ключа, как steam-tradeoffer-manager.
    Fallback: HTML-страница tradeoffers (если API не принял токен).

    Возвращает dict, как отдаёт роут /tradeoffers (см. докстринг роута).
    """
    key = str(steamid)
    now = time.time()
    with tradeoffers_lock:
        cached = tradeoffers_cache.get(key)
        if cached and now - cached['ts'] < TRADEOFFERS_CACHE_TTL:
            return cached['result']

    # --- access_token из JWT-части steamLoginSecure ------------------------
    # Кука: "<steamid64>%7C%7C<jwt>"; нужен jwt (после декодирования %7C→|).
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

    if access_token:
        params = {
            'get_sent_offers': 1,
            'get_received_offers': 1,
            'get_descriptions': 0,
            'active_only': 0,          # все офферы: и активные, и завершённые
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
                sent = [_tradeoffer_from_raw(o)
                        for o in (resp.get('trade_offers_sent') or [])]
                received = [_tradeoffer_from_raw(o)
                             for o in (resp.get('trade_offers_received') or [])]
            else:
                api_error = f'HTTP {r.status_code}'
        except Exception as e:
            api_error = str(e)
    else:
        api_error = 'steamLoginSecure cookie missing — re-login required'

    # --- fallback: HTML-страницы tradeoffers -------------------------------
    # Порядок как у go-steam: sent/ — исходящие, основная — входящие.
    # ВАЖНО: исходящие лежат ТОЛЬКО на /sent/ — если ходить лишь на основную
    # страницу, монитор никогда не увидит исходящие офферы.
    if api_error and not (sent or received):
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
                return None  # не залогинен / страница не отдалась

            sent_html = _fetch_page(TRADEOFFERS_SENT_HTML_URL)
            if sent_html is not None:
                sent = _parse_tradeoffers_html(sent_html, is_sent=True)
                source = 'html'
                api_error = None
                # входящие — вторым шагом; монитор их не использует, отдаём
                # для полноты ответа (не взялась — не страшно)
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

    # Лог в терминал: каким путём взяли офферы, сколько и в каких состояниях.
    # FIX «sent растёт, а получатель не блокируется»: свежий исходящий оффер
    # со Steam Guard висит в state=9 (ждёт мобильного подтверждения), а не 2 —
    # прежний лог считал только state=2, и было не видно, ПОЧЕМУ монитор
    # молчит. Теперь печатаем и количество по состояниям.
    active_sent = sum(1 for o in sent if o.get('state') == 2)
    confirm_sent = sum(1 for o in sent if o.get('state') == 9)
    state_counts = {}
    for o in sent:
        state_counts[o.get('state')] = state_counts.get(o.get('state'), 0) + 1
    states_str = ','.join(f"{k}:{v}" for k, v in
                          sorted(state_counts.items(), key=lambda kv: -kv[1])) or '-'
    print(f"[tradeoffers] {steamid} source={source} "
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
                print(f"[qr] success steamid={sid} nick={prof.get('nick')} cookies={len(export_cookies)}")
                # ПРЕДПРОГРЕВ ИНВЕНТАРЯ: как только QR-логин завершён, в фоне
                # парсим инвентарь (CS2 / Dota 2 / Rust) через LOLZTEAM — к моменту,
                # когда панель заберёт аккаунт из /completed, цены уже в кэше.
                threading.Thread(target=prewarm_lolz_inventory,
                                 args=(str(sid),), daemon=True).start()
                return
        except Exception as e:
            print(f"[qr] poll error: {e}")


def cffi_multipart_post(url, fields, headers, impersonate='chrome', timeout=20):
    """POST multipart/form-data через curl_cffi (ajaxsetprivacy и т.п.).

    Новые версии curl_cffi НЕ принимают files= и падают с ошибкой
    "files is not supported, use 'multipart'" — им нужен multipart=CurlMime.
    Старые версии, наоборот, не знают multipart= — им подходит files=.
    Поддерживаем оба варианта."""
    try:
        from curl_cffi import CurlMime
        mp = CurlMime()
        for name, value in fields.items():
            mp.addpart(name=name, data=str(value))
        return cffi_requests.post(url, multipart=mp, headers=headers,
                                  impersonate=impersonate, timeout=timeout)
    except (ImportError, TypeError):
        # старая curl_cffi: нет CurlMime / не принят multipart= — files= ещё работает
        files = {k: (None, str(v)) for k, v in fields.items()}
        return cffi_requests.post(url, files=files, headers=headers,
                                  impersonate=impersonate, timeout=timeout)


class Handler(BaseHTTPRequestHandler):
    def _cors(self):
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'POST, OPTIONS, GET')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')

    def do_OPTIONS(self):
        self.send_response(200)
        self._cors()
        self.end_headers()

    def serve_file(self, fname, ctype):
        # FIX: файлы панели берём из PANEL_DIR (= FACEIT\panel)
        path = os.path.join(PANEL_DIR, fname)
        try:
            with open(path, 'rb') as f:
                data = f.read()
            self.send_response(200)
            self.send_header('Content-Type', ctype)
            # FIX: запрет кэширования — браузер не сможет показывать старую
            # версию панели из кэша (index.html/app.js всегда свежие).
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

        if path_only == '/completed':
            # NOTE: last_cred НЕ очищаем после выдачи: панель может быть
            # закрыта в момент QR-логина и заберёт аккаунт при следующем
            # открытии. Отката ника нет, потому что (1) панель с меткой
            # _editedAt не даёт затереть ручные правки, (2) /update-profile
            # синхронизирует last_cred с новым ником (handle_update_profile).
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
                # FIX (бесконечный QR-опрос): после ok/error отдаём результат
                # ещё 10 раз, затем запись удаляем из qr_sessions. Сам ответ
                # продолжаем отдавать из qr_finished — статус не «откатится»
                # в pending, и страница не начнёт цикл заново.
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
        elif path_only == '/bot-login':
            self.handle_bot_login(data)
        elif path_only == '/bot-trade-link':
            self.handle_bot_trade_link(data)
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
        # FIX: старые версии панели шлют описание под ключом bio — принимаем оба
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

            # 2) POST — зеркалим форму браузера (как node-steamcommunity editProfile).
            # FIX «описание не сохраняется»: браузер отправляет ВСЕ поля формы
            # (personaName, summary, customURL, real_name, weblink_1..3,
            # country, state, city). Мы скребём их прямо с edit-страницы (шаг 1)
            # и подменяем только ник/описание — ничего не затирается пустотой
            # и ничего не ломается, даже если Valve переименует поля.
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
            # если форму не удалось распарсить — оба известных варианта имён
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

            # 3) Steam может вернуть HTML при CSRF-фейле — парсим аккуратно.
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

            # 4) Контрольный перечит edit-страницы — что РЕАЛЬНО сохранилось
            # в Steam (защита от «success:1, а по факту ничего не изменилось»).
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

            # FIX (откат ника): синхронизируем last_cred с только что
            # сохранённым ником — иначе опрос /completed ещё долго раздаёт
            # панелям ник, снятый в момент QR-логина, и старое значение
            # затирает новое (актуально и для старых вкладок без _editedAt).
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

    # ------------------------------------------------------------------
    # POST /check-session — РЕАЛЬНАЯ проверка валидности сессии аккаунта
    # (кнопка «Обновить сессию» ↻ в таблице панели).
    #
    # Как проверяем: GET https://steamcommunity.com/my/ с куками аккаунта.
    # Steam редиректит /my/ на профиль владельца сессии; в HTML страницы:
    #   живая сессия   → g_steamID = "7656119..." (и редирект на /profiles/<sid>)
    #   протухшая кука  → g_steamID = false (страница «не авторизован»)
    # Дополнительно из HTML снимаем актуальный ник (persona_name) и steamid —
    # панель обновляет «Статус» записи (VALID/NOT VALID) по этим данным.
    # Тело: {"cookies": [...экспорт кук...]} — тот же формат, что и в
    # /update-profile. Ответ: {success, valid, steamid, nick, reason?}.
    # ------------------------------------------------------------------
    def handle_check_session(self, data):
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

            # g_steamID = "76561..." есть ТОЛЬКО на авторизованной странице;
            # для гостя Steam пишет g_steamID = false.
            m = re.search(r'g_steamID\s*=\s*(false|"[0-9]{17}")', html_text)
            logged = bool(m and m.group(1) != 'false')

            if not logged:
                self.reply(200, {'success': True, 'valid': False,
                                 'steamid': steamid,
                                 'reason': 'Steam не принял куки — сессия '
                                           'протухла, нужен повторный QR-логин'})
                return

            # актуальный steamid из страницы (защита от расхождения куки/аккаунта)
            sid_on_page = m.group(1).strip('"')
            # ник: g_personaName = "..." в шапке страницы
            nick = None
            mnick = re.search(r'g_personaName\s*=\s*"([^"]*)"', html_text)
            if mnick:
                nick = mnick.group(1)
                try:  # unicode-escape вроде \uXXXX Steam пишет в JSON-строках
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

    # ------------------------------------------------------------------
    # POST /statuses — пакетная проверка онлайн-статусов (графа «В сети»).
    # Тело: {"steamids": [...]} — SteamID64 каждого аккаунта.
    # Для каждого: GET https://steamcommunity.com/profiles/<sid64>/?xml=1 —
    # публичный XML профиля (ключ API не нужен, куки не нужны). Там:
    #   <onlineState>online|offline|away|in-game</onlineState>
    #   <stateMessage>In-Game<br/>Counter-Strike 2</stateMessage> — у играющего
    #   в stateMessage сначала «In-Game», затем <br/> и название игры.
    # Ответ: {success, results: [{steamid, state, game}]}.
    # state: 'online' | 'offline' | 'away' | 'ingame' | null (Steam не
    #   ответил — тогда отдаём последний кэш, а не пустоту).
    # game: строка или null.
    # ВАЖНО: 404 = профиль приватный/не существует, но XML всё равно отдаёт
    # onlineState (обычно offline) — поэтому это не ошибка.
    #
    # FIX («обновляется по настроению»): раньше при 429/500/таймауте ответ
    # содержал state=null, фронт пропускал такой аккаунт, и графа зависала
    # на старом статусе до следующего цикла. Теперь:
    #   1) сбой → отдаём последний успешно измеренный статус из кэша;
    #   2) свежий кэш (< TTL) → не дёргаем Steam вообще;
    #   3) sid в cooldown после сбоя → тоже отдаём кэш, Steam не дёргаем;
    #   4) все потоки ДОЖИДАЮТСЯ — ни один аккаунт не «теряется молча».
    # ------------------------------------------------------------------
    def handle_statuses(self, data):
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

        BASE = 76561197960265728  # валидный SteamID64 всегда больше этой базы

        def parse_status_xml(text):
            """XML профиля → (state, game) или (None, None), если не распознано."""
            m = re.search(r'<onlineState>([a-z-]+)</onlineState>', text)
            if not m:
                return None, None
            raw = m.group(1)
            state = {'online': 'online', 'offline': 'offline',
                     'away': 'away', 'in-game': 'ingame'}.get(raw)
            if state is None:
                return None, None  # незнакомое состояние — считаем сбой
            game = None
            if state == 'ingame':
                # <stateMessage>In-Game<br/>Название игры</stateMessage>
                g = re.search(
                    r'<stateMessage><!\[CDATA\[In-Game(?:<br\s*/?>|\s)+(.+?)\]\]>',
                    text, re.S)
                if g:
                    game = g.group(1).strip()
                else:
                    # запасной путь: блок inGameInfo (может отсутствовать,
                    # если игра не из Steam Store)
                    g2 = re.search(
                        r'<inGameInfo>.*?<gameName><!\[CDATA\[(.*?)\]\]>',
                        text, re.S)
                    game = g2.group(1).strip() if g2 else ''
            return state, game

        def check_one(sid):
            """Проверка одного SteamID с кэшем. Возвращает (sid, state, game);
            state=None только если никогда не было успешного измерения."""
            sid = str(sid).strip()
            now = time.time()
            with status_lock:
                cached = status_cache.get(sid)
                inflight = status_inflight.get(sid)

            # 1) Свежий успех в кэше — Steam не дёргаем вовсе (защита от
            # наложившихся запросов панели).
            if cached and cached.get('state') is not None \
                    and now - cached['ts'] < STATUS_CACHE_TTL:
                return sid, cached['state'], cached.get('game')

            # 2) Cooldown после сбоя: Steam только что душил этот профиль —
            # отдаём кэш (если есть) и не бьём по нему повторно.
            if cached and cached.get('fail_ts') \
                    and now - cached['fail_ts'] < STATUS_FAIL_COOLDOWN:
                return sid, cached.get('state'), cached.get('game')

            # 3) Такая же проверка уже летит (наложенный запрос) — ждём её.
            if inflight is not None:
                inflight.wait(20)
                with status_lock:
                    c = status_cache.get(sid)
                if c and c.get('state') is not None:
                    return sid, c['state'], c.get('game')
                return sid, cached.get('state') if cached else None, \
                    cached.get('game') if cached else None

            # 4) Идём к Steam сами.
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
                    # до 2 попыток: Steam при перегреве отвечает 429/500,
                    # после короткой паузы обычно пропускает повтор.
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
                            time.sleep(2.5)  # переждать rate-limit и повторить раз
                            continue
                        break
                    text = r.text or ''
                    # 403/429/5xx — Steam душит запросы. 404 и 200 обрабатываем
                    # одинаково — XML там и там содержит onlineState.
                    if r.status_code in (200, 404):
                        state, game = parse_status_xml(text)
                except Exception:
                    state, game = None, None  # сеть/таймаут

                with status_lock:
                    if state is not None:
                        # успех: перезаписываем, сбрасываем fail-метку
                        status_cache[sid] = {'state': state, 'game': game,
                                             'ts': time.time(), 'fail_ts': None}
                    else:
                        # сбой: сохраняем последний успешный статус (если был),
                        # ставим fail_ts — cooldown, чтобы не долбить Steam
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
                # пауза между запросами внутри потока — Steam не любит шквал
                # даже из 4 потоков (живьём поймали 429/500 при скане).
                time.sleep(0.4)

        # 4 потока на пачку. Больше не надо: Steam за шквал подряд отвечает
        # HTTP 500 (наблюдено живьём), так что гонять 20 параллельно нельзя.
        chunk = max(1, (len(steamids) + 3) // 4)
        for i in range(0, len(steamids), chunk):
            t = threading.Thread(target=worker, args=(steamids[i:i + chunk],))
            t.start(); threads.append(t)
        # FIX: раньше join(timeout=60) — медленный воркер молча бросал пачку,
        # и часть аккаунтов вообще не попадала в results. Ждём до конца.
        for t in threads:
            t.join()

        self.reply(200, {'success': True, 'results': results})

    def handle_profile_info(self, data):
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
        """Собрать поля формы profileSave из HTML edit-страницы.

        Возвращает dict {имя_поля: значение} — ровно те пары, которые
        отправил бы браузер (input/textarea/select). Ищутся подстрокой имени:
        'personaname', 'summary', 'customurl'. None — если форму не нашли.
        """
        # берём <form>, в которой есть profileSave (на странице их несколько)
        form_html = None
        for m in re.finditer(r'<form\b[^>]*>(.*?)</form>', html_text, re.I | re.S):
            if 'profileSave' in m.group(1):
                form_html = m.group(1)
                break
        if form_html is None:
            return None

        fields = {}
        # <input name=... value=...> — любой порядок атрибутов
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

        # <textarea name=...>текст</textarea>
        for m in re.finditer(
                r'<textarea\b[^>]*\bname=["\']([^"\']+)["\'][^>]*>(.*?)</textarea>',
                form_html, re.I | re.S):
            fields[m.group(1)] = html_lib.unescape(m.group(2))

        # <select name=...> — выбранная (или первая) <option>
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
                # FIX («ошибка, но работает»): AddFriendAjax может ответить
                # и JSON {success:1}, и голым `true` — оцениваем толерантно.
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
                # acceptFriendRequest: тот же AddFriendAjax c accept_invite=1;
                # node-steamcommunity тут тело НЕ парсит (err || null) —
                # Steam может вернуть голый `true` вместо JSON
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
                # removeFriend: RemoveFriendAjax; node-steamcommunity тело НЕ
                # парсит — Steam часто отвечает пустым телом/`true` при успехе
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
                # blockCommunication: BlockUserAjax. node-steamcommunity тело
                # НЕ парсит (только HTTP-ошибки), и не зря: BlockUserAjax
                # отвечает голым `true` — старый парсер падал с ошибкой
                # «unexpected JSON: True», хотя блокировка проходила.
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

            # action == 'unblock': POST /profiles/<мой>/friends/blocked/ —
            # копия формы браузера: sessionid + action=unignore +
            # friends[<sid>]=1. FIX (разблокировка не работала): раньше sessionid
            # в форме НЕ было — Steam молча игнорировал такой POST (редирект без
            # действия), панель показывала «Готово», а юзер оставался в блоке.
            # После POST делаем контрольный GET списка заблокированных и
            # проверяем, что юзер действительно исчез из него (эндпоинт
            # отвечает HTML, а не JSON — «success» из тела не вытащить).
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

            # контрольная перечитка списка заблокированных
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
        """Толерантная трактовка ответа Steam-экшена в духе node-steamcommunity:
        успех = нет HTTP-ошибки / редиректа на логин / явного success!=1.

        Ajax-эндпоинты (AddFriendAjax / RemoveFriendAjax / BlockUserAjax)
        отвечают НЕ только JSON {success:1}: BlockUserAjax и RemoveFriendAjax
        часто возвращают голый `true` или пустое тело — это НЕ ошибка
        (прежний строгий парсер падал с «unexpected JSON: True», хотя
        действие на самом деле проходило).

        Возвращает (result|None, None) при успехе или (None, (code, obj)).
        """
        try:
            parsed = resp.json()
        except Exception:
            parsed = None

        if isinstance(parsed, bool):
            if parsed:
                return None, None  # `true` → успех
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
                # Steam вернул HTML: почти всегда — редирект на логин
                return None, (401, {'success': False,
                                    'error': 'not logged in — cookies invalid/expired, re-login'})
            # пустое тело / plain-text OK → успех (node-steamcommunity: err || null)
            return None, None
        return None, (resp.status_code if resp.status_code >= 400 else 502,
                      {'success': False, 'error': f'HTTP {resp.status_code}: {text[:200]}'})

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
    # POST /inventory — стоимость инвентаря Steam через LOLZTEAM Market API
    # (api.lzt.market/steam-value): CS2, Dota 2, Rust — в долларах США.
    # Тело: {steamid: <SteamID64>, force?: bool, token?: <LOLZTEAM token>}.
    # Панель дёргает роут сама, как только аккаунт появился на панели
    # (QR-логин → /completed), и по кнопке «Обновить цены» в модалке.
    # ------------------------------------------------------------------
    def handle_inventory(self, data):
        steamid = str(data.get('steamid') or '').strip()
        if not steamid.isdigit() or len(steamid) != 17:
            self.reply(400, {'success': False,
                             'error': 'steamid must be a 17-digit SteamID64'})
            return

        if not get_lolz_token(data.get('token')):
            self.reply(400, {'success': False,
                             'error': 'LOLZTEAM token not found — создайте токен '
                                      '(scope "market") на https://lzt.market/account/api '
                                      'и положите его в файл data/lolz_token.txt рядом '
                                      'с backend.py (или env LOLZTEAM_TOKEN)'})
            return

        force = bool(data.get('force'))

        # 1) свежий кэш (5 минут) — LOLZ и сам кэширует парсинг
        if not force:
            snap = lolz_inventory_snapshot(steamid)
            if snap is not None:
                self.reply(200, snap)
                return

        # 2) парсим (с дедупликацией: параллельный запрос того же аккаунта
        #    подождёт результат, а не задублирует вызовы LOLZ)
        self.reply(200, run_lolz_parse(steamid, force=force,
                                       token_override=data.get('token')))

    # ------------------------------------------------------------------
    # POST /tradeoffers — список трейд-офферов аккаунта (монитор исходящих
    # трейдов на панели). Тело: {"cookies": [...экспорт...]} — как везде.
    # Основной путь: IEconService/GetTradeOffers/v1 с access_token из JWT-куи
    # steamLoginSecure (WebAPI-ключ не нужен). Если Steam не принял токен —
    # fallback на HTML tradeoffers-страницу с куками.
    # Ответ: {success, steamid, source: 'api'|'html', sent: [...],
    #         received: [...], updatedAt, error?}.
    # ------------------------------------------------------------------
    def handle_tradeoffers(self, data):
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

        # panelVersion handshake: app.js (v18+) шлёт свою версию с каждым
        # опросом монитора. Если в браузере исполняется старый код (v<18 —
        # фильтр только state=2, получатель не блокируется) — кричим в лог
        # ОДИН раз за запуск, а не в каждом цикле.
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
                print(f"[panel] в браузере исполняется app.js v{pv} — ок")

        # панель опрашивает часто; на 401 (протухшие куки) отвечаем 200 с
        # success:false, чтобы монитор спокойно пометил сессию невалидной
        self.reply(200, result)

    # ------------------------------------------------------------------
    # POST /bot-login — логин бота по логину/паролю + maFile:
    # шифруем пароль (RSA PKCS#1 v1.5), BeginAuthSessionViaCredentials(прото),
    # TOTP из shared_secret, PollAuthSessionStatus → refresh_token →
    # finalize_login → веб-куки. Панель получает steamid + куки бота.
    # ------------------------------------------------------------------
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
            print(f"[bot-login] {login}: {e}")
            self.reply(200, {'success': False, 'error': str(e)})
        except Exception as e:
            print(f"[bot-login] {login}: unexpected {e}")
            self.reply(200, {'success': False, 'error': f'ошибка: {e}'})

    # ------------------------------------------------------------------
    # POST /bot-trade-link — трейд-ссылка бота с privacy-страницы
    # steamcommunity.com/profiles/<id>/tradeoffers/privacy (нужны куки бота).
    # ------------------------------------------------------------------
    def handle_bot_trade_link(self, data):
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
        print(f"[bot-trade-link] {steamid}: "
              f"{'ok' if res.get('success') else res.get('error')}")
        self.reply(200, res)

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
            #    "it's multipart because lolvalve").
            #    FIX: новые curl_cffi не принимают files= («files is not
            #    supported, use 'multipart'») — шлём через cffi_multipart_post.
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


def print_panel_diagnostics():
    """При старте печатает, ИЗ КАКОЙ ПАПКИ реально раздаётся панель и какая
    версия index.html в ней лежит. Панель раздаётся ТОЛЬКО из FACEIT\\panel —
    подпапка рядом с backend.py (Desktop\\panel больше НЕ используется)."""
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
                    note = ' -> АКТУАЛЬНАЯ (v16+)' if v >= 16 else \
                           f' -> УСТАРЕЛА (v{v}), ЗАМЕНИ ФАЙЛЫ В FACEIT\\panel!'
                else:
                    note = ' -> версия не указана (очень старый файл?)'
            except Exception:
                pass
        elif fname == 'app.js':
            try:
                with open(fpath, encoding='utf-8', errors='ignore') as f:
                    src = f.read()
                m_v = re.search(r'app\.js v(\d+) loaded', src)
                v = int(m_v.group(1)) if m_v else 0
                if 'fetchInventory' in src and 'BACKEND_API' in src:
                    if v >= 18:
                        note = (f' -> АКТУАЛЬНЫЙ v{v} '
                                '(инвентарь LOLZTEAM + монитор трейдов state 2/9)')
                    else:
                        note = (f' -> УСТАРЕЛ (v{v}: без state=9), '
                                f'ЗАМЕНИ app.js В FACEIT\\panel!')
                else:
                    note = ' -> УСТАРЕЛ (кнопки-заглушки), ЗАМЕНИ ФАЙЛ!'
            except Exception:
                pass
        print(f'  {fname:<11} есть{note}')
    tok = get_lolz_token()
    if tok:
        print(f'  LOLZTEAM token: найден ({len(tok)} симв.) — парсинг инвентаря готов')
    else:
        print('  LOLZTEAM token: НЕ НАЙДЕН! Создайте токен (scope "market") на')
        print('  https://lzt.market/account/api и положите его в data/lolz_token.txt')
    print('=' * 64)
    print('ЧТО ПРОВЕРИТЬ ПЕРЕД ТЕСТОМ:')
    print('  1) Все вкладки панели из прошлых запусков ЗАКРЫТЬ (Ctrl+F5 не поможет,')
    print('     если вкладка осталась открытой — она исполняет старый app.js).')
    print('  2) Открыть панель заново, в DevTools Console должна быть строка:')
    print("     [scp] app.js v20 loaded (SVG-иконки)")
    print('  3) В аккаунте Steam: включить мобильное подтверждение Steam Guard,')
    print('     создать ИСХОДЯЩИЙ трейд — лог покажет states=9:N, а через ≤4 сек')
    print('     в терминале появится POST /friend-action (блок получателя).')


if __name__ == '__main__':
    print('backend on http://localhost:8082')
    print_panel_diagnostics()
    ThreadedHTTPServer(('127.0.0.1', 8082), Handler).serve_forever()
