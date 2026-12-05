"""Windowless Android UHID controls using the pinned scrcpy 5.0.1 server.

Only phone sockets receive input; no desktop input API or window is used.
Protocol reference: Genymobile/scrcpy v5.0.1 control_msg.c and develop.md.
"""
import argparse
import json
import socket
import struct
import subprocess
import time
import secrets
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from .mobile_bridge import ADB, SCRCPY, connect

# Single contact digitizer: tip, contact id, absolute X/Y (0..32767).
TOUCH = bytes.fromhex('050d0904a1010922a102094215002501750195018102950781030951750895011500257f810205010930093116000026ff7f751095028102c0050d095415002501750895018102c0')
KEYBOARD = bytes.fromhex('05010906a101050719e029e71500250175019508810295017508810395067508150025650507190029658100c0')


class BackgroundControl:
    def __init__(self, endpoint=None):
        self.endpoint = connect(endpoint)
        self.proc = None
        self.sock = None
        self.port = None

    def adb(self, *args, binary=False):
        r = subprocess.run([str(ADB), '-s', self.endpoint, *args], capture_output=True,
                           timeout=40, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        if r.returncode:
            raise RuntimeError(r.stderr.decode(errors='replace'))
        return r.stdout if binary else r.stdout.decode(errors='replace').strip()

    def __enter__(self):
        self.adb('push', str(SCRCPY.parent / 'scrcpy-server'), '/data/local/tmp/one-bg-server.jar')
        scid=f'{secrets.randbits(30):08x}'
        self.port = int(self.adb('forward', 'tcp:0', 'localabstract:scrcpy_'+scid))
        self.log = open(Path.cwd()/'mobile-background-server.log','ab')
        self.proc = subprocess.Popen([str(ADB), '-s', self.endpoint, 'shell',
            'CLASSPATH=/data/local/tmp/one-bg-server.jar', 'app_process', '/',
            'com.genymobile.scrcpy.Server', '5.0.1', 'scid='+scid,
            'video=false', 'audio=false', 'control=true', 'tunnel_forward=true',
            'clipboard_autosync=false', 'cleanup=false'],
            stdout=self.log, stderr=self.log,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        try:
            for _ in range(30):
                try:
                    s = socket.create_connection(('127.0.0.1', self.port), timeout=1)
                    if s.recv(1) == b'\0':
                        self.sock = s
                        break
                    s.close()
                    time.sleep(.2)
                except OSError:
                    time.sleep(.1)
            if not self.sock:
                raise RuntimeError('Phone control socket did not start')
            # Device name is sent on the sole (control) socket.
            name = b''
            while len(name) < 64:
                chunk = self.sock.recv(64-len(name))
                if not chunk: raise RuntimeError('Incomplete device handshake')
                name += chunk
            self.create(71, 'ONE absolute touch', TOUCH)
            self.create(72, 'ONE keyboard', KEYBOARD)
            time.sleep(1.5)
            return self
        except Exception:
            self.__exit__(None, None, None)
            raise

    def create(self, ident, name, descriptor):
        name = name.encode()
        self.sock.sendall(struct.pack('>BHHHB',12,ident,0,0,len(name))+name+struct.pack('>H',len(descriptor))+descriptor)

    def report(self, ident, report):
        self.sock.sendall(struct.pack('>BHH',13,ident,len(report))+report)

    def tap(self,x,y,width=1080,height=2400):
        if not (0<=x<width and 0<=y<height): raise ValueError('Point outside phone display')
        point=struct.pack('<HH',round(x*32767/(width-1)),round(y*32767/(height-1)))
        self.report(71,b'\x01\x00'+point+b'\x01')
        time.sleep(.3)
        self.report(71,b'\x00\x00'+point+b'\x01')
        time.sleep(.7)

    def key(self,usage,modifier=0):
        self.report(72,bytes([modifier,0,usage,0,0,0,0,0]))
        time.sleep(.04)
        self.report(72,bytes(8))

    def text(self,text):
        for c in text:
            if c.isascii() and c.isalpha(): self.key(ord(c.lower())-97+4,2 if c.isupper() else 0)
            elif c in '1234567890': self.key(30+'1234567890'.index(c))
            elif c==' ': self.key(44)
            else: raise ValueError('Only ASCII search text supported')

    def __exit__(self,*_):
        if self.sock: self.sock.close()
        if self.proc:
            self.proc.terminate()
            self.proc.wait(timeout=5)
        if self.port: self.adb('forward','--remove',f'tcp:{self.port}')
        if hasattr(self,'log'): self.log.close()


def main():
    p=argparse.ArgumentParser()
    p.add_argument('action',choices=['tap','key','text','screenshot','xml','serve'])
    p.add_argument('values',nargs='*')
    p.add_argument('--endpoint')
    a=p.parse_args()
    if a.action=='serve':
        state_path=Path(a.values[0]).resolve()
        with BackgroundControl(a.endpoint) as control:
            token=secrets.token_urlsafe(32)
            class Handler(BaseHTTPRequestHandler):
                def log_message(self,*args): pass
                def do_POST(self):
                    if self.headers.get('Authorization')!='Bearer '+token:
                        self.send_error(403);return
                    try:
                        row=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                        action=row['action']
                        if action=='tap':control.tap(int(row['x']),int(row['y']))
                        elif action=='key':control.key(int(row['usage']))
                        elif action=='text':control.text(row['text'])
                        elif action=='screenshot':
                            data=control.adb('exec-out','screencap','-p',binary=True)
                            self.send_response(200);self.end_headers();self.wfile.write(data);return
                        elif action=='status':
                            if control.proc.poll() is not None or control.adb('get-state')!='device':
                                raise RuntimeError('PHONE_DISCONNECTED')
                        else:raise ValueError('Unsupported action')
                        data=json.dumps({'status':'OK','desktop_input':False,'action':action}).encode()
                        self.send_response(200);self.end_headers();self.wfile.write(data)
                    except Exception as exc:
                        self.send_error(400,str(exc))
            server=HTTPServer(('127.0.0.1',0),Handler)
            state_path.parent.mkdir(parents=True,exist_ok=True)
            temporary=state_path.with_name(state_path.name+'.tmp')
            temporary.write_text(json.dumps({'url':f'http://127.0.0.1:{server.server_port}',
                'token':token,'endpoint':control.endpoint}),encoding='utf-8')
            temporary.replace(state_path)
            print('BACKGROUND_SERVER_READY',flush=True)
            try:server.serve_forever()
            finally:
                server.server_close()
                # A retired controller must not erase its successor's state.
                try:
                    if json.loads(state_path.read_text(encoding='utf-8')).get('token')==token:
                        state_path.unlink(missing_ok=True)
                except (OSError,ValueError):pass
        return
    if a.action in {'screenshot','xml'}:
        c=BackgroundControl(a.endpoint)
        path=Path(a.values[0]);path.parent.mkdir(parents=True,exist_ok=True)
        if a.action=='screenshot': path.write_bytes(c.adb('exec-out','screencap','-p',binary=True))
        else:
            c.adb('shell','uiautomator','dump','/sdcard/one-window.xml')
            path.write_text(c.adb('shell','cat','/sdcard/one-window.xml'),encoding='utf-8')
        print(path)
        return
    with BackgroundControl(a.endpoint) as c:
        if a.action=='tap': c.tap(*map(int,a.values))
        elif a.action=='key': c.key(int(a.values[0]))
        else: c.text(' '.join(a.values))
        time.sleep(.4)
    print(json.dumps({'status':'SENT','action':a.action,'desktop_input':False}))


if __name__=='__main__':main()
