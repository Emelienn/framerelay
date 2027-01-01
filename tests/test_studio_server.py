import json, re, shutil, tempfile, threading, time, unittest, urllib.error, urllib.request
from pathlib import Path
from framerelay import cli
from framerelay.studio_server import StudioHTTPServer, RenderQueue, within

@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg required')
class StudioHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.root=Path(cls.tmp.name);cls.project=cls.root/'episode';cls.project.mkdir();manifest=cli.demo(cls.project);cls.data=json.loads(manifest.read_text(encoding='utf-8'));cls.server=StudioHTTPServer(cls.root,0);cls.base=f'http://127.0.0.1:{cls.server.server_port}';cls.thread=threading.Thread(target=cls.server.serve_forever,daemon=True);cls.thread.start()
        html=urllib.request.urlopen(cls.base+'/').read().decode();cls.token=re.search(r'name="framerelay-token" content="([^"]+)"',html).group(1)
    @classmethod
    def tearDownClass(cls):
        cls.server.studio.pending.join();cls.server.shutdown();cls.server.server_close();cls.thread.join(timeout=3);cls.tmp.cleanup()
    def request(self,path,body=None,token=True,headers=None):
        h=dict(headers or {})
        if token:h['X-FrameRelay-Token']=self.token
        if body is not None:h['Content-Type']='application/json'
        req=urllib.request.Request(self.base+path,data=json.dumps(body).encode() if body is not None else None,headers=h)
        with urllib.request.urlopen(req,timeout=30) as f:return f.status,f.read(),dict(f.headers)
    def get_jobs(self):return json.loads(self.request('/api/jobs')[1])['jobs']
    def test_api_security(self):
        for path,body,token,headers in [('/api/jobs',None,False,{}),('/api/jobs',{'directory':'episode','manifest':self.data},True,{'Origin':'https://example.invalid'}),('/api/jobs',None,True,{'Host':'example.invalid'})]:
            with self.assertRaises(urllib.error.HTTPError) as cm:self.request(path,body,token,headers)
            self.assertEqual(cm.exception.code,403)
    def test_local_path_guard(self):
        for request in [{'directory':'../','manifest':self.data},{'directory':str(self.project),'manifest':self.data},{'directory':'episode','manifest':{**self.data,'shots':[{'visual':'../../outside.mp4'}]}}]:
            with self.assertRaises(urllib.error.HTTPError) as cm:self.request('/api/jobs',request)
            self.assertEqual(cm.exception.code,400)
    def test_assets_and_ui(self):
        status,body,_=self.request('/studio.js');self.assertEqual(status,200);self.assertIn(b'function getManifest',body);self.assertIn(b'/api/jobs',body)
        status,body,_=self.request('/studio.css');self.assertEqual(status,200)
        with self.assertRaises(urllib.error.HTTPError) as cm:self.request('/r/'+'a'*32+'/../../project.json');self.assertEqual(cm.exception.code,404)
    def test_queue_render_and_range(self):
        status,body,_=self.request('/api/jobs',{'directory':'episode','manifest':self.data,'preview':True});self.assertEqual(status,201);job=json.loads(body);jid=job['id']
        start=time.monotonic()
        while time.monotonic()-start<70:
            job=next(j for j in self.get_jobs() if j['id']==jid)
            if job['status'] in ('complete','failed'):break
            time.sleep(.15)
        self.assertEqual(job['status'],'complete',job);self.assertEqual(job['current_shot'],3);self.assertTrue(job['review_url'])
        status,page,_=self.request(job['review_url']);self.assertEqual(status,200);self.assertIn(b'FrameRelay',page)
        status,part,h=self.request(f'/r/{jid}/reel.mp4',headers={'Range':'bytes=0-63'});self.assertEqual(status,206);self.assertEqual(len(part),64);self.assertEqual(h['Accept-Ranges'],'bytes')
        q=json.loads(self.request(f'/r/{jid}/qc.json')[1]);self.assertEqual(q['actual_frames'],149);self.assertLess(abs(q['audio_video_delta_seconds']),.1)
        self.assertEqual(json.loads((self.project/'project.json').read_text(encoding='utf-8')),self.data)
    def test_locked_dialogue_queued_and_edit_sheet(self):
        import wave,csv,io
        src=self.project/'master.wav'
        with wave.open(str(src),'wb') as w:
            w.setnchannels(1);w.setsampwidth(2);w.setframerate(48000);w.writeframes(bytes(48000*2))
        data={'version':1,'title':'Master fixture','dialogue_audio':'master.wav','normalize_audio':False,'shots':[{'visual':'scene1.png','duration':1}]}
        with self.assertRaises(urllib.error.HTTPError) as cm:self.request('/api/jobs',{'directory':'episode','manifest':{**data,'dialogue_audio':'../../outside.wav'}})
        self.assertEqual(cm.exception.code,400)
        status,body,_=self.request('/api/jobs',{'directory':'episode','manifest':data,'preview':True});self.assertEqual(status,201);job=json.loads(body);jid=job['id']
        deadline=time.monotonic()+70
        while time.monotonic()<deadline:
            job=next(j for j in self.get_jobs() if j['id']==jid)
            if job['status'] in ('complete','failed'):break
            time.sleep(.15)
        self.assertEqual(job['status'],'complete',job);q=json.loads(self.request(f'/r/{jid}/qc.json')[1]);self.assertEqual(q['dialogue_input_samples'],48000);self.assertEqual(q['actual_frames'],24)
        status,body,_=self.request(f'/r/{jid}/timeline.csv');self.assertEqual(status,200);row=next(csv.DictReader(io.StringIO(body.decode('utf-8-sig'))));self.assertEqual(row['audio_mode'],'locked_dialogue');self.assertEqual(row['end_sample_48k'],'48000')
    def test_queue_cancel(self):
        # A queued job is safely cancellable; running jobs are intentionally not aborted.
        with self.server.studio.lock:
            job=self.server.studio.add({'directory':'episode','manifest':self.data,'preview':True})
            result=self.server.studio.cancel(job['id']);self.assertEqual(result['status'],'cancelled')

class BudgetTests(unittest.TestCase):
    def test_budget_and_doctor(self):
        from types import SimpleNamespace
        p=SimpleNamespace(title='estimate',seconds=120,fps=24,shots=[SimpleNamespace(frames=2880)])
        res=cli.estimate_budget(p,6,18,2,1,.63,1);self.assertEqual(res['usable_clips_needed'],20);self.assertEqual(res['estimated_attempts'],40);self.assertEqual(res['estimated_cost'],453.6)
        self.assertEqual(cli.estimate_budget(p,6,18,2,1,.63,0)['estimated_cost'],0)
        with self.assertRaises(cli.RelayError):cli.estimate_budget(p,6,18,2,0,.63,1)
        self.assertTrue(cli.doctor()['ok'])
