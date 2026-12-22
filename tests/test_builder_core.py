"""Unit tests for PySide6-Android-Native builder_core."""

from __future__ import annotations

import subprocess
import sys
import zipfile
from pathlib import Path

KIT_ROOT = Path(__file__).resolve().parents[1]
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from common import builder_core as core


def test_splash_v31_theme_removes_white_icon_halo() -> None:
    """Android 12+ (API 31+) splash style uses transparent icon background and padded safe icon."""
    styles_v31 = core.generate_styles_v31_xml()
    assert 'android:windowSplashScreenBackground">@color/sw_splash_bg<' in styles_v31
    assert 'android:windowSplashScreenAnimatedIcon">@drawable/splash_icon<' in styles_v31
    assert 'android:windowSplashScreenIconBackgroundColor">@android:color/transparent<' in styles_v31

    splash_icon = core.generate_splash_icon_xml()
    assert 'android:width="288dp"' in splash_icon
    assert 'android:width="96dp"' in splash_icon
    assert "@android:color/transparent" in splash_icon
    assert "@mipmap/ic_launcher" in splash_icon


def test_generate_libs_xml_formats_arm64_entries() -> None:
    xml = core.generate_libs_xml(
        ["libc++_shared.so", "libQt6Core_arm64-v8a.so"],
        ["libpython3.14.so", "libpyside6.abi3.so"],
    )
    assert "arm64-v8a;c++_shared" in xml
    assert "arm64-v8a;Qt6Core_arm64-v8a" in xml
    assert "arm64-v8a;python3.14" in xml
    assert "use_local_qt_libs" in xml


def test_stage_android_wheels_renames_extensions_and_collects_preload_libs(tmp_path: Path) -> None:
    whl = tmp_path / "demo-1.0.0-cp314-cp314-android_24_arm64_v8a.whl"
    with zipfile.ZipFile(whl, "w") as zf:
        zf.writestr("demo/__init__.py", "VALUE = 1\n")
        zf.writestr("demo/_core.cpython-314-aarch64-linux-android.so", b"\x7fELF")
        zf.writestr("demo.libs/libc++_shared-abc.so", b"\x7fELF")
        zf.writestr("demo.libs/libopenblas-xyz.so", b"\x7fELF")
        zf.writestr("demo/tests/test_skip.py", "pass\n")

    jni_libs = tmp_path / "jniLibs"
    jni_libs.mkdir()
    ext_manifest: dict[str, str] = {}
    pure_files, preload_libs = core.stage_android_wheels(
        (str(whl),), tmp_path / "cache", jni_libs, ext_manifest
    )

    assert [arc for arc, _ in pure_files] == ["demo/__init__.py"]
    assert ext_manifest == {"demo._core": "libpyext_demo__core.so"}
    assert (jni_libs / "libpyext_demo__core.so").is_file()
    assert preload_libs == ["libc++_shared-abc.so", "libopenblas-xyz.so"]


def test_host_cli_help_runs_cleanly() -> None:
    for script in ("windows/build_apk.py", "linux/build_apk.py"):
        res = subprocess.run(
            [sys.executable, str(KIT_ROOT / script), "--help"],
            capture_output=True,
            text=True,
            check=False,
        )
        assert res.returncode == 0
        assert "--build-dir" in res.stdout
        assert "--android-wheel" in res.stdout
        assert "--extra-site-package" in res.stdout
        assert "--keystore" in res.stdout
        assert "--aab" in res.stdout
