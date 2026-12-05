"""Exercise real publishers against an isolated HTTP fixture, never cloud credentials."""
import argparse
import base64
import http.client
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.main import RecorderServer, Handler
from server.accounts import create_record
AUTH = "Basic " + base64.b64encode(b"fixture:Password123").decode()

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--android', action='store_true')
    args = parser.parse_args()
    events = []
    original = Handler.reply
    def reply(self, status, *values, **kwargs):
        if self.command == 'POST' and self.path.startswith('/api/frame/'):
            events.append((time.monotonic(), self.path, status))
        return original(self, status, *values, **kwargs)
    Handler.reply = reply
    server = RecorderServer(('127.0.0.1', 0), {'fixture': create_record('Password123')}, secure_cookie=False)
    car = server.cars['fixture']
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_port
    root = Path(__file__).resolve().parents[1]
    process = None
    try:
        if args.android:
            subprocess.run(['adb','-s','emulator-5556','reverse',f'tcp:{port}',f'tcp:{port}'],check=True)
            command = ['adb','-s','emulator-5556','shell','am','instrument','-w','-e','url',f'http://127.0.0.1:{port}','-e','account','fixture','-e','password','Password123','cn.personal.c11recorder/.RemoteDemandTest']
        else:
            command = [sys.executable,str(root/'remote-test/push_test_frames.py'),'--url',f'http://127.0.0.1:{port}','--duration','32']
        process = subprocess.Popen(command, env={**os.environ,'VEHICLE_ACCOUNT':'fixture','VEHICLE_PASSWORD':'Password123'}, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        started = time.monotonic()
        time.sleep(4)
        assert not events and car.stream_packets == 0, 'Idle publisher sent JPEG data'
        print('PASS: initial idle has zero JPEG requests', flush=True)
        for _ in range(7):
            connection = http.client.HTTPConnection('127.0.0.1',port,timeout=3)
            connection.request('POST','/api/watch',json.dumps({'viewer':'fixture-demand-0001','action':'heartbeat','fps':5}),{'Authorization':AUTH})
            response = connection.getresponse(); assert response.status == 204; response.read(); connection.close()
            time.sleep(2)
        accepted = sum(car.accepted)
        assert all(count > 0 for count in car.accepted), car.accepted
        print('PASS: watching receives all four channels; accepted='+str(accepted), flush=True)
        connection = http.client.HTTPConnection('127.0.0.1',port,timeout=3)
        connection.request('POST','/api/watch',json.dumps({'viewer':'fixture-demand-0001','action':'leave'}),{'Authorization':AUTH})
        response=connection.getresponse(); assert response.status==204; response.read(); connection.close()
        time.sleep(5)
        stopped = (len(events), car.stream_packets)
        output,_ = process.communicate(timeout=20)
        assert (len(events), car.stream_packets) == stopped, 'Publisher continued JPEG requests after cached permission expired'
        assert process.returncode == 0, output
        if args.android:
            assert 'INSTRUMENTATION_CODE: -1' in output, output
        print('PASS: last viewer leaves, JPEG requests stop; '+('Android' if args.android else 'local publisher'), flush=True)
    finally:
        if process and process.poll() is None:
            process.terminate(); process.wait(timeout=5)
        if args.android:
            subprocess.run(['adb','-s','emulator-5556','reverse','--remove',f'tcp:{port}'],check=False)
        server.shutdown(); server.server_close(); thread.join()
        Handler.reply = original
