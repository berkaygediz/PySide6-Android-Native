# Changelog

All notable changes to PySide6-Android-Native are listed in this file.
The project follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [2.5.0] - 2026-12-30

### Changed

- Aligned package release version to the unified 2.5.0 ecosystem release line.

## [2.4.1] - 2026-12-29

### Changed

- Added Apache-2.0 `NOTICE`, GitHub issue/PR templates, and Dependabot
  configuration, updated README version examples, and aligned to 2.4.1.

## [2.4.0] - 2026-12-29

### Changed

- Aligned package release version to the unified 2.4.0 ecosystem release line
  and simplified contributor documentation.

## [2.1.0] - 2026-12-25

### Added

- CLI options `--compile-sdk`, `--target-sdk`, and `--min-sdk` set Android SDK
  levels (`compile_sdk` validated from 31 through 37, matching AGP 9.5.3 support).
- Android backup prevention rules (`allowBackup=false`, `backup_rules.xml`, and
  `data_extraction_rules.xml`) and strict validation for package, app, library,
  activity, icon, and version inputs.
- Launcher icon validation (PNG signature, square dimensions, size bounds) and
  a deterministic 512x512 default PNG when `--icon` is omitted. The manifest and
  Android 12+ splash screen always reference the packaged icon.
- Pinned SHA-256 verification for official PySide6/Shiboken6/Chaquopy downloads,
  HTTPS-only remote wheel downloads, repeatable `--sha256` verification for
  `--android-wheel`, and core SHA-256 maps for aarch64/x86_64 Qt wheels.
- Rejects ZIP path traversal in cached archives and Chaquopy runtime extraction,
  and checks wheel staging for duplicate paths, library basenames, extension
  modules, and wheel filenames.
- Gradle version validation (`gradle --version` must be >= 9.6.0 for AGP 9.5.3),
  Linux discovery preference for `/opt/gradle/gradle-9.9.4`, and generated Gradle
  wrapper properties with `distributionSha256Sum`.
- Temporary-output signing: AABs are signed and verified with
  `jarsigner -verify -strict` before atomic replacement; APKs are aligned, signed,
  and verified through temporary files that are cleaned up on failure.
- Optional `pyproject.toml` packaging, builder `--version`/`--builder-version`,
  and `pyside6-android-native` console entrypoint.
- `THIRD_PARTY_NOTICES.md` licensing/compliance guide and an expanded
  `SECURITY.md` threat model.
- CI coverage for Python 3.11, 3.12, 3.13, 3.14, and 3.15; release workflow
  attaches sdist, wheel, and `SHA256SUMS`.

### Changed

- `--abi` is validated and passed through build, staging, manifest resources,
  CMake, and default output naming; unsupported ABIs fail clearly.
- Managed build directories are recreated each run to avoid stale plugins, JARs,
  and extensions.
- `--extra-site-package` is explicit: the hidden default site-package was removed,
  and missing packages, duplicates, or native files fail the build instead of
  being silently skipped.
- Release signing requires `--aab`; the builder passes passwords to `jarsigner`
  and `apksigner` through environment variables, not command-line arguments, and
  rejects `--install`/`--launch` for release and AAB builds.
- Debug-signed AABs (`--aab` without `--keystore`) now print a clear warning, and
  the docs state they are for local testing only.
- Native manifest adaptation parses XML instead of brittle regexes and always
  points the custom manifest application icon at the packaged icon.
- ZIP outputs use deterministic timestamps and permissions.
- Bootstrap templates forward generic URI schemes, detect entrypoint signatures
  with `inspect`, treat `None` entrypoint returns as exit code 0, preserve
  `SystemExit` codes, expose standard text-stream attributes on `_LogTee`, avoid
  duplicate `Os.setenv` calls, and add size/name/extension guards.
- Documentation compares current `pyside6-android-deploy`/`buildozer` behavior,
  uses current command-line tools and stable NDK wording, qualifies build-time
  claims, includes `--icon` examples, and shows secure signing password prompts.
- CI uses GitHub Actions `checkout@v7` and `setup-python@v7`.

### Fixed

- Missing Qt plugins, JARs, and required wheel/runtime files now fail the build
  instead of being silently skipped.
- Wheel staging preserves `.dist-info` metadata and applies the test-file filter
  with explicit precedence.
- Release AABs are verified after signing, and failed APK/AAB signing steps clean
  up temporary files without leaving partial outputs behind.
- Removed private template test references and added `.gitattributes` line-ending
  and binary-file rules.

## [2.0.0] - 2026-12-22

### Added

- Native PySide6 6.12.1 + Python 3.14 Android `arm64-v8a` APK packaging toolkit
  for Windows and Linux hosts, with no `buildozer`, `python-for-android`, or
  cross-compiled CPython/Qt toolchain.
- Java shell and JNI C++ launcher templates with incremental Gradle builds.
- Pure Python host builders under `windows/` and `linux/` with a shared core in
  `common/builder_core.py`.
- Support for pure-Python `--extra-site-package` packages and precompiled
  PEP 738 `--android-wheel` packages with native library preloading.
- 16 KiB page-aligned ELF output and APK zip alignment for modern Android
  devices.
- Usage guides for Windows and Linux, CLI reference, cache layout notes, and
  CI coverage on Ubuntu and Windows with Python 3.12 and 3.14.

[2.4.0]: https://github.com/berkaygediz/PySide6-Android-Native/releases/tag/v2.4.0
[2.1.0]: https://github.com/berkaygediz/PySide6-Android-Native/releases/tag/v2.1.0
[2.0.0]: https://github.com/berkaygediz/PySide6-Android-Native/releases/tag/v2.0.0
