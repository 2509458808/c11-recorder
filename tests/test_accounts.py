import base64
import http.client
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest

from server.accounts import create_record, verify_password
from server.main import RecorderServer


class AccountTests(unittest.TestCase):
    def test_password_unicode_spaces_salt(self):
        password = ' 中文 Password 123 '
        a, b = create_record(password), create_record(password)
        self.assertNotEqual(a, b)
        self.assertNotIn(password, json.dumps(a))
        self.assertTrue(verify_password(password, a))
        self.assertFalse(verify_password(password.strip(), a))
        for password in ('short', 'x' * 129):
            with self.assertRaises(ValueError):
                create_record(password)

    def test_cli_duplicate_and_management(self):
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / 'accounts.json')
            for action, account, expected in [('create', 'car1', 0), ('create', 'car1', 1),
                                               ('create', '../bad', 1), ('password', 'car1', 0),
                                               ('delete', 'car1', 0)]:
                result = subprocess.run([sys.executable, '-m', 'server.accounts', '--file', path,
                                         action, account], input='Password123\nPassword123\n',
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, expected, result.stderr)
            self.assertEqual(json.loads(Path(path).read_text()), {})


class MultiCarTests(unittest.TestCase):
    def setUp(self):
        self.server = RecorderServer(('127.0.0.1', 0), {
            'car1': create_record('车一 Password1'), 'car2': create_record('Password2')})
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection(*self.server.server_address, timeout=4)
        connection.request(method, path, body, headers or {})
        response = connection.getresponse()
        result = response.status, dict(response.getheaders()), response.read()
        connection.close()
        return result

    def test_frames_demand_and_same_viewer_id_are_isolated(self):
        cookies, basic = {}, {}
        for account, password in [('car1', '车一 Password1'), ('car2', 'Password2')]:
            status, headers, _ = self.request('POST', '/api/login', json.dumps({'account': account, 'password': password}))
            self.assertEqual(status, 204)
            cookies[account] = {'Cookie': headers['Set-Cookie'].split(';')[0]}
            basic[account] = {'Authorization': 'Basic ' + base64.b64encode(f'{account}:{password}'.encode()).decode(), 'Content-Type': 'image/jpeg'}
        self.assertEqual(self.request('POST', '/api/login', json.dumps({'account': 'car1', 'password': 'Password2'}))[0], 401)
        viewer = 'same-viewer-id-0001'
        self.request('POST', '/api/watch', json.dumps({'viewer': viewer, 'action': 'heartbeat', 'fps': 20, 'channels': [2]}), cookies['car1'])
        self.assertTrue(json.loads(self.request('GET', '/api/demand', headers=basic['car1'])[2])['upload'])
        self.assertFalse(json.loads(self.request('GET', '/api/demand', headers=basic['car2'])[2])['upload'])
        self.assertEqual(self.request('POST', '/api/frame/2', b'\xff\xd8car2\xff\xd9', basic['car2'])[0], 409)
        self.request('POST', '/api/watch', json.dumps({'viewer': viewer, 'action': 'heartbeat', 'fps': 3, 'channels': [2]}), cookies['car2'])
        for account in cookies:
            jpeg = b'\xff\xd8' + account.encode() + b'\xff\xd9'
            self.assertEqual(self.request('POST', '/api/frame/2', jpeg, basic[account])[0], 204)
            self.assertEqual(self.request('GET', '/api/frame/2', headers=cookies[account])[2], jpeg)
        self.assertEqual(json.loads(self.request('GET', '/api/demand', headers=basic['car2'])[2])['fps'], 3)
        self.request('POST', '/api/watch', json.dumps({'viewer': viewer, 'action': 'leave'}), cookies['car1'])
        self.assertEqual(self.request('GET', '/api/frame/2', headers=cookies['car1'])[0], 404)
        self.assertEqual(self.request('GET', '/api/frame/2', headers=cookies['car2'])[2], b'\xff\xd8car2\xff\xd9')
        self.assertEqual(self.request('POST', '/api/frame/2', b'\xff\xd8bad\xff\xd9', cookies['car2'])[0], 401)

    def test_auth_failure_limit_and_unregistered_accounts(self):
        payload = json.dumps({'account': 'missing', 'password': 'Password2'})
        for _ in range(10):
            self.assertEqual(self.request('POST', '/api/login', payload)[0], 401)
        self.assertEqual(self.request('POST', '/api/login', payload)[0], 429)
        self.assertLessEqual(len(self.server.auth_failures), 4096)

    def test_cookie_account_mismatch_and_validation_budget(self):
        status, headers, _ = self.request('POST', '/api/login', json.dumps({'account': 'car1', 'password': '车一 Password1'}))
        self.assertEqual(status, 204)
        cookie = {'Cookie': headers['Set-Cookie'].split(';')[0]}
        self.assertEqual(self.request('GET', '/api/status', headers={**cookie, 'X-Vehicle-Account': 'car2'})[0], 401)
        self.assertEqual(self.request('POST', '/api/watch', json.dumps({'viewer': 'wrong-account-0001', 'action': 'heartbeat', 'account': 'car2'}), cookie)[0], 401)
        self.server.attempt_limit = 2
        payload = json.dumps({'account': 'car1', 'password': '车一 Password1'})
        self.assertEqual(self.request('POST', '/api/login', payload)[0], 204)
        self.assertEqual(self.request('POST', '/api/login', payload)[0], 429)

    def test_cached_valid_auth_survives_unrelated_failures_and_proxy_peers(self):
        auth = {'Authorization': 'Basic ' + base64.b64encode(b'car2:Password2').decode()}
        self.assertEqual(self.request('GET', '/api/demand', headers=auth)[0], 200)
        self.server.auth_failures['127.0.0.1'] = (10, __import__('time').monotonic() + 60)
        self.assertEqual(self.request('GET', '/api/demand', headers=auth)[0], 200)
        self.server.trust_proxy = True
        unknown = json.dumps({'account': 'missing', 'password': 'Password2'})
        for _ in range(10):
            self.assertEqual(self.request('POST', '/api/login', unknown, {'X-Forwarded-For': '192.0.2.1'})[0], 401)
        valid = json.dumps({'account': 'car2', 'password': 'Password2'})
        self.assertEqual(self.request('POST', '/api/login', valid, {'X-Forwarded-For': '192.0.2.2'})[0], 204)

    def test_relogin_reclaims_replaced_cookie_before_capacity_check(self):
        payload = json.dumps({'account': 'car2', 'password': 'Password2'})
        _, headers, _ = self.request('POST', '/api/login', payload)
        cookie = headers['Set-Cookie'].split(';')[0]
        old = cookie.split('=', 1)[1]
        with self.server.lock:
            for i in range(127):
                key = 'other-browser-' + str(i)
                self.server.sessions[key] = __import__('time').time() + 3600
                self.server.session_accounts[key] = 'car1'
        self.assertEqual(self.request('POST', '/api/login', payload, {'Cookie': cookie})[0], 204)
        self.assertNotIn(old, self.server.sessions)
        self.assertEqual(len(self.server.sessions), 128)
