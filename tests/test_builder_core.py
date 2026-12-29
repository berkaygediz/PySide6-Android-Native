"""Unit tests for PySide6-Android-Native builder_core."""

from __future__ import annotations

import hashlib
import io
import json
import os
import struct
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

KIT_ROOT = Path(__file__).resolve().parents[1]
if str(KIT_ROOT) not in sys.path:
    sys.path.insert(0, str(KIT_ROOT))

from common import builder_core as core


def make_host(**overrides: object) -> core.HostSpec:
    values: dict[str, object] = {
        "name": "Test",
        "llvm_host": "linux-x86_64",
        "exe_suffix": "",
        "apksigner_name": "apksigner",
        "gradle_name": "gradle",
        "default_sdk_paths": (),
        "default_gradle_paths": (),
        "default_cache_dir": Path("/tmp/pyside-test-cache"),
        "default_gradle_roots": (),
        "default_jdk_paths": (),
        "default_jdk_roots": (),
    }
    values.update(overrides)
    return core.HostSpec(**values)  # type: ignore[arg-type]


def make_app(tmp_path: Path, **overrides: object) -> core.AppSpec:
    project = tmp_path / "project"
    package = project / "myapp"
    package.mkdir(parents=True, exist_ok=True)
    values: dict[str, object] = {
        "project_root": project,
        "package_name": "org.example.myapp",
        "app_name": "MyApp",
        "lib_name": "myapp",
        "activity_class": "MainPySideActivity",
        "package_dirs": ("myapp",),
        "entry": "myapp.__main__:main",
        "icon_path": None,
        "manifest_path": None,
    }
    values.update(overrides)
    return core.AppSpec(**values)  # type: ignore[arg-type]


def make_elf(
    *,
    machine: int = 183,
    align: int = 0x4000,
    e_type: int = 3,
    elf_class: int = 2,
    endian: int = 1,
    offset: int = 0,
    vaddr: int = 0,
) -> bytes:
    header = bytearray(64)
    header[:4] = b"\x7fELF"
    header[4] = elf_class
    header[5] = endian
    header[6] = 1
    struct.pack_into("<HHI", header, 16, e_type, machine, 1)
    struct.pack_into("<Q", header, 32, 64)  # e_phoff
    struct.pack_into("<H", header, 52, 64)  # e_ehsize
    struct.pack_into("<H", header, 54, 56)  # e_phentsize
    struct.pack_into("<H", header, 56, 1)  # e_phnum
    phdr = bytearray(56)
    struct.pack_into("<I", phdr, 0, 1)  # PT_LOAD
    struct.pack_into("<I", phdr, 4, 5)  # R+X
    struct.pack_into("<Q", phdr, 8, offset)
    struct.pack_into("<Q", phdr, 16, vaddr)
    struct.pack_into("<Q", phdr, 24, 0)
    struct.pack_into("<Q", phdr, 32, 128)
    struct.pack_into("<Q", phdr, 40, 128)
    struct.pack_into("<Q", phdr, 48, align)
    return bytes(header + phdr).ljust(128, b"\0")


def zip_bytes(entries: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, blob in sorted(entries.items()):
            zf.writestr(name, blob)
    return buffer.getvalue()


def test_splash_v31_theme_removes_white_icon_halo() -> None:
    """Android 12+ (API 31+) splash style uses transparent icon background and padded safe icon."""
    styles_v31 = core.generate_styles_v31_xml()
    assert 'android:windowSplashScreenBackground">@color/pyside_splash_bg<' in styles_v31
    assert 'android:windowSplashScreenAnimatedIcon">@drawable/splash_icon<' in styles_v31
    assert 'android:windowSplashScreenIconBackgroundColor">@android:color/transparent<' in styles_v31
    assert "pyside_splash_bg" in core.generate_colors_xml()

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


def test_validate_abi_accepts_arm64_and_rejects_unknown() -> None:
    assert core.validate_abi("arm64-v8a") == "arm64-v8a"
    with pytest.raises(ValueError, match="Unsupported ABI 'x86_64'.*arm64-v8a"):
        core.validate_abi("x86_64")
    with pytest.raises(ValueError, match="Unsupported ABI"):
        core.generate_libs_xml([], [], abi="x86_64")


def test_default_output_path_uses_requested_abi(tmp_path: Path) -> None:
    path = core.default_output_path(
        tmp_path, "MyApp", "1.2.3", "arm64-v8a", "debug", "apk"
    )
    assert path == tmp_path / "dist" / "MyApp-1.2.3-android-arm64-v8a-debug.apk"
    with pytest.raises(ValueError, match="Unsupported ABI"):
        core.default_output_path(tmp_path, "MyApp", "1.2.3", "x86_64", "debug", "apk")


def test_build_apk_rejects_unsupported_abi_before_touching_files(tmp_path: Path) -> None:
    app = make_app(tmp_path)
    with pytest.raises(ValueError, match="Unsupported ABI"):
        core.build_apk(
            kit_root=KIT_ROOT,
            host=make_host(),
            app=app,
            cache_dir=tmp_path / "cache",
            sdk_root=tmp_path / "sdk",
            ndk_dir=tmp_path / "ndk",
            out_apk=tmp_path / "out.apk",
            abi="x86_64",
        )
    assert not (tmp_path / "sdk").exists()
    assert not (tmp_path / "out.apk").exists()


def test_cli_rejects_unsupported_abi(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    app = make_app(tmp_path)
    with pytest.raises(SystemExit) as exc:
        core.cli_main(
            make_host(),
            [
                "--project-root",
                str(app.project_root),
                "--package-name",
                app.package_name,
                "--app-name",
                app.app_name,
                "--package-dir",
                "myapp",
                "--entry",
                app.entry,
                "--abi",
                "x86_64",
            ],
        )
    assert exc.value.code == 2
    assert "Unsupported ABI 'x86_64'" in capsys.readouterr().err


def test_cli_passes_validated_abi_sdk_levels_and_output_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = make_app(tmp_path)
    captured: dict[str, object] = {}

    def fake_build_apk(**kwargs: object) -> Path:
        captured.update(kwargs)
        return kwargs["out_apk"]  # type: ignore[return-value]

    monkeypatch.setattr(core, "find_sdk_root", lambda host, explicit: tmp_path)
    monkeypatch.setattr(core, "find_ndk_dir", lambda sdk, preferred: tmp_path)
    monkeypatch.setattr(core, "build_apk", fake_build_apk)
    rc = core.cli_main(
        make_host(),
        [
            "--project-root",
            str(app.project_root),
            "--package-name",
            app.package_name,
            "--app-name",
            app.app_name,
            "--package-dir",
            "myapp",
            "--entry",
            app.entry,
            "--version",
            "1.2.3",
            "--abi",
            "arm64-v8a",
            "--compile-sdk",
            "37",
            "--target-sdk",
            "36",
            "--min-sdk",
            "24",
        ],
    )
    assert rc == 0
    assert captured["abi"] == "arm64-v8a"
    out_apk = captured["out_apk"]
    assert isinstance(out_apk, Path)
    assert out_apk.name == "MyApp-1.2.3-android-arm64-v8a-debug.apk"
    built_app = captured["app"]
    assert isinstance(built_app, core.AppSpec)
    assert built_app.compile_sdk == 37
    assert built_app.target_sdk == 36
    assert built_app.min_sdk == 24


def test_stage_android_wheels_renames_extensions_and_collects_preload_libs(
    tmp_path: Path,
) -> None:
    whl = tmp_path / "demo-1.0.0-cp314-cp314-android_24_arm64_v8a.whl"
    with zipfile.ZipFile(whl, "w") as zf:
        zf.writestr("demo/__init__.py", "VALUE = 1\n")
        zf.writestr("demo/_core.cpython-314-aarch64-linux-android.so", make_elf())
        zf.writestr("demo.libs/libc++_shared-abc.so", make_elf())
        zf.writestr("demo.libs/libopenblas-xyz.so", make_elf())
        zf.writestr("demo/tests/test_skip.py", "pass\n")
        zf.writestr("demo/testing/__init__.py", "HELPER = 1\n")
        zf.writestr("demo/testing/_speedups.cpython-314-aarch64-linux-android.so", make_elf())
        zf.writestr("demo-1.0.0.dist-info/METADATA", "Name: demo\nVersion: 1.0.0\n")
        zf.writestr("demo-1.0.0.dist-info/WHEEL", "Wheel-Version: 1.0\n")
        zf.writestr("demo-1.0.0.data/scripts/tool.sh", "#!/bin/sh\n")

    jni_libs = tmp_path / "jniLibs"
    jni_libs.mkdir()
    ext_manifest: dict[str, str] = {}
    pure_files, preload_libs = core.stage_android_wheels(
        (str(whl),), tmp_path / "cache", jni_libs, ext_manifest
    )

    pure_map = dict(pure_files)
    assert set(pure_map) == {
        "demo/__init__.py",
        "demo/testing/__init__.py",
        "demo-1.0.0.dist-info/METADATA",
        "demo-1.0.0.dist-info/WHEEL",
    }
    assert pure_map["demo-1.0.0.dist-info/METADATA"] == b"Name: demo\nVersion: 1.0.0\n"
    assert "demo/tests/test_skip.py" not in pure_map
    assert not any(name.endswith(".data/scripts/tool.sh") for name in pure_map)
    assert ext_manifest == {"demo._core": "libpyext_demo__core.so"}
    assert not (jni_libs / "libpyext_demo_testing__speedups.so").exists()
    assert (jni_libs / "libpyext_demo__core.so").is_file()
    assert preload_libs == ["libc++_shared-abc.so", "libopenblas-xyz.so"]


def test_stage_android_wheels_validates_elf_machine_and_16k_alignment(tmp_path: Path) -> None:
    for name, blob in (
        ("wrong-machine.whl", make_elf(machine=62)),
        ("misaligned.whl", make_elf(align=0x1000)),
    ):
        whl = tmp_path / name
        with zipfile.ZipFile(whl, "w") as zf:
            zf.writestr("demo/_core.cpython-314-aarch64-linux-android.so", blob)
        jni_libs = tmp_path / f"libs-{name}"
        jni_libs.mkdir()
        with pytest.raises(ValueError, match="ELF machine|p_align"):
            core.stage_android_wheels(
                (str(whl),), tmp_path / "cache", jni_libs, {}, abi="arm64-v8a"
            )


def test_validate_android_elf_checks_header_and_alignment() -> None:
    core.validate_android_elf(make_elf(), abi="arm64-v8a")
    with pytest.raises(ValueError, match="ELF machine"):
        core.validate_android_elf(make_elf(machine=62), abi="arm64-v8a")
    with pytest.raises(ValueError, match="p_align"):
        core.validate_android_elf(make_elf(align=0x1000), abi="arm64-v8a")
    with pytest.raises(ValueError, match="offset/vaddr"):
        core.validate_android_elf(make_elf(offset=0x100), abi="arm64-v8a")
    with pytest.raises(ValueError, match="truncated"):
        core.validate_android_elf(b"\x7fELF")


def test_stage_android_wheels_rejects_non_wheel_and_bad_url(tmp_path: Path) -> None:
    bad = tmp_path / "bad.zip"
    bad.write_bytes(zip_bytes({"x": b"1"}))
    with pytest.raises(ValueError, match=r"\.whl"):
        core.stage_android_wheels((str(bad),), tmp_path / "cache", tmp_path, {})
    with pytest.raises(ValueError, match=r"\.whl"):
        core.stage_android_wheels(
            ("https://example.invalid/file.zip",), tmp_path / "cache", tmp_path, {}
        )


def test_package_pyside_py_zip_is_deterministic(tmp_path: Path) -> None:
    shiboken = tmp_path / "shiboken.whl"
    pyside = tmp_path / "pyside.whl"
    with zipfile.ZipFile(shiboken, "w") as zf:
        zf.writestr("shiboken6/__init__.py", "VALUE = 1\n")
    with zipfile.ZipFile(pyside, "w") as zf:
        zf.writestr("PySide6/__init__.py", "VALUE = 2\n")
    with zipfile.ZipFile(shiboken) as szf, zipfile.ZipFile(pyside) as pzf:
        first = tmp_path / "first.zip"
        second = tmp_path / "second.zip"
        core.package_pyside_py_zip(
            szf,
            pzf,
            first,
            (),
            wheel_pure_files=[("demo-1.0.dist-info/METADATA", b"Name: demo\n")],
        )
        core.package_pyside_py_zip(
            szf,
            pzf,
            second,
            (),
            wheel_pure_files=[("demo-1.0.dist-info/METADATA", b"Name: demo\n")],
        )
    assert first.read_bytes() == second.read_bytes()
    with zipfile.ZipFile(first) as zf:
        infos = zf.infolist()
        assert all(info.date_time == core.FIXED_ZIP_DATE_TIME for info in infos)
        assert "demo-1.0.dist-info/METADATA" in zf.namelist()


def test_package_app_zip_is_deterministic_and_ignores_mtime(tmp_path: Path) -> None:
    app = make_app(tmp_path)
    source = app.project_root / "myapp" / "__init__.py"
    source.write_text("VALUE = 1\n", encoding="utf-8")
    first = tmp_path / "first.zip"
    second = tmp_path / "second.zip"
    core.package_app_zip(app, first)
    os.utime(source, (1_234_567_890, 1_234_567_890))
    core.package_app_zip(app, second)
    assert first.read_bytes() == second.read_bytes()
    with zipfile.ZipFile(first) as zf:
        info = zf.getinfo("myapp/__init__.py")
        assert info.date_time == core.FIXED_ZIP_DATE_TIME
        assert info.external_attr == 0o100644 << 16


def _make_pyside_wheels(
    tmp_path: Path,
    *,
    omit_pyside: set[str] | None = None,
    abi: str = "arm64-v8a",
) -> tuple[Path, Path]:
    omit = omit_pyside or set()
    shiboken = tmp_path / "shiboken.whl"
    pyside = tmp_path / "pyside.whl"
    with zipfile.ZipFile(shiboken, "w") as zf:
        zf.writestr("shiboken6/libshiboken6.abi3.so", b"shib")
        zf.writestr("shiboken6/Shiboken.abi3.so", b"shib-ext")
        zf.writestr("shiboken6/__init__.py", "VALUE = 1\n")
    with zipfile.ZipFile(pyside, "w") as zf:
        zf.writestr("PySide6/libpyside6.abi3.so", b"pyside")
        zf.writestr("PySide6/__init__.py", "VALUE = 2\n")
        for libname in core.root_qt_libs(abi):
            zf.writestr(f"PySide6/Qt/lib/{libname}", b"qt")
        for plugin in core.qt_plugins(abi):
            zf.writestr(plugin, b"plugin")
        for jar in core.QT_JARS:
            zf.writestr(jar, b"jar")
        for mod_name, arc in core.PYSIDE_EXTENSION_MODULES:
            if arc.startswith("PySide6/"):
                zf.writestr(arc, b"ext")
    if omit:
        entries: dict[str, bytes] = {}
        with zipfile.ZipFile(pyside) as zf:
            for name in zf.namelist():
                if name not in omit:
                    entries[name] = zf.read(name)
        with zipfile.ZipFile(pyside, "w") as zf:
            for name, blob in entries.items():
                zf.writestr(name, blob)
    return shiboken, pyside


def test_stage_pyside_wheel_contents_copies_all_required_files(tmp_path: Path) -> None:
    shiboken, pyside = _make_pyside_wheels(tmp_path)
    jni_libs = tmp_path / "jniLibs"
    libs = tmp_path / "libs"
    jni_libs.mkdir()
    libs.mkdir()
    ext_manifest: dict[str, str] = {}
    with zipfile.ZipFile(shiboken) as szf, zipfile.ZipFile(pyside) as pzf:
        qt_libs = core.stage_pyside_wheel_contents(
            szf,
            pzf,
            jni_libs=jni_libs,
            libs_jar_dir=libs,
            ext_manifest=ext_manifest,
            abi="arm64-v8a",
        )
    assert qt_libs == list(core.root_qt_libs("arm64-v8a"))
    assert (jni_libs / "libshiboken6.abi3.so").is_file()
    assert (jni_libs / "libpyside6.abi3.so").is_file()
    for libname in core.root_qt_libs("arm64-v8a"):
        assert (jni_libs / libname).is_file()
    for plugin in core.qt_plugins("arm64-v8a"):
        assert (jni_libs / Path(plugin).name).is_file()
    for jar in core.QT_JARS:
        assert (libs / Path(jar).name).is_file()
    assert ext_manifest["PySide6.QtCore"] == "libpyext_PySide6_QtCore.so"
    assert ext_manifest["shiboken6.Shiboken"] == "libpyext_shiboken6_Shiboken.so"


def test_stage_pyside_wheel_contents_fails_loudly_for_missing_members(tmp_path: Path) -> None:
    for missing, expected in (
        (
            "PySide6/Qt/plugins/platforms/libplugins_platforms_qtforandroid_arm64-v8a.so",
            "Qt plugin",
        ),
        ("PySide6/jar/Qt6Android.jar", "Qt JAR"),
        ("PySide6/Qt/lib/libQt6Core_arm64-v8a.so", "Qt libraries"),
    ):
        shiboken, pyside = _make_pyside_wheels(tmp_path, omit_pyside={missing})
        jni_libs = tmp_path / "jniLibs"
        libs = tmp_path / "libs"
        jni_libs.mkdir(exist_ok=True)
        libs.mkdir(exist_ok=True)
        with (
            zipfile.ZipFile(shiboken) as szf,
            zipfile.ZipFile(pyside) as pzf,
            pytest.raises(FileNotFoundError, match=expected),
        ):
            core.stage_pyside_wheel_contents(
                szf,
                pzf,
                jni_libs=jni_libs,
                libs_jar_dir=libs,
                ext_manifest={},
                abi="arm64-v8a",
            )


def test_input_validation_rejects_injection_and_invalid_values(tmp_path: Path) -> None:
    app = make_app(tmp_path)
    core.validate_app_spec(app)
    for validator, value in (
        (core.validate_package_name, "org.example.class"),
        (core.validate_package_name, "org..example"),
        (core.validate_app_name, 'Bad"Name'),
        (core.validate_app_name, "Bad\nName"),
        (core.validate_lib_name, "../evil"),
        (core.validate_lib_name, "bad-name"),
        (core.validate_activity_class, "Bad-Class"),
        (core.validate_version_name, "1.0'; rm -rf /"),
        (core.validate_version_code, 0),
        (core.validate_version_code, 2_100_000_001),
    ):
        with pytest.raises(ValueError):
            validator(value)  # type: ignore[operator]
    with pytest.raises(ValueError):
        core.validate_sdk_levels(30, 36, 26)
    with pytest.raises(ValueError):
        core.validate_sdk_levels(36, 37, 26)
    with pytest.raises(ValueError):
        core.validate_sdk_levels(36, 36, 23)
    with pytest.raises(ValueError):
        core.validate_ks_alias("bad alias")
    with pytest.raises(ValueError):
        core.validate_app_spec(make_app(tmp_path, app_name="bad'name"))
    with pytest.raises(FileNotFoundError):
        core.validate_app_spec(make_app(tmp_path, manifest_path=tmp_path / "missing.xml"))


def test_default_manifest_and_backup_rules_deny_backup() -> None:
    app = core.AppSpec(
        project_root=Path("."),
        package_name="org.example.myapp",
        app_name="My App & Co",
        lib_name="myapp",
        activity_class="MainActivity",
        package_dirs=("myapp",),
        entry="myapp:main",
        icon_path=None,
        manifest_path=None,
    )
    manifest_text = core.build_default_manifest(app)
    root = core.ET.fromstring(manifest_text.encode("utf-8"))
    application = root.find("application")
    assert application is not None
    ns = "{http://schemas.android.com/apk/res/android}"
    assert application.get(f"{ns}allowBackup") == "false"
    assert application.get(f"{ns}fullBackupContent") == "@xml/backup_rules"
    assert application.get(f"{ns}dataExtractionRules") == "@xml/data_extraction_rules"
    assert application.get(f"{ns}label") == "My App & Co"

    backup = core.ET.fromstring(core.generate_backup_rules_xml().encode("utf-8"))
    assert backup.tag == "full-backup-content"
    excluded = {element.get("domain") for element in backup.findall("exclude")}
    assert excluded == set(core.ANDROID_BACKUP_DOMAINS)

    extraction = core.ET.fromstring(
        core.generate_data_extraction_rules_xml().encode("utf-8")
    )
    assert extraction.tag == "data-extraction-rules"
    for section in ("cloud-backup", "device-transfer"):
        node = extraction.find(section)
        assert node is not None
        assert {el.get("domain") for el in node.findall("exclude")} == set(
            core.ANDROID_BACKUP_DOMAINS
        )


def test_adapt_manifest_handles_multiple_activities_and_removes_legacy_attrs(
    tmp_path: Path,
) -> None:
    manifest = tmp_path / "AndroidManifest.xml"
    manifest.write_text(
        """<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://schemas.android.com/apk/res/android"
    package="com.wrong.package">
    <uses-sdk android:minSdkVersion="24" android:targetSdkVersion="30" />
    <application android:allowBackup="true">
        <activity android:name="com.example.HelperActivity" android:exported="false" />
        <activity android:name="org.qtproject.qt.android.bindings.QtActivity"
            android:theme="@style/OldLaunchTheme">
            <intent-filter>
                <action android:name="android.intent.action.MAIN" />
                <category android:name="android.intent.category.LAUNCHER" />
            </intent-filter>
        </activity>
    </application>
</manifest>
""",
        encoding="utf-8",
    )
    app = make_app(
        tmp_path,
        manifest_path=manifest,
        package_name="org.example.myapp",
        activity_class="MainActivity",
        lib_name="mylib",
    )
    output = core.adapt_manifest(app)
    root = core.ET.fromstring(output.encode("utf-8"))
    ns = "{http://schemas.android.com/apk/res/android}"
    assert root.get("package") is None
    assert root.find("uses-sdk") is None
    application = root.find("application")
    assert application is not None
    assert application.get(f"{ns}allowBackup") == "false"
    assert application.get(f"{ns}fullBackupContent") == "@xml/backup_rules"
    assert application.get(f"{ns}dataExtractionRules") == "@xml/data_extraction_rules"
    activities = application.findall("activity")
    assert len(activities) == 2
    helper, launcher = activities
    assert helper.get(f"{ns}name") == "com.example.HelperActivity"
    assert helper.findall("meta-data") == []
    assert launcher.get(f"{ns}name") == "org.example.myapp.MainActivity"
    assert launcher.get(f"{ns}theme") == "@style/Theme.PySideAndroid.Splash"
    meta = {
        element.get(f"{ns}name"): element.get(f"{ns}value")
        for element in launcher.findall("meta-data")
    }
    assert meta["android.app.lib_name"] == "mylib"
    assert meta["android.app.extract_android_style"] == "none"
    assert meta["android.app.background_running"] == "false"
    assert activities[0].findall("meta-data") == []


def test_adapt_manifest_rejects_missing_or_invalid_custom_manifest(tmp_path: Path) -> None:
    app = make_app(tmp_path, manifest_path=tmp_path / "missing.xml")
    with pytest.raises(FileNotFoundError):
        core.adapt_manifest(app)
    bad = tmp_path / "bad.xml"
    bad.write_text("<manifest", encoding="utf-8")
    app = make_app(tmp_path, manifest_path=bad)
    with pytest.raises(ValueError, match="Invalid AndroidManifest.xml"):
        core.adapt_manifest(app)


def test_generate_app_build_gradle_uses_sdk_levels_and_abi(tmp_path: Path) -> None:
    app = make_app(
        tmp_path,
        compile_sdk=37,
        target_sdk=36,
        min_sdk=24,
        version_name="2.1.0-beta.1",
        version_code=2_100_000,
    )
    gradle = core.generate_app_build_gradle(
        app, abi="arm64-v8a", build_tools_version="37.0.0", ndk_version="30.0.16248370"
    )
    assert "compileSdk = 37" in gradle
    assert "minSdk = 24" in gradle
    assert "targetSdk = 36" in gradle
    assert "versionCode = 2100000" in gradle
    assert "versionName = '2.1.0-beta.1'" in gradle
    assert "abiFilters.addAll(['arm64-v8a'])" in gradle
    assert "buildToolsVersion = '37.0.0'" in gradle
    assert "ndkVersion = '30.0.16248370'" in gradle
    with pytest.raises(ValueError, match="Invalid build-tools"):
        core.generate_app_build_gradle(
            app, abi="arm64-v8a", build_tools_version="36.0.0'evil", ndk_version="30.0.1"
        )


def test_find_ndk_dir_numeric_latest_and_exact_preferred(tmp_path: Path) -> None:
    sdk = tmp_path / "sdk"
    for version in ("28.0.13004108", "30.0.16248370", "9.9.9", "28.0.99999999"):
        (sdk / "ndk" / version).mkdir(parents=True)
    assert core.find_ndk_dir(sdk).name == "30.0.16248370"
    assert core.find_ndk_dir(sdk, "28.0.13004108").name == "28.0.13004108"
    with pytest.raises(FileNotFoundError, match="99.0.0.*available:"):
        core.find_ndk_dir(sdk, "99.0.0")
    with pytest.raises(ValueError, match="Invalid NDK version"):
        core.find_ndk_dir(sdk, "../outside")


def test_find_cmake_and_build_tools_use_numeric_version_order(tmp_path: Path) -> None:
    sdk = tmp_path / "sdk"
    for version in ("3.9.0", "3.31.6"):
        bin_dir = sdk / "cmake" / version / "bin"
        bin_dir.mkdir(parents=True)
        (bin_dir / "cmake").write_text("", encoding="utf-8")
        (bin_dir / "ninja").write_text("", encoding="utf-8")
    cmake, ninja = core.find_cmake_and_ninja(make_host(), sdk)
    assert cmake.parent.parent.name == "3.31.6"
    assert ninja.parent.parent.name == "3.31.6"

    for version in ("9.0.0", "36.0.0"):
        bt = sdk / "build-tools" / version
        bt.mkdir(parents=True)
        (bt / "zipalign").write_text("", encoding="utf-8")
        (bt / "apksigner").write_text("", encoding="utf-8")
    assert core.find_build_tools(make_host(), sdk).name == "36.0.0"


def test_find_gradle_discovers_roots_numeric_and_gradle_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "gradle"
    for version in ("gradle-9.9.4", "gradle-9.10.0"):
        bin_dir = root / version / "bin"
        bin_dir.mkdir(parents=True)
        (bin_dir / "gradle").write_text("", encoding="utf-8")
    host = make_host(default_gradle_roots=(root,))
    monkeypatch.delenv("GRADLE_HOME", raising=False)
    monkeypatch.setattr(core.shutil, "which", lambda name: None)
    assert core.find_gradle(host).parent.parent.name == "gradle-9.10.0"

    custom = tmp_path / "custom-gradle"
    (custom / "bin").mkdir(parents=True)
    (custom / "bin" / "gradle").write_text("", encoding="utf-8")
    monkeypatch.setenv("GRADLE_HOME", str(custom))
    assert core.find_gradle(host) == custom / "bin" / "gradle"

    monkeypatch.delenv("GRADLE_HOME", raising=False)
    monkeypatch.setattr(
        core.shutil, "which", lambda name: str(custom / "bin" / "gradle") if name == "gradle" else None
    )
    host_path_only = make_host()
    assert core.find_gradle(host_path_only) == custom / "bin" / "gradle"


def test_find_jdk_home_discovers_standard_roots_and_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "jvm"
    for name in ("java-17-openjdk", "java-21-openjdk"):
        bin_dir = root / name / "bin"
        bin_dir.mkdir(parents=True)
        (bin_dir / "java").write_text("", encoding="utf-8")
    host = make_host(default_jdk_roots=(root,))
    monkeypatch.delenv("JAVA_HOME", raising=False)
    monkeypatch.setattr(core.shutil, "which", lambda name: None)
    assert core.find_jdk_home(host) == root / "java-21-openjdk"

    path_jdk = tmp_path / "path-jdk"
    (path_jdk / "bin").mkdir(parents=True)
    java_bin = path_jdk / "bin" / "java"
    java_bin.write_text("", encoding="utf-8")
    monkeypatch.setattr(
        core.shutil, "which", lambda name: str(java_bin) if name == "java" else None
    )
    assert core.find_jdk_home(host) == path_jdk

    explicit = tmp_path / "explicit-jdk"
    (explicit / "bin").mkdir(parents=True)
    (explicit / "bin" / "java").write_text("", encoding="utf-8")
    monkeypatch.setenv("JAVA_HOME", str(explicit))
    assert core.find_jdk_home(host) == explicit


def test_validate_build_request_blocks_release_and_aab_misuse(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = make_app(tmp_path)
    keystore = tmp_path / "release.keystore"
    keystore.write_bytes(b"fake")
    common = {
        "app": app,
        "abi": "arm64-v8a",
        "build_aab": False,
        "keystore": None,
        "ks_alias": "release",
        "ks_pass_env": "",
        "key_pass_env": "",
        "install_adb": False,
        "launch": False,
    }
    core.validate_build_request(out_path=tmp_path / "out.apk", **common)
    with pytest.raises(ValueError, match="Release signing.*requires --aab"):
        core.validate_build_request(
            out_path=tmp_path / "out.apk",
            **{**common, "keystore": keystore, "ks_pass_env": "KS_PASS"},
        )
    with pytest.raises(ValueError, match="AAB output path"):
        core.validate_build_request(
            out_path=tmp_path / "out.apk", **{**common, "build_aab": True}
        )
    with pytest.raises(ValueError, match="--install and --launch are not allowed"):
        core.validate_build_request(
            out_path=tmp_path / "out.aab",
            **{**common, "build_aab": True, "install_adb": True},
        )
    with pytest.raises(ValueError, match="--launch requires --install"):
        core.validate_build_request(
            out_path=tmp_path / "out.apk", **{**common, "launch": True}
        )
    monkeypatch.setenv("KS_PASS", "secret")
    with pytest.raises(ValueError, match="ks-pass-env"):
        core.validate_build_request(
            out_path=tmp_path / "out.aab",
            **{**common, "build_aab": True, "keystore": keystore},
        )
    core.validate_build_request(
        out_path=tmp_path / "out.aab",
        **{
            **common,
            "build_aab": True,
            "keystore": keystore,
            "ks_pass_env": "KS_PASS",
        },
    )


def test_signing_commands_use_environment_not_password_arguments(tmp_path: Path) -> None:
    keystore = tmp_path / "release.keystore"
    keystore.write_bytes(b"fake")
    out = tmp_path / "out.aab"
    jarsigner_cmd = core.jarsigner_command(
        jarsigner=tmp_path / "jarsigner",
        keystore=keystore,
        alias="release",
        target=out,
    )
    assert "-storepass:env" in jarsigner_cmd
    assert jarsigner_cmd[jarsigner_cmd.index("-storepass:env") + 1] == core.SIGNING_KS_PASS_ENV
    assert "-keypass:env" in jarsigner_cmd
    assert jarsigner_cmd[jarsigner_cmd.index("-keypass:env") + 1] == core.SIGNING_KEY_PASS_ENV
    assert "secret" not in " ".join(jarsigner_cmd)

    apk = tmp_path / "out.apk"
    signer_cmd = core.apksigner_sign_command(
        apksigner=tmp_path / "apksigner",
        keystore=keystore,
        alias="release",
        input_apk=tmp_path / "aligned.apk",
        output_apk=apk,
    )
    assert signer_cmd[signer_cmd.index("--ks-pass") + 1] == f"env:{core.SIGNING_KS_PASS_ENV}"
    assert signer_cmd[signer_cmd.index("--key-pass") + 1] == f"env:{core.SIGNING_KEY_PASS_ENV}"
    assert "secret" not in " ".join(signer_cmd)
    assert "android" not in " ".join(signer_cmd)

    keytool_cmd = core.keytool_debug_command(
        keytool=tmp_path / "keytool", keystore=keystore
    )
    assert "-storepass:env" in keytool_cmd
    assert keytool_cmd[keytool_cmd.index("-storepass:env") + 1] == core.SIGNING_KS_PASS_ENV
    assert "-keypass:env" in keytool_cmd
    assert keytool_cmd[keytool_cmd.index("-keypass:env") + 1] == core.SIGNING_KEY_PASS_ENV
    assert "-storepass" not in keytool_cmd
    assert "-keypass" not in keytool_cmd


def test_apk_verification_commands_and_subprocess_checks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    host = make_host()
    build_tools = tmp_path / "build-tools" / "36.0.0"
    out_apk = tmp_path / "out.apk"
    commands = core.apk_verification_commands(host, build_tools, out_apk)
    assert commands == [
        [str(build_tools / "apksigner"), "verify", "--verbose", str(out_apk)],
        [str(build_tools / "zipalign"), "-c", "-P", "16", "4", str(out_apk)],
    ]
    recorded: list[tuple[list[str], dict[str, object]]] = []

    def fake_run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        recorded.append((command, kwargs))
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(core.subprocess, "run", fake_run)
    core.verify_signed_apk(host, build_tools, out_apk, env={"JAVA_HOME": "jdk"})
    assert [cmd for cmd, _ in recorded] == commands
    assert all(kwargs.get("check") is True for _, kwargs in recorded)
    assert all(kwargs.get("env") == {"JAVA_HOME": "jdk"} for _, kwargs in recorded)


def test_ensure_cached_file_downloads_validates_and_reuses_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    payload = zip_bytes({"demo/__init__.py": b"VALUE = 1\n"})
    calls: list[dict[str, object]] = []

    def fake_urlopen(request: object, *, timeout: float) -> io.BytesIO:
        calls.append({"url": getattr(request, "full_url", request), "timeout": timeout})
        return io.BytesIO(payload)

    monkeypatch.setattr(core.urllib.request, "urlopen", fake_urlopen)
    cache_dir = tmp_path / "cache"
    dest = core.ensure_cached_file(
        cache_dir,
        "demo-1.0-py3-none-any.whl",
        "https://example.invalid/demo-1.0-py3-none-any.whl",
        timeout=7.5,
        retry_delay=0,
    )
    assert dest == cache_dir / "demo-1.0-py3-none-any.whl"
    assert dest.read_bytes() == payload
    assert calls == [
        {
            "url": "https://example.invalid/demo-1.0-py3-none-any.whl",
            "timeout": 7.5,
        }
    ]
    second = core.ensure_cached_file(
        cache_dir,
        "demo-1.0-py3-none-any.whl",
        "https://example.invalid/demo-1.0-py3-none-any.whl",
        timeout=1,
        retries=1,
    )
    assert second == dest
    assert len(calls) == 1


def test_ensure_cached_file_replaces_corrupt_cached_zip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    filename = "artifact.zip"
    dest = cache_dir / filename
    dest.write_bytes(b"not a zip" * 5000)
    payload = zip_bytes({"file.txt": b"ok"})
    calls: list[int] = []

    def fake_urlopen(request: object, *, timeout: float) -> io.BytesIO:
        calls.append(1)
        return io.BytesIO(payload)

    monkeypatch.setattr(core.urllib.request, "urlopen", fake_urlopen)
    result = core.ensure_cached_file(
        cache_dir, filename, "https://example.invalid/artifact.zip", retry_delay=0
    )
    assert result == dest
    assert dest.read_bytes() == payload
    assert calls == [1]


def test_ensure_cached_file_retries_invalid_or_truncated_downloads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache_dir = tmp_path / "cache"
    truncated = zip_bytes({"file.txt": b"content" * 100})[:20]
    payload = zip_bytes({"file.txt": b"ok"})
    calls: list[int] = []

    def truncated_urlopen(request: object, *, timeout: float) -> io.BytesIO:
        calls.append(1)
        return io.BytesIO(truncated)

    monkeypatch.setattr(core.urllib.request, "urlopen", truncated_urlopen)
    with pytest.raises(RuntimeError, match="Failed to download valid artifact.zip"):
        core.ensure_cached_file(
            cache_dir,
            "artifact.zip",
            "https://example.invalid/artifact.zip",
            retries=2,
            retry_delay=0,
        )
    assert len(calls) == 2
    assert not (cache_dir / "artifact.zip").exists()
    assert list(cache_dir.glob("*.part")) == []
    truncated_file = cache_dir / "truncated.bin"
    truncated_file.write_bytes(truncated)
    with pytest.raises(ValueError, match="Invalid ZIP|not a valid ZIP"):
        core.validate_cached_artifact(truncated_file, artifact_name="artifact.zip")

    # A matching sha256 succeeds; a mismatch fails and retries.
    calls.clear()
    bad_digest = "0" * 64
    good_digest = hashlib.sha256(payload).hexdigest()

    def good_urlopen(request: object, *, timeout: float) -> io.BytesIO:
        calls.append(1)
        return io.BytesIO(payload)

    monkeypatch.setattr(core.urllib.request, "urlopen", good_urlopen)
    with pytest.raises(RuntimeError, match="SHA-256 mismatch"):
        core.ensure_cached_file(
            cache_dir,
            "signed.zip",
            "https://example.invalid/signed.zip",
            sha256=bad_digest,
            retries=1,
            retry_delay=0,
        )
    assert len(calls) == 1
    result = core.ensure_cached_file(
        cache_dir,
        "signed.zip",
        "https://example.invalid/signed.zip",
        sha256=good_digest,
        retries=1,
        retry_delay=0,
    )
    assert result.read_bytes() == payload


def test_prepare_build_dir_removes_stale_managed_outputs(tmp_path: Path) -> None:
    work_dir = tmp_path / "build"
    stale_files = [
        work_dir / "py_stage" / "stale.txt",
        work_dir / "gradle_project" / "app" / "libs" / "stale.jar",
        work_dir / "cmake_arm64" / "CMakeCache.txt",
    ]
    for path in stale_files:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("stale", encoding="utf-8")
    keep = work_dir / "user_notes.txt"
    keep.write_text("keep", encoding="utf-8")

    core.prepare_build_dir(work_dir)

    assert keep.read_text(encoding="utf-8") == "keep"
    for path in stale_files:
        assert not path.exists()
    assert not (work_dir / "py_stage").exists()
    assert not (work_dir / "gradle_project").exists()
    assert not (work_dir / "cmake_arm64").exists()


def test_java_template_env_calls_and_guards() -> None:
    source = (KIT_ROOT / "common" / "templates" / "BootstrapActivity.java.tmpl").read_text(
        encoding="utf-8"
    )
    assert source.count('Os.setenv("PYSIDE_ANDROID_BUNDLE_DIR"') == 1
    assert source.count('Os.setenv("PYSIDE_ANDROID_NATIVE_LIB_DIR"') == 1
    assert "MAX_OPEN_FILE_NAME" in source
    assert "MAX_OPEN_FILE_BYTES" in source
    assert "MAX_UNZIP_TOTAL_BYTES" in source
    assert "sanitizeOpenFileName" in source


def test_bootstrap_template_callable_detection_and_metadata_guards(tmp_path: Path) -> None:
    source = (
        KIT_ROOT / "common" / "templates" / "bootstrap_android.py.tmpl"
    ).read_text(encoding="utf-8")
    namespace: dict[str, object] = {"__name__": "bootstrap_template_test"}
    exec(  # noqa: S102
        compile(source, str(KIT_ROOT / "common" / "templates" / "bootstrap_android.py.tmpl"), "exec"),
        namespace,
    )
    invoke = namespace["_invoke_entry"]
    accepts = namespace["_accepts_positional_argument"]
    validate_lib = namespace["_validate_native_lib_name"]
    assert callable(invoke) and callable(accepts) and callable(validate_lib)

    def zero_arg() -> str:
        return "zero"

    def one_arg(argv: list[str]) -> list[str]:
        return argv

    def varargs(*args: object) -> tuple[object, ...]:
        return args

    def keyword_only(*, value: int = 1) -> int:
        return value

    class CallableObject:
        def __call__(self, argv: list[str]) -> int:
            return len(argv)

    class BoundMethod:
        def method(self) -> str:
            return "bound"

    assert invoke(zero_arg, ["a"]) == "zero"
    assert invoke(one_arg, ["a"]) == ["a"]
    assert invoke(varargs, ["a"]) == (["a"],)
    assert invoke(CallableObject(), ["a", "b"]) == 2
    assert invoke(BoundMethod().method, ["a"]) == "bound"
    assert invoke(keyword_only, ["a"]) == 1
    assert accepts(zero_arg) is False
    assert accepts(one_arg) is True
    assert accepts(varargs) is True
    assert accepts(keyword_only) is False

    assert validate_lib("libfoo.so") == "libfoo.so"
    assert validate_lib("libfoo.so.1") == "libfoo.so.1"
    for bad in ("", "../libfoo.so", "libfoo", "lib/foo.so", "libfoo.so;rm"):
        with pytest.raises(ValueError):
            validate_lib(bad)

    meta = tmp_path / "meta.json"
    meta.write_text(json.dumps({"entry": "app:main"}), encoding="utf-8")
    read_json = namespace["_read_bundle_json"]
    assert read_json(meta) == {"entry": "app:main"}  # type: ignore[operator]
    with pytest.raises(ValueError, match="too large"):
        read_json(meta, max_bytes=2)  # type: ignore[operator]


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
        assert "--abi" in res.stdout
        assert "--compile-sdk" in res.stdout
        assert "--target-sdk" in res.stdout
        assert "--min-sdk" in res.stdout
        assert "--sha256" in res.stdout
        assert "--builder-version" in res.stdout


def _write_wheel_file(path: Path, entries: dict[str, bytes]) -> Path:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, blob in entries.items():
            zf.writestr(name, blob)
    return path


def test_png_icon_validation_and_default_generation(tmp_path: Path) -> None:
    icon_bytes = core.generate_default_icon_png()
    assert icon_bytes[:8] == core.PNG_SIGNATURE
    assert core.validate_png_bytes(icon_bytes) == (512, 512)
    icon_path = tmp_path / "icon.png"
    icon_path.write_bytes(icon_bytes)
    assert core.validate_png_icon(icon_path) == (512, 512)
    assert core.generate_default_icon_png() == icon_bytes

    bad = tmp_path / "bad.png"
    bad.write_bytes(b"not a png file" * 4)
    with pytest.raises(ValueError, match="PNG signature"):
        core.validate_png_icon(bad)

    header = bytearray(icon_bytes[:33])
    struct.pack_into(">II", header, 16, 64, 32)
    with pytest.raises(ValueError, match="square"):
        core.validate_png_bytes(bytes(header))
    struct.pack_into(">II", header, 16, 0, 0)
    with pytest.raises(ValueError, match="positive"):
        core.validate_png_bytes(bytes(header))
    struct.pack_into(">II", header, 16, 5000, 5000)
    with pytest.raises(ValueError, match="exceed maximum"):
        core.validate_png_bytes(bytes(header))

    app = make_app(tmp_path, icon_path=bad)
    with pytest.raises(ValueError, match="PNG signature"):
        core.validate_app_spec(app)
    good_app = make_app(tmp_path, icon_path=icon_path)
    core.validate_app_spec(good_app)


def test_custom_manifest_always_references_packaged_icon(tmp_path: Path) -> None:
    manifest = tmp_path / "AndroidManifest.xml"
    manifest.write_text(
        """<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://schemas.android.com/apk/res/android">
    <application android:label="Custom">
        <activity android:name="org.example.myapp.MainPySideActivity" />
    </application>
</manifest>
""",
        encoding="utf-8",
    )
    app = make_app(tmp_path, manifest_path=manifest)
    root = core.ET.fromstring(core.adapt_manifest(app).encode("utf-8"))
    application = root.find("application")
    assert application is not None
    ns = "{http://schemas.android.com/apk/res/android}"
    assert application.get(f"{ns}icon") == "@mipmap/ic_launcher"


def test_bootstrap_none_system_exit_and_logtee_standard_attributes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    source = (
        KIT_ROOT / "common" / "templates" / "bootstrap_android.py.tmpl"
    ).read_text(encoding="utf-8")
    namespace: dict[str, object] = {"__name__": "bootstrap_template_audit_test"}
    exec(compile(source, "<bootstrap_template>", "exec"), namespace)  # noqa: S102
    coerce = namespace["_coerce_exit_code"]
    system_exit_code = namespace["_system_exit_code"]
    main_fn = namespace["_main"]
    run_fn = namespace["_run"]
    tee_cls = namespace["_LogTee"]
    assert callable(coerce) and callable(system_exit_code) and callable(main_fn)
    assert coerce(None) == 0  # type: ignore[operator]
    assert coerce(0) == 0  # type: ignore[operator]
    assert coerce(7) == 7  # type: ignore[operator]
    assert system_exit_code(SystemExit()) == 0  # type: ignore[operator]
    assert system_exit_code(SystemExit(11)) == 11  # type: ignore[operator]
    assert system_exit_code(SystemExit("message")) == 1  # type: ignore[operator]
    assert "message" in capsys.readouterr().err

    class FakeStream:
        encoding = "utf-8"
        errors = "strict"
        name = "<fake>"
        mode = "w"
        custom = "delegated"

        def __init__(self) -> None:
            self.written: list[str] = []
            self.flushed = False
            self.closed = False

        def write(self, data: str) -> int:
            self.written.append(data)
            return len(data)

        def flush(self) -> None:
            self.flushed = True

        def isatty(self) -> bool:
            return True

        def fileno(self) -> int:
            return 42

    orig = FakeStream()
    log_fp = io.StringIO()
    logcat: list[tuple[int, bytes, bytes]] = []
    tee = tee_cls(orig, log_fp, lambda level, tag, msg: logcat.append((level, tag, msg)))
    assert tee.encoding == "utf-8"
    assert tee.errors == "strict"
    assert tee.name == "<fake>"
    assert tee.mode == "w"
    assert tee.newlines is None
    assert tee.line_buffering is False
    assert tee.write_through is False
    assert tee.closed is False
    assert tee.isatty() is True
    assert tee.readable() is False
    assert tee.writable() is True
    assert tee.seekable() is False
    assert tee.fileno() == 42
    assert tee.custom == "delegated"
    assert tee.write("hello\n") == 6
    tee.writelines(["world\n"])
    tee.flush()
    assert "".join(orig.written) == "hello\nworld\n"
    assert log_fp.getvalue() == "hello\nworld\n"
    assert [line for _, _, line in logcat] == [b"hello", b"world"]

    monkeypatch.setitem(namespace, "_run", lambda: 0)
    assert main_fn() == 0  # type: ignore[operator]

    def raise_system_exit() -> int:
        raise SystemExit(9)

    monkeypatch.setitem(namespace, "_run", raise_system_exit)
    assert main_fn() == 9  # type: ignore[operator]

    def raise_runtime() -> int:
        raise RuntimeError("boom")

    monkeypatch.setitem(namespace, "_run", raise_runtime)
    assert main_fn() == 1  # type: ignore[operator]
    assert "RuntimeError: boom" in capsys.readouterr().err

    (tmp_path / "demo_entry.py").write_text(
        "def returns_none():\n    return None\n\n"
        "def returns_code():\n    return 7\n\n"
        "def exits():\n    raise SystemExit(9)\n",
        encoding="utf-8",
    )
    (tmp_path / "ext_manifest.json").write_text("{}", encoding="utf-8")
    meta_path = tmp_path / "app_meta.json"
    monkeypatch.setenv("PYSIDE_ANDROID_BUNDLE_DIR", str(tmp_path))
    monkeypatch.setenv("PYSIDE_ANDROID_NATIVE_LIB_DIR", str(tmp_path))
    monkeypatch.setenv("PYSIDE_ANDROID_OPEN_PATH", "")
    old_meta = list(sys.meta_path)
    old_stdout, old_stderr = sys.stdout, sys.stderr

    def run_entry(entry: str) -> tuple[int, BaseException | None]:
        meta_path.write_text(
            json.dumps({"app_name": "Demo", "entry": entry, "preload_libs": []}),
            encoding="utf-8",
        )
        sys.meta_path[:] = old_meta
        try:
            sys.path.insert(0, str(tmp_path))
            try:
                return int(run_fn()), None  # type: ignore[operator]
            except BaseException as exc:  # noqa: BLE001 - test inspects SystemExit
                return 1, exc
        finally:
            sys.path.remove(str(tmp_path))
            active_out = sys.stdout
            sys.stdout, sys.stderr = old_stdout, old_stderr
            sys.meta_path[:] = old_meta
            log_fp_obj = getattr(active_out, "_log_fp", None)
            if log_fp_obj is not None:
                log_fp_obj.close()
            sys.modules.pop("demo_entry", None)

    assert run_entry("demo_entry:returns_none") == (0, None)
    assert run_entry("demo_entry:returns_code") == (7, None)
    rc, exc = run_entry("demo_entry:exits")
    assert rc == 1 and isinstance(exc, SystemExit) and exc.code == 9
    assert meta_path.is_file()


def test_extra_site_packages_are_explicit_and_fail_loudly(tmp_path: Path) -> None:
    shiboken, pyside = _make_pyside_wheels(tmp_path)
    site = tmp_path / "site-packages"
    (site / "goodpkg").mkdir(parents=True)
    (site / "goodpkg" / "__init__.py").write_text("VALUE = 1\n", encoding="utf-8")
    (site / "goodpkg" / "tests").mkdir()
    (site / "goodpkg" / "tests" / "test_skip.py").write_text("pass\n", encoding="utf-8")
    (site / "nativepkg").mkdir()
    (site / "nativepkg" / "__init__.py").write_text("VALUE = 1\n", encoding="utf-8")
    (site / "nativepkg" / "_core.so").write_bytes(b"native")
    (site / "single.py").write_text("VALUE = 2\n", encoding="utf-8")

    with zipfile.ZipFile(shiboken) as szf, zipfile.ZipFile(pyside) as pzf:
        out = tmp_path / "good.zip"
        core.package_pyside_py_zip(szf, pzf, out, ("goodpkg", "single"), site_packages_dir=site)
        with zipfile.ZipFile(out) as zf:
            names = set(zf.namelist())
        assert "goodpkg/__init__.py" in names
        assert "single.py" in names
        assert not any("tests" in name for name in names)

        with pytest.raises(FileNotFoundError, match="Requested --extra-site-package 'missing'"):
            core.package_pyside_py_zip(szf, pzf, out, ("missing",), site_packages_dir=site)
        with pytest.raises(ValueError, match="unsupported native file"):
            core.package_pyside_py_zip(szf, pzf, out, ("nativepkg",), site_packages_dir=site)
        with pytest.raises(ValueError, match="site_packages_dir is required"):
            core.package_pyside_py_zip(szf, pzf, out, ("goodpkg",), site_packages_dir=None)
        with pytest.raises(ValueError, match="Duplicate --extra-site-package"):
            core.package_pyside_py_zip(
                szf, pzf, out, ("goodpkg", "goodpkg"), site_packages_dir=site
            )
    assert make_app(tmp_path).extra_site_packages == ()
    assert core.AppSpec.__dataclass_fields__["extra_site_packages"].default == ()


def test_cli_has_no_hidden_extra_site_packages_and_forwards_sha256(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = make_app(tmp_path)
    captured: dict[str, object] = {}
    digest = "a" * 64

    def fake_build_apk(**kwargs: object) -> Path:
        captured.update(kwargs)
        return kwargs["out_apk"]  # type: ignore[return-value]

    monkeypatch.setattr(core, "find_sdk_root", lambda host, explicit: tmp_path)
    monkeypatch.setattr(core, "find_ndk_dir", lambda sdk, preferred: tmp_path)
    monkeypatch.setattr(core, "build_apk", fake_build_apk)
    rc = core.cli_main(
        make_host(),
        [
            "--project-root",
            str(app.project_root),
            "--package-name",
            app.package_name,
            "--app-name",
            app.app_name,
            "--package-dir",
            "myapp",
            "--entry",
            app.entry,
            "--android-wheel",
            "https://example.invalid/demo-1.0.0-cp314-android_24_arm64_v8a.whl",
            "--sha256",
            digest,
        ],
    )
    assert rc == 0
    built_app = captured["app"]
    assert isinstance(built_app, core.AppSpec)
    assert built_app.extra_site_packages == ()
    assert built_app.android_wheels == (
        "https://example.invalid/demo-1.0.0-cp314-android_24_arm64_v8a.whl",
    )
    assert built_app.android_wheel_sha256 == (digest,)


def test_core_hashes_https_wheel_hash_and_manifest_validation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    spec = core.get_abi_spec("arm64-v8a")
    for digest in (
        core.PYSIDE_WHEEL_SHA256,
        core.SHIBOKEN_WHEEL_SHA256,
        core.PYSIDE_WHEEL_X86_64_SHA256,
        core.SHIBOKEN_WHEEL_X86_64_SHA256,
        core.CHAQUOPY_TARGET_SHA256,
        core.CHAQUOPY_STDLIB_SHA256,
        spec.pyside_wheel_sha256,
        spec.shiboken_wheel_sha256,
        spec.chaquopy_target_sha256,
    ):
        assert len(digest) == 64
        assert set(digest) <= set("0123456789abcdef")
    assert spec.pyside_wheel_sha256 == core.PYSIDE_WHEEL_SHA256
    assert spec.shiboken_wheel_sha256 == core.SHIBOKEN_WHEEL_SHA256
    assert (
        core.OFFICIAL_WHEEL_SHA256[spec.pyside_wheel_name] == core.PYSIDE_WHEEL_SHA256
    )
    assert (
        core.OFFICIAL_WHEEL_SHA256["shiboken6-6.12.1-6.12.1-cp310-abi3-android_x86_64.whl"]
        == core.SHIBOKEN_WHEEL_X86_64_SHA256
    )
    assert spec.pyside_wheel_url.startswith("https://")
    assert spec.shiboken_wheel_url.startswith("https://")

    with pytest.raises(ValueError, match="non-HTTPS"):
        core.ensure_cached_file(
            tmp_path / "cache",
            "demo.whl",
            "http://example.invalid/demo.whl",
        )
    jni = tmp_path / "jni_http"
    jni.mkdir()
    with pytest.raises(ValueError, match="Plain HTTP"):
        core.stage_android_wheels(
            ("http://example.invalid/demo-1.0.0-cp314-android_24_arm64_v8a.whl",),
            tmp_path / "cache",
            jni,
            {},
        )

    wheel = _write_wheel_file(
        tmp_path / "demo-1.0.0-cp314-android_24_arm64_v8a.whl",
        {"demo/__init__.py": b"VALUE = 1\n"},
    )
    good_digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        core.stage_android_wheels(
            (str(wheel),),
            tmp_path / "cache",
            jni,
            {},
            sha256s=("0" * 64,),
        )
    pure_files, _ = core.stage_android_wheels(
        (str(wheel),),
        tmp_path / "cache",
        jni,
        {},
        sha256s=(good_digest,),
    )
    assert [arc for arc, _ in pure_files] == ["demo/__init__.py"]

    recorded: dict[str, object] = {}

    def fake_ensure(cache_dir: Path, filename: str, url: str, **kwargs: object) -> Path:
        recorded["sha256"] = kwargs.get("sha256")
        recorded["filename"] = filename
        return wheel

    monkeypatch.setattr(core, "ensure_cached_file", fake_ensure)
    jni_url = tmp_path / "jni_url"
    jni_url.mkdir()
    core.stage_android_wheels(
        ("https://example.invalid/demo-1.0.0-cp314-android_24_arm64_v8a.whl",),
        tmp_path / "cache",
        jni_url,
        {},
        sha256s=(good_digest,),
    )
    assert recorded == {
        "filename": "demo-1.0.0-cp314-android_24_arm64_v8a.whl",
        "sha256": good_digest,
    }

    app = make_app(tmp_path, android_wheels=("https://example.invalid/a.whl",))
    bad_app = core.AppSpec(**{**app.__dict__, "android_wheel_sha256": ("a" * 64, "b" * 64)})
    with pytest.raises(ValueError, match="once per --android-wheel"):
        core.validate_app_spec(bad_app)


def test_zip_traversal_validation_and_safe_extraction(tmp_path: Path) -> None:
    for bad_name in ("../evil.txt", "a/../../evil.txt", "/abs.txt", "a\\b.txt", "a\x00b"):
        with pytest.raises(ValueError):
            core.validate_zip_member_path(bad_name)
    assert core.validate_zip_member_path("ok/file.py") == "ok/file.py"

    bad_zip = tmp_path / "bad.zip"
    bad_zip.write_bytes(zip_bytes({"include/../../evil.txt": b"evil"}))
    with pytest.raises(ValueError, match="traversal|Unsafe"):
        core.validate_cached_artifact(bad_zip, artifact_name="bad.zip")
    dest = tmp_path / "stage"
    with (
        zipfile.ZipFile(bad_zip) as zf,
        pytest.raises(ValueError, match="traversal|Unsafe"),
    ):
        core.extract_zip_members(zf, dest, ("include/",), label="bad.zip")
    assert not (tmp_path / "evil.txt").exists()

    safe_zip = tmp_path / "safe.zip"
    with zipfile.ZipFile(safe_zip, "w") as zf:
        zf.writestr("include/python3.14/header.h", "/* header */\n")
        zf.writestr("jniLibs/arm64-v8a/libdemo.so", make_elf())
        zf.writestr("other/ignored.txt", "ignored\n")
    with zipfile.ZipFile(safe_zip) as zf:
        core.extract_zip_members(
            zf,
            dest,
            ("include/", "jniLibs/arm64-v8a/"),
            label="safe.zip",
        )
    assert (dest / "include" / "python3.14" / "header.h").read_text(encoding="utf-8") == "/* header */\n"
    assert (dest / "jniLibs" / "arm64-v8a" / "libdemo.so").is_file()
    assert not (dest / "other").exists()

    symlink_zip = tmp_path / "symlink.zip"
    with zipfile.ZipFile(symlink_zip, "w") as zf:
        info = zipfile.ZipInfo("include/link.h")
        info.external_attr = (0o120777 << 16)
        zf.writestr(info, "target")
    with (
        zipfile.ZipFile(symlink_zip) as zf,
        pytest.raises(ValueError, match="Symlink"),
    ):
        core.extract_zip_members(zf, tmp_path / "stage2", ("include/",), label="symlink.zip")


def test_gradle_version_validation_linux_preference_and_wrapper_checksum(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    wrapper = core.generate_gradle_wrapper_properties()
    assert "gradle-9.9.4-bin.zip" in wrapper
    assert f"distributionSha256Sum={core.GRADLE_DISTRIBUTION_SHA256}" in wrapper
    assert core.validate_gradle_version_output("Gradle 9.9.4\n") == (9, 9, 4)
    assert core.validate_gradle_version_output("Gradle 9.6.0\n") == (9, 6, 0)
    assert core.validate_gradle_version_output("Gradle 10.0.0\n") == (10, 0, 0)
    with pytest.raises(ValueError, match="too old"):
        core.validate_gradle_version_output("Gradle 9.5.9\n")
    with pytest.raises(ValueError, match="Could not determine"):
        core.validate_gradle_version_output("not gradle output")

    def good_run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(command, 0, stdout="Gradle 9.9.4\n", stderr="")

    monkeypatch.setattr(core.subprocess, "run", good_run)
    assert core.check_gradle_version(tmp_path / "gradle") == (9, 9, 4)

    def old_run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(command, 0, stdout="Gradle 9.5.0\n", stderr="")

    monkeypatch.setattr(core.subprocess, "run", old_run)
    with pytest.raises(RuntimeError, match="too old"):
        core.check_gradle_version(tmp_path / "gradle")

    def failed_run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(command, 1, stdout="", stderr="failed")

    monkeypatch.setattr(core.subprocess, "run", failed_run)
    with pytest.raises(RuntimeError, match="Failed to run"):
        core.check_gradle_version(tmp_path / "gradle")

    from linux import build_apk as linux_entry

    assert linux_entry.LINUX_HOST.default_gradle_paths[0].as_posix() == (
        "/opt/gradle/gradle-9.9.4/bin/gradle"
    )


def test_compile_sdk_is_capped_at_37() -> None:
    core.validate_sdk_levels(37, 37, 26)
    core.validate_sdk_levels(37, 36, 24)
    with pytest.raises(ValueError, match="<= 37"):
        core.validate_sdk_levels(38, 38, 26)


def test_stage_android_wheels_collision_checks(tmp_path: Path) -> None:
    pure_wheel = _write_wheel_file(
        tmp_path / "a-1.0.0-cp314-android_24_arm64_v8a.whl",
        {"pkg/__init__.py": b"VALUE = 1\n"},
    )
    dup_pure = _write_wheel_file(
        tmp_path / "b-1.0.0-cp314-android_24_arm64_v8a.whl",
        {"pkg/__init__.py": b"VALUE = 2\n"},
    )
    jni = tmp_path / "jni_pure"
    jni.mkdir()
    with pytest.raises(ValueError, match="Duplicate Android wheel filename"):
        core.stage_android_wheels((str(pure_wheel), str(pure_wheel)), tmp_path / "c", jni, {})
    with pytest.raises(ValueError, match="Duplicate wheel file path"):
        core.stage_android_wheels((str(pure_wheel), str(dup_pure)), tmp_path / "c", jni, {})

    lib_wheel_a = _write_wheel_file(
        tmp_path / "liba-1.0.0-cp314-android_24_arm64_v8a.whl",
        {"a.libs/libdup.so": make_elf()},
    )
    lib_wheel_b = _write_wheel_file(
        tmp_path / "libb-1.0.0-cp314-android_24_arm64_v8a.whl",
        {"b.libs/libdup.so": make_elf()},
    )
    jni_lib = tmp_path / "jni_lib"
    jni_lib.mkdir()
    with pytest.raises(ValueError, match="Native library collision"):
        core.stage_android_wheels((str(lib_wheel_a), str(lib_wheel_b)), tmp_path / "c", jni_lib, {})

    jni_existing = tmp_path / "jni_existing"
    jni_existing.mkdir()
    (jni_existing / "libdup.so").write_bytes(b"existing")
    with pytest.raises(ValueError, match="Native library collision"):
        core.stage_android_wheels((str(lib_wheel_a),), tmp_path / "c", jni_existing, {})

    ext_wheel_a = _write_wheel_file(
        tmp_path / "exta-1.0.0-cp314-android_24_arm64_v8a.whl",
        {"pkg/_core.cpython-314-aarch64-linux-android.so": make_elf()},
    )
    ext_wheel_b = _write_wheel_file(
        tmp_path / "extb-1.0.0-cp314-android_24_arm64_v8a.whl",
        {"pkg/_core.cpython-314-aarch64-linux-android.so": make_elf()},
    )
    jni_ext = tmp_path / "jni_ext"
    jni_ext.mkdir()
    manifest: dict[str, str] = {}
    core.stage_android_wheels((str(ext_wheel_a),), tmp_path / "c", jni_ext, manifest)
    assert manifest == {"pkg._core": "libpyext_pkg__core.so"}
    with pytest.raises(ValueError, match="Extension module collision"):
        core.stage_android_wheels((str(ext_wheel_b),), tmp_path / "c", jni_ext, manifest)


def test_jarsigner_verify_aab_temp_rename_and_failure_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    jarsigner = tmp_path / "jarsigner"
    keystore = tmp_path / "upload.jks"
    keystore.write_bytes(b"fake")
    raw = tmp_path / "raw.aab"
    raw.write_bytes(b"raw-aab")
    out = tmp_path / "out.aab"
    calls: list[list[str]] = []

    def fake_run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(command)
        assert kwargs.get("check") is True
        assert isinstance(kwargs.get("env"), dict)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(core.subprocess, "run", fake_run)
    core.sign_aab_with_jarsigner(
        jarsigner=jarsigner,
        keystore=keystore,
        alias="upload",
        raw_aab=raw,
        out_aab=out,
        env={"KS": "x"},
    )
    temp = tmp_path / "out.tmp.aab"
    assert out.read_bytes() == b"raw-aab"
    assert not temp.exists()
    assert calls[0] == core.jarsigner_command(
        jarsigner=jarsigner, keystore=keystore, alias="upload", target=temp
    )
    assert calls[1] == core.jarsigner_verify_command(jarsigner=jarsigner, target=temp)
    assert core.jarsigner_verify_command(jarsigner=jarsigner, target=temp)[:3] == [
        str(jarsigner),
        "-verify",
        "-strict",
    ]

    out.write_bytes(b"previous-good-aab")
    fail_calls = {"count": 0}

    def fail_on_verify(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        fail_calls["count"] += 1
        if fail_calls["count"] == 2:
            raise subprocess.CalledProcessError(1, command)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(core.subprocess, "run", fail_on_verify)
    with pytest.raises(subprocess.CalledProcessError):
        core.sign_aab_with_jarsigner(
            jarsigner=jarsigner,
            keystore=keystore,
            alias="upload",
            raw_aab=raw,
            out_aab=out,
            env={"KS": "x"},
        )
    assert out.read_bytes() == b"previous-good-aab"
    assert not temp.exists()


def test_sign_and_verify_apk_temp_files_and_cleanup_on_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    host = make_host()
    build_tools = tmp_path / "build-tools" / "36.0.0"
    build_tools.mkdir(parents=True)
    raw_apk = tmp_path / "raw.apk"
    raw_apk.write_bytes(b"raw-apk")
    out_apk = tmp_path / "app.apk"
    keystore = tmp_path / "debug.keystore"
    keystore.write_bytes(b"ks")
    calls: list[list[str]] = []

    def fake_run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(command)
        if "sign" in command:
            out_index = command.index("--out") + 1
            Path(command[out_index]).write_bytes(b"signed-apk")
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(core.subprocess, "run", fake_run)
    core.sign_and_verify_apk(
        host=host,
        build_tools=build_tools,
        raw_apk=raw_apk,
        out_apk=out_apk,
        keystore=keystore,
        alias="androiddebugkey",
        env={"KS": "x"},
    )
    assert out_apk.read_bytes() == b"signed-apk"
    assert not (tmp_path / "app.aligned.apk").exists()
    assert not (tmp_path / "app.signed.apk").exists()
    assert not (tmp_path / "app.signed.apk.idsig").exists()
    assert any(command[0].endswith("apksigner") and "verify" in command for command in calls)
    assert any(command[0].endswith("zipalign") and "-c" in command for command in calls)

    fail_out = tmp_path / "fail.apk"

    def fail_sign(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        if "sign" in command:
            raise subprocess.CalledProcessError(1, command)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(core.subprocess, "run", fail_sign)
    with pytest.raises(subprocess.CalledProcessError):
        core.sign_and_verify_apk(
            host=host,
            build_tools=build_tools,
            raw_apk=raw_apk,
            out_apk=fail_out,
            keystore=keystore,
            alias="androiddebugkey",
            env={"KS": "x"},
        )
    assert list(tmp_path.glob("fail*")) == []


def test_pyproject_version_console_entrypoint_and_version_flag(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import tomllib

    metadata = tomllib.loads((KIT_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    project = metadata["project"]
    assert project["version"] == core.__version__
    assert project["scripts"]["pyside6-android-native"] == "common.builder_core:main"
    assert project["requires-python"] == ">=3.11"

    assert core.cli_main(make_host(), ["--version"]) == 0
    assert core.__version__ in capsys.readouterr().out
    assert core.cli_main(make_host(), ["--builder-version"]) == 0
    assert core.__version__ in capsys.readouterr().out
    assert core.main(["--version"]) == 0
    assert core.__version__ in capsys.readouterr().out

    for script in ("windows/build_apk.py", "linux/build_apk.py"):
        res = subprocess.run(
            [sys.executable, str(KIT_ROOT / script), "--version"],
            capture_output=True,
            text=True,
            check=False,
        )
        assert res.returncode == 0
        assert core.__version__ in res.stdout
    assert "--version" in (KIT_ROOT / "README.md").read_text(encoding="utf-8")


def test_docs_workflows_notices_and_private_string_cleanup() -> None:
    readme = (KIT_ROOT / "README.md").read_text(encoding="utf-8")
    assert ("7 to " + "15 seconds") not in readme
    assert "pyside6-android-deploy" in readme
    assert "THIRD_PARTY_NOTICES.md" in readme
    assert "--sha256" in readme
    assert "--icon" in readme
    assert "--aab" in readme and "debug" in readme.lower()

    linux_readme = (KIT_ROOT / "linux" / "README.md").read_text(encoding="utf-8")
    assert "commandlinetools-linux_latest.zip" in linux_readme
    assert ("your-" + "keystore-password") not in linux_readme
    assert "read -rsp" in linux_readme
    assert "9.6.0" in linux_readme and "9.9.4" in linux_readme
    assert ("r30" + "+") not in linux_readme
    assert "--icon" in linux_readme

    windows_readme = (KIT_ROOT / "windows" / "README.md").read_text(encoding="utf-8")
    assert "--icon" in windows_readme
    assert "Debug-signed AAB warning" in windows_readme
    assert "9.6.0" in windows_readme
    assert ("r30" + "+") not in windows_readme

    security = (KIT_ROOT / "SECURITY.md").read_text(encoding="utf-8")
    assert "Threat model" in security
    assert "Out of scope" in security
    notices = (KIT_ROOT / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    assert "LGPL" in notices
    assert "Chaquopy" in notices
    assert (KIT_ROOT / ".gitattributes").is_file()

    ci = (KIT_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "actions/checkout@v7" in ci
    assert "actions/setup-python@v7" in ci
    for version in ("3.11", "3.12", "3.13", "3.14", "3.15"):
        assert f'"{version}"' in ci
    release = (KIT_ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "SHA256SUMS" in release
    assert "python -m build" in release
    assert "actions/checkout@v7" in release
    assert "actions/setup-python@v7" in release

    private_marker = "mesh" + "ranium"
    suffixes = {".py", ".md", ".tmpl", ".yml", ".toml", ".cpp", ".txt", ".xml", ".gradle"}
    for path in KIT_ROOT.rglob("*"):
        if not path.is_file() or path.suffix not in suffixes:
            continue
        if any(
            part in {"_local_fedora_backups", "__pycache__", ".git", ".pytest_cache", ".ruff_cache"}
            for part in path.parts
        ):
            continue
        assert private_marker not in path.read_text(encoding="utf-8", errors="ignore").lower(), path


def test_package_pyside_py_zip_resolves_editable_pth_extra_package(tmp_path: Path) -> None:
    src_root = tmp_path / "editable_repo" / "src"
    pkg_dir = src_root / "my_editable_pkg"
    pkg_dir.mkdir(parents=True)
    (pkg_dir / "__init__.py").write_text("VALUE = 42\n", encoding="utf-8")

    site_dir = tmp_path / "site-packages"
    site_dir.mkdir()
    (site_dir / "_my_editable_pkg.pth").write_text(f"{src_root}\n", encoding="utf-8")

    shiboken_zip = tmp_path / "shiboken.zip"
    pyside_zip = tmp_path / "pyside.zip"
    with zipfile.ZipFile(shiboken_zip, "w") as zf:
        zf.writestr("shiboken6/__init__.py", "")
    with zipfile.ZipFile(pyside_zip, "w") as zf:
        zf.writestr("PySide6/__init__.py", "")

    out_zip = tmp_path / "pyside_py.zip"
    with zipfile.ZipFile(shiboken_zip) as szf, zipfile.ZipFile(pyside_zip) as pzf:
        core.package_pyside_py_zip(
            szf, pzf, out_zip, ("my_editable_pkg",), site_packages_dir=site_dir
        )
    with zipfile.ZipFile(out_zip) as zf:
        assert "my_editable_pkg/__init__.py" in zf.namelist()
