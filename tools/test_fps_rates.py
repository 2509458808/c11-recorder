"""Measure real per-channel upload and MJPEG delivery with slow HTTP acknowledgements."""
import base64
import http.client
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from server.main import RecorderServer,Handler
from server.accounts import create_record
AUTH = "Basic " + base64.b64encode(b"fixture:Password123").decode()

if __name__ == '__main__':
    original = Handler.reply
    def slow_reply(self,*args,**kwargs):
        time.sleep(.1)
        return original(self,*args,**kwargs)
    Handler.reply = slow_reply
    server=RecorderServer(('127.0.0.1',0),{'fixture': create_record('Password123')},secure_cookie=False)
    car=server.cars['fixture']
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    fps=1;channels=[0,1,2,3];running=True;deliveries=[];publisher=None
    def heartbeat():
        while running:
            connection=http.client.HTTPConnection(*server.server_address,timeout=3)
            connection.request('POST','/api/watch',json.dumps({'viewer':'fps-measure-viewer01','action':'heartbeat','fps':fps,'channels':channels}),{'Authorization':AUTH})
            response=connection.getresponse();response.read();connection.close();time.sleep(.5)
    watcher=threading.Thread(target=heartbeat,daemon=True);watcher.start();time.sleep(.3)
    def receive():
        connection=http.client.HTTPConnection(*server.server_address,timeout=5)
        try:
            connection.request('GET','/api/stream/0/fps-measure-viewer01',headers={'Authorization':AUTH})
            response=connection.getresponse();assert response.status==200
            while running:
                boundary=response.readline()
                if not boundary:break
                if boundary!=b'--c11frame\r\n':continue
                length=0
                while True:
                    line=response.readline()
                    if line==b'\r\n':break
                    if line.lower().startswith(b'content-length:'):length=int(line.split(b':')[1])
                assert len(response.read(length))==length
                response.read(2);deliveries.append(time.monotonic())
        finally:connection.close()
    reader=threading.Thread(target=receive,daemon=True);reader.start()
    try:
        publisher=subprocess.Popen([sys.executable,'remote-test/push_test_frames.py','--url',f'http://127.0.0.1:{server.server_port}','--duration','42'],env={**os.environ,'VEHICLE_ACCOUNT':'fixture','VEHICLE_PASSWORD':'Password123'},stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
        for target in (1,5,15,20):
            fps=target;time.sleep(4)
            before=list(car.accepted);start=time.monotonic();delivered=len(deliveries)
            time.sleep(3)
            elapsed=time.monotonic()-start
            rates=[round((current-old)/elapsed,1) for current,old in zip(car.accepted,before)]
            rate=(len(deliveries)-delivered)/elapsed
            print(f'Target={target}; actual upload={rates}; actual MJPEG delivery={rate:.1f} FPS',flush=True)
            assert all(target*.9 <= value <= target*1.25 for value in rates),(target,rates)
            assert target*.9 <= rate <= target*1.25,(target,rate)
        channels=[2];time.sleep(3)
        before=list(car.accepted);start=time.monotonic();time.sleep(3)
        focused=[round((current-old)/(time.monotonic()-start),1) for current,old in zip(car.accepted,before)]
        print('Focused channel2 actual FPS: '+str(focused),flush=True)
        assert focused[0]==0 and focused[1]==0 and focused[3]==0 and focused[2]>=18,focused
        print('PASS: actual 1/5/15/20 FPS upload and browser stream delivery with 100ms HTTP response delay',flush=True)
    finally:
        running=False;watcher.join(timeout=3)
        if publisher and publisher.poll() is None:publisher.terminate();publisher.wait(timeout=5)
        server.shutdown();server.server_close();thread.join();reader.join(timeout=6)
        Handler.reply=original
