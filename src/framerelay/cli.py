"""A deterministic FFmpeg finishing pipeline. No network or AI credentials."""
from __future__ import annotations
import argparse, array, csv, dataclasses, hashlib, html, json, math, os, re, shutil, subprocess, sys, textwrap, wave
from pathlib import Path
from typing import Any
from . import __version__

FPS = (24, 25, 30, 50, 60)
SAMPLE_RATE = 48000
IMAGE_SUFFIX = {'.png', '.jpg', '.jpeg', '.webp', '.bmp', '.tiff'}

class RelayError(Exception): pass

def run(cmd, *, cwd=None, capture=False):
    p = subprocess.run([str(x) for x in cmd], cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE if capture else subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, encoding='utf-8', errors='replace')
    if p.returncode:
        raise RelayError(f'{Path(str(cmd[0])).name} failed ({p.returncode}): {p.stderr[-1800:].strip()}')
    return p.stdout if capture else ''

def ff(*args, cwd=None):
    run(['ffmpeg','-hide_banner','-loglevel','error','-nostdin','-y','-threads','2','-filter_threads','2','-filter_complex_threads','2',*args],cwd=cwd)

def probe(path: Path) -> dict:
    return json.loads(run(['ffprobe','-v','error','-protocol_whitelist','file,pipe','-show_format','-show_streams','-of','json',path],capture=True))

def stream(info, kind):
    return next((s for s in info.get('streams',[]) if s.get('codec_type') == kind and not s.get('disposition',{}).get('attached_pic')),None)

def duration(info, kind=None):
    s=stream(info,kind) if kind else None
    if kind and not s: return 0.0
    for value in ((s or {}).get('duration'), info.get('format',{}).get('duration')):
        try:
            n=float(value)
            if math.isfinite(n) and n > 0: return n
        except (ValueError,TypeError): pass
    return 0.0

def numeric(v, name, lo, hi):
    if isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) or not lo <= v <= hi:
        raise RelayError(f'{name}: expected number between {lo} and {hi}')
    return float(v)

def integer(v,name,lo,hi):
    n=numeric(v,name,lo,hi)
    if n != int(n): raise RelayError(f'{name}: expected integer')
    return int(n)

def local(root, value, name):
    if not isinstance(value,str) or not value.strip() or '\x00' in value: raise RelayError(f'{name}: expected a local file path')
    p=(root / value).resolve()
    if not p.is_file(): raise RelayError(f'{name}: file not found: {value}')
    return p

def pcm48_samples(path):
    """Use PCM sample counts, not rounded container duration, for the locked dialogue clock."""
    if path.suffix.casefold() != '.wav':
        raise RelayError('dialogue_audio must be a 48 kHz mono/stereo 16-bit PCM WAV')
    try:
        with wave.open(str(path),'rb') as w:
            if (w.getframerate(), w.getsampwidth(), w.getcomptype()) != (SAMPLE_RATE,2,'NONE') or w.getnchannels() not in (1,2):
                raise RelayError('dialogue_audio must be a 48 kHz mono/stereo 16-bit PCM WAV')
            count=w.getnframes(); frame_bytes=w.getnchannels()*2
            if not 0 < count <= 1800*SAMPLE_RATE: raise RelayError('dialogue_audio duration must be in (0, 1800] seconds')
            # Detect truncated or inconsistent PCM without loading the complete track into memory.
            remaining=count*frame_bytes
            while remaining:
                chunk=w.readframes(min(48000,remaining//frame_bytes))
                if not chunk or len(chunk)%frame_bytes:raise RelayError('dialogue_audio contains truncated PCM data')
                remaining-=len(chunk)
            return count
    except (wave.Error,EOFError) as e:
        raise RelayError(f'dialogue_audio is not a readable PCM WAV: {e}') from e

def hash_file(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''): h.update(chunk)
    return h.hexdigest()

def save_json(p, obj):
    p.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

@dataclasses.dataclass
class Cue:
    start: float
    end: float
    text: str

@dataclasses.dataclass
class Shot:
    number:int
    visual:Path
    voice:Path|None
    source_kind:str
    source_audio:bool
    frames:int
    start_frame:int
    video_start:float
    audio_start:float
    voice_delay:float
    audio_duration:float
    gain:float
    fit:str
    motion:str
    transition:str
    caption:str

@dataclasses.dataclass
class Plan:
    manifest:Path
    title:str
    width:int
    height:int
    fps:int
    shots:list[Shot]
    cues:list[Cue]
    notes:list[str]
    normalize:bool
    burn:bool
    font:str
    caption_size:int
    cover_at:float
    background:Path|None
    background_gain:float
    dialogue_audio:Path|None = None
    dialogue_samples:int = 0
    dialogue_gain:float = 0.0
    source_srt:Path|None = None
    @property
    def frames(self): return sum(s.frames for s in self.shots)
    @property
    def seconds(self): return self.frames/self.fps

# SRT parse is strict about timestamps, but tolerates CRLF, multi-line text and BOM.
TIMECODE=re.compile(r'^(\d+):(\d{2}):(\d{2})[,.](\d{3})$')
def parse_time(s):
    m=TIMECODE.fullmatch(s.strip())
    if not m: raise RelayError(f'invalid SRT timestamp: {s}')
    h,mi,sec,ms=map(int,m.groups())
    if mi>=60 or sec>=60: raise RelayError(f'invalid SRT timestamp: {s}')
    return h*3600+mi*60+sec+ms/1000

def read_srt(path):
    raw=Path(path).read_text(encoding='utf-8-sig').replace('\r\n','\n').strip()
    cues=[]
    for block in re.split(r'\n\s*\n',raw) if raw else []:
        lines=block.splitlines(); index=1 if lines[0].strip().isdigit() else 0
        if len(lines)<=index+1 or '-->' not in lines[index]: raise RelayError('invalid SRT block')
        a,b=lines[index].split('-->',1)
        if not b.strip():raise RelayError('invalid SRT end timestamp')
        start=parse_time(a); end=parse_time(b.split()[0]); txt='\n'.join(lines[index+1:]).strip()
        if end<=start or not txt: raise RelayError('SRT contains an empty or reversed cue')
        cues.append(Cue(start,end,txt))
    if any(b.start<a.start for a,b in zip(cues,cues[1:])): raise RelayError('SRT cues must be ordered')
    return cues

def stamp(sec, sep=','):
    ms=max(0,round(sec*1000)); h,ms=divmod(ms,3600000); m,ms=divmod(ms,60000); s,ms=divmod(ms,1000)
    return f'{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}'

def chunk_text(txt, width=28):
    # Never split words; two lines per subtitle, Unicode-safe.
    lines=textwrap.wrap(' '.join(txt.split()),width=width,break_long_words=False,break_on_hyphens=False)
    return ['\n'.join(lines[i:i+2]) for i in range(0,len(lines),2)]

def auto_cues(txt,start,end):
    chunks=chunk_text(txt)
    if not chunks or end<=start:return []
    weights=[max(1,len(x.replace('\n',' '))) for x in chunks]; total=sum(weights); out=[]; pos=start
    for i,(chunk,weight) in enumerate(zip(chunks,weights)):
        nxt=end if i==len(chunks)-1 else pos+(end-start)*weight/total
        out.append(Cue(pos,nxt,chunk)); pos=nxt
    return out

def ass_stamp(s):
    cs=max(0,round(s*100)); h,cs=divmod(cs,360000); m,cs=divmod(cs,6000); sec,cs=divmod(cs,100)
    return f'{h}:{m:02d}:{sec:02d}.{cs:02d}'

def ass_text(t):
    # Prevent user text from injecting ASS override tags.
    return t.replace('\\','／').replace('{','｛').replace('}','｝').replace('\n',r'\N')

def write_subs(directory,cues,w,h,font,size):
    (directory/'captions.srt').write_text('\n\n'.join(f'{i}\n{stamp(c.start)} --> {stamp(c.end)}\n{c.text}' for i,c in enumerate(cues,1))+ ('\n' if cues else ''),encoding='utf-8')
    (directory/'captions.vtt').write_text('WEBVTT\n\n'+'\n\n'.join(f'{stamp(c.start,".")} --> {stamp(c.end,".")}\n{c.text}' for c in cues)+ ('\n' if cues else ''),encoding='utf-8')
    header=f'''[Script Info]\nScriptType: v4.00+\nPlayResX: {w}\nPlayResY: {h}\nWrapStyle: 0\nScaledBorderAndShadow: yes\n\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\nStyle: Default,{font},{size},&H00FFFFFF,&H00FFFFFF,&H00181818,&H80000000,-1,0,0,0,100,100,0,0,1,{max(2,round(size/12))},1,2,{round(w*.09)},{round(w*.09)},{round(h*.19)},1\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n'''
    events=''.join(f'Dialogue: 0,{ass_stamp(c.start)},{ass_stamp(c.end)},Default,,0,0,0,,{ass_text(c.text)}\n' for c in cues)
    (directory/'captions.ass').write_text(header+events,encoding='utf-8')

def select(v, choices, label):
    if v not in choices: raise RelayError(f'{label}: choose one of {", ".join(choices)}')
    return v

def load_plan(path, preview=False):
    path=Path(path).resolve(); root=path.parent
    try: data=json.loads(path.read_text(encoding='utf-8-sig'))
    except (OSError,ValueError) as e: raise RelayError(f'Cannot read manifest: {e}') from e
    if not isinstance(data,dict) or data.get('version')!=1: raise RelayError('manifest version must be 1')
    canvas=data.get('canvas',{})
    if not isinstance(canvas,dict):raise RelayError('canvas must be an object')
    w=integer(canvas.get('width',1080),'width',240,2160); h=integer(canvas.get('height',1920),'height',240,3840)
    fps=integer(canvas.get('fps',24),'fps',24,60)
    if fps not in FPS or w%2 or h%2: raise RelayError('Use even dimensions and FPS 24, 25, 30, 50 or 60')
    if preview: w,h= max(2,round(w/2/2)*2),max(2,round(h/2/2)*2)
    raw=data.get('shots'); notes=[]; shots=[]; cues=[]; frame=0
    dialogue_audio=local(root,data['dialogue_audio'],'dialogue_audio') if data.get('dialogue_audio') else None
    dialogue_samples=pcm48_samples(dialogue_audio) if dialogue_audio else 0
    dialogue_gain=numeric(data.get('dialogue_gain_db',0),'dialogue_gain_db',-40,20)
    if not dialogue_audio and dialogue_gain:raise RelayError('dialogue_gain_db requires dialogue_audio')
    if not isinstance(raw,list) or not raw or len(raw)>500: raise RelayError('shots: expected 1–500 entries')
    info_cache={}
    def get(p):
        if p not in info_cache: info_cache[p]=probe(p)
        return info_cache[p]
    for i,item in enumerate(raw,1):
        if not isinstance(item,dict): raise RelayError(f'shot {i}: expected object')
        visual=local(root,item.get('visual'),f'shot {i} visual'); vi=get(visual)
        if not stream(vi,'video'): raise RelayError(f'shot {i}: visual has no image/video stream')
        kind='image' if visual.suffix.lower() in IMAGE_SUFFIX else 'video'
        voice=local(root,item['voice'],f'shot {i} voice') if item.get('voice') else None
        if voice and dialogue_audio:raise RelayError(f'shot {i}: dialogue_audio and per-shot voice are mutually exclusive')
        if dialogue_audio and any(item.get(k,0) for k in ('voice_delay','audio_start','gain_db','tail')):
            raise RelayError(f'shot {i}: per-shot audio settings are incompatible with dialogue_audio')
        if voice and not stream(get(voice),'audio'): raise RelayError(f'shot {i}: voice has no audio stream')
        vs=numeric(item.get('video_start',0),f'shot {i} video_start',0,7200)
        if kind=='image' and vs: raise RelayError(f'shot {i}: video_start is for videos only')
        vdur=duration(vi,'video'); source_audio=bool(stream(vi,'audio')) and item.get('use_source_audio',True) and not voice and not dialogue_audio
        if dialogue_audio and stream(vi,'audio') and item.get('use_source_audio',True):
            raise RelayError(f'shot {i}: set use_source_audio=false when using dialogue_audio')
        if kind=='video' and (not vdur or vs>=vdur): raise RelayError(f'shot {i}: video_start exceeds media duration')
        astart=numeric(item.get('audio_start',0),f'shot {i} audio_start',0,7200)
        adur=duration(get(voice),'audio') if voice else duration(vi,'audio') if source_audio else 0.0
        offset=astart if voice else vs+astart
        if adur and offset>=adur: raise RelayError(f'shot {i}: audio start exceeds duration')
        available=max(0,adur-offset); delay=numeric(item.get('voice_delay',0),f'shot {i} voice_delay',0,30)
        tail=numeric(item.get('tail',0.15 if voice else 0),f'shot {i} tail',0,30)
        default=delay+available+tail if voice else max(0,vdur-vs) if kind=='video' else 3.0
        if dialogue_audio and 'duration' not in item:raise RelayError(f'shot {i}: dialogue_audio requires explicit shot durations')
        length=numeric(item.get('duration',default),f'shot {i} duration',1/fps,600)
        frames=max(1,math.ceil(length*fps-1e-8)); actual=frames/fps
        if voice and delay+available>actual+1/fps: raise RelayError(f'shot {i}: voice would be cut; increase duration or remove explicit duration')
        if kind=='video' and actual>vdur-vs+1/fps: notes.append(f'Shot {i}: video will hold final frame after source ends')
        if delay>=actual: raise RelayError(f'shot {i}: audio delay exceeds duration')
        fit=select(item.get('fit','crop'),('crop','pad','blur'),f'shot {i} fit')
        motion=select(item.get('motion','none'),('none','push','pull'),f'shot {i} motion')
        if kind=='video' and motion!='none': raise RelayError(f'shot {i}: still-image motion requires an image')
        transition=select(item.get('transition','cut'),('cut','fade'),f'shot {i} transition')
        caption=item.get('caption','')
        if not isinstance(caption,str) or len(caption)>4000: raise RelayError(f'shot {i}: invalid caption')
        gain=numeric(item.get('gain_db',0),f'shot {i} gain_db',-40,20)
        s=Shot(i,visual,voice,kind,source_audio,frames,frame,vs,astart,delay,available,gain,fit,motion,transition,caption)
        shots.append(s)
        speech=min(actual-delay,available) if available else actual-delay
        cues.extend(auto_cues(caption,frame/fps+delay,frame/fps+delay+speech))
        frame+=frames
    total=frame/fps
    if total>1800: raise RelayError('maximum timeline is 30 minutes')
    if dialogue_audio:
        planned_samples=frame*SAMPLE_RATE//fps
        if dialogue_samples>planned_samples:
            raise RelayError(f'dialogue_audio would be cut by {dialogue_samples-planned_samples} samples; extend the last shot or adjust cuts')
        if dialogue_samples<planned_samples:
            notes.append(f'Locked dialogue ends {float(planned_samples-dialogue_samples)/SAMPLE_RATE:.3f}s before picture; silence will fill the remaining samples')
    subs=data.get('subtitles',{})
    if not isinstance(subs,dict): raise RelayError('subtitles must be an object')
    source_srt=local(root,subs['srt'],'subtitles.srt') if subs.get('srt') else None
    if source_srt: cues=read_srt(source_srt)
    elif dialogue_audio and cues:notes.append('Dialogue master uses estimated shot-based captions; import a timed SRT to retain exact cue positions')
    if dialogue_audio and source_srt and any(c.end>total+.001 for c in cues):raise RelayError('locked dialogue SRT end exceeds picture timeline')
    if any(c.end>total+1/fps for c in cues): raise RelayError('subtitle end exceeds timeline')
    if dialogue_audio and any(c.end>dialogue_samples/SAMPLE_RATE+.001 for c in cues):notes.append('Caption extends beyond the end of the dialogue master; review the silent tail')
    cues=[Cue(c.start,min(c.end,total),c.text) for c in cues if c.start<total]
    for a,b in zip(cues,cues[1:]):
        if b.start<a.end-0.01: notes.append('Overlapping subtitle cues (retained)')
    for c in cues:
        if len(c.text.replace('\n',' '))/max(.01,c.end-c.start)>22: notes.append('Fast-reading caption: '+c.text.replace('\n',' ')[:45])
    font=subs.get('font','DejaVu Sans')
    if not isinstance(font,str) or not re.fullmatch(r'[\w .-]{1,60}',font): raise RelayError('invalid subtitle font family')
    size=integer(subs.get('size',round((w*2 if preview else w)*.052)),'subtitle size',12,200)
    if preview:size=max(12,size//2)
    title=data.get('title','Untitled')
    if not isinstance(title,str):raise RelayError('title must be text')
    background=local(root,data['background_audio'],'background_audio') if data.get('background_audio') else None
    if background and not stream(get(background),'audio'):raise RelayError('background_audio: no audio stream')
    return Plan(path,title,w,h,fps,shots,cues,notes,bool(data.get('normalize_audio',True)),bool(subs.get('burn',True)),font,size,numeric(data.get('cover_at',min(1,max(0,total-1/fps))),'cover_at',0,max(0,total-1/fps)),background,numeric(data.get('background_gain_db',-24),'background_gain_db',-60,0),dialogue_audio,dialogue_samples,dialogue_gain,source_srt)

def geometry(s,w,h):
    if s.fit=='crop':return f'scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h},setsar=1'
    return f'scale={w}:{h}:force_original_aspect_ratio=decrease:flags=lanczos,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1'

def render_visual(plan,s,out):
    w,h,f=plan.width,plan.height,plan.fps; frames=s.frames; seconds=frames/f
    if s.fit=='blur':
        # Use a separate branch for blurred background, keep subject within canvas.
        graph=f'[0:v]split[bg][fg];[bg]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},boxblur=20:1[bg2];[fg]scale={w}:{h}:force_original_aspect_ratio=decrease[fg2];[bg2][fg2]overlay=(W-w)/2:(H-h)/2,setsar=1'
    else: graph='[0:v]'+geometry(s,w,h)
    if s.source_kind=='image' and s.motion!='none':
        z='1+0.12*on/max(1,%d)'%(frames-1) if s.motion=='push' else '1.12-0.12*on/max(1,%d)'%(frames-1)
        graph+=f',scale={w*2}:{h*2},zoompan=z=\'{z}\':x=\'iw/2-iw/zoom/2\':y=\'ih/2-ih/zoom/2\':d={frames}:s={w}x{h}:fps={f}'
        inp=['-protocol_whitelist','file,pipe','-i',s.visual]
    elif s.source_kind=='image': inp=['-loop','1','-framerate',str(f),'-protocol_whitelist','file,pipe','-i',s.visual];graph+=f',fps={f}'
    else: inp=['-ss',f'{s.video_start:.6f}','-protocol_whitelist','file,pipe','-i',s.visual];graph+=f',fps={f},tpad=stop_mode=clone:stop_duration={seconds:.6f}'
    if s.transition=='fade' and seconds>=.3:
        edge=min(.18,seconds/4); graph+=f',fade=t=in:st=0:d={edge:.6f},fade=t=out:st={seconds-edge:.6f}:d={edge:.6f}'
    graph+=',format=yuv420p[v]'
    ff(*inp,'-filter_complex',graph,'-map','[v]','-an','-frames:v',str(frames),'-c:v','libx264','-preset','veryfast','-crf','20','-threads','2','-video_track_timescale','24000',out)

def render_audio(plan,s,out):
    samples=s.frames*SAMPLE_RATE//plan.fps; source=s.voice or (s.visual if s.source_audio else None)
    if not source:
        ff('-f','lavfi','-i','anullsrc=r=48000:cl=stereo','-af',f'atrim=end_sample={samples}','-c:a','pcm_s16le',out);return
    offset=s.audio_start+(0 if s.voice else s.video_start)
    delay=round(s.voice_delay*SAMPLE_RATE)
    af=f'aresample={SAMPLE_RATE},aformat=sample_fmts=s16:channel_layouts=stereo,asetpts=PTS-STARTPTS,volume={s.gain:.4f}dB'
    if delay:af+=f',adelay={delay}S:all=1'
    af+=f',apad,atrim=end_sample={samples}'
    ff('-ss',f'{offset:.6f}','-protocol_whitelist','file,pipe','-i',source,'-map','0:a:0','-vn','-af',af,'-c:a','pcm_s16le',out)

def plan_dict(plan):
    return {'version':1,'title':plan.title,'canvas':{'width':plan.width,'height':plan.height,'fps':plan.fps},'frames':plan.frames,'duration_seconds':round(plan.seconds,6),'shots':[{'index':s.number,'start':round(s.start_frame/plan.fps,6),'duration':round(s.frames/plan.fps,6),'frames':s.frames,'visual':s.visual.name,'audio':'locked dialogue' if plan.dialogue_audio else 'separate voice' if s.voice else 'source' if s.source_audio else 'silence','fit':s.fit,'motion':s.motion} for s in plan.shots],'captions':len(plan.cues),'audio_mode':'locked_dialogue' if plan.dialogue_audio else 'shot_audio','dialogue_input_samples':plan.dialogue_samples if plan.dialogue_audio else None,'dialogue_timeline_samples':plan.frames*SAMPLE_RATE//plan.fps,'dialogue_padding_samples':plan.frames*SAMPLE_RATE//plan.fps-plan.dialogue_samples if plan.dialogue_audio else None,'warnings':list(dict.fromkeys(plan.notes))}

def safe_cell(value):
    # Text columns may be opened in spreadsheets. Preserve the strings without evaluating formulas.
    if isinstance(value,str) and value.lstrip().startswith(('=','+','-','@')):return "'"+value
    return value


def write_edit_sheet(path,plan,exclusive=False):
    """Generic CSV, not a proprietary NLE project. End frame/sample is exclusive."""
    with Path(path).open('x' if exclusive else 'w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f)
        w.writerow(['shot','start_frame','end_frame','duration_frames','fps','start_sample_48k','end_sample_48k','start_seconds','end_seconds','visual','source_kind','video_start_seconds','fit','motion','transition','audio_mode','caption'])
        for s in plan.shots:
            end=s.start_frame+s.frames
            visual=s.visual.relative_to(plan.manifest.parent).as_posix() if s.visual.is_relative_to(plan.manifest.parent) else s.visual.name
            w.writerow([s.number,s.start_frame,end,s.frames,plan.fps,s.start_frame*SAMPLE_RATE//plan.fps,end*SAMPLE_RATE//plan.fps,f'{s.start_frame/plan.fps:.6f}',f'{end/plan.fps:.6f}',safe_cell(visual),s.source_kind,f'{s.video_start:.6f}',s.fit,s.motion,s.transition,'locked_dialogue' if plan.dialogue_audio else 'voice' if s.voice else 'source' if s.source_audio else 'silence',safe_cell(s.caption)])


def write_locked_pcm(source,out,expected_samples,gain_db=0):
    """Convert mono to dual-mono and pad to exact frame samples; no shot-boundary recuts."""
    gain=10**(gain_db/20); count=0; clipped=0
    with wave.open(str(source),'rb') as a, wave.open(str(out),'wb') as b:
        channels=a.getnchannels()
        if (a.getframerate(),a.getsampwidth(),a.getcomptype())!=(SAMPLE_RATE,2,'NONE') or channels not in (1,2):raise RelayError('dialogue_audio format changed while rendering')
        b.setnchannels(2);b.setsampwidth(2);b.setframerate(SAMPLE_RATE)
        if a.getnframes()>expected_samples:raise RelayError('dialogue_audio would be cut')
        while True:
            raw=a.readframes(48000)
            if not raw:break
            count+=len(raw)//(channels*2)
            if count>expected_samples:raise RelayError('dialogue_audio would be cut')
            if channels==2 and gain_db==0:b.writeframesraw(raw);continue
            values=array.array('h');values.frombytes(raw)
            if sys.byteorder!='little':values.byteswap()
            if gain_db!=0:
                for i,x in enumerate(values):
                    y=round(x*gain)
                    if y>32767 or y<-32768:clipped+=1
                    values[i]=min(32767,max(-32768,y))
            if channels==1:
                stereo=array.array('h',[0])*(len(values)*2)
                stereo[::2]=values;stereo[1::2]=values;values=stereo
            if sys.byteorder!='little':values.byteswap()
            b.writeframesraw(values.tobytes())
        if count!=a.getnframes():raise RelayError('dialogue_audio truncated while rendering')
        remain=expected_samples-count
        while remain:
            size=min(remain,48000);b.writeframesraw(bytes(size*4));remain-=size
    return clipped


def join_waves(files,out):
    with wave.open(str(out),'wb') as w:
        w.setnchannels(2);w.setsampwidth(2);w.setframerate(SAMPLE_RATE)
        for p in files:
            with wave.open(str(p),'rb') as a:
                if (a.getnchannels(),a.getsampwidth(),a.getframerate())!=(2,2,SAMPLE_RATE):raise RelayError('internal audio format mismatch')
                while True:
                    b=a.readframes(48000)
                    if not b:break
                    w.writeframesraw(b)

def audit(path, srt=None, deep=False):
    info=probe(path); v=stream(info,'video'); a=stream(info,'audio')
    if not v:raise RelayError('No video stream')
    vd=duration(info,'video');ad=duration(info,'audio'); warnings=[]
    if not a:warnings.append('Missing audio stream')
    if v['height']<=v['width']:warnings.append('Not portrait')
    if abs(v['width']/v['height']-9/16)>.02:warnings.append('Not exactly 9:16')
    if a and abs(vd-ad)>.1:warnings.append('Audio/video duration differs by more than 100 ms')
    volume={}
    if a:
        p=subprocess.run(['ffmpeg','-hide_banner','-nostdin','-protocol_whitelist','file,pipe','-i',str(path),'-map','0:a:0','-af','volumedetect','-vn','-f','null','-'],stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,text=True,encoding='utf-8',errors='replace')
        if p.returncode==0:
            for k,val in re.findall(r'(mean_volume|max_volume):\s*(-?[\d.]+) dB',p.stderr):volume[k+'_dbfs']=float(val)
            if volume.get('mean_volume_dbfs',-99)<-32:warnings.append('Quiet audio; listen before publishing')
            if volume.get('max_volume_dbfs',-99)>=-.1:warnings.append('Audio peaks near clipping')
        else:warnings.append('Audio level measurement failed')
    findings={}
    if deep:
        p=subprocess.run(['ffmpeg','-hide_banner','-nostdin','-protocol_whitelist','file,pipe','-i',str(path),'-vf','blackdetect=d=0.25:pix_th=0.08','-an','-f','null','-'],stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,text=True,encoding='utf-8',errors='replace')
        findings['black_intervals']=[{'start':float(a),'end':float(b)} for a,b in re.findall(r'black_start:([0-9.]+) black_end:([0-9.]+)',p.stderr)] if p.returncode==0 else None
        if a:
            p=subprocess.run(['ffmpeg','-hide_banner','-nostdin','-protocol_whitelist','file,pipe','-i',str(path),'-map','0:a:0','-af','silencedetect=n=-40dB:d=0.6','-vn','-f','null','-'],stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,text=True,encoding='utf-8',errors='replace')
            events=re.findall(r'silence_(start|end):\s*([0-9.]+)',p.stderr); intervals=[]; start=None
            for k,val in events:
                if k=='start':start=float(val)
                elif start is not None:intervals.append({'start':start,'end':float(val)});start=None
            if start is not None:intervals.append({'start':start,'end':ad})
            findings['silent_intervals']=intervals if p.returncode==0 else None
    count=None
    if srt:
        cues=read_srt(srt);count=len(cues)
        if any(c.end>vd+.1 for c in cues):warnings.append('Subtitle ends after video')
    return {'file':Path(path).name,'width':v['width'],'height':v['height'],'fps':v.get('avg_frame_rate'),'actual_frames':int(v['nb_frames']) if str(v.get('nb_frames','')).isdigit() else None,'video_codec':v.get('codec_name'),'video_duration':vd,'audio_codec':a.get('codec_name') if a else None,'audio_duration':ad,'audio_sample_rate':a.get('sample_rate') if a else None,'audio_video_delta_seconds':round(ad-vd,6) if a else None,'captions':count,'bytes':Path(path).stat().st_size,'audio_levels':volume,'warnings':warnings,'deep_checks':findings}

def build(plan,out,resume=False):
    out=Path(out).resolve()
    inputs={s.visual for s in plan.shots}|{s.voice for s in plan.shots if s.voice}|{p for p in (plan.background,plan.dialogue_audio,plan.manifest,plan.source_srt) if p}
    outputs=('reel.mp4','reel.tmp.mp4','mobile.mp4','cover.jpg','captions.srt','captions.vtt','captions.ass','timeline.json','timeline.csv','qc.json','review.html','joined.mp4','dialogue.wav','dialogue.tmp.wav','concat.txt')
    if any((out/name).resolve() in inputs for name in outputs):raise RelayError('Output would overwrite an input; choose a different --out directory')
    if any((out/name).is_symlink() for name in outputs):raise RelayError('A named output is a symlink; choose a different --out directory')
    out.mkdir(parents=True,exist_ok=True); cache=out/'cache'
    if cache.is_symlink():raise RelayError('Cache directory is a symlink; choose a different --out directory')
    cache.mkdir(exist_ok=True)
    # Cache only successful intermediates; fingerprints include content and render settings.
    paths=[];audios=[]; hashes={}
    for s in plan.shots:
        for p in (s.visual,s.voice):
            if p and p not in hashes:hashes[p]=hash_file(p)
        members=dataclasses.asdict(s);members.pop('start_frame');members['visual']=hashes[s.visual];members['voice']=hashes[s.voice] if s.voice else None
        key=hashlib.sha256(json.dumps([__version__,plan.width,plan.height,plan.fps,members],sort_keys=True).encode()).hexdigest()[:20]
        v=cache/(key+'.mp4');a=cache/(key+'.wav')
        vt=cache/(key+'.tmp.mp4');at=cache/(key+'.tmp.wav')
        if any(p.is_symlink() for p in (v,a,vt,at)):raise RelayError('A cache entry is a symlink; use a different --out directory')
        needs_audio=not plan.dialogue_audio and (not a.exists() or a.stat().st_size<44)
        if not resume or not v.exists() or v.stat().st_size==0:
            render_visual(plan,s,vt);os.replace(vt,v)
        if not plan.dialogue_audio and (not resume or needs_audio):
            render_audio(plan,s,at);os.replace(at,a)
        paths.append(v)
        if not plan.dialogue_audio:audios.append(a)
        print(f'Shot {s.number}/{len(plan.shots)}',file=sys.stderr,flush=True)
    write_subs(out,plan.cues,plan.width,plan.height,plan.font,plan.caption_size);save_json(out/'timeline.json',plan_dict(plan));write_edit_sheet(out/'timeline.csv',plan)
    # Fixed generated cache filenames avoid concat path escaping and shell execution.
    (out/'concat.txt').write_text(''.join(f"file 'cache/{p.name}'\n" for p in paths),encoding='utf-8')
    ff('-f','concat','-safe','1','-i','concat.txt','-c','copy','joined.mp4',cwd=out)
    clipped=0
    if plan.dialogue_audio:
        # PCM is copied in one pass so cuts cannot add/drop samples at shot boundaries.
        samples=plan.frames*SAMPLE_RATE//plan.fps;tmp=out/'dialogue.tmp.wav'
        try:
            if pcm48_samples(plan.dialogue_audio)!=plan.dialogue_samples:raise RelayError('dialogue_audio sample count changed since planning')
            clipped=write_locked_pcm(plan.dialogue_audio,tmp,samples,plan.dialogue_gain)
            if pcm48_samples(tmp)!=samples:raise RelayError('Locked dialogue output sample count differs from picture timeline')
            os.replace(tmp,out/'dialogue.wav')
        finally:tmp.unlink(missing_ok=True)
    else:join_waves(audios,out/'dialogue.wav')
    cmd=['-i','joined.mp4','-i','dialogue.wav']; audio_label='[1:a]'
    if plan.background:
        cmd+=['-stream_loop','-1','-protocol_whitelist','file,pipe','-i',plan.background]
        af=f'[2:a]aresample=48000,volume={plan.background_gain:.3f}dB,atrim=duration={plan.seconds:.6f}[bg];[1:a][bg]amix=inputs=2:duration=first:normalize=0[mix];[mix]'
    else:af=audio_label
    af+=('loudnorm=I=-16:TP=-1.5:LRA=11,' if plan.normalize else '')+f'aresample=48000,apad,atrim=duration={plan.seconds:.6f}[a]'
    cmd+=['-filter_complex',af,'-map','0:v:0','-map','[a]']
    if plan.burn and plan.cues:cmd+=['-vf','subtitles=captions.ass','-c:v','libx264','-preset','veryfast','-crf','20','-threads','2']
    else:cmd+=['-c:v','copy']
    cmd+=['-c:a','aac','-b:a','160k','-movflags','+faststart','-t',f'{plan.seconds:.6f}','reel.tmp.mp4'];ff(*cmd,cwd=out);os.replace(out/'reel.tmp.mp4',out/'reel.mp4')
    # Cover source is the joined clean video, before caption burn-in.
    ff('-ss',f'{plan.cover_at:.6f}','-i','joined.mp4','-frames:v','1','cover.jpg',cwd=out)
    ff('-i','reel.mp4','-vf','scale=540:960:force_original_aspect_ratio=decrease:force_divisible_by=2','-c:v','libx264','-preset','veryfast','-crf','25','-threads','2','-c:a','aac','-b:a','96k','-movflags','+faststart','mobile.mp4',cwd=out)
    report=audit(out/'reel.mp4',out/'captions.srt');report['expected_duration']=plan.seconds;report['expected_frames']=plan.frames;report['audio_mode']='locked_dialogue' if plan.dialogue_audio else 'shot_audio';report['dialogue_input_samples']=plan.dialogue_samples if plan.dialogue_audio else None;report['dialogue_timeline_samples']=plan.frames*SAMPLE_RATE//plan.fps;report['dialogue_gain_clipped_samples']=clipped if plan.dialogue_audio else None;report['dialogue_padding_samples']=plan.frames*SAMPLE_RATE//plan.fps-plan.dialogue_samples if plan.dialogue_audio else None;report['timeline_warnings']=list(dict.fromkeys(plan.notes));
    if clipped:report['warnings'].append(f'Locked dialogue gain saturated {clipped} input channel samples; lower dialogue_gain_db')
    save_json(out/'qc.json',report);write_review(out,plan,report)
    if abs(report['video_duration']-plan.seconds)>1/plan.fps+.02:raise RelayError('Rendered duration differs from timeline')
    if report['actual_frames'] is not None and report['actual_frames']!=plan.frames:raise RelayError('Rendered frame count differs from timeline')
    return report

def write_review(out,plan,report):
    rows=''.join(f'<tr><td>{s.number}</td><td><button data-time="{s.start_frame/plan.fps:.3f}">{s.start_frame/plan.fps:.2f}s</button></td><td>{s.frames/plan.fps:.2f}s</td><td>{html.escape(s.visual.name)}</td><td>{html.escape(s.caption)}</td></tr>' for s in plan.shots)
    warning=''.join(f'<li>{html.escape(x)}</li>' for x in report['warnings']+report['timeline_warnings']) or '<li>No automated warnings</li>'
    page="""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>FrameRelay review</title><style>body{font:16px system-ui;background:#10131a;color:#e9edf4;margin:0}header,main{max-width:1100px;margin:auto;padding:24px}header{border-bottom:1px solid #293247}.grid{display:grid;grid-template-columns: minmax(230px,340px) 1fr;gap:24px}video{width:100%;max-height:70vh;background:#000;border-radius:12px}section{background:#1b2230;border-radius:12px;padding:22px;margin:12px 0;overflow:auto}h1{font-size:28px}.muted{color:#a7b3c9}table{width:100%;border-collapse:collapse;font-size:14px}td,th{padding:10px;text-align:left;border-bottom:1px solid #374052}button,a{color:#79e0bb;background:transparent;border:0;cursor:pointer}pre{white-space:pre-wrap}.pill{display:inline-block;background:#214f45;color:#9ff4d9;padding:5px 12px;border-radius:18px}img{max-width:100%;border-radius:8px}@media(max-width:720px){.grid{grid-template-columns:1fr}header,main{padding:14px}}</style><header><span class="pill">OFFLINE REVIEW</span><h1>__TITLE__</h1><p class="muted">FrameRelay · review before publication · local files only</p></header><main><div class="grid"><div><video controls playsinline src="reel.mp4">__TRACK__</video><section><h2>Cover</h2><img src="cover.jpg" alt="Cover frame"><p><a href="mobile.mp4">Mobile preview</a> · <a href="captions.srt">SRT</a> · <a href="captions.vtt">VTT</a> · <a href="timeline.csv">Edit sheet (CSV)</a></p></section></div><div><section><h2>Render quality</h2><p>__SUMMARY__</p><ul>__WARNINGS__</ul><p class="muted">Audio checks measure levels and duration, not spoken-word accuracy or lip sync.</p><a href="qc.json">Full JSON report</a></section><section><h2>Shot timeline</h2><table><thead><tr><th>#</th><th>Start</th><th>Duration</th><th>Visual</th><th>Caption</th></tr></thead><tbody>__ROWS__</tbody></table></section></div></div></main><script>document.querySelectorAll('button[data-time]').forEach(b=>b.onclick=()=>{const v=document.querySelector('video');v.currentTime=Number(b.dataset.time);v.play().catch(()=>{});});</script></html>"""
    summary=f'{plan.width} × {plan.height} · {plan.fps} fps · {plan.seconds:.2f}s · {len(plan.shots)} shots · {len(plan.cues)} captions'
    if plan.dialogue_audio:summary+=f' · locked dialogue {plan.dialogue_samples:,} input samples → {plan.frames*SAMPLE_RATE//plan.fps:,} timeline samples'
    track='<track kind="subtitles" src="captions.vtt" label="Dialogue captions" default>' if not plan.burn and plan.cues else ''
    slots={'__TITLE__':html.escape(plan.title),'__SUMMARY__':summary,'__WARNINGS__':warning,'__ROWS__':rows,'__TRACK__':track}
    page=re.sub('|'.join(slots),lambda m:slots[m.group()],page)
    (out/'review.html').write_text(page,encoding='utf-8')

def scaffold(directory,output):
    d=Path(directory).resolve(); target=(d/output).resolve()
    if target.parent!=d or target.suffix.lower()!='.json':raise RelayError('output must be a JSON filename within directory')
    if target.exists():raise RelayError('manifest already exists; choose a different output filename')
    def natural(p):return tuple((0,int(x)) if x.isdigit() else (1,x.casefold()) for x in re.split(r'(\d+)',p.name))
    videos={'.mp4','.mov','.mkv','.webm'}
    files=sorted((p for p in d.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_SUFFIX|videos),key=natural)
    if not files:raise RelayError('no images or videos in directory')
    shots=[]
    for p in files:
        shot={'visual':p.name}; voice=p.with_suffix('.wav'); caption=p.with_suffix('.txt')
        if voice.is_file():shot['voice']=voice.name
        if caption.is_file():shot['caption']=caption.read_text(encoding='utf-8').strip()
        shots.append(shot)
    save_json(target,{'version':1,'title':d.name,'canvas':{'width':1080,'height':1920,'fps':24},'shots':shots})
    return target


def attach_dialogue(manifest,audio,srt,output,replace_shot_audio=False,extend_last=False,preserve_levels=False):
    """Copy a visual plan and attach a locked, previously edited dialogue WAV / timed SRT."""
    manifest=Path(manifest).resolve(); root=manifest.parent
    output=Path(output).resolve()
    if output.parent!=root or output.suffix.casefold()!='.json':
        raise RelayError('output must be a new .json beside the original manifest')
    if output.exists():raise RelayError('output already exists; choose a different filename')
    # Input names are normal CLI paths, then stored relative to the project for portability.
    audio=Path(audio).resolve();srt=Path(srt).resolve()
    for path in (audio,srt):
        if not path.is_file() or not path.is_relative_to(root):raise RelayError('dialogue WAV and SRT must be files within the project directory')
    samples=pcm48_samples(audio); read_srt(srt)
    plan=load_plan(manifest)
    data=json.loads(manifest.read_text(encoding='utf-8-sig'))
    if plan.dialogue_audio:raise RelayError('manifest already contains a dialogue_audio; edit a copy instead')
    if not replace_shot_audio and any(s.voice or s.source_audio for s in plan.shots):
        raise RelayError('existing per-shot audio; pass --replace-shot-audio only if you intend to replace it')
    needed=(samples+SAMPLE_RATE//plan.fps-1)//(SAMPLE_RATE//plan.fps)
    extra=max(0,needed-plan.frames)
    if extra and not extend_last:raise RelayError(f'dialogue is longer than picture by {extra} frame(s); use --extend-last if intended')
    for item,shot in zip(data['shots'],plan.shots):
        item['duration']=(shot.frames+(extra if shot.number==len(plan.shots) else 0))/plan.fps
        for key in ('voice','voice_delay','audio_start','gain_db','tail'):item.pop(key,None)
        item['use_source_audio']=False
    data['dialogue_audio']=audio.relative_to(root).as_posix()
    data.setdefault('subtitles',{})['srt']=srt.relative_to(root).as_posix()
    if preserve_levels:data['normalize_audio']=False
    # Verify original and new plans and keep the original file safe. A temporary file beside
    # the manifest is required for relative media resolution; use unique, exclusive creation.
    import tempfile
    fd,tmp=tempfile.mkstemp(prefix='.framerelay-attach-',suffix='.json',dir=root);os.close(fd);tmp=Path(tmp)
    try:
        save_json(tmp,data);locked=load_plan(tmp)
        if locked.frames!=plan.frames+extra:raise RelayError('new cut durations changed unexpectedly')
        with output.open('x',encoding='utf-8') as f:json.dump(data,f,ensure_ascii=False,indent=2);f.write('\n')
    finally:tmp.unlink(missing_ok=True)
    return {'manifest':str(output),'frames':locked.frames,'dialogue_samples':samples,'extra_last_shot_frames':extra,'original_frames':plan.frames,'captions':len(locked.cues),'warnings':locked.notes}


def demo(directory):
    d=Path(directory).resolve();d.mkdir(parents=True,exist_ok=True)
    # Never overwrite existing files in an example directory.
    generated=['project.json']+[f'{prefix}{i}.{ext}' for i in range(1,4) for prefix,ext in [('scene','png'),('cue','wav')]]
    if any((d/name).exists() or (d/name).is_symlink() for name in generated):raise RelayError('Demo would overwrite existing files; choose a fresh directory')
    # Original graphic fixtures and short nonmusical test tones (NOT voice recordings).
    for i,color in enumerate(('0x16465b','0x8c4a2d','0x271f43'),1):
        ff('-f','lavfi','-i',f'color=c={color}:s=540x960','-vf',f'drawbox=x=110:y=120:w=320:h=320:color=white@0.9:t=fill,drawbox=x={80+i*40}:y=490:w=180:h=180:color=0xf5c15b:t=fill','-frames:v','1',d/f'scene{i}.png')
        ff('-f','lavfi','-i',f'sine=frequency={330+i*55}:sample_rate=48000:duration={1.3+i*.3}','-af','volume=-18dB','-c:a','pcm_s16le',d/f'cue{i}.wav')
    data={'version':1,'title':'FrameRelay demo — synthetic timing signals','canvas':{'width':1080,'height':1920,'fps':24},'shots':[{'visual':f'scene{i}.png','voice':f'cue{i}.wav','caption':text,'motion':motion,'transition':'fade' if i==3 else 'cut'} for i,(text,motion) in enumerate([('A vertical workflow starts here.','push'),('Субтитры идут по длительности аудио.','pull'),('Export. Review. Publish manually.','none')],1)]}
    save_json(d/'project.json',data);return d/'project.json'

def doctor():
    details={'python':sys.version.split()[0],'ffmpeg':shutil.which('ffmpeg'),'ffprobe':shutil.which('ffprobe'),'checks':{},'ok':False}
    if not details['ffmpeg'] or not details['ffprobe']:return details
    enc=run(['ffmpeg','-hide_banner','-encoders'],capture=True);filters=run(['ffmpeg','-hide_banner','-filters'],capture=True)
    details['checks']={'h264':bool(re.search(r'\blibx264\b',enc)),'aac':bool(re.search(r'\baac\b',enc)),'subtitles':bool(re.search(r'\bsubtitles\b',filters)),'loudnorm':bool(re.search(r'\bloudnorm\b',filters)),'zoompan':bool(re.search(r'\bzoompan\b',filters))}
    details['ok']=all(details['checks'].values());details['ffmpeg_version']=run(['ffmpeg','-version'],capture=True).splitlines()[0];return details

def estimate_budget(plan,seconds,credits,attempts,usable,price,generated):
    seconds=numeric(seconds,'clip seconds',.1,120);credits=numeric(credits,'credits per clip',0,10000000);attempts=numeric(attempts,'average attempts',1,20);usable=numeric(usable,'usable fraction',.05,1);price=numeric(price,'price per credit',0,10000000);generated=numeric(generated,'share generated',0,1)
    # Model assumes the generated fraction applies uniformly across shots and usable length is an estimate.
    useful=seconds*usable;needed=sum(math.ceil((s.frames/plan.fps)*generated/useful-1e-8) for s in plan.shots);calls=math.ceil(needed*attempts);total=calls*credits
    return {'title':plan.title,'episode_seconds':plan.seconds,'generated_seconds_estimate':round(plan.seconds*generated,3),'clip_seconds':seconds,'usable_seconds_per_clip':round(useful,3),'attempts_per_usable_clip':attempts,'usable_clips_needed':needed,'estimated_attempts':calls,'estimated_credits':round(total,4),'currency_units_per_credit':price,'estimated_cost':round(total*price,2),'cost_per_finished_minute':round(total*price/(plan.seconds/60),2),'note':'Scenario estimate, not live model pricing; excludes assets, narration, fees, and other work.'}

def batch(manifests,out,preview=False,resume=False):
    base=Path(out).resolve();base.mkdir(parents=True,exist_ok=True);results=[];seen=set()
    for i,manifest in enumerate(manifests,1):
        path=Path(manifest).resolve();name=re.sub(r'[^a-zA-Z0-9_-]+','-',path.parent.name+'-'+path.stem).strip('-') or 'episode';name=f'{i:03d}-{name[:70]}'
        if name in seen:raise RelayError('Duplicate output directory')
        seen.add(name)
        try:report=build(load_plan(path,preview),base/name,resume);results.append({'manifest':str(path),'status':'complete','output':name,'duration':report['video_duration'],'warnings':report['warnings']})
        except (RelayError,OSError,ValueError,TypeError,KeyError) as e:results.append({'manifest':str(path),'status':'failed','error':str(e)})
        save_json(base/'batch-report.json',results)
    return {'complete':sum(x['status']=='complete' for x in results),'failed':sum(x['status']=='failed' for x in results),'jobs':results}

def main(argv=None):
    # CLI JSON and diagnostics have a stable UTF-8 byte encoding even when
    # Windows redirects text through a legacy code page. A replaced/captured
    # text stream (e.g. StringIO) is left alone. Escaping lone surrogates also
    # keeps filesystem-path diagnostics printable on every platform.
    for stream in (sys.stdout,sys.stderr):
        reconfigure=getattr(stream,'reconfigure',None)
        if callable(reconfigure):reconfigure(encoding='utf-8',errors='backslashreplace')
    ap=argparse.ArgumentParser(prog='framerelay',description=__doc__);ap.add_argument('--version',action='version',version=__version__);sub=ap.add_subparsers(dest='command',required=True)
    for cmd in ('plan','build'):
        p=sub.add_parser(cmd);p.add_argument('manifest');p.add_argument('--preview',action='store_true')
        if cmd=='build':p.add_argument('--out',required=True);p.add_argument('--resume',action='store_true')
    p=sub.add_parser('edit-sheet');p.add_argument('manifest');p.add_argument('--out',required=True)
    p=sub.add_parser('attach-dialogue');p.add_argument('manifest');p.add_argument('--audio',required=True);p.add_argument('--srt',required=True);p.add_argument('--out',required=True);p.add_argument('--replace-shot-audio',action='store_true');p.add_argument('--extend-last',action='store_true');p.add_argument('--preserve-levels',action='store_true')
    p=sub.add_parser('audit');p.add_argument('video');p.add_argument('--srt');p.add_argument('--json-out');p.add_argument('--deep',action='store_true')
    p=sub.add_parser('demo');p.add_argument('directory')
    p=sub.add_parser('scaffold');p.add_argument('directory');p.add_argument('--output',default='project.json')
    sub.add_parser('doctor')
    p=sub.add_parser('budget');p.add_argument('manifest');p.add_argument('--clip-seconds',type=float,required=True);p.add_argument('--credits-per-clip',type=float,required=True);p.add_argument('--attempts',type=float,default=2);p.add_argument('--usable-fraction',type=float,default=.85);p.add_argument('--price-per-credit',type=float,default=1);p.add_argument('--generated-fraction',type=float,default=1)
    p=sub.add_parser('batch');p.add_argument('manifests',nargs='+');p.add_argument('--out',required=True);p.add_argument('--preview',action='store_true');p.add_argument('--resume',action='store_true')
    p=sub.add_parser('serve');p.add_argument('--workspace',default='.');p.add_argument('--port',type=int,default=8765)
    args=ap.parse_args(argv)
    try:
        if args.command=='doctor':
            result=doctor();print(json.dumps(result,ensure_ascii=False,indent=2));return 0 if result['ok'] else 2
        if not shutil.which('ffmpeg') or not shutil.which('ffprobe'):raise RelayError('Install FFmpeg and ffprobe first')
        if args.command=='serve':
            from .studio_server import serve
            serve(args.workspace,args.port);return 0
        if args.command=='attach-dialogue':
            result=attach_dialogue(args.manifest,args.audio,args.srt,args.out,args.replace_shot_audio,args.extend_last,args.preserve_levels);print(json.dumps(result,ensure_ascii=False,indent=2));return 0
        if args.command=='edit-sheet':
            out=Path(args.out)
            if out.exists():raise RelayError('edit sheet already exists; choose a new output file')
            plan=load_plan(args.manifest);write_edit_sheet(out,plan,exclusive=True);print(out);return 0
        if args.command=='budget':
            plan=load_plan(args.manifest);result=estimate_budget(plan,args.clip_seconds,args.credits_per_clip,args.attempts,args.usable_fraction,args.price_per_credit,args.generated_fraction);print(json.dumps(result,ensure_ascii=False,indent=2));return 0
        if args.command=='batch':
            result=batch(args.manifests,args.out,args.preview,args.resume);print(json.dumps(result,ensure_ascii=False,indent=2));return int(result['failed']>0)
        if args.command=='demo':print(demo(args.directory));return 0
        if args.command=='scaffold':print(scaffold(args.directory,args.output));return 0
        if args.command=='audit':
            result=audit(Path(args.video).resolve(),args.srt,args.deep)
            if args.json_out:save_json(Path(args.json_out),result)
        else:
            plan=load_plan(args.manifest,args.preview);result=plan_dict(plan) if args.command=='plan' else build(plan,args.out,args.resume)
        print(json.dumps(result,ensure_ascii=False,indent=2));return 0
    except (RelayError,OSError,ValueError,KeyError,TypeError) as e:
        print(f'FrameRelay: {e}',file=sys.stderr);return 2
