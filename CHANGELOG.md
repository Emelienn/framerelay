# Changelog

## 0.3.0

Add the locked PCM dialogue master with exact sample count, safe attach-dialogue conversion into a new manifest, explicit final-shot extension and replacement approval, original SRT handoff, Studio support, and generic frame/sample CSV edit sheets. Preserve prior per-shot mode. Improve known input/output collision checks, reject output symlinks, avoid redundant per-shot PCM rendering for locked mode, and add real CLI/HTTP regression tests.

## 0.2.0

Local Studio server with a guarded render queue, job status and completed output review; batch rendering; environment diagnostics; scenario cost estimates in CLI and planner; package static assets. Existing CLI retains manifest compatibility.

## 0.1.0

Initial local video-finishing CLI: frame-aligned manifest, scene composition, timed subtitles, exports, resume cache, local review dashboard and media QC. Includes synthetic integration tests. No network services, automatic posting or AI model downloads.

### Connected toolkit demonstration

- Add a reproducible synthetic walkthrough linking AudioSeam, SceneCheck, FrameRelay, and ReelSignal, plus a workflow diagram, rendered preview and measured summary.
