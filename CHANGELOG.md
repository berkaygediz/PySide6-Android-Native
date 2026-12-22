# Changelog

All notable changes to PySide6-Android-Native are documented in this file.
The project follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [2.0.0] - 2026-12-22

### Added

- Native PySide6 6.12.1 + Python 3.14 Android `arm64-v8a` APK packaging toolkit
  for Windows and Linux hosts with no `buildozer`, `python-for-android`, or
  cross-compiled CPython/Qt toolchain required.
- Java shell and JNI C++ launcher templates with incremental Gradle builds.
- Pure Python host builders under `windows/` and `linux/` with a shared core in
  `common/builder_core.py`.
- Support for pure-Python `--extra-site-package` packages and precompiled
  PEP 738 `--android-wheel` packages with native library preloading.
- 16 KiB page-aligned ELF output and APK zip alignment for modern Android
  devices.
- Usage guides for Windows and Linux, CLI reference, cache layout notes, and
  CI coverage on Ubuntu and Windows with Python 3.12 and 3.14.

[2.0.0]: https://github.com/berkaygediz/PySide6-Android-Native/releases/tag/v2.0.0
