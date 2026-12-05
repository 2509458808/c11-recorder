import base64
import http.client
import json
import threading
import time
import unittest
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

from server.main import RecorderServer, MAX_FRAME
from server.accounts import create_record

AUTH = "Basic " + base64.b64encode(b"car1:Password123").decode()
WRONG = "Basic " + base64.b64encode(b"car1:wrongpassword").decode()
RECORD = create_record("Password123")


class ServerTests(unittest.TestCase):
    def test_explicit_public_http_mode_and_cookie(self):
        help_output = subprocess.run([sys.executable, '-m', 'server.main', '--help'], capture_output=True, text=True, check=True).stdout
        self.assertIn('--http', help_output)
        self.server.secure_cookie = False
        status, headers, _ = self.request('POST', '/api/login', json.dumps({'account': 'car1', 'password': 'Password123'}))
        self.assertEqual(status, 204)
        cookie = headers['Set-Cookie']
        self.assertNotIn('; Secure', cookie)
        self.assertIn('HttpOnly', cookie)
        self.assertIn('SameSite=Strict', cookie)
        self.assertEqual(self.request('GET', '/api/status', headers={'Cookie': cookie})[0], 200)
        self.assertEqual(self.request('GET', '/api/status')[0], 401)

    def setUp(self):
        self.server = RecorderServer(('127.0.0.1', 0), {'car1': RECORD}, secure_cookie=True)
        self.car = self.server.cars['car1']
        self.server.failure_limit = 1000
        self.server.attempt_limit = 1000
        self.server.global_attempt_limit = 1000
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection(*self.server.server_address, timeout=3)
        connection.request(method, path, body, headers or {})
        response = connection.getresponse()
        result = response.status, dict(response.getheaders()), response.read()
        connection.close()
        return result

    def test_separate_tokens_and_freshness(self):
        self.assertEqual(self.request('POST', '/api/watch', json.dumps({'viewer': 'fixture-viewer-0001', 'action': 'heartbeat'}), {'Authorization': AUTH})[0], 204)
        jpeg = b'\xff\xd8example\xff\xd9'
        self.assertEqual(self.request('POST', '/api/frame/0', jpeg, {'Authorization': WRONG})[0], 401)
        self.assertEqual(self.request('POST', '/api/frame/0', jpeg, {'Authorization': AUTH, 'Content-Type': 'image/jpeg'})[0], 204)
        self.assertEqual(self.request('GET', '/api/frame/0', headers={'Authorization': WRONG})[0], 401)
        auth = {'Authorization': AUTH}
        self.assertEqual(self.request('GET', '/api/frame/0', headers=auth)[2], jpeg)
        self.assertEqual(self.request('GET', '/api/frame/1', headers=auth)[0], 404)
        with self.server.lock:
            self.car.frames[0] = (jpeg, time.time() - 31)
        self.assertEqual(self.request('GET', '/api/frame/0', headers=auth)[0], 404)
        status = json.loads(self.request('GET', '/api/status', headers=auth)[2])
        self.assertFalse(status['channels'][0]['fresh'])
        self.assertIsNotNone(status['channels'][0]['receivedAt'])

    def test_login_cookie_and_no_secret_leak(self):
        self.assertEqual(self.request('POST', '/api/login', b'{')[0], 400)
        self.assertEqual(self.request('POST', '/api/login', json.dumps({'account': 'car1', 'password': 'badpassword'}))[0], 401)
        status, headers, body = self.request('POST', '/api/login', json.dumps({'account': 'car1', 'password': 'Password123'}))
        self.assertEqual(status, 204)
        cookie = headers['Set-Cookie']
        self.assertNotIn('v' * 32, cookie)
        for attribute in ['HttpOnly', 'SameSite=Strict', 'Secure']:
            self.assertIn(attribute, cookie)
        self.assertEqual(self.request('GET', '/api/status', headers={'Cookie': cookie.split(';')[0]})[0], 200)
        self.assertEqual(self.request('GET', '/api/status?token=' + 'v' * 32)[0], 400)
        page = self.request('GET', '/')[2]
        self.assertNotIn(('v' * 32).encode(), page)
        self.assertNotIn(('d' * 32).encode(), page)

    def test_ingestion_bounds_and_validation(self):
        self.assertEqual(self.request('POST', '/api/watch', json.dumps({'viewer': 'fixture-viewer-0001', 'action': 'heartbeat'}), {'Authorization': AUTH})[0], 204)
        auth = {'Authorization': AUTH, 'Content-Type': 'image/jpeg'}
        self.assertEqual(self.request('POST', '/api/frame/4', b'xx', auth)[0], 404)
        self.assertEqual(self.request('POST', '/api/frame/0', b'xx', auth)[0], 400)
        self.assertEqual(self.request('POST', '/api/frame/0', b'', {**auth, 'Content-Length': str(MAX_FRAME + 1)})[0], 413)
        self.assertEqual(self.request('POST', '/api/frame/0', b'', {**auth, 'Transfer-Encoding': 'chunked'})[0], 400)
        self.assertTrue(all(frame is None for frame in self.car.frames))

    def test_configuration_requires_registered_accounts(self):
        for accounts in ({}, None, 'old-token'):
            with self.assertRaises(ValueError):
                RecorderServer(('127.0.0.1', 0), accounts)

    def test_rejected_bounded_uploads_return_status_without_tcp_reset(self):
        auth = {'Authorization': WRONG, 'Content-Type': 'image/jpeg'}
        for length in (13, 65536, MAX_FRAME):
            payload = b'\xff\xd8' + b'x' * (length - 4) + b'\xff\xd9'
            for attempt in range(12):
                with self.subTest(length=length, attempt=attempt):
                    self.assertEqual(self.request('POST', '/api/frame/0', payload, auth)[0], 401)
        self.assertTrue(all(frame is None for frame in self.car.frames))

    def test_rejected_upload_drain_has_total_deadline(self):
        connection = http.client.HTTPConnection(*self.server.server_address, timeout=3)
        connection.putrequest('POST', '/api/frame/0')
        connection.putheader('Content-Length', str(MAX_FRAME))
        connection.putheader('Authorization', WRONG)
        connection.endheaders()
        # A peer promises a bounded payload but stalls after one byte.
        started = time.monotonic()
        connection.send(b'x')
        response = connection.getresponse()
        self.assertEqual(response.status, 401)
        response.read()
        connection.close()
        self.assertLess(time.monotonic() - started, 2.8)
        self.assertTrue(all(frame is None for frame in self.car.frames))

    def test_sessions_expire_and_latest_updates_are_atomic(self):
        self.assertEqual(self.request('POST', '/api/watch', json.dumps({'viewer': 'fixture-viewer-0001', 'action': 'heartbeat'}), {'Authorization': AUTH})[0], 204)
        _, headers, _ = self.request('POST', '/api/login', json.dumps({'account': 'car1', 'password': 'Password123'}))
        cookie = headers['Set-Cookie'].split(';')[0]
        with self.server.lock:
            for session in self.server.sessions:
                self.server.sessions[session] = time.time() - 1
        self.assertEqual(self.request('GET', '/api/status', headers={'Cookie': cookie})[0], 401)
        payloads = [b'\xff\xd8' + bytes([i]) * 8192 + b'\xff\xd9' for i in range(8)]
        auth = {'Authorization': AUTH, 'Content-Type': 'image/jpeg'}
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda body: self.request('POST', '/api/frame/2', body, auth)[0], payloads))
        self.assertEqual(results, [204] * 8)
        latest = self.request('GET', '/api/frame/2', headers={'Authorization': AUTH})[2]
        self.assertIn(latest, payloads)
        self.assertEqual(sum(frame is not None for frame in self.car.frames), 1)

    def test_demand_requires_watch_not_login_or_reads(self):
        device = {'Authorization': AUTH}
        viewer = {'Authorization': AUTH}
        self.assertEqual(self.request('GET', '/api/demand', headers={'Authorization': WRONG})[0], 401)
        self.assertEqual(self.request('GET', '/api/demand?token=x', headers=device)[0], 400)
        self.assertEqual(self.request('POST', '/api/watch', json.dumps({'viewer': 'tab-000000000001', 'action': 'heartbeat'}), {'Authorization': WRONG})[0], 401)
        _, headers, _ = self.request('POST', '/api/login', json.dumps({'account': 'car1', 'password': 'Password123'}))
        cookie = {'Cookie': headers['Set-Cookie'].split(';')[0]}
        self.request('GET', '/api/status', headers=cookie)
        self.request('GET', '/api/frame/0', headers=cookie)
        self.assertEqual(json.loads(self.request('GET', '/api/demand', headers=device)[2]), {'upload': False, 'viewers': 0, 'validForSeconds': 4, 'fps': 0, 'channels': []})
        jpeg = b'\xff\xd8xx\xff\xd9'
        self.assertEqual(self.request('POST', '/api/frame/0', jpeg, {**device, 'Content-Type': 'image/jpeg'})[0], 409)
        self.assertEqual(self.request('POST', '/api/watch', json.dumps({'viewer': 'tab-000000000001', 'action': 'heartbeat'}), cookie)[0], 204)
        self.assertTrue(json.loads(self.request('GET', '/api/demand', headers=device)[2])['upload'])
        self.assertEqual(self.request('POST', '/api/frame/0', jpeg, {**device, 'Content-Type': 'image/jpeg'})[0], 204)
        self.assertEqual(self.request('POST', '/api/watch', json.dumps({'viewer': 'tab-000000000001', 'action': 'leave'}), viewer)[0], 403)
        self.assertEqual(self.request('POST', '/api/watch', json.dumps({'viewer': 'tab-000000000002', 'action': 'heartbeat'}), viewer)[0], 204)
        self.assertEqual(self.request('POST', '/api/watch', json.dumps({'viewer': 'tab-000000000001', 'action': 'leave'}), cookie)[0], 204)
        self.assertEqual(json.loads(self.request('GET', '/api/demand', headers=device)[2])['viewers'], 1)
        self.request('POST', '/api/watch', json.dumps({'viewer': 'tab-000000000002', 'action': 'leave'}), viewer)
        self.assertFalse(json.loads(self.request('GET', '/api/demand', headers=device)[2])['upload'])
        self.assertTrue(all(item is None for item in self.car.frames))

    def test_upload_rechecks_demand_after_body_read_and_lease_cap(self):
        viewer = {'Authorization': AUTH}
        self.request('POST', '/api/watch', json.dumps({'viewer': 'read-race-0000001', 'action': 'heartbeat'}), viewer)
        connection = http.client.HTTPConnection(*self.server.server_address, timeout=3)
        connection.putrequest('POST', '/api/frame/0')
        connection.putheader('Authorization', AUTH)
        connection.putheader('Content-Type', 'image/jpeg')
        connection.putheader('Content-Length', '6')
        connection.endheaders()
        connection.send(b'\xff\xd8')
        time.sleep(0.1)
        with self.server.lock:
            self.car.leases['read-race-0000001'] = ('bearer', time.monotonic() - 1)
        connection.send(b'xx\xff\xd9')
        response = connection.getresponse()
        self.assertEqual(response.status, 409)
        response.read()
        connection.close()
        self.assertTrue(all(item is None for item in self.car.frames))
        with self.server.lock:
            self.car.leases = {f'capacity-{i:08d}': ('bearer', time.monotonic() + 12) for i in range(128)}
        self.assertEqual(self.request('POST', '/api/watch', json.dumps({'viewer': 'capacity-extra', 'action': 'heartbeat'}), viewer)[0], 400)
        self.assertEqual(self.request('POST', '/api/watch', json.dumps({'viewer': 'capacity-extra001', 'action': 'heartbeat'}), viewer)[0], 429)
        self.assertTrue(all(item is None for item in self.car.frames))

    def test_lease_expiry_session_ownership_and_validation(self):
        viewer = {'Authorization': AUTH}
        device = {'Authorization': AUTH}
        for identifier in ('short', 'x' * 129, 'x' * 15 + '中', 'x' * 15 + '/'):
            self.assertEqual(self.request('POST', '/api/watch', json.dumps({'viewer': identifier, 'action': 'heartbeat'}), viewer)[0], 400)
        self.request('POST', '/api/watch', json.dumps({'viewer': 'expiry-0000000001', 'action': 'heartbeat'}), viewer)
        with self.server.lock:
            owner, _ = self.car.leases['expiry-0000000001']
            self.car.leases['expiry-0000000001'] = (owner, time.monotonic() - 1)
        self.assertFalse(json.loads(self.request('GET', '/api/demand', headers=device)[2])['upload'])
        _, headers, _ = self.request('POST', '/api/login', json.dumps({'account': 'car1', 'password': 'Password123'}))
        cookie = {'Cookie': headers['Set-Cookie'].split(';')[0]}
        self.request('POST', '/api/watch', json.dumps({'viewer': 'session-000000001', 'action': 'heartbeat'}), cookie)
        with self.server.lock:
            for session in self.server.sessions:
                self.server.sessions[session] = time.time() - 1
        self.assertFalse(json.loads(self.request('GET', '/api/demand', headers=device)[2])['upload'])

    def test_continuous_upload_and_mjpeg_delivery(self):
        auth = {'Authorization': AUTH}
        viewer = 'continuous-viewer01'
        self.request('POST','/api/watch',json.dumps({'viewer':viewer,'action':'heartbeat','fps':20}),auth)
        import socket
        upload = socket.create_connection(self.server.server_address, timeout=3)
        upload.sendall(('POST /api/publish HTTP/1.1\r\nHost: localhost\r\nAuthorization: '+ AUTH +'\r\nContent-Type: application/x-c11-jpeg-stream\r\nTransfer-Encoding: chunked\r\nExpect: 100-continue\r\n\r\n').encode())
        incoming = upload.makefile('rb')
        self.assertIn(b'100', incoming.readline())
        self.assertEqual(incoming.readline(), b'\r\n')
        jpeg = b'\xff\xd8fixture\xff\xd9'
        for channel in range(4):
            payload = bytes([channel])+jpeg
            packet=len(payload).to_bytes(4,'big')+payload
            upload.sendall(format(len(packet),'x').encode()+b'\r\n'+packet+b'\r\n')
        deadline = time.monotonic()+2
        while sum(self.car.accepted) < 4 and time.monotonic()<deadline:
            time.sleep(.01)
        self.assertEqual(self.car.accepted,[1]*4)
        stream = http.client.HTTPConnection(*self.server.server_address, timeout=3)
        stream.request('GET','/api/stream/0/'+viewer,headers=auth)
        response = stream.getresponse()
        self.assertEqual(response.status,200)
        self.assertIn('multipart/x-mixed-replace',response.getheader('Content-Type'))
        self.assertEqual(response.readline(), b'--c11frame\r\n')
        while response.readline() != b'\r\n':
            pass
        self.assertEqual(response.read(len(jpeg)),jpeg)
        stream.close()
        self.request('POST','/api/watch',json.dumps({'viewer':viewer,'action':'heartbeat','fps':20,'channels':[2]}),auth)
        for channel in range(4):
            payload=bytes([channel])+jpeg
            packet=len(payload).to_bytes(4,'big')+payload
            upload.sendall(format(len(packet),'x').encode()+b'\r\n'+packet+b'\r\n')
        deadline=time.monotonic()+2
        while self.car.accepted[2]<2 and time.monotonic()<deadline:time.sleep(.01)
        self.assertEqual(self.car.accepted,[1,1,2,1])
        self.request('POST','/api/watch',json.dumps({'viewer':viewer,'action':'leave'}),auth)
        payload=b'\x00'+jpeg
        try:
            packet=len(payload).to_bytes(4,'big')+payload
            upload.sendall(format(len(packet),'x').encode()+b'\r\n'+packet+b'\r\n')
        except OSError:
            pass
        time.sleep(.1)
        self.assertEqual(self.car.accepted,[1,1,2,1])
        incoming.close();upload.close()

    def test_single_channel_demand_upload_and_stream_gates(self):
        viewer={'Authorization':AUTH}
        device={'Authorization':AUTH,'Content-Type':'image/jpeg'}
        identifier='focus-viewer-0001'
        for channels in ([],[0,0],[True],[4],['2'],None):
            self.assertEqual(self.request('POST','/api/watch',json.dumps({'viewer':identifier,'action':'heartbeat','channels':channels}),viewer)[0],400)
        self.assertEqual(self.request('POST','/api/watch',json.dumps({'viewer':identifier,'action':'heartbeat','fps':20,'channels':[2]}),viewer)[0],204)
        demand=json.loads(self.request('GET','/api/demand',headers=device)[2])
        self.assertEqual(demand['channels'],[2])
        self.assertEqual(self.request('GET','/api/stream/0/'+identifier,headers=viewer)[0],409)
        jpeg=b'\xff\xd8focus\xff\xd9'
        self.assertEqual(self.request('POST','/api/frame/0',jpeg,device)[0],409)
        self.assertEqual(self.request('POST','/api/frame/2',jpeg,device)[0],204)
        self.request('POST','/api/watch',json.dumps({'viewer':'focus-other-00001','action':'heartbeat','channels':[3]}),viewer)
        self.assertEqual(json.loads(self.request('GET','/api/demand',headers=device)[2])['channels'],[2,3])
        self.request('POST','/api/watch',json.dumps({'viewer':identifier,'action':'heartbeat','channels':[0,1,2,3]}),viewer)
        self.assertEqual(json.loads(self.request('GET','/api/demand',headers=device)[2])['channels'],[0,1,2,3])

    def test_stream_packet_lengths_survive_split_and_merged_http_chunks(self):
        import socket
        self.request('POST', '/api/watch', json.dumps({'viewer': 'rechunk-viewer-001', 'action': 'heartbeat'}), {'Authorization': AUTH})
        upload = socket.create_connection(self.server.server_address, timeout=3)
        try:
            upload.sendall(('POST /api/publish HTTP/1.1\r\nHost: localhost\r\nAuthorization: ' + AUTH + '\r\nContent-Type: application/x-c11-jpeg-stream\r\nTransfer-Encoding: chunked\r\nExpect: 100-continue\r\n\r\n').encode())
            incoming = upload.makefile('rb')
            self.assertIn(b'100', incoming.readline())
            self.assertEqual(incoming.readline(), b'\r\n')
            packets = b''
            for channel in (0, 1):
                payload = bytes([channel]) + b'\xff\xd8rechunk\xff\xd9'
                packets += len(payload).to_bytes(4, 'big') + payload
            for chunk in (packets[:2], packets[2:5], packets[5:9], packets[9:]):
                upload.sendall(f'{len(chunk):x}\r\n'.encode() + chunk + b'\r\n')
            upload.sendall(b'0\r\n\r\n')
            self.assertIn(b'204', incoming.readline())
            self.assertEqual(self.car.accepted, [1, 1, 0, 0])
            incoming.close()
        finally:
            upload.close()

    def test_requested_fps_uses_highest_live_viewer(self):
        auth = {'Authorization': AUTH}
        device = {'Authorization': AUTH}
        for fps in (0, 2, 30, True, '5', None):
            self.assertEqual(self.request('POST', '/api/watch', json.dumps({'viewer':'fps-viewer-000001','action':'heartbeat','fps':fps}), auth)[0], 400)
        for viewer, fps in [('fps-viewer-000001', 3), ('fps-viewer-000002', 20)]:
            self.assertEqual(self.request('POST', '/api/watch', json.dumps({'viewer':viewer,'action':'heartbeat','fps':fps}), auth)[0], 204)
        self.assertEqual(json.loads(self.request('GET', '/api/demand', headers=device)[2])['fps'], 20)
        self.request('POST', '/api/watch', json.dumps({'viewer':'fps-viewer-000002','action':'leave'}), auth)
        self.assertEqual(json.loads(self.request('GET', '/api/demand', headers=device)[2])['fps'], 3)
        with self.server.lock:
            self.car.leases['fps-viewer-000001'] = ('bearer', time.monotonic()-1)
        self.assertEqual(json.loads(self.request('GET', '/api/demand', headers=device)[2])['fps'], 0)

    def test_leave_blocks_late_heartbeat_but_new_generation_can_watch(self):
        auth = {'Authorization': AUTH}
        device = {'Authorization': AUTH}
        old = 'generation-old-0001'
        for action in ('heartbeat', 'leave'):
            self.assertEqual(self.request('POST', '/api/watch', json.dumps({'viewer':old, 'action':action, 'fps':5}), auth)[0], 204)
        self.assertEqual(self.request('POST', '/api/watch', json.dumps({'viewer':old,'action':'heartbeat','fps':5}), auth)[0], 409)
        self.assertFalse(json.loads(self.request('GET','/api/demand',headers=device)[2])['upload'])
        self.assertEqual(self.request('POST', '/api/watch', json.dumps({'viewer':'fps-fifteen-00001','action':'heartbeat','fps':15}), auth)[0], 204)
        self.assertEqual(json.loads(self.request('GET','/api/demand',headers=device)[2])['fps'], 15)
        self.request('POST','/api/watch',json.dumps({'viewer':'fps-fifteen-00001','action':'leave'}),auth)
        new = 'generation-new-0001'
        self.assertEqual(self.request('POST', '/api/watch', json.dumps({'viewer':new,'action':'heartbeat','fps':5}), auth)[0], 204)
        self.request('POST','/api/watch',json.dumps({'viewer':old,'action':'leave'}),auth)
        self.assertEqual(json.loads(self.request('GET','/api/demand',headers=device)[2])['viewers'], 1)


if __name__ == '__main__':
    unittest.main()
