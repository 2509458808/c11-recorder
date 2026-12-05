"""Real streams with a 4.5 Mbps cap per channel: compare original-size and compact JPEGs."""
import base64
import http.client
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from server.main import RecorderServer,Handler
from server.accounts import create_record
AUTH = "Basic " + base64.b64encode(b"fixture:Password123").decode()

if __name__ == '__main__':
    setup=Handler.setup
    class ThrottledWriter:
        def __init__(self,writer):self.writer=writer
        def write(self,data):
            if data.startswith(b'--c11frame'):
                time.sleep(len(data)*8/4500000)
            return self.writer.write(data)
        def __getattr__(self,name):return getattr(self.writer,name)
    def slow_setup(self):
        setup(self);self.wfile=ThrottledWriter(self.wfile)
    Handler.setup=slow_setup
    server=RecorderServer(('127.0.0.1',0),{'fixture': create_record('Password123')},secure_cookie=False)
    car=server.cars['fixture']
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    running=True;received=[];publisher=None
    def heartbeat():
        while running:
            connection=http.client.HTTPConnection(*server.server_address,timeout=3)
            connection.request('POST','/api/watch',json.dumps({'viewer':'bandwidth-viewer01','action':'heartbeat','fps':20}),{'Authorization':AUTH})
            response=connection.getresponse();response.read();connection.close();time.sleep(1)
    watcher=threading.Thread(target=heartbeat,daemon=True);watcher.start();time.sleep(.1)
    def read_stream():
        connection=http.client.HTTPConnection(*server.server_address,timeout=5)
        try:
            connection.request('GET','/api/stream/0/bandwidth-viewer01',headers={'Authorization':AUTH})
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
                response.read(length);response.read(2);received.append(time.monotonic())
        finally:connection.close()
    reader=threading.Thread(target=read_stream,daemon=True);reader.start()
    try:
        compact=Path('remote-test/frames/ch0_a.jpg').read_bytes()
        # A valid JPEG comment restores the original approx60KB transmission size.
        padding=b'x'*(60000-len(compact)-4)
        large=compact[:2]+b'\xff\xfe'+(len(padding)+2).to_bytes(2,'big')+padding+compact[2:]
        for label,jpeg in [('old60KB',large),('compact18KB',compact)]:
            end=time.monotonic()+4;next_due=time.monotonic()
            start=time.monotonic();before=len(received)
            while time.monotonic()<end:
                with server.changed:
                    server.frames[0]=(jpeg,time.time());car.accepted[0]+=1;server.changed.notify_all()
                next_due+=.05;time.sleep(max(0,next_due-time.monotonic()))
            rate=(len(received)-before)/(time.monotonic()-start)
            print(f'{label}: downstream {rate:.1f} FPS at4.5Mbps/channel',flush=True)
            if label=='old60KB':assert 7<=rate<=11,rate
            else:assert rate>=18,rate
    finally:
        running=False;watcher.join(timeout=3)
        connection=http.client.HTTPConnection(*server.server_address,timeout=3)
        connection.request('POST','/api/watch',json.dumps({'viewer':'bandwidth-viewer01','action':'leave'}),{'Authorization':AUTH})
        response=connection.getresponse();response.read();connection.close()
        server.shutdown();server.server_close();thread.join();reader.join(timeout=6);Handler.setup=setup
