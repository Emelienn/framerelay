"""Synthetic sample-count fixtures; no speech, music or third-party assets."""
import array, csv, json, os, shutil, struct, subprocess, sys, tempfile, unittest, wave
from pathlib import Path
from framerelay import cli


def write_pcm(path, samples, rate=48000, channels=1):
    with wave.open(str(path), 'wb') as w:
        w.setnchannels(channels); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes(struct.pack('<'+'h'*len(samples), *samples))


def pcm_bytes(path):
    with wave.open(str(path), 'rb') as w:
        return w.getnframes(),w.getnchannels(),w.readframes(w.getnframes())


class PCMTests(unittest.TestCase):
    def test_exact_stereo_copy_and_silence_pad(self):
        with tempfile.TemporaryDirectory() as t:
            src=Path(t)/'master.wav';out=Path(t)/'out.wav'
            values=[-32768,32767,500,-700,0,3200]
            write_pcm(src,values,channels=2)
            self.assertEqual(cli.pcm48_samples(src),3)
            self.assertEqual(cli.write_locked_pcm(src,out,5),0)
            samples,channels,data=pcm_bytes(out)
            self.assertEqual((samples,channels),(5,2));self.assertEqual(struct.unpack('<10h',data),tuple(values+[0]*4))
    def test_dual_mono_and_gain_clipping(self):
        with tempfile.TemporaryDirectory() as t:
            src=Path(t)/'master.wav';out=Path(t)/'out.wav'
            write_pcm(src,[1000,-1000,32000]);self.assertEqual(cli.write_locked_pcm(src,out,4,6),1)
            samples,channels,data=pcm_bytes(out);values=struct.unpack('<8h',data)
            self.assertEqual((samples,channels),(4,2));self.assertEqual(values,(1995,1995,-1995,-1995,32767,32767,0,0))
    def test_invalid_rate_and_truncated_pcm(self):
        with tempfile.TemporaryDirectory() as t:
            src=Path(t)/'master.wav';write_pcm(src,[1]*10,rate=44100)
            with self.assertRaisesRegex(cli.RelayError,'48 kHz'):cli.pcm48_samples(src)
            write_pcm(src,[1]*10);src.write_bytes(src.read_bytes()[:-4])
            with self.assertRaisesRegex(cli.RelayError,'truncated'):cli.pcm48_samples(src)


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg required')
class DialogueIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory();cls.root=Path(cls.tmp.name);cls.manifest=cli.demo(cls.root)
        cls.original=json.loads(cls.manifest.read_text(encoding='utf-8'))
    @classmethod
    def tearDownClass(cls):cls.tmp.cleanup()
    def setUp(self):
        self.data={'version':1,'title':'Locked synthetic project','canvas':{'width':480,'height':854,'fps':24},'normalize_audio':False,'shots':[{'visual':'scene1.png','duration':1,'caption':'=not-formula'},{'visual':'scene2.png','duration':1}]}
        self.source=self.root/'visual.json';cli.save_json(self.source,self.data)
        self.master=self.root/'master.wav';self.srt=self.root/'dialogue.srt';self.out=self.root/'locked.json';self.out.unlink(missing_ok=True)
        write_pcm(self.master,[((n%200)-100)*10 for n in range(90001)])
        self.srt.write_text('1\n00:00:00,625 --> 00:00:01,350\nТочный сигнал, не речь.\n',encoding='utf-8')
    def attach(self,**kwargs):return cli.attach_dialogue(self.source,self.master,self.srt,self.out,**kwargs)
    def test_actual_cli_attach_and_render_exact_pcm(self):
        before=self.source.read_bytes()
        # Force a restrictive redirected stream, reproducing the Windows failure
        # while also checking the exact Cyrillic cue/warnings in the UTF-8 output.
        env={**os.environ,'PYTHONIOENCODING':'ascii'}
        p=subprocess.run([sys.executable,'-m','framerelay','attach-dialogue',str(self.source),'--audio',str(self.master),'--srt',str(self.srt),'--out',str(self.out),'--preserve-levels'],capture_output=True,encoding='utf-8',env=env)
        self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(json.loads(p.stdout)['frames'],48);self.assertEqual(before,self.source.read_bytes())
        locked=json.loads(self.out.read_text(encoding='utf-8'));self.assertEqual(locked['dialogue_audio'],'master.wav');self.assertEqual(locked['subtitles']['srt'],'dialogue.srt')
        target=self.root/'render-locked';p=subprocess.run([sys.executable,'-m','framerelay','build',str(self.out),'--out',str(target),'--preview'],capture_output=True,encoding='utf-8',env=env)
        self.assertEqual(p.returncode,0,p.stderr);q=json.loads(p.stdout);self.assertEqual(q['actual_frames'],48);self.assertLess(abs(q['audio_video_delta_seconds']),.1);self.assertEqual(q['audio_mode'],'locked_dialogue');self.assertEqual(q['dialogue_input_samples'],90001);self.assertEqual(q['dialogue_timeline_samples'],96000)
        self.assertEqual(cli.read_srt(target/'captions.srt'),cli.read_srt(self.srt));n,ch,out=pcm_bytes(target/'dialogue.wav');self.assertEqual((n,ch),(96000,2))
        _,_,raw=pcm_bytes(self.master);v=array.array('h');v.frombytes(raw);expected=array.array('h',[0])*(2*96000);expected[:2*len(v):2]=v;expected[1:2*len(v):2]=v
        self.assertEqual(out,expected.tobytes())
        with (target/'timeline.csv').open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
        self.assertEqual(rows[1]['start_sample_48k'],'48000');self.assertEqual(rows[1]['end_frame'],'48');self.assertEqual(rows[0]['caption'],"'=not-formula")
    def test_unicode_diagnostic_under_ascii_redirect(self):
        broken=self.root/'missing-project-Ж.json'
        p=subprocess.run([sys.executable,'-m','framerelay','plan',str(broken)],capture_output=True,encoding='utf-8',env={**os.environ,'PYTHONIOENCODING':'ascii'})
        self.assertEqual(p.returncode,2);self.assertIn('Ж',p.stderr);self.assertIn('FrameRelay:',p.stderr);self.assertNotIn('Traceback',p.stderr)
    def test_explicit_extend_last_and_no_overwrite(self):
        write_pcm(self.master,[0]*96001)
        with self.assertRaisesRegex(cli.RelayError,'1 frame'):self.attach()
        self.assertFalse(self.out.exists());result=self.attach(extend_last=True);self.assertEqual(result['extra_last_shot_frames'],1)
        plan=cli.load_plan(self.out);self.assertEqual([s.frames for s in plan.shots],[24,25]);old=self.out.read_bytes()
        with self.assertRaisesRegex(cli.RelayError,'exists'):self.attach(extend_last=True)
        self.assertEqual(old,self.out.read_bytes())
    def test_replace_existing_shot_voice_requires_explicit_flag(self):
        self.data['shots'][0]['voice']='cue1.wav';self.data['shots'][0]['duration']=2;cli.save_json(self.source,self.data)
        with self.assertRaisesRegex(cli.RelayError,'--replace-shot-audio'):self.attach()
        result=self.attach(replace_shot_audio=True);self.assertEqual(result['frames'],72)
        locked=json.loads(self.out.read_text(encoding='utf-8'));self.assertNotIn('voice',locked['shots'][0]);self.assertFalse(locked['shots'][0]['use_source_audio'])
    def test_raw_master_manifest_guards_against_mixing_and_truncation(self):
        self.data['dialogue_audio']='master.wav';self.data['shots'][0]['duration']=.5;self.data['shots'][1]['duration']=.5;cli.save_json(self.source,self.data)
        with self.assertRaisesRegex(cli.RelayError,'would be cut'):cli.load_plan(self.source)
        self.data['shots'][0]['duration']=1;self.data['shots'][1]['duration']=1;self.data['shots'][0]['voice']='cue1.wav';cli.save_json(self.source,self.data)
        with self.assertRaisesRegex(cli.RelayError,'mutually exclusive'):cli.load_plan(self.source)
        self.data['shots'][0].pop('voice');self.data['shots'][0].pop('duration');cli.save_json(self.source,self.data)
        with self.assertRaisesRegex(cli.RelayError,'explicit shot durations'):cli.load_plan(self.source)
    def test_output_would_overwrite_input_master(self):
        self.data['dialogue_audio']='dialogue.wav';write_pcm(self.root/'dialogue.wav',[0]*100);cli.save_json(self.source,self.data)
        with self.assertRaisesRegex(cli.RelayError,'overwrite an input'):cli.build(cli.load_plan(self.source,True),self.root)
    def test_reject_srt_past_locked_picture(self):
        self.srt.write_text('1\n00:00:00,625 --> 00:00:02,030\nToo long\n',encoding='utf-8')
        with self.assertRaisesRegex(cli.RelayError,'locked dialogue SRT end exceeds'):self.attach()
        self.assertFalse(self.out.exists())
    def test_output_would_overwrite_external_srt(self):
        self.data['subtitles']={'srt':'captions.srt'};copy=self.root/'captions.srt';copy.write_bytes(self.srt.read_bytes());cli.save_json(self.source,self.data)
        plan=cli.load_plan(self.source)
        with self.assertRaisesRegex(cli.RelayError,'overwrite an input'):cli.build(plan,self.root)
        self.assertEqual(copy.read_bytes(),self.srt.read_bytes())
    def test_demo_cannot_overwrite_existing_files(self):
        before=self.manifest.read_bytes()
        with self.assertRaisesRegex(cli.RelayError,'would overwrite'):cli.demo(self.root)
        self.assertEqual(before,self.manifest.read_bytes())
    def test_cli_edit_sheet_no_overwrite(self):
        out=self.root/'sheet-export.csv';out.unlink(missing_ok=True)
        self.assertEqual(cli.main(['edit-sheet',str(self.source),'--out',str(out)]),0)
        data=out.read_bytes();self.assertEqual(cli.main(['edit-sheet',str(self.source),'--out',str(out)]),2);self.assertEqual(out.read_bytes(),data)
