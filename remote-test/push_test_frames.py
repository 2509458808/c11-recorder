"""Inject clearly labelled synthetic frames; no camera or production settings changes."""
import argparse
import base64
import re
from concurrent.futures import ThreadPoolExecutor
import getpass
import json
import os
from pathlib import Path
import sys
import socket
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Upload four TEST channels, alternating A/B frames at the requested FPS.')
    parser.add_argument('--url', default='http://127.0.0.1:8888')
    parser.add_argument('--account', default=os.environ.get('VEHICLE_ACCOUNT', ''), help='registered vehicle account')
    parser.add_argument('--duration', type=int, default=300, help='seconds (1..3600); Ctrl+C stops early')
    parser.add_argument('--ask-password', action='store_true', help='enter password locally without displaying it')
    args = parser.parse_args()
    url = urllib.parse.urlsplit(args.url)
    if url.scheme not in ('http', 'https') or not url.hostname or url.username or url.password or url.query or url.fragment or url.path not in ('', '/'):
        parser.error('--url must be an HTTP/HTTPS root address')
    if not 1 <= args.duration <= 3600:
        parser.error('--duration must be 1..3600 seconds')
    password = getpass.getpass('Password (input hidden): ') if args.ask_password else os.environ.get('VEHICLE_PASSWORD', '')
    if not re.fullmatch(r'[A-Za-z0-9_.-]{1,64}', args.account) or not 8 <= len(password) <= 128:
        parser.error('Provide --account and --ask-password (or VEHICLE_ACCOUNT / VEHICLE_PASSWORD for local tests)')
    token = base64.b64encode((args.account + ':' + password).encode('utf-8')).decode('ascii')
    directory = Path(__file__).resolve().parent / 'frames'
    frames = [[(directory / ('ch%d_%s.jpg' % (channel, state))).read_bytes() for state in ('a', 'b')] for channel in range(4)]
    opener = urllib.request.build_opener(NoRedirect())
    control_pool=ThreadPoolExecutor(max_workers=1)
    control_future=None
    control_response=None
    count = 0
    next_poll = 0
    demand_until = 0
    watching = False
    stream = None
    reported_fps = None
    requested_channels = [0,1,2,3]
    counts = [0]*4
    previous_counts = [0]*4
    print('On-demand TEST publisher. No viewers = no JPEG uploads. Open the webpage to start. Ctrl+C stops.', flush=True)
    try:
        fps = 5
        tick = 0
        frame_due = 0
        last_report = time.monotonic()
        reported_count = 0
        end = time.monotonic() + args.duration
        while time.monotonic() < end:
            started = time.monotonic()
            if started >= next_poll and control_future is None:
                demand_request = urllib.request.Request(args.url.rstrip('/') + '/api/demand', headers={'Authorization': 'Basic ' + token, 'Cache-Control': 'no-cache'})
                control_future=control_pool.submit(opener.open,demand_request,timeout=5)
            if control_future is not None and control_future.done() and control_response is None:
                try:
                    control_response=control_future.result()
                except Exception:
                    pass
                else:
                    control_future=control_pool.submit(control_response.read,4097)
            if control_future is not None and control_future.done():
                try:
                    data = control_future.result()
                    if len(data)>4096:
                        raise ValueError('Invalid demand response')
                    demand = json.loads(data)
                    if type(demand.get('upload')) is not bool or type(demand.get('validForSeconds')) is not int or not 1 <= demand['validForSeconds'] <= 5:
                        raise ValueError('Invalid demand response')
                    wanted = demand['upload']
                    fps = demand.get('fps', 1)
                    requested_channels = demand.get('channels',[0,1,2,3])
                    if not isinstance(requested_channels,list) or any(type(ch) is not int or ch not in (0,1,2,3) for ch in requested_channels):
                        raise ValueError('Invalid demand channels')
                    if type(fps) is not int or (wanted and fps not in (1, 3, 5, 10, 15, 20)):
                        raise ValueError('Invalid demand fps')
                    demand_until = time.monotonic() + demand['validForSeconds'] if wanted else 0
                    next_poll = time.monotonic() + (1 if wanted else 10)
                    if wanted != watching or tick == 0:
                        print('Viewer connected: uploading TEST images.' if wanted else 'No viewers: waiting, JPEG uploads stopped.', flush=True)
                    watching = wanted
                    if wanted and fps != reported_fps:
                        print('Target FPS per channel: %d (continuous connection)' % fps, flush=True)
                        reported_fps = fps
                except urllib.error.HTTPError as error:
                    demand_until = 0
                    if error.code in (401, 404):
                        print('Demand HTTP %d: check vehicle account/password and upgrade the server to the on-demand version.' % error.code, file=sys.stderr)
                        sys.exit(1)
                    next_poll = time.monotonic() + 10
                    print('Demand check failed; image uploads paused.', flush=True)
                except (OSError, ValueError):
                    demand_until = 0
                    next_poll = time.monotonic() + 10
                    print('Demand connection failed; image uploads paused.', flush=True)
                finally:
                    if control_response is not None:control_response.close();control_response=None
                    control_future=None
            if time.monotonic() >= demand_until:
                if stream is not None:
                    stream.close(); stream = None
                time.sleep(max(0,min(.02 if control_future is not None else 1,1-(time.monotonic()-started))))
                continue
            if started < frame_due:
                time.sleep(min(.02,frame_due-started))
                continue
            tick += 1
            try:
                if stream is None:
                    stream = socket.create_connection((url.hostname, url.port or (443 if url.scheme == 'https' else 80)),timeout=3)
                    stream.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
                    if url.scheme == 'https':
                        stream = ssl.create_default_context().wrap_socket(stream,server_hostname=url.hostname)
                    headers = ('POST /api/publish HTTP/1.1\r\nHost: '+url.netloc+'\r\nAuthorization: Basic '+token+'\r\nContent-Type: application/x-c11-jpeg-stream\r\nTransfer-Encoding: chunked\r\nExpect: 100-continue\r\nConnection: close\r\n\r\n')
                    stream.sendall(headers.encode('ascii'))
                    incoming = stream.makefile('rb')
                    first = incoming.readline(256)
                    size = len(first)
                    while True:
                        line = incoming.readline(256);size += len(line)
                        if not line or line == b'\r\n': break
                        if size > 4096: raise OSError('Invalid stream handshake')
                    incoming.close()
                    if b' 100 ' not in first:
                        raise OSError('Stream handshake failed; upgrade server: '+first.decode('ascii',errors='replace').strip())
                for channel in requested_channels:
                    if time.monotonic() >= demand_until: break
                    payload = bytes([channel])+frames[channel][tick % 2]
                    packet = len(payload).to_bytes(4, 'big') + payload
                    stream.sendall(format(len(packet),'x').encode()+b'\r\n'+packet+b'\r\n')
                    count += 1
                    counts[channel] += 1
            except (OSError, ValueError) as error:
                if stream is not None: stream.close();stream = None
                demand_until = 0;next_poll = time.monotonic()+3
                print('Continuous upload paused: '+str(error),flush=True)
            if time.monotonic()-last_report >= 5:
                measured = [round((counts[i]-previous_counts[i])/(time.monotonic()-last_report),1) for i in range(4)]
                print('Target=%d FPS; channels=%s; actual sent FPS [0,1,2,3]=%s; uploads=%d' % (fps,requested_channels,measured,count),flush=True)
                last_report=time.monotonic();reported_count=count;previous_counts=list(counts)
            interval = 1/max(1,fps)
            frame_due = max(started-interval,frame_due)+interval
            time.sleep(max(0,min(.02,frame_due-time.monotonic())))
    except KeyboardInterrupt:
        pass
    finally:
        control_pool.shutdown(wait=False,cancel_futures=True)
        if control_response is not None:control_response.close()
        if stream is not None: stream.close()
    print('Test ended. No more image uploads.', flush=True)
