"""Personal four-channel latest-JPEG relay; Python standard library only."""
import argparse
from collections import deque
import base64
import hashlib
import hmac
from types import SimpleNamespace
from server.accounts import load_accounts, verify_password
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import ipaddress
import os
from pathlib import Path
import secrets
import ssl
import threading
import time

MAX_FRAME = 1024 * 1024
FRESH_SECONDS = 30
SESSION_SECONDS = 12 * 3600
WATCH_SECONDS = 12
DEMAND_SECONDS = 4


class RecorderServer(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 32

    def __init__(self, address, accounts, secure_cookie=True, trust_proxy=False):
        if not isinstance(accounts, dict) or not accounts or len(accounts) > 64:
            raise ValueError('Create at least one vehicle account (maximum 64)')
        self.accounts = accounts
        self.secure_cookie = secure_cookie
        self.trust_proxy = trust_proxy
        self.cars = {account: SimpleNamespace(
            frames=[None]*4, leases={}, viewer_fps={}, viewer_channels={}, closed_viewers={},
            accepted=[0]*4, arrivals=[deque(maxlen=200) for _ in range(4)], stream_packets=0
        ) for account in accounts}
        self.sessions = {}
        self.session_accounts = {}
        self.auth_cache = {}
        self.auth_failures = {}
        self.auth_attempts = deque()
        self.failure_limit = 10
        self.attempt_limit = 20
        self.global_attempt_limit = 60
        self.lock = threading.Lock()
        self.auth_lock = threading.Lock()
        self.changed = threading.Condition(self.lock)
        self.connections = threading.BoundedSemaphore(32)
        super().__init__(address, Handler)

    def process_request(self, request, client_address):
        if not self.connections.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.connections.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.connections.release()


class Handler(BaseHTTPRequestHandler):
    # One request per connection, bounded header parser from stdlib and read timeout.
    protocol_version = 'HTTP/1.0'

    def setup(self):
        self.request.settimeout(10)
        super().setup()

    def log_message(self, format, *args):
        # Paths, Authorization, cookies and login payloads never enter logs.
        pass

    def reply(self, status, body=b'', content_type='application/json', cookie=None):
        # Windows may reset a closing socket with unread upload bytes, hiding
        # the response. Consume only a well-framed, bounded rejected body;
        # never follow chunked, oversized, missing or ambiguous lengths.
        if self.command == 'POST' and not getattr(self, 'body_consumed', False):
            self.body_consumed = True
            lengths = self.headers.get_all('Content-Length', [])
            limit = 4096 if self.path in ('/api/login', '/api/watch') else MAX_FRAME
            if (not self.headers.get('Transfer-Encoding') and len(lengths) == 1
                    and len(lengths[0]) <= 7 and lengths[0].isascii()
                    and lengths[0].isdigit() and int(lengths[0]) <= limit):
                remaining = int(lengths[0])
                deadline = time.monotonic() + 1
                try:
                    while remaining:
                        available = deadline - time.monotonic()
                        if available <= 0:
                            break
                        self.request.settimeout(available)
                        chunk = self.rfile.read1(min(remaining, 65536))
                        if not chunk:
                            break
                        remaining -= len(chunk)
                except (TimeoutError, OSError):
                    pass
                finally:
                    self.request.settimeout(10)
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        if cookie:
            self.send_header('Set-Cookie', cookie)
        self.end_headers()
        if body:
            self.wfile.write(body)

    def authorized(self, device=False):
        if not getattr(self, 'device_authenticated', False):
            self.auth_status = 401
            account = None
            authorization = self.headers.get('Authorization', '')
            if authorization:
                with self.server.auth_lock:
                    now = time.monotonic()
                    self.server.auth_failures = {ip: item for ip, item in self.server.auth_failures.items() if item[1] > now}
                    ip = self.client_address[0]
                    if self.server.trust_proxy and self.headers.get('X-Forwarded-For'):
                        try:
                            ip = str(ipaddress.ip_address(self.headers['X-Forwarded-For'].split(',')[-1].strip()))
                        except ValueError:
                            return False
                    failures, deadline = self.server.auth_failures.get(ip, (0, now + 60))
                    key = hashlib.sha256(authorization.encode()).digest()
                    cached = self.server.auth_cache.get(key)
                    if cached and cached[1] > now:
                        account = cached[0]
                    else:
                        if failures >= self.server.failure_limit:
                            self.auth_status = 429
                            return False
                        self.server.auth_attempts = deque((peer, stamp) for peer, stamp in self.server.auth_attempts if stamp > now - 60)
                        if (len(self.server.auth_attempts) >= self.server.global_attempt_limit or sum(peer == ip for peer, _ in self.server.auth_attempts) >= self.server.attempt_limit):
                            self.auth_status = 429
                            return False
                        self.server.auth_attempts.append((ip, now))
                        try:
                            if not authorization.startswith('Basic ') or len(authorization) > 1024:
                                raise ValueError()
                            name, password = base64.b64decode(authorization[6:], validate=True).decode('utf-8').split(':', 1)
                            record = self.server.accounts.get(name)
                            if record and verify_password(password, record):
                                account = name
                        except (ValueError, UnicodeError):
                            pass
                        if account:
                            self.server.auth_cache = {k: item for k, item in self.server.auth_cache.items() if item[1] > now}
                            if len(self.server.auth_cache) >= 128:
                                self.server.auth_cache.pop(next(iter(self.server.auth_cache)))
                            self.server.auth_cache[key] = (account, now + 60)
                    if not account:
                        if ip not in self.server.auth_failures and len(self.server.auth_failures) >= 4096:
                            self.server.auth_failures.pop(next(iter(self.server.auth_failures)))
                        self.server.auth_failures[ip] = (failures + 1, deadline)
                        return False
                self.viewer_owner = 'bearer'
                if device:
                    self.device_authenticated = True
            elif not device:
                cookie = SimpleCookie()
                try:
                    cookie.load(self.headers.get('Cookie', ''))
                    session = cookie['session'].value if 'session' in cookie else ''
                except Exception:
                    return False
                with self.server.lock:
                    if self.server.sessions.get(session, 0) > time.time():
                        account = self.server.session_accounts.get(session)
                        self.viewer_owner = session
            if account not in self.server.cars or (self.headers.get('X-Vehicle-Account') is not None and self.headers['X-Vehicle-Account'] != account):
                return False
            self.account = account
            self.car = self.server.cars[account]
        with self.server.lock:
            now, wall = time.monotonic(), time.time()
            self.car.closed_viewers = {key: expiry for key, expiry in self.car.closed_viewers.items() if expiry > now}
            self.car.leases = {key: (owner, expiry) for key, (owner, expiry) in self.car.leases.items()
                              if expiry > now and (owner == 'bearer' or self.server.sessions.get(owner, 0) > wall)}
            self.car.viewer_channels = {key: channels for key, channels in self.car.viewer_channels.items() if key in self.car.leases}
            self.car.viewer_fps = {key: fps for key, fps in self.car.viewer_fps.items() if key in self.car.leases}
            if not self.car.leases:
                self.car.frames = [None] * 4
        return True

    def do_GET(self):
        if '?' in self.path:
            self.reply(400)
            return
        static = {'/': ('index.html', 'text/html; charset=utf-8'), '/viewer.js': ('viewer.js', 'application/javascript'), '/style.css': ('style.css', 'text/css')}
        if self.path in static:
            name, content_type = static[self.path]
            self.reply(200, (Path(__file__).parent / 'static' / name).read_bytes(), content_type)
            return
        if self.path == '/api/demand':
            if not self.authorized(device=True):
                self.reply(getattr(self, 'auth_status', 401))
                return
            with self.server.lock:
                viewers = len(self.car.leases)
                self.car.viewer_fps = {key: value for key, value in self.car.viewer_fps.items() if key in self.car.leases}
                fps = max((self.car.viewer_fps.get(key, 5) for key in self.car.leases), default=0)
                channels = sorted({channel for key in self.car.leases for channel in self.car.viewer_channels.get(key,(0,1,2,3))})
            self.reply(200, json.dumps({'upload': viewers > 0, 'viewers': viewers, 'validForSeconds': DEMAND_SECONDS, 'fps': fps, 'channels': channels}).encode())
            return
        if not self.authorized():
            self.reply(getattr(self, 'auth_status', 401))
            return
        if self.path == '/api/status':
            now = time.time()
            with self.server.lock:
                channels = [{'channel': i, 'receivedAt': item[1] if item else None,
                             'ageSeconds': max(0, now - item[1]) if item else None,
                             'fresh': bool(item and now - item[1] <= FRESH_SECONDS),
                             'receivedFrames': self.car.accepted[i],
                             'receivedFps': round(sum(stamp >= time.monotonic()-3 for stamp in self.car.arrivals[i])/3, 1)}
                            for i, item in enumerate(self.car.frames)]
            self.reply(200, json.dumps({'channels': channels, 'freshSeconds': FRESH_SECONDS}).encode())
            return
        if self.path.startswith('/api/stream/'):
            parts = self.path.split('/')
            if len(parts) != 5 or parts[3] not in ('0','1','2','3'):
                self.reply(404)
                return
            channel, viewer = int(parts[3]), parts[4]
            with self.server.lock:
                lease = self.car.leases.get(viewer)
                allowed = lease and lease[0] == self.viewer_owner and channel in self.car.viewer_channels.get(viewer,(0,1,2,3))
            if not allowed:
                self.reply(409)
                return
            self.send_response(200)
            self.send_header('Content-Type', 'multipart/x-mixed-replace; boundary=c11frame')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Connection', 'close')
            self.end_headers()
            previous, next_frame = -1, 0
            try:
                while True:
                    with self.server.changed:
                        now = time.monotonic()
                        lease = self.car.leases.get(viewer)
                        if (not lease or channel not in self.car.viewer_channels.get(viewer,(0,1,2,3)) or lease[0] != self.viewer_owner or lease[1] <= now
                                or (self.viewer_owner != 'bearer' and self.server.sessions.get(self.viewer_owner,0) <= time.time())):
                            break
                        item = self.car.frames[channel]
                        serial = self.car.accepted[channel]
                        if not item or serial == previous or now < next_frame:
                            self.server.changed.wait(timeout=min(1, max(.001, next_frame-now)) if now < next_frame else 1)
                            continue
                        previous = serial
                        interval = 1/self.car.viewer_fps.get(viewer,5)
                        next_frame = max(now-interval,next_frame)+interval
                    self.wfile.write(b'--c11frame\r\nContent-Type: image/jpeg\r\nContent-Length: '+str(len(item[0])).encode()+b'\r\nX-Frame-Sequence: '+str(serial).encode()+b'\r\n\r\n'+item[0]+b'\r\n')
                    self.wfile.flush()
            except (OSError, TimeoutError):
                pass
            self.close_connection = True
            return
        if self.path in [f'/api/frame/{i}' for i in range(4)]:
            channel = int(self.path[-1])
            with self.server.lock:
                item = self.car.frames[channel]
            if not item or time.time() - item[1] > FRESH_SECONDS:
                self.reply(404)
                return
            self.reply(200, item[0], 'image/jpeg')
            return
        self.reply(404)

    def do_POST(self):
        if self.path == '/api/publish':
            self.body_consumed = True
            if not self.authorized(device=True):
                self.reply(getattr(self, 'auth_status', 401))
                return
            if (self.headers.get_all('Transfer-Encoding') != ['chunked']
                    or self.headers.get('Content-Length') is not None
                    or self.headers.get('Expect','').lower() != '100-continue'
                    or self.headers.get('Content-Type') != 'application/x-c11-jpeg-stream'):
                self.reply(400)
                return
            with self.server.lock:
                wanted = bool(self.car.leases)
            if not wanted:
                self.reply(409)
                return
            self.send_response_only(100)
            self.end_headers()
            self.wfile.flush()
            result = 204
            packet_buffer = bytearray()
            try:
                while True:
                    if not self.authorized(device=True):
                        result = 401
                        break
                    with self.server.lock:
                        wanted = bool(self.car.leases)
                    if not wanted:
                        result = 409
                        break
                    line = self.rfile.readline(16)
                    if not line.endswith(b'\r\n') or not 1 <= len(line)-2 <= 8 or any(c not in b'0123456789abcdefABCDEF' for c in line[:-2]):
                        result = 400
                        break
                    length = int(line[:-2],16)
                    if length == 0:
                        if self.rfile.read(2) != b'\r\n' or packet_buffer:
                            result = 400
                        break
                    if length > MAX_FRAME + 5:
                        result = 413
                        break
                    remaining = length
                    while remaining and result == 204:
                        chunk = self.rfile.read(min(remaining, 65536))
                        if not chunk:
                            result = 400
                            break
                        remaining -= len(chunk)
                        packet_buffer.extend(chunk)
                        while len(packet_buffer) >= 4:
                            packet_size = int.from_bytes(packet_buffer[:4], 'big')
                            if not 5 <= packet_size <= MAX_FRAME + 1:
                                result = 413
                                break
                            if len(packet_buffer) < packet_size + 4:
                                break
                            payload = bytes(packet_buffer[4:packet_size+4])
                            del packet_buffer[:packet_size+4]
                            if payload[0] > 3 or not payload[1:].startswith(b'\xff\xd8') or not payload.endswith(b'\xff\xd9'):
                                result = 400
                                break
                            self.authorized(device=True)
                            with self.server.changed:
                                if not self.car.leases:
                                    result = 409
                                    break
                                self.car.stream_packets += 1
                                channel = payload[0]
                                if not any(channel in self.car.viewer_channels.get(key,(0,1,2,3)) for key in self.car.leases):
                                    continue
                                self.car.frames[channel] = (payload[1:],time.time())
                                self.car.accepted[channel] += 1
                                self.car.arrivals[channel].append(time.monotonic())
                                self.server.changed.notify_all()
                    if result != 204:
                        break
                    if self.rfile.read(2) != b'\r\n':
                        result = 400
                        break
            except (OSError, TimeoutError):
                return
            self.reply(result)
            self.close_connection = True
            return
        if '?' in self.path or self.headers.get('Transfer-Encoding'):
            self.reply(400)
            return
        login = self.path == '/api/login'
        watch = self.path == '/api/watch'
        if not login and not watch and self.path not in [f'/api/frame/{i}' for i in range(4)]:
            self.reply(404)
            return
        if not login and not self.authorized(device=not watch):
            self.reply(getattr(self, 'auth_status', 401))
            return
        lengths = self.headers.get_all('Content-Length', [])
        if len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdigit():
            self.reply(411)
            return
        if len(lengths[0]) > 7:
            self.reply(413)
            return
        length = int(lengths[0])
        if length > (4096 if login or watch else MAX_FRAME):
            self.reply(413)
            return
        if not login and not watch:
            with self.server.lock:
                wanted = any(int(self.path[-1]) in self.car.viewer_channels.get(key,(0,1,2,3)) for key in self.car.leases)
            if not wanted:
                self.reply(409)
                return
        self.body_consumed = True
        try:
            body = self.rfile.read(length)
        except (TimeoutError, OSError):
            self.reply(408)
            return
        if len(body) != length:
            self.reply(400)
            return
        if login:
            try:
                payload = json.loads(body)
                account, password = payload.get('account'), payload.get('password')
            except (ValueError, AttributeError):
                self.reply(400)
                return
            with self.server.auth_lock:
                now = time.monotonic()
                self.server.auth_failures = {ip: item for ip, item in self.server.auth_failures.items() if item[1] > now}
                ip = self.client_address[0]
                if self.server.trust_proxy and self.headers.get('X-Forwarded-For'):
                    try:
                        ip = str(ipaddress.ip_address(self.headers['X-Forwarded-For'].split(',')[-1].strip()))
                    except ValueError:
                        self.reply(401)
                        return
                failures, deadline = self.server.auth_failures.get(ip, (0, now + 60))
                if failures >= self.server.failure_limit:
                    self.reply(429)
                    return
                self.server.auth_attempts = deque((peer, stamp) for peer, stamp in self.server.auth_attempts if stamp > now - 60)
                if (len(self.server.auth_attempts) >= self.server.global_attempt_limit or sum(peer == ip for peer, _ in self.server.auth_attempts) >= self.server.attempt_limit):
                    self.reply(429)
                    return
                self.server.auth_attempts.append((ip, now))
                record = self.server.accounts.get(account) if isinstance(account, str) else None
                if not record or not verify_password(password, record):
                    if ip not in self.server.auth_failures and len(self.server.auth_failures) >= 4096:
                        self.server.auth_failures.pop(next(iter(self.server.auth_failures)))
                    self.server.auth_failures[ip] = (failures + 1, deadline)
                    self.reply(401)
                    return
            now = time.time()
            session = secrets.token_urlsafe(32)
            old_session = ''
            try:
                previous_cookie = SimpleCookie()
                previous_cookie.load(self.headers.get('Cookie', ''))
                if 'session' in previous_cookie:
                    old_session = previous_cookie['session'].value
            except Exception:
                pass
            with self.server.lock:
                self.server.sessions = {key: expiry for key, expiry in self.server.sessions.items() if expiry > now}
                self.server.session_accounts = {key: name for key, name in self.server.session_accounts.items() if key in self.server.sessions}
                self.server.sessions.pop(old_session, None)
                self.server.session_accounts.pop(old_session, None)
                if len(self.server.sessions) >= 128:
                    self.reply(429)
                    return
                self.server.sessions[session] = now + SESSION_SECONDS
                self.server.session_accounts[session] = account
            cookie = f'session={session}; Path=/; HttpOnly; SameSite=Strict; Max-Age={SESSION_SECONDS}'
            if self.server.secure_cookie:
                cookie += '; Secure'
            self.reply(204, cookie=cookie)
            return
        if watch:
            try:
                payload = json.loads(body)
                viewer, action = payload.get('viewer'), payload.get('action')
                if payload.get('account', self.account) != self.account:
                    self.reply(401)
                    return
                fps = payload.get('fps', 5)
                requested = payload.get('channels',[0,1,2,3])
            except (ValueError, AttributeError):
                self.reply(400)
                return
            if (not isinstance(viewer, str) or not 16 <= len(viewer) <= 128
                    or not all(c in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-' for c in viewer)
                    or action not in ('heartbeat', 'leave')
                    or (action == 'heartbeat' and (type(fps) is not int or fps not in (1, 3, 5, 10, 15, 20)
                        or not isinstance(requested,list) or not 1 <= len(requested) <= 4
                        or any(type(ch) is not int or ch not in (0,1,2,3) for ch in requested)
                        or len(set(requested)) != len(requested)))):
                self.reply(400)
                return
            if not self.authorized():
                self.reply(getattr(self, 'auth_status', 401))
                return
            with self.server.lock:
                existing = self.car.leases.get(viewer)
                if existing and existing[0] != self.viewer_owner:
                    result = 403
                elif action == 'heartbeat' and viewer in self.car.closed_viewers:
                    result = 409
                elif action == 'leave':
                    self.car.leases.pop(viewer, None)
                    self.car.viewer_fps.pop(viewer, None)
                    self.car.viewer_channels.pop(viewer,None)
                    if viewer not in self.car.closed_viewers and len(self.car.closed_viewers) >= 4096:
                        self.car.closed_viewers.pop(next(iter(self.car.closed_viewers)))
                    self.car.closed_viewers[viewer] = time.monotonic() + 30
                    result = 204
                elif not existing and len(self.car.leases) >= 128:
                    result = 429
                else:
                    self.car.leases[viewer] = (self.viewer_owner, time.monotonic() + WATCH_SECONDS)
                    self.car.viewer_fps[viewer] = fps
                    self.car.viewer_channels[viewer] = tuple(requested)
                    self.server.changed.notify_all()
                    result = 204
                if not self.car.leases:
                    self.car.frames = [None] * 4
            self.reply(result)
            return
        if self.headers.get('Content-Type', '').split(';')[0].strip().lower() != 'image/jpeg':
            self.reply(415)
            return
        if not (body.startswith(b'\xff\xd8') and body.endswith(b'\xff\xd9')):
            self.reply(400)
            return
        with self.server.lock:
            now, wall = time.monotonic(), time.time()
            self.car.leases = {key: (owner, expiry) for key, (owner, expiry) in self.car.leases.items()
                                  if expiry > now and (owner == 'bearer' or self.server.sessions.get(owner, 0) > wall)}
            if not any(int(self.path[-1]) in self.car.viewer_channels.get(key,(0,1,2,3)) for key in self.car.leases):
                result = 409
            else:
                self.car.frames[int(self.path[-1])] = (body, wall)
                self.car.accepted[int(self.path[-1])] += 1
                self.car.arrivals[int(self.path[-1])].append(now)
                self.server.changed.notify_all()
                result = 204
        self.reply(result)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--trust-proxy', action='store_true', help='trust Caddy X-Forwarded-For; private backend only')
    parser.add_argument('--accounts', default=os.environ.get('ACCOUNTS_FILE', '/opt/c11/accounts/accounts.json'))
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8080)
    parser.add_argument('--cert')
    parser.add_argument('--key')
    parser.add_argument('--local-http', action='store_true', help='loopback development only')
    parser.add_argument('--http', action='store_true', help='plain HTTP with IP access and non-Secure login cookies')
    args = parser.parse_args()
    if bool(args.cert) != bool(args.key):
        parser.error('--cert and --key must be used together')
    if args.cert and (args.http or args.local_http):
        parser.error('HTTP modes cannot be combined with TLS certificates')
    if args.local_http and args.host not in ('127.0.0.1', '::1', 'localhost'):
        parser.error('--local-http only permits loopback binding')
    server = RecorderServer((args.host, args.port), load_accounts(args.accounts), secure_cookie=not (args.local_http or args.http), trust_proxy=args.trust_proxy)
    if args.cert:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(args.cert, args.key)
        server.socket = context.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
    try:
        print('Personal recorder listening in plain HTTP mode.' if args.http or args.local_http else 'Personal recorder listening; use HTTPS directly or through a trusted reverse proxy.')
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
