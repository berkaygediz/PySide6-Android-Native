# Contributing to PySide6-Android-Native

## Development Rules

1. Keep the builder pure standard-library Python 3.11+ on the host; `windows/build_apk.py` and `linux/build_apk.py` need no `pip` packages.
2. Never hardcode personal user paths, device serial numbers, or local keystore credentials.
3. Run the tests before submitting changes:
   ```bash
   python -m pytest tests/
   ```
4. Keep Android outputs 16 KiB ELF page-aligned (`-Wl,-z,max-page-size=16384`, `zipalign -P 16 4`), with default `compileSdk = 36` / `targetSdk = 36` / `minSdk = 26` (configurable via `--compile-sdk`, `--target-sdk`, `--min-sdk`).
5. Write concise, plain-English commit messages without emojis or tag prefixes.
