"""Loopback-only render queue for the local Studio. Not a public web service."""
from __future__ import annotations
import http.server, json, mimetypes, os, queue, re, secrets, shutil, subprocess, sys, threading, time, urllib.parse, uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from .cli import RelayError, load_plan, save_json

STATIC = Path(__file__).resolve().parent / 'static'
OUTPUT_FILES = {'reel.mp4','mobile.mp4','cover.jpg','captions.srt','captions.vtt','captions.ass','timeline.json','timeline.csv','qc.json','review.html'}
MAX_BODY = 2*1024*1024

@dataclass
class Job:
    id: str
    title: str
    directory: Path
    manifest: Path
    output: Path
    preview: bool
    status: str='queued'
    current_shot:int=0
    total_shots:int=0
    created:float=field(default_factory=time.time)
    started:float|None=None
    finished:float|None=None
    error:str|None=None
    log:list[str]=field(default_factory=list)
    def public(self):
        return {'id':self.id,'title':self.title,'status':self.status,'preview':self.preview,'current_shot':self.current_shot,'total_shots':self.total_shots,'created':self.created,'error':self.error,'log':self.log[-10:],'review_url':f'/r/{self.id}/review.html' if self.status=='complete' else None}

def within(base:Path,path:Path)->Path:
    p=path.resolve()
    if not p.is_relative_to(base): raise RelayError('Path leaves the selected workspace')
    return p

class RenderQueue:
    def __init__(self,root):
        self.root=Path(root).resolve()
        if not self.root.is_dir():raise RelayError('Workspace directory does not exist')
        self.jobs={};self.lock=threading.RLock();self.pending=queue.Queue();self.worker=threading.Thread(target=self._worker,daemon=True);self.worker.start()
    def add(self,request):
        if not isinstance(request,dict):raise RelayError('Expected JSON object')
        sub=request.get('directory','.')
        if not isinstance(sub,str) or not sub.strip():raise RelayError('Directory must be relative to workspace')
        if Path(sub).is_absolute():raise RelayError('Use a relative workspace directory')
        directory=within(self.root,self.root/sub)
        if not directory.is_dir():raise RelayError('Project directory does not exist in workspace')
        data=request.get('manifest')
        if not isinstance(data,dict):raise RelayError('Manifest must be an object')
        if not isinstance(request.get('preview',True),bool):raise RelayError('preview must be boolean')
        # Validate all explicitly referenced assets before saving a job. Resolve symlinks.
        shots=data.get('shots',[])
        if not isinstance(shots,list):raise RelayError('shots must be an array')
        assets=[]
        for s in shots:
            if not isinstance(s,dict):raise RelayError('shot must be an object')
            assets.extend(s[k] for k in ('visual','voice') if s.get(k))
        subs=data.get('subtitles',{})
        if not isinstance(subs,dict):raise RelayError('subtitles must be an object')
        if subs.get('srt'):assets.append(subs['srt'])
        if data.get('background_audio'):assets.append(data['background_audio'])
        if data.get('dialogue_audio'):assets.append(data['dialogue_audio'])
        for x in assets:
            if not isinstance(x,str) or not x or Path(x).is_absolute():raise RelayError('Studio assets must use relative paths')
            within(self.root,directory/x)
        with self.lock:
            active=sum(j.status in ('queued','running') for j in self.jobs.values())
            if active>=20:raise RelayError('Queue limit: 20 active jobs')
            if len(self.jobs)>=100:raise RelayError('Session job limit: 100; restart Studio to clear history')
            jid=uuid.uuid4().hex; manifest=within(self.root,directory/f'.framerelay-{jid}.json');out=within(self.root,self.root/'.framerelay-output'/jid)
            # Never overwrite existing files; random names keep the user's manifest unchanged.
            with manifest.open('x',encoding='utf-8') as f:json.dump(data,f,ensure_ascii=False,indent=2)
            try:
                plan=load_plan(manifest,request.get('preview',True))
            except Exception:
                manifest.unlink(missing_ok=True);raise
            job=Job(jid,plan.title,directory,manifest,out,request.get('preview',True),total_shots=len(plan.shots));self.jobs[jid]=job;self.pending.put(jid);return job.public()
    def list(self):
        with self.lock:return [j.public() for j in self.jobs.values()]
    def cancel(self,jid):
        with self.lock:
            job=self.jobs.get(jid)
            if not job:raise RelayError('Job not found')
            if job.status!='queued':raise RelayError('Only queued jobs may be cancelled; a running render finishes normally')
            job.status='cancelled';job.finished=time.time();job.manifest.unlink(missing_ok=True);return job.public()
    def _worker(self):
        while True:
            jid=self.pending.get()
            try:
                with self.lock:
                    job=self.jobs[jid]
                    if job.status=='cancelled':continue
                    job.status='running';job.started=time.time()
                # Revalidate paths at execution time in case files or symlinks changed while queued.
                data=json.loads(job.manifest.read_text(encoding='utf-8'))
                paths=[s[k] for s in data['shots'] for k in ('visual','voice') if s.get(k)]
                if data.get('background_audio'):paths.append(data['background_audio'])
                if data.get('dialogue_audio'):paths.append(data['dialogue_audio'])
                if data.get('subtitles',{}).get('srt'):paths.append(data['subtitles']['srt'])
                for path in paths:within(self.root,job.directory/path)
                within(self.root,job.output);within(self.root,job.manifest)
                args=[sys.executable,'-m','framerelay','build',str(job.manifest),'--out',str(job.output),'--resume']+(['--preview'] if job.preview else [])
                env=os.environ.copy();pkg=str(Path(__file__).resolve().parents[1]);env['PYTHONPATH']=pkg+os.pathsep+env.get('PYTHONPATH','')
                # Do not expose secrets through the queue UI; all executable paths and switches are fixed.
                with subprocess.Popen(args,cwd=job.directory,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace',env=env) as proc:
                    assert proc.stdout is not None
                    for line in proc.stdout:
                        msg=line.strip()[:500];m=re.fullmatch(r'Shot (\d+)/(\d+)',msg)
                        with self.lock:
                            job.log=(job.log+[msg])[-100:]
                            if m:job.current_shot=int(m[1]);job.total_shots=int(m[2])
                    ret=proc.wait()
                with self.lock:
                    if ret==0 and (job.output/'reel.mp4').is_file() and (job.output/'review.html').is_file():job.status='complete'
                    else:job.status='failed';job.error='Render failed; see job log'
                    job.finished=time.time()
            except Exception as e:
                with self.lock:job.status='failed';job.error=str(e)[:500];job.finished=time.time()
            finally:self.pending.task_done()

class StudioHandler(http.server.BaseHTTPRequestHandler):
    server_version='FrameRelayStudio/0.3'
    @property
    def studio(self):return self.server.studio
    def log_message(self,fmt,*args):pass
    def _host_ok(self):
        port=self.server.server_port;return self.headers.get('Host','') in (f'127.0.0.1:{port}',f'localhost:{port}')
    def _token_ok(self):
        return secrets.compare_digest(self.headers.get('X-FrameRelay-Token',''),self.server.token)
    def _origin_ok(self):
        value=self.headers.get('Origin');return value in (None,f'http://127.0.0.1:{self.server.server_port}',f'http://localhost:{self.server.server_port}')
    def _headers(self,status,typ,length,*,range_header=None,accept_ranges=False):
        self.send_response(status);self.send_header('Content-Type',typ);self.send_header('Content-Length',str(length));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Referrer-Policy','no-referrer');self.send_header('X-Frame-Options','DENY');self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; media-src 'self' blob:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'")
        if accept_ranges:self.send_header('Accept-Ranges','bytes')
        if range_header:self.send_header('Content-Range',range_header)
        self.end_headers()
    def _json(self,obj,status=200):
        payload=json.dumps(obj,ensure_ascii=False).encode('utf-8');self._headers(status,'application/json; charset=utf-8',len(payload));self.wfile.write(payload)
    def _bytes(self,data,typ):self._headers(200,typ,len(data));self.wfile.write(data)
    def _file(self,path):
        n=path.stat().st_size;start=0;end=n-1;status=200;range_header=None
        r=self.headers.get('Range')
        if r:
            m=re.fullmatch(r'bytes=(\d*)-(\d*)',r)
            if not m or not(m[1] or m[2]):self._headers(416,'text/plain',0,range_header=f'bytes */{n}');return
            if m[1]:start=int(m[1]);end=min(n-1,int(m[2])) if m[2] else n-1
            else:start=max(0,n-int(m[2]))
            if start> end or start>=n:self._headers(416,'text/plain',0,range_header=f'bytes */{n}');return
            status=206;range_header=f'bytes {start}-{end}/{n}'
        length=max(0,end-start+1);typ=mimetypes.guess_type(str(path))[0] or 'application/octet-stream'
        self._headers(status,typ,length,range_header=range_header,accept_ranges=True)
        with path.open('rb') as f:
            f.seek(start);remaining=length
            while remaining:
                chunk=f.read(min(65536,remaining))
                if not chunk:break
                self.wfile.write(chunk);remaining-=len(chunk)
    def do_GET(self):
        if not self._host_ok():return self._json({'error':'Invalid Host'},403)
        path=urllib.parse.urlsplit(self.path).path
        if path=='/':
            text=(STATIC/'index.html').read_text(encoding='utf-8').replace('<head>','<head><meta name="framerelay-token" content="'+self.server.token+'">',1);return self._bytes(text.encode(),'text/html; charset=utf-8')
        if path in ('/studio.css','/studio.js'):
            return self._file(STATIC/path[1:])
        if path=='/api/jobs':
            if not self._token_ok():return self._json({'error':'Invalid session'},403)
            return self._json({'jobs':self.studio.list()})
        m=re.fullmatch(r'/r/([a-f0-9]{32})/([a-zA-Z0-9_.-]+)',path)
        if m and m[2] in OUTPUT_FILES:
            with self.studio.lock:job=self.studio.jobs.get(m[1])
            if job and job.status=='complete':
                target=within(job.output,job.output/m[2])
                if target.is_file():return self._file(target)
        return self._json({'error':'Not found'},404)
    def do_POST(self):
        if not self._host_ok() or not self._origin_ok() or not self._token_ok():return self._json({'error':'Invalid local session'},403)
        try:
            n=int(self.headers.get('Content-Length','0'))
            if n<=0 or n>MAX_BODY:return self._json({'error':'Invalid request size'},413)
            if not self.headers.get('Content-Type','').startswith('application/json'):return self._json({'error':'JSON required'},415)
            data=json.loads(self.rfile.read(n))
            path=urllib.parse.urlsplit(self.path).path
            if path=='/api/jobs':return self._json(self.studio.add(data),201)
            if path=='/api/cancel' and isinstance(data,dict):return self._json(self.studio.cancel(data.get('id')))
            return self._json({'error':'Not found'},404)
        except (RelayError,OSError,ValueError,TypeError,KeyError) as e:return self._json({'error':str(e)[:600]},400)

class StudioHTTPServer(http.server.ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,root,port=8765):
        self.studio=RenderQueue(root);self.token=secrets.token_urlsafe(24);super().__init__(('127.0.0.1',port),StudioHandler)

def serve(root,port=8765):
    if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):raise RelayError('Install FFmpeg first')
    server=StudioHTTPServer(root,port)
    print(f'FrameRelay Studio at http://127.0.0.1:{server.server_port}/',flush=True)
    print(f'Workspace: {server.studio.root} (local only; Ctrl+C to exit)',flush=True)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()
