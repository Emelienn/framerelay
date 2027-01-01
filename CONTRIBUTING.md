# Contributing

1. Reproduce the problem with a minimal manifest and generated/synthetic assets.
2. Add a test and change one behavior at a time.
3. Run `PYTHONPATH=src python -m unittest discover -s tests -v`.
4. Include FFmpeg version and platform in bug reports. Never upload secrets, private videos or copyrighted third-party assets to an issue.

Code is formatted for readability; no runtime Python dependencies beyond the standard library. Changes that add network calls or automatic publication are out of scope for the local core.
