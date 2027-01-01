# Security

Use trusted local media and keep FFmpeg updated. The CLI does not use a shell, does not fetch remote media, and restricts protocols for user-supplied media. It can read files you explicitly reference and writes generated files into the requested output directory. It is not a sandbox for running hostile media or untrusted manifests.

Do not submit private data in public issue reports. Include a synthetic reproduction. No automatic publishing, credential collection, or telemetry is part of the core.

The optional Studio HTTP service listens on `127.0.0.1` only. It restricts asset paths to an explicitly chosen workspace, uses per-session anti-CSRF tokens, verifies local Host/Origin and allows only known generated result filenames. It is intended for a single trusted local operator, not remote hosting or hostile input. Do not expose it through proxies/tunnels or bind it to a public interface. Queued jobs can be cancelled; a running job is allowed to finish.

Locked dialogue uses only local PCM WAV and SRT inputs. Studio confines the additional WAV path to its workspace. Generated outputs and cache entries refuse symlinks and the build refuses direct collisions with known inputs. Use a trusted project/output directory; these checks are not a sandbox against concurrent local modification.
