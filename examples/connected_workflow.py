"""Run a reproducible local studio workflow with synthetic assets, no accounts/API.
Requires FrameRelay >=0.3.0, AudioSeam >=0.2.0, SceneCheck >=0.2.0 and ReelSignal >=0.2.0.
All packages must already be installed in the current Python environment.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import struct
import subprocess
import sys
import wave


def run(module: str, *args: object) -> None:
    subprocess.run([sys.executable, '-m', module, *(str(x) for x in args)], check=True)


def write_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding='utf-8'))


def diagnostic_tone(path: Path, duration: float, frequency: float, amplitude: int) -> None:
    # Deliberately nonmusical test signal; no spoken words or protected material.
    rate = 48000
    samples = int(round(duration * rate))
    with wave.open(str(path), 'wb') as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        for start in range(0, samples, 4096):
            end = min(start + 4096, samples)
            values = [round(amplitude * math.sin(2 * math.pi * frequency * i / rate))
                      for i in range(start, end)]
            out.writeframesraw(struct.pack('<' + 'h' * len(values), *values))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out', type=Path, help='Fresh output directory (must not exist)')
    opt = parser.parse_args()
    root = opt.out.absolute()
    if root.exists() or root.is_symlink():
        parser.error('Choose a new output directory; existing work is never overwritten.')
    root.mkdir(parents=True)
    episode = root / 'episode'
    run('framerelay', 'demo', episode)
    cuts = [(1.5, 247, 2200), (2.0, 331, 11000), (2.5, 421, 5000)]
    audio_takes, shots = [], []
    for i, (duration, freq, amplitude) in enumerate(cuts, 1):
        audio_file = f'line{i}.wav'
        diagnostic_tone(episode / audio_file, duration, freq, amplitude)
        text = f'Tone {i} (test signal).'
        audio_takes.append({'id': f'line-{i}', 'speaker': f'Demo {i}', 'file': audio_file,
                            'trim_silence': False, 'pause_after_ms': 0, 'text': text})
        shots.append({'visual': f'scene{i}.png', 'duration': duration, 'motion': 'push',
                      'use_source_audio': False})
    audio_manifest = episode / 'dialogue.json'
    write_json(audio_manifest, {'version': 1, 'title': 'Connected studio diagnostic tones',
                                'settings': {'sample_rate': 48000, 'gap_ms': 0, 'target_rms_dbfs': -20},
                                'takes': audio_takes})
    audio_out = episode / 'audio'
    run('audioseam', 'build', audio_manifest, audio_out)
    run('audioseam', 'verify', audio_out)
    video_manifest = episode / 'picture.json'
    write_json(video_manifest, {'version': 1, 'title': 'Connected studio synthetic workflow',
                               'canvas': {'width': 1080, 'height': 1920, 'fps': 24},
                               'cover_at': 0, 'shots': shots})
    visual_manifest = episode / 'continuity.json'
    run('scenecheck', 'import-framerelay', video_manifest, '--out', visual_manifest)
    visual_out = root / 'visual-review'
    run('scenecheck', 'check', visual_manifest, '--out', visual_out, '--standalone')
    locked = episode / 'locked.json'
    run('framerelay', 'attach-dialogue', video_manifest, '--audio', audio_out / 'master.wav',
        '--srt', audio_out / 'dialogue.srt', '--out', locked, '--preserve-levels')
    video_out = root / 'video-review'
    run('framerelay', 'build', locked, '--out', video_out, '--preview')
    analytics_out = root / 'fictional-analytics'
    run('reelsignal', 'demo', '--out', analytics_out)
    video = read_json(video_out / 'qc.json')
    audio = read_json(audio_out / 'qc.json')
    visual = read_json(visual_out / 'report.json')
    analytics = read_json(analytics_out / 'report.json')
    if video['actual_frames'] != 144 or abs(video['video_duration'] - 6) > 0.001:
        raise RuntimeError('Unexpected video cut length')
    if abs(video['audio_video_delta_seconds']) > 0.042:
        raise RuntimeError('Audio/video difference exceeds one frame')
    if int(audio['master']['sample_count']) != 288000:
        raise RuntimeError('Unexpected dialogue sample length')
    if visual['summary']['errors']:
        raise RuntimeError('Visual QA found a media error')
    summary = {'synthetic_only': True, 'video_frames': video['actual_frames'],
               'video_duration_seconds': video['video_duration'],
               'audio_video_delta_seconds': video['audio_video_delta_seconds'],
               'dialogue_samples': audio['master']['sample_count'],
               'dialogue_cues': len(audio['cues']), 'visual_summary': visual['summary'],
               'fictional_post_rows': len(analytics['posts']),
               'reports': {'audio': 'episode/audio/review.html', 'visual': 'visual-review/index-standalone.html',
                           'video': 'video-review/review.html', 'analytics': 'fictional-analytics/report.html'}}
    write_json(root / 'workflow-summary.json', summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
