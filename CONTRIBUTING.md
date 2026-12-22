# Contributing to PySide6-Android-Native

Thank you for contributing to **PySide6-Android-Native**.

## Development Rules

1. Keep the builder pure standard-library Python 3.11+ on the host (no `pip` dependencies required to run `windows/build_apk.py` or `linux/build_apk.py`).
2. Never hardcode personal user paths, device serial numbers, or local keystore credentials.
3. Run the test suite before submitting changes:
   ```bash
   python -m pytest tests/
   ```
4. Keep Android outputs 16 KiB ELF page-aligned (`-Wl,-z,max-page-size=16384`, `zipalign -P 16 4`), targeting `compileSdk = 36` / `targetSdk = 36`.
5. Commit messages should be concise, plain English, without emojis or tag prefixes.
