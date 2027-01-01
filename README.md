# FrameRelay

[![CI](https://github.com/Emelienn/framerelay/actions/workflows/test.yml/badge.svg)](https://github.com/Emelienn/framerelay/actions)


**A local finishing pipeline for vertical video, AI animation and episodic stories.**

FrameRelay turns a folder of shots, supplied dialogue audio and captions into a reproducible vertical master, a compact phone preview, a cover, timed subtitles and a browser-based review page. It uses Python and FFmpeg; no inference API, external account, watermark or subscription is required. This is a finishing and orchestration tool, not a text-to-video generator.

## Why it exists

Independent creators spend time repeatedly fitting clips to 9:16, matching durations to speech, retyping subtitles, exporting phone previews and checking for technical defects. FrameRelay makes that repetitive part explicit and repeatable. Keep voice and character generation in your existing toolchain; use the manifest as a neutral handoff between generation and editing.

### Features (v0.3.0)

- Mix still images, existing videos and separate dialogue audio; keep source video audio if desired.
- Frame-aligned scenes; optional speech delay and tail; freeze the final video frame for short footage. Refuses to trim separately supplied narration by accident.
- Crop, letterbox or blurred background; Ken Burns push/pull for stills; hard cuts and short fade-to-black transitions.
- Generate multilingual SRT, WebVTT and ASS captions from the provided text and audio duration, or import precisely timed SRT. Automatic timings are estimates by text length, not word recognition.
- H.264/AAC export with fast start, optional loudness normalization and optional user-supplied background audio at a defined gain.
- Local HTML review dashboard, clickable shot seek points, cover image and phone preview.
- JSON timeline and technical QC: stream dimensions, codec, duration, A/V offset, mean/peak levels, out-of-range captions. Optional deeper black-frame and silence scanning.
- Resume previously completed shot renders when inputs and settings match; deterministic planning, not bit-identical encoding on all FFmpeg builds.
- `scaffold` makes a manifest from a numbered folder with matching `.wav` and `.txt` files.
- Local Studio (`serve`) with serial render queue, progress, queued-job cancellation, output review links and byte-range video playback.
- Batch multiple episodes, environment checks, and a generation-cost calculator accounting for retakes and unusable portions of clips.
- Locked dialogue master: retain a pre-edited WAV and exact SRT across all cuts, with sample-count validation, no per-shot recuts, and explicit guards against accidental truncation or duplicate sound.
- Frame/sample edit sheet CSV for shot handoff and review; no proprietary project format required.

## Quick start

Requires Python 3.10+ and FFmpeg with `ffprobe`, `libx264`, AAC and `libass`. Install FFmpeg from https://ffmpeg.org/download.html or your operating system package manager. Install a subtitle font supporting your language (DejaVu Sans is the default). Use trusted input media only; FFmpeg is an external dependency, kept up-to-date separately.

```bash
# Linux/macOS, from repository root (no third-party Python packages needed)
export PYTHONPATH="$PWD/src"
python -m framerelay demo ./demo-work
python -m framerelay plan ./demo-work/project.json
python -m framerelay build ./demo-work/project.json --out ./demo-work/output --preview
```

Windows PowerShell:

```powershell
$env:PYTHONPATH = "$PWD/src"
python -m framerelay demo ./demo-work
python -m framerelay build ./demo-work/project.json --out ./demo-work/output --preview
```

Alternatively `python -m pip install .` installs the `framerelay` command (requires build tooling). Open `demo-work/output/review.html` locally. Demo fixtures are original shapes with short synthetic test tones, not speech, so they demonstrate timing rather than voice quality. `demo` refuses to overwrite an existing example; choose a fresh directory when repeating it.

## Local Studio — render directly from a browser

Start the engine from a chosen workspace containing your episode folders:

```bash
python -m framerelay doctor
python -m framerelay serve --workspace ./my-projects --port 8765
```

Open `http://127.0.0.1:8765` on the same computer. Import a footage folder or a manifest, set the project folder relative to the workspace (e.g. `episode-01`), choose Preview or Full Master, then queue a render. The server will write a unique hidden job manifest beside the project, without overwriting `project.json`, and put exports under `.framerelay-output/<job-id>` in the workspace. Jobs execute one at a time; queued jobs can be cancelled. Review the finished output from its link. The job list is session-local and resets on restart; exported files remain. Keep the server running during renders.

The local server listens on loopback only, checks session tokens and request origin/host, validates paths against the selected workspace, and serves only generated result files by job ID. Use a workspace containing media you trust. It is not designed to be exposed to a LAN, public internet, or untrusted users. Nothing gets published automatically.

### Batch and cost estimates

```bash
python -m framerelay batch ep1/project.json ep2/project.json --out ./season --resume
python -m framerelay budget ep1/project.json --clip-seconds 6 --credits-per-clip 18 --attempts 2 --usable-fraction .85 --price-per-credit .63
```

The batch writes `batch-report.json`, and continues to later episodes when one fails. Budget is a scenario based on your input prices and useful seconds; it does not fetch model prices. The optional `--generated-fraction` is a uniform fraction of each shot, not an actual shot-selection model. Studio's browser calculator uses explicit durations only, while CLI `budget` probes all assets.

## Visual planner (optional)

Open `studio/index.html` directly in a modern browser. Import a footage folder, reorder or edit shots, and export `project.json`. No files are uploaded; this editor creates a manifest, while the CLI does all actual rendering. Folder selection uses Chromium-style directory input; you can also enter paths manually on other browsers. The Studio handles the core shot fields and preserves advanced fields when importing a manifest. Advanced manifest options can be edited directly in JSON.

## Keep dialogue locked across visual cuts (v0.3)

If you edit dialogue before the visuals, you do not need to cut the same audio again. Export a **48 kHz mono/stereo 16-bit PCM WAV** and a timed UTF-8 SRT from a local editor, or use AudioSeam's `master.wav` and `dialogue.srt`. Place both files inside your FrameRelay project folder. Use a valid visual manifest with explicit shot durations, then:

```bash
python -m framerelay attach-dialogue ./episode/project.json --audio ./episode/audio/master.wav --srt ./episode/audio/dialogue.srt --out ./episode/locked.json --preserve-levels
python -m framerelay plan ./episode/locked.json
python -m framerelay edit-sheet ./episode/locked.json --out ./episode/shot-marks.csv
python -m framerelay build ./episode/locked.json --out ./episode/output --preview
```

The helper creates a **new** manifest beside the original and does not change sources. It resolves the original shot durations to whole frames first, then freezes them. Choose `--replace-shot-audio` only if you explicitly wish to discard old shot voices or embedded source audio. If the dialogue is longer than the picture, the helper refuses by default; `--extend-last` adds only the minimum number of whole frames to the last shot. Shorter dialogue is padded with silence, reported in QC. `--preserve-levels` turns off final loudness normalization; it does not prevent AAC encoding or background mix. The intermediate `dialogue.wav` is sample-exact for stereo PCM at 0 dB gain; mono is duplicated to stereo at the same per-channel amplitude. Any requested locked-dialogue gain that clips is reported. The encoded AAC is lossy.

This works without AudioSeam installed: the only handoff inputs are a supported WAV and SRT, and the same principle works with any local editor. If instead you receive individual 48 kHz WAV segments per shot, use the existing `voice` field and frame-aligned durations. AudioSeam is an optional companion, not a dependency, and FrameRelay does not measure speech intelligibility or lipsync.

To edit the manifest directly, add `dialogue_audio` and optional `dialogue_gain_db` at the top level, explicitly set all shot durations, remove per-shot voice/voice delay/audio offset/gain/tail, and set `use_source_audio: false` on videos with embedded sound. Use the `subtitles.srt` path for exact externally authored cues. The Studio includes fields for this mode, too; CLI probing verifies actual media. `timeline.csv` uses a zero-based, end-exclusive frame range and matching 48 kHz sample indices, rounded display seconds, source-video start time, visual path relative to the project when possible (basename for external files), fit/motion/transition and raw per-shot caption text, UTF-8 BOM, and guards text cells against spreadsheet formula interpretation. It is a generic interchange sheet, not a native Premiere/Resolve/CapCut project.

## Your own episode

Put numbered shots in a folder: `01.png`, `01.wav`, `01.txt`, `02.mp4`, etc. Run:

```bash
python -m framerelay scaffold ./my-shots
python -m framerelay plan ./my-shots/project.json
python -m framerelay build ./my-shots/project.json --out ./my-shots/output --resume
python -m framerelay audit ./my-shots/output/reel.mp4 --srt ./my-shots/output/captions.srt --deep
```

All paths in the manifest resolve relative to the manifest. `scaffold` will not overwrite a manifest. `build` writes/updates its named outputs inside the chosen output directory; it refuses direct known input/output collisions and generated-output symlinks. Keep originals elsewhere and use trusted directories. Review before publishing. Nothing is posted or uploaded.

### Manifest example

```json
{
  "version": 1,
  "title": "Episode 01",
  "canvas": {"width": 1080, "height": 1920, "fps": 24},
  "normalize_audio": true,
  "subtitles": {"font": "DejaVu Sans", "burn": true},
  "cover_at": 1.0,
  "shots": [
    {"visual": "scene01.png", "voice": "line01.wav", "caption": "Мама, это твоя подпись?", "tail": 0.25, "motion": "push"},
    {"visual": "scene02.mp4", "video_start": 0.5, "duration": 4.0, "fit": "blur", "transition": "fade"}
  ]
}
```

| Field | Meaning |
|---|---|
| `duration` | Scene length, optional; defaults to narration duration plus delay and tail, available video duration, or 3 s for a silent image. Rounded up to whole frames. |
| `video_start`, `audio_start` | Source trim offsets, in seconds; separate narration and video can use different starts. |
| `voice_delay`, `tail` | Timing before and after the line. No speech speeding or fake lip synchronization. |
| `use_source_audio` | Default `true` for video; a separately supplied `voice` takes precedence. |
| `fit` | `crop`, `pad` or `blur` (fit subject over blurred background). |
| `motion` | `none`, `push` or `pull` for still images only. |
| `transition` | `cut` or `fade` (each shot fades to/from black, without changing audio timeline). |
| `gain_db` | Gain for the shot audio, -40 to +20 dB. |
| `subtitles.srt` | Optional path to pre-timed subtitles, which overrides estimated cues. Set `burn` to false if subtitles are already in the source. |
| `dialogue_audio`, `dialogue_gain_db` | Optional pre-edited 48 kHz PCM16 mono/stereo WAV covering all shots; explicit shot durations, no per-shot voice or embedded source audio. Gain defaults to 0 dB. |
| `background_audio` | Optional local audio supplied by you; looped and mixed at `background_gain_db` (default -24 dB). Use only assets you have rights to use. No automatic music generation. |
| `normalize_audio` | Single-pass EBU R128 normalization to -16 LUFS target, -1.5 dBTP target. Review the final mix; audio measurement is not a guarantee of speech intelligibility. |

Supported canvas dimensions are even, up to 2160 × 3840; FPS 24/25/30/50/60. The current implementation is capped at 500 shots and 30 min. Per-shot processing is CPU-based. `--preview` halves the target resolution; it is not the final master.

## Output

`reel.mp4`, `mobile.mp4`, `cover.jpg`, `captions.srt`, `captions.vtt`, `captions.ass`, `timeline.json`, `timeline.csv`, `qc.json`, `review.html`. Intermediate caches and dialogue WAV are also local. A report's audio levels check mechanics, not words or lip sync. Warnings are signals for human review, not automatic moderation or creative approval.

## Tests

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
node --test tests/studio.test.cjs
```

The integration suite creates short original fixtures with FFmpeg, renders and probes real files. `--deep` flags dark/silent intervals; these can be intentional (e.g. endcards). GitHub Actions runs Python and Node tests on Linux and Windows when configured in a repository. No run results are claimed until the workflow actually executes.

## Roadmap / limitations

- Exact word timing and phoneme/viseme synchronization require another tool; FrameRelay accepts already aligned SRT and audio. No model is downloaded.
- No automatic character generation, voice cloning, external uploading or platform analytics. These are separate integrations, not implemented in v0.3.
- Audio supplied by the user must be rights-cleared. Do not redistribute actual production media, private scripts, voice weights, tokens, credentials or third-party assets in this code repository.
- Future work: optional adapter interfaces for renderers, editor integration, faster incremental exports, subtitle line wrapping by measured glyph width, and optional two-pass loudness measurement.

Contributions: report reproducible bugs with FFmpeg version, manifest and synthetic sample assets, not sensitive production media. See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md).

License: MIT (software only; FFmpeg and media assets retain their own licenses).

## Connected open-source studio

![Four local tools in the studio workflow](docs/connected-workflow.svg)

Use [AudioSeam](https://github.com/Emelienn/audioseam) for dialogue and precise captions, [SceneCheck](https://github.com/Emelienn/scenecheck) for source review, FrameRelay for the final cut, and [ReelSignal](https://github.com/Emelienn/reelsignal) for exported post metrics after manual publication. [Run the connected workflow](STUDIO_WORKFLOW.md) on synthetic fixtures.

<img src="docs/connected-demo.gif" alt="Six-second synthetic preview rendered by FrameRelay from three graphics and AudioSeam timing" width="270">

This preview uses original abstract graphics and test signals, not generated speech or production footage.
