# Local validation — 0.2.0

Tested in a Linux cloud development environment with Python 3.12 and FFmpeg 7.1.6. Windows/macOS have not been tested end-to-end in that environment. CI configuration is included but has not yet run on GitHub.

- 21 Python unit/integration tests: all passed, including actual encode, reload/resume, mixed audio, SRT validation, frame-count/duration match, missing media, silent/dark intervals and narration truncation guard.
- 4 Node tests for the Studio planner (scene ordering/manifest export, invalid input checks, preserving imported settings, budget calculations): all passed. These use a small DOM test harness, not a real browser. Visual/browser end-to-end testing remains unverified.
- Studio: actual local HTTP integration test queued and encoded a 149-frame video, polled progress to completion, opened review HTML and requested a 64-byte video range. Authentication, cross-origin rejection, path confinement and queued-job cancellation also passed. This is API integration, not a visual browser test.
- Batch test: two valid projects completed (6.208333 s and 4.125 s); a deliberately missing manifest was reported as failed without stopping the later valid job.
- Python wheel built locally, contains all three Studio static assets and installed without external dependencies.
- Independent synthetic demo: 149 frames, 24 fps, 540 × 960, 6.208333 seconds, 3 captions, audio/video difference 0.000333 seconds.
- Private production integration test: reassembled six contiguous ranges of an existing 115-second vertical animated episode, retaining the supplied soundtrack and embedded captions. The exported 1080 × 1920, 24 fps H.264/AAC master contains 2,760 frames, 115 seconds of video and audio, and 43 imported SRT cues. Mean level -17.9 dBFS, peak -1.4 dBFS, no automated QC warnings. Sampled one frame per second after scaling to 270 × 480: SSIM 0.998903 versus the source. These metrics validate technical preservation, not creative quality, speech accuracy or independent community adoption.
- A separate 4.125-second private test used supplied narration and a still image, with camera push, generated captions and normalization. Audio and video both measured 4.125 seconds, no dark or silence intervals under the configured thresholds. This does not create lip sync.

The private source assets, episode identifiers, video exports, audio and old production engine are **not included** in the repository. The public demo can be regenerated with `python -m framerelay demo ./demo-work`.
