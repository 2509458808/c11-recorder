"""Optional real Caddy regression: continuous upload must exceed 1 MB."""
import argparse
import base64
import http.client
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.accounts import create_record
from server.main import RecorderServer, Handler


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--caddy', default='build/caddy-test/caddy.exe')
    parser.add_argument('--original', action='store_true', help='reproduce the old all-path body limit')
    args = parser.parse_args()
    original_reply = Handler.reply
    def diagnostic_reply(self, status, *values, **kwargs):
        if self.path == '/api/publish':
            print('Publish response:', status, 'transfer:', self.headers.get('Transfer-Encoding'), 'expect:', self.headers.get('Expect'), flush=True)
        return original_reply(self, status, *values, **kwargs)
    Handler.reply = diagnostic_reply
    server = RecorderServer(('127.0.0.1', 0), {'fixture': create_record('Password123')}, trust_proxy=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    process = None
    upload = incoming = None
    try:
        with socket.socket() as reservation:
            reservation.bind(('127.0.0.1', 0))
            port = reservation.getsockname()[1]
        with tempfile.TemporaryDirectory() as directory:
            config = Path('server/Caddyfile').read_text(encoding='utf-8')
            config = config.replace('{$RECORDER_DOMAIN}', f'http://127.0.0.1:{port}').replace('recorder:8080', f'127.0.0.1:{server.server_port}')
            if args.original:
                config = config.replace('    @bounded not path /api/publish\n', '').replace('request_body @bounded', 'request_body')
            path = Path(directory) / 'Caddyfile'
            path.write_text('{\n admin off\n}\n' + config, encoding='utf-8')
            process = subprocess.Popen([str(Path(args.caddy).resolve()), 'run', '--config', str(path)],
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            deadline = time.monotonic() + 8
            while True:
                try:
                    connection = http.client.HTTPConnection('127.0.0.1', port, timeout=2)
                    connection.request('GET', '/')
                    response = connection.getresponse()
                    assert response.status == 200
                    response.read()
                    connection.close()
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(.1)
            auth = 'Basic ' + base64.b64encode(b'fixture:Password123').decode()
            connection = http.client.HTTPConnection('127.0.0.1', port, timeout=3)
            connection.request('POST', '/api/watch', json.dumps({'viewer': 'caddy-viewer-0001', 'action': 'heartbeat'}), {'Authorization': auth})
            response = connection.getresponse()
            assert response.status == 204
            response.read()
            connection.close()
            upload = socket.create_connection(('127.0.0.1', port), timeout=4)
            upload.sendall(('POST /api/publish HTTP/1.1\r\nHost: 127.0.0.1:' + str(port) + '\r\nAuthorization: ' + auth + '\r\nContent-Type: application/x-c11-jpeg-stream\r\nTransfer-Encoding: chunked\r\nExpect: 100-continue\r\n\r\n').encode())
            incoming = upload.makefile('rb')
            assert b'100' in incoming.readline()
            while incoming.readline() != b'\r\n':
                pass
            payload = b'\x00\xff\xd8' + b'x' * 49996 + b'\xff\xd9'
            packet = len(payload).to_bytes(4, 'big') + payload
            for _ in range(30):
                upload.sendall(f'{len(packet):x}\r\n'.encode() + packet + b'\r\n')
            upload.sendall(b'0\r\n\r\n')
            deadline = time.monotonic() + 3
            while server.cars['fixture'].accepted[0] < 30 and time.monotonic() < deadline:
                time.sleep(.01)
            assert server.cars['fixture'].accepted[0] == 30, server.cars['fixture'].accepted
            assert len(payload) * 30 > 1024 * 1024
            print('PASS: production Caddy route relayed 30 JPEGs / 1.5 MB in one continuous request')
    finally:
        if incoming:
            incoming.close()
        if upload:
            upload.close()
        if process:
            process.terminate()
            process.wait(timeout=5)
        server.shutdown()
        server.server_close()
        thread.join()
