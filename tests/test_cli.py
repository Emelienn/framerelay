import json, os, shutil, subprocess, sys, tempfile, unittest, wave
from pathlib import Path
from framerelay import cli

class UnitTests(unittest.TestCase):
    def test_srt_timestamps(self):
        self.assertAlmostEqual(cli.parse_time('01:02:03,456'),3723.456)
        self.assertEqual(cli.stamp(61.125),'00:01:01,125')
        with self.assertRaises(cli.RelayError): cli.parse_time('00:99:00,000')
    def test_subtitle_split_unicode(self):
        text='Это длинная реплика на русском языке, которая проверяет автоматическое разбиение субтитров.'
        cues=cli.auto_cues(text,0,5)
        self.assertGreater(len(cues),1);self.assertEqual(cues[0].start,0);self.assertEqual(cues[-1].end,5)
        self.assertTrue(all(b.start==a.end for a,b in zip(cues,cues[1:])))
    def test_ass_escape(self):
        self.assertNotIn('{',cli.ass_text(r'{\pos(1,2)}hello'))
    def test_srt_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            d=Path(td); cues=[cli.Cue(0.2,1.3,'Привет\nмир'),cli.Cue(1.3,2,'Next')]
            cli.write_subs(d,cues,540,960,'DejaVu Sans',28)
            self.assertEqual(cli.read_srt(d/'captions.srt'),cues)
    def test_invalid_srt(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'bad.srt';p.write_text('1\n00:00:02,000 --> 00:00:01,000\nInvalid')
            with self.assertRaises(cli.RelayError):cli.read_srt(p)

@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg required')
class Integration(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.manifest=cli.demo(self.root);self.data=json.loads(self.manifest.read_text(encoding='utf-8'))
    def tearDown(self): self.tmp.cleanup()
    def save(self): cli.save_json(self.manifest,self.data)
    def test_render_demo_resume(self):
        plan=cli.load_plan(self.manifest,True); out=self.root/'output'
        report=cli.build(plan,out);self.assertEqual((report['width'],report['height']),(540,960));self.assertEqual(report['captions'],3);self.assertEqual(report['actual_frames'],plan.frames)
        self.assertLess(abs(report['audio_video_delta_seconds']),.1)
        self.assertAlmostEqual(report['video_duration'],plan.seconds,places=4)
        for name in ('reel.mp4','mobile.mp4','cover.jpg','captions.srt','captions.vtt','captions.ass','timeline.json','qc.json','review.html'):
            self.assertGreater((out/name).stat().st_size,0,name)
        cache={p.name:p.stat().st_mtime_ns for p in (out/'cache').glob('*.mp4')}
        cli.build(plan,out,resume=True)
        self.assertEqual(cache,{p.name:p.stat().st_mtime_ns for p in (out/'cache').glob('*.mp4')})
    def test_voice_truncation_guard(self):
        self.data['shots'][0]['duration']=.4;self.save()
        with self.assertRaisesRegex(cli.RelayError,'voice would be cut'):cli.load_plan(self.manifest)
    def test_missing_file(self):
        self.data['shots'][0]['visual']='missing.png';self.save()
        with self.assertRaisesRegex(cli.RelayError,'file not found'):cli.load_plan(self.manifest)
    def test_external_srt_out_of_range(self):
        (self.root/'bad.srt').write_text('1\n00:00:30,000 --> 00:00:31,000\nToo late')
        self.data['subtitles']={'srt':'bad.srt'};self.save()
        with self.assertRaisesRegex(cli.RelayError,'exceeds timeline'):cli.load_plan(self.manifest)
    def test_video_source_audio_and_blur(self):
        clip=self.root/'clip.mp4'
        cli.ff('-f','lavfi','-i','color=c=red:s=320x240:r=24:d=1','-f','lavfi','-i','sine=frequency=440:duration=1','-c:v','libx264','-c:a','aac','-shortest',clip)
        self.data['shots']=[{'visual':'clip.mp4','duration':1.5,'fit':'blur','caption':'Video audio will be padded.'}];self.data['cover_at']=0;self.save()
        plan=cli.load_plan(self.manifest,True);self.assertTrue(plan.shots[0].source_audio);self.assertTrue(plan.notes)
        q=cli.build(plan,self.root/'video');self.assertAlmostEqual(q['video_duration'],1.5,places=2);self.assertLess(abs(q['audio_video_delta_seconds']),.1)
        self.assertIsNotNone(q['audio_codec'])
    def test_background_audio_mix(self):
        self.data['shots']=[{'visual':'scene1.png','voice':'cue1.wav','caption':'One','voice_delay':.2,'fit':'pad'}];self.data['background_audio']='cue2.wav';self.data['background_gain_db']=-30;self.data['cover_at']=0;self.save()
        plan=cli.load_plan(self.manifest,True);q=cli.build(plan,self.root/'mixed');self.assertEqual(q['actual_frames'],plan.frames);self.assertLess(abs(q['audio_video_delta_seconds']),.1)
    def test_black_and_silence_detection(self):
        p=self.root/'black.mp4';cli.ff('-f','lavfi','-i','color=black:s=240x426:r=24:d=1','-f','lavfi','-i','anullsrc=r=48000:cl=stereo','-t','1','-c:v','libx264','-c:a','aac',p)
        q=cli.audit(p,deep=True);self.assertTrue(q['deep_checks']['black_intervals']);self.assertTrue(q['deep_checks']['silent_intervals']);self.assertTrue(q['warnings'])
    def test_invalid_canvas(self):
        self.data['canvas']={'width':1081,'height':1920,'fps':24};self.save()
        with self.assertRaises(cli.RelayError):cli.load_plan(self.manifest)
    def test_scaffold_no_overwrite(self):
        (self.root/'x10.png').touch();(self.root/'x2.png').touch()
        m=cli.scaffold(self.root,'new.json');data=json.loads(m.read_text(encoding='utf-8'));names=[x['visual'] for x in data['shots']];self.assertLess(names.index('x2.png'),names.index('x10.png'))
        with self.assertRaises(cli.RelayError):cli.scaffold(self.root,'new.json')
    def test_short_scene_and_silence(self):
        self.data['shots']=[{'visual':'scene1.png','duration':1/24}];self.save();p=cli.load_plan(self.manifest,True);self.assertEqual(p.frames,1);self.assertEqual(p.cover_at,0)

if __name__=='__main__': unittest.main()
