# Local validation — 0.2.0

Tested in a Linux cloud development environment with Python 3.12 and FFmpeg 7.1.6. Windows/macOS have not been tested end-to-end in that environment. This historical report describes local v0.2.0 tests; the subsequent v0.2.0 Windows UTF-8 test fix passed the published CI. The v0.3.0 results are listed below.

- 21 Python unit/integration tests: all passed, including actual encode, reload/resume, mixed audio, SRT validation, frame-count/duration match, missing media, silent/dark intervals and narration truncation guard.
- 4 Node tests for the Studio planner (scene ordering/manifest export, invalid input checks, preserving imported settings, budget calculations): all passed. These use a small DOM test harness, not a real browser. Visual/browser end-to-end testing remains unverified.
- Studio: actual local HTTP integration test queued and encoded a 149-frame video, polled progress to completion, opened review HTML and requested a 64-byte video range. Authentication, cross-origin rejection, path confinement and queued-job cancellation also passed. This is API integration, not a visual browser test.
- Batch test: two valid projects completed (6.208333 s and 4.125 s); a deliberately missing manifest was reported as failed without stopping the later valid job.
- Python wheel built locally, contains all three Studio static assets and installed without external dependencies.
- Independent synthetic demo: 149 frames, 24 fps, 540 × 960, 6.208333 seconds, 3 captions, audio/video difference 0.000333 seconds.
- Private production integration test: reassembled six contiguous ranges of an existing 115-second vertical animated episode, retaining the supplied soundtrack and embedded captions. The exported 1080 × 1920, 24 fps H.264/AAC master contains 2,760 frames, 115 seconds of video and audio, and 43 imported SRT cues. Mean level -17.9 dBFS, peak -1.4 dBFS, no automated QC warnings. Sampled one frame per second after scaling to 270 × 480: SSIM 0.998903 versus the source. These metrics validate technical preservation, not creative quality, speech accuracy or independent community adoption.
- A separate 4.125-second private test used supplied narration and a still image, with camera push, generated captions and normalization. Audio and video both measured 4.125 seconds, no dark or silence intervals under the configured thresholds. This does not create lip sync.

The private source assets, episode identifiers, video exports, audio and old production engine are **not included** in the repository. The public demo can be regenerated with `python -m framerelay demo ./demo-work`.

# Local validation — 0.3.0

The new release was developed and verified locally on Linux, Python 3.12.16 and FFmpeg 7.1.6. Windows/macOS and remote CI for this release are not claimed until they run.

- 34 Python unit/integration tests and 5 Node planner logic tests passed locally. The previous 0.2 tests are retained, plus real locked-dialogue CLI and HTTP renders, exact PCM stereo copy/mono duplication, one-frame extension, imported SRT checks, invalid/truncated WAV, output and manifest collisions, no-overwrite demo, explicit replacement guard, and CSV spreadsheet-text safety. The Node suite is a DOM harness, not a visual browser test.
- Actual independent AudioSeam 0.2 synthetic handoff: 3 cut ranges (23 + 22 + 20 = 65 frames at 24 fps); a 48 kHz mono PCM master with 129,600 samples and imported SRT. FrameRelay rendered a 540 × 960 H.264/AAC video of 2.708333 seconds, with a −0.000333-second A/V offset, all 3 cue times/text retained, 130,000 output dialogue sample frames, and only 400 appended zero samples. Both channels of the intermediate stereo WAV matched all original mono samples bit-for-bit. No technical QC warnings or gain-induced clips; synthetic cue readability and intentional padding appeared as timeline notes.
- Actual Studio HTTP integration: locked-dialogue job with 24 frames, guarded input path, polled completion and retrieved frame/sample CSV; prior queue/render/range, security and cancellation tests passed.
- Wheel built offline using installed build tooling, installed in a fresh virtual environment without dependencies/network; installed CLI version, FFmpeg capability doctor, package static assets and 65-frame locked plan (400 pad samples) verified.
- The installed browser launcher did not have its Chromium executable in this environment, so visual browser E2E is not claimed. Source and demo use original synthetic graphics/signal audio, not real speech, licensed music, private production media or claims of independent adoption.

## Connected four-tool synthetic workflow

The checked-in `examples/connected_workflow.py` ran using local FrameRelay 0.3.0, AudioSeam 0.2.0, SceneCheck 0.2.0 and ReelSignal 0.2.0 source trees while the releases were being prepared. It created original abstract graphics and test tones, a verified audio receipt, a visual report through actual FrameRelay manifest import, a frame-locked vertical video, and a separate fictional analytics report. Observed: 144 frames at 24 FPS; 288,000 audio samples; exactly 6.0 seconds of video and AAC audio; three captions; zero technical QC warnings; 3/3 visual sources readable with zero media errors; 8 fictional post rows from 48 fictional snapshots. The GIF and JSON in `docs/` are derived from that synthetic run only. This is interoperability validation, not adoption or user-growth evidence.

After the first release-branch CI run exposed a Windows redirected-console encoding error, the CLI was changed to produce UTF-8 output and a regression was added with forced ASCII redirection and Cyrillic diagnostics. The complete local suite then passed 35 Python tests and 5 JavaScript tests; the remote CI is checked independently before merging.
