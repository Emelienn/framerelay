# Connected studio workflow: four tools, one local project

FrameRelay is the finishing stage of a small open-source toolkit. The tools do different work, and do not require a cloud account or an inference API.

| Tool | What it does | Output used in the workflow |
|---|---|---|
| [AudioSeam](https://github.com/Emelienn/audioseam) | Assemble dialogue takes, measure quality, protect timing | 48 kHz PCM master, timed SRT, QC receipt |
| [SceneCheck](https://github.com/Emelienn/scenecheck) | Review visual continuity, duplicates and frame differences | Local review report, contact sheets and diagnostic flags |
| [FrameRelay](https://github.com/Emelienn/framerelay) | Lock the dialogue master to the picture and render | H.264/AAC vertical video, captions and review |
| [ReelSignal](https://github.com/Emelienn/reelsignal) | Compare exported cumulative post metrics | Age-matched analytics and experiment report |

## Run the reproducible demonstration

Prerequisites: Python 3.10+ and FFmpeg/ffprobe with H.264, AAC and libass. Install the same Python environment with the four projects (v0.3.0 of FrameRelay and v0.2.0 of the others). Clone each repository and install its local package using `python -m pip install .` from the checkout. The command below uses the installed modules; it downloads nothing and publishes nothing.

```bash
python examples/connected_workflow.py connected-demo
```

Choose a new directory. The script creates three **original abstract graphics** and nonmusical diagnostic waveforms, not speech or actual animation footage. It builds an AudioSeam master at 48 kHz, verifies the receipt, converts the FrameRelay picture manifest into a SceneCheck source-review manifest and runs visual QA against the three original shots, attaches the master/SRT to a six-second FrameRelay picture, and generates a separate ReelSignal dashboard from fictional observations. No real account metrics are queried. Expected results: 144 frames at 24 FPS, 288,000 audio samples, three caption cues, exact six-second picture and sound, and three readable shots. Inspect the generated `workflow-summary.json` and reports; a decoder/encoder may produce tiny duration reporting differences, so the script checks a one-frame tolerance for A/V duration.

## Adapt to an actual episode

1. Put your authorized audio takes and shot candidates into a local project.
2. Use AudioSeam's manifest to select takes, preserve meaningful pauses, match levels and export the final dialogue master plus subtitles.
3. Run SceneCheck on the candidate shots. Use the report to inspect potential continuity failures, not to make automatic creative decisions.
4. Create an explicit FrameRelay picture manifest with durations and cuts. Attach the AudioSeam master using `attach-dialogue`, then build and review a preview and the final master.
5. Publish manually using the platform's supported workflow. When actual cumulative post measurements are available, enter them into ReelSignal at comparable ages. Never treat fictional demo metrics as audience results.

The local reports use human-reviewed heuristics and measured timings. None of the tools claims speech recognition, lip synchronization, face identity verification or a guaranteed social-media outcome. Use only source assets you have rights to use.
