"""Cross-platform core builder for native PySide6 6.12.1 + Python 3.14 Android APKs."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from pathlib import Path

PYSIDE_WHEEL_URL = (
    "https://download.qt.io/official_releases/QtForPython/pyside6/"
    "pyside6-6.12.1-6.12.1-cp310-abi3-android_aarch64.whl"
)
SHIBOKEN_WHEEL_URL = (
    "https://download.qt.io/official_releases/QtForPython/shiboken6/"
    "shiboken6-6.12.1-6.12.1-cp310-abi3-android_aarch64.whl"
)
CHAQUOPY_TARGET_URL = (
    "https://repo1.maven.org/maven2/com/chaquo/python/target/3.14.8-0/"
    "target-3.14.8-0-arm64-v8a.zip"
)
CHAQUOPY_STDLIB_URL = (
    "https://repo1.maven.org/maven2/com/chaquo/python/target/3.14.8-0/"
    "target-3.14.8-0-stdlib.zip"
)

ROOT_QT_LIBS = (
    "libQt6Core_arm64-v8a.so",
    "libQt6Gui_arm64-v8a.so",
    "libQt6Widgets_arm64-v8a.so",
    "libQt6Svg_arm64-v8a.so",
    "libQt6SvgWidgets_arm64-v8a.so",
    "libQt6PrintSupport_arm64-v8a.so",
    "libQt6Network_arm64-v8a.so",
    "libQt6OpenGL_arm64-v8a.so",
    "libQt6OpenGLWidgets_arm64-v8a.so",
)

QT_PLUGINS = (
    "PySide6/Qt/plugins/platforms/libplugins_platforms_qtforandroid_arm64-v8a.so",
    "PySide6/Qt/plugins/styles/libplugins_styles_qandroidstyle_arm64-v8a.so",
    "PySide6/Qt/plugins/iconengines/libplugins_iconengines_qsvgicon_arm64-v8a.so",
    "PySide6/Qt/plugins/imageformats/libplugins_imageformats_qjpeg_arm64-v8a.so",
    "PySide6/Qt/plugins/imageformats/libplugins_imageformats_qgif_arm64-v8a.so",
    "PySide6/Qt/plugins/imageformats/libplugins_imageformats_qsvg_arm64-v8a.so",
    "PySide6/Qt/plugins/imageformats/libplugins_imageformats_qwebp_arm64-v8a.so",
    "PySide6/Qt/plugins/tls/libplugins_tls_qcertonlybackend_arm64-v8a.so",
    "PySide6/Qt/plugins/networkinformation/libplugins_networkinformation_qandroidnetworkinformation_arm64-v8a.so",
)

QT_JARS = (
    "PySide6/jar/Qt6Android.jar",
    "PySide6/jar/Qt6AndroidBindings.jar",
    "PySide6/jar/Qt6AndroidNetwork.jar",
    "PySide6/jar/Qt6AndroidNetworkInformationBackend.jar",
)

PYSIDE_EXTENSION_MODULES = (
    ("shiboken6.Shiboken", "shiboken6/Shiboken.abi3.so"),
    ("PySide6.QtCore", "PySide6/QtCore.abi3.so"),
    ("PySide6.QtGui", "PySide6/QtGui.abi3.so"),
    ("PySide6.QtWidgets", "PySide6/QtWidgets.abi3.so"),
    ("PySide6.QtSvg", "PySide6/QtSvg.abi3.so"),
    ("PySide6.QtSvgWidgets", "PySide6/QtSvgWidgets.abi3.so"),
    ("PySide6.QtPrintSupport", "PySide6/QtPrintSupport.abi3.so"),
    ("PySide6.QtNetwork", "PySide6/QtNetwork.abi3.so"),
    ("PySide6.QtOpenGL", "PySide6/QtOpenGL.abi3.so"),
    ("PySide6.QtOpenGLWidgets", "PySide6/QtOpenGLWidgets.abi3.so"),
)

_ELF_SO_RE = re.compile(rb"lib[A-Za-z0-9_.+-]+\.so(?:\.[0-9]+)?")


@dataclass(frozen=True)
class HostSpec:
    """Host OS-specific SDK/NDK binary names and prebuilt host triplet."""

    name: str
    llvm_host: str
    exe_suffix: str
    apksigner_name: str
    gradle_name: str
    default_sdk_paths: tuple[Path, ...]
    default_gradle_paths: tuple[Path, ...]
    default_cache_dir: Path


@dataclass(frozen=True)
class AppSpec:
    """Application metadata for Android APK packaging."""

    project_root: Path
    package_name: str
    app_name: str
    lib_name: str
    activity_class: str
    package_dirs: tuple[str, ...]
    entry: str
    icon_path: Path | None
    manifest_path: Path | None
    extra_site_packages: tuple[str, ...] = ("fontTools",)
    android_wheels: tuple[str, ...] = ()
    version_name: str = "1.0.0"
    version_code: int = 1


def ensure_cached_file(cache_dir: Path, filename: str, url: str) -> Path:
    cache_dir.mkdir(parents=True, exist_ok=True)
    dest = cache_dir / filename
    if dest.is_file() and dest.stat().st_size > 10_000:
        return dest
    print(f"[cache] Downloading {filename} ...")
    tmp = dest.with_suffix(dest.suffix + ".part")
    urllib.request.urlretrieve(url, tmp)
    tmp.replace(dest)
    return dest


def scan_transitive_qt_libs(pyside_zf: zipfile.ZipFile, initial_libs: tuple[str, ...]) -> list[str]:
    available = {
        Path(entry).name: entry
        for entry in pyside_zf.namelist()
        if entry.startswith("PySide6/Qt/lib/") and entry.endswith(".so")
    }
    resolved: list[str] = []
    seen: set[str] = set()
    queue = list(initial_libs)
    while queue:
        name = queue.pop(0)
        if name in seen or name not in available:
            continue
        seen.add(name)
        resolved.append(name)
        blob = pyside_zf.read(available[name])
        for match in _ELF_SO_RE.findall(blob):
            dep = match.decode("ascii", errors="ignore")
            if dep in available and dep not in seen:
                queue.append(dep)
    return resolved


def strip_lib_prefix_suffix(filename: str) -> str:
    if filename.startswith("lib") and filename.endswith(".so"):
        return filename[3:-3]
    return filename


def generate_libs_xml(qt_lib_files: list[str], bundled_lib_files: list[str]) -> str:
    root = ET.Element("resources")

    def add_array(name: str, items: list[str]) -> None:
        arr = ET.SubElement(root, "array", {"name": name})
        for item in items:
            ET.SubElement(arr, "item").text = item

    def add_string(name: str, value: str) -> None:
        ET.SubElement(root, "string", {"name": name}).text = value

    add_array("qt_libs", [f"arm64-v8a;{strip_lib_prefix_suffix(n)}" for n in qt_lib_files])
    add_array(
        "bundled_libs", [f"arm64-v8a;{strip_lib_prefix_suffix(n)}" for n in bundled_lib_files]
    )
    load_local_libs = (
        "arm64-v8a;libplugins_platforms_qtforandroid_arm64-v8a.so:"
        "libplugins_styles_qandroidstyle_arm64-v8a.so"
    )
    add_array("load_local_libs", [load_local_libs])
    add_array("static_init_classes", [])
    add_string("use_local_qt_libs", "1")
    add_string("bundle_local_qt_libs", "1")
    add_string("system_libs_prefix", "")
    ET.indent(root, space="    ")
    return '<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def generate_splash_xml() -> str:
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<layer-list xmlns:android="http://schemas.android.com/apk/res/android">\n'
        '    <item android:drawable="@color/sw_splash_bg" />\n'
        '    <item android:width="84dp" android:height="84dp" android:gravity="center">\n'
        '        <bitmap android:gravity="fill" android:src="@mipmap/ic_launcher" />\n'
        '    </item>\n'
        '</layer-list>\n'
    )


def generate_splash_icon_xml() -> str:
    """Centered 96dp icon inside a transparent 288dp Android 12+ SplashScreen safe canvas."""
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<layer-list xmlns:android="http://schemas.android.com/apk/res/android">\n'
        '    <item android:width="288dp" android:height="288dp">\n'
        '        <shape android:shape="rectangle">\n'
        '            <solid android:color="@android:color/transparent" />\n'
        '        </shape>\n'
        '    </item>\n'
        '    <item android:width="96dp" android:height="96dp" android:gravity="center">\n'
        '        <bitmap android:gravity="fill" android:src="@mipmap/ic_launcher" />\n'
        '    </item>\n'
        '</layer-list>\n'
    )


def generate_colors_xml() -> str:
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<resources>\n'
        '    <color name="sw_splash_bg">#181A1F</color>\n'
        '</resources>\n'
    )


def generate_styles_xml() -> str:
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<resources>\n'
        '    <style name="Theme.PySideAndroid.Splash" '
        'parent="@android:style/Theme.DeviceDefault.NoActionBar">\n'
        '        <item name="android:windowBackground">@drawable/splash_background</item>\n'
        '        <item name="android:windowNoTitle">true</item>\n'
        '    </style>\n'
        '</resources>\n'
    )


def generate_styles_v31_xml() -> str:
    """Android 12+ (API 31+) system splash theme without white circular icon halo."""
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<resources>\n'
        '    <style name="Theme.PySideAndroid.Splash" '
        'parent="@android:style/Theme.DeviceDefault.NoActionBar">\n'
        '        <item name="android:windowBackground">@drawable/splash_background</item>\n'
        '        <item name="android:windowNoTitle">true</item>\n'
        '        <item name="android:windowSplashScreenBackground">@color/sw_splash_bg</item>\n'
        '        <item name="android:windowSplashScreenAnimatedIcon">@drawable/splash_icon</item>\n'
        '        <item name="android:windowSplashScreenIconBackgroundColor">@android:color/transparent</item>\n'
        '    </style>\n'
        '</resources>\n'
    )


def build_default_manifest(app: AppSpec) -> str:
    fqcn = f"{app.package_name}.{app.activity_class}"
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<manifest xmlns:android="http://schemas.android.com/apk/res/android"\n'
        '    android:installLocation="auto">\n\n'
        '    <uses-permission android:name="android.permission.INTERNET" />\n\n'
        '    <application\n'
        '        android:name="org.qtproject.qt.android.bindings.QtApplication"\n'
        f'        android:label="{app.app_name}"\n'
        '        android:icon="@mipmap/ic_launcher"\n'
        '        android:allowBackup="true"\n'
        '        android:supportsRtl="true">\n\n'
        '        <activity\n'
        f'            android:name="{fqcn}"\n'
        '            android:theme="@style/Theme.PySideAndroid.Splash"\n'
        f'            android:label="{app.app_name}"\n'
        '            android:configChanges="orientation|uiMode|screenLayout|screenSize|smallestScreenSize|layoutDirection|locale|fontScale|keyboard|keyboardHidden|navigation|mcc|mnc|density"\n'
        '            android:launchMode="singleTask"\n'
        '            android:windowSoftInputMode="adjustResize"\n'
        '            android:exported="true">\n'
        '            <intent-filter>\n'
        '                <action android:name="android.intent.action.MAIN" />\n'
        '                <category android:name="android.intent.category.LAUNCHER" />\n'
        '            </intent-filter>\n'
        f'            <meta-data android:name="android.app.lib_name" android:value="{app.lib_name}" />\n'
        '            <meta-data android:name="android.app.extract_android_style" android:value="none" />\n'
        '            <meta-data android:name="android.app.background_running" android:value="false" />\n'
        '        </activity>\n'
        '    </application>\n'
        '</manifest>\n'
    )


def adapt_manifest(app: AppSpec) -> str:
    if app.manifest_path is None or not app.manifest_path.is_file():
        return build_default_manifest(app)
    text = app.manifest_path.read_text(encoding="utf-8")
    # Strip deprecated AGP 9 manifest attributes/elements
    text = re.sub(r'\s+package="[^"]*"', "", text)
    text = re.sub(r"<uses-sdk\b[^>]*/>\s*", "", text)
    fqcn = f"{app.package_name}.{app.activity_class}"
    text = text.replace(
        'android:name="org.qtproject.qt.android.bindings.QtActivity"',
        f'android:name="{fqcn}"',
    )
    if 'android:theme="' not in text.split("<activity", 1)[-1].split(">", 1)[0]:
        text = re.sub(
            r"(<activity\b[^>]*)(>)",
            r'\1\n            android:theme="@style/Theme.PySideAndroid.Splash"\2',
            text,
            count=1,
        )
    # Replace custom launch theme reference if it isn't defined locally
    text = re.sub(
        r'android:theme="@style/[A-Za-z0-9_]*LaunchTheme"',
        'android:theme="@style/Theme.PySideAndroid.Splash"',
        text,
    )
    if 'android:name="android.app.lib_name"' not in text:
        meta_block = (
            f'            <meta-data android:name="android.app.lib_name" android:value="{app.lib_name}" />\n'
            '            <meta-data android:name="android.app.extract_android_style" android:value="none" />\n'
            '            <meta-data android:name="android.app.background_running" android:value="false" />\n'
            "        </activity>"
        )
        text = re.sub(r"\s*</activity>", "\n" + meta_block, text, count=1)
    return text


def find_sdk_root(host: HostSpec, explicit: str | None = None) -> Path:
    candidates = [
        explicit,
        os.environ.get("ANDROID_HOME"),
        os.environ.get("ANDROID_SDK_ROOT"),
        *(str(p) for p in host.default_sdk_paths),
    ]
    for cand in candidates:
        if cand and Path(cand).is_dir():
            return Path(cand)
    raise FileNotFoundError("Android SDK not found; set ANDROID_HOME or pass --sdk.")


def find_ndk_dir(sdk_root: Path, preferred: str | None = None) -> Path:
    ndk_base = sdk_root / "ndk"
    if preferred and (ndk_base / preferred).is_dir():
        return ndk_base / preferred
    if ndk_base.is_dir():
        dirs = sorted((d for d in ndk_base.iterdir() if d.is_dir()), reverse=True)
        if dirs:
            return dirs[0]
    raise FileNotFoundError(f"Android NDK not found under {ndk_base}")


def find_jdk_home(host: HostSpec) -> Path:
    java_exe = "java" + host.exe_suffix
    env_home = os.environ.get("JAVA_HOME")
    if env_home and (Path(env_home) / "bin" / java_exe).is_file():
        return Path(env_home)
    java_bin = shutil.which("java")
    if java_bin:
        return Path(java_bin).resolve().parent.parent
    raise FileNotFoundError("JDK 17+ not found; set JAVA_HOME.")


def find_cmake_and_ninja(host: HostSpec, sdk_root: Path) -> tuple[Path, Path]:
    cm_name = "cmake" + host.exe_suffix
    nj_name = "ninja" + host.exe_suffix
    cmake_root = sdk_root / "cmake"
    if cmake_root.is_dir():
        for ver in sorted((d for d in cmake_root.iterdir() if d.is_dir()), reverse=True):
            cm = ver / "bin" / cm_name
            nj = ver / "bin" / nj_name
            if cm.is_file() and nj.is_file():
                return cm, nj
    cm_w, nj_w = shutil.which("cmake"), shutil.which("ninja")
    if cm_w and nj_w:
        return Path(cm_w), Path(nj_w)
    raise FileNotFoundError(f"CMake/Ninja not found under {cmake_root} or PATH")


def find_gradle(host: HostSpec) -> Path:
    for cand in host.default_gradle_paths:
        if cand.is_file():
            return cand
    found = shutil.which(host.gradle_name) or shutil.which("gradle")
    if found:
        return Path(found)
    raise FileNotFoundError(f"{host.gradle_name} not found on PATH.")


def find_build_tools(host: HostSpec, sdk_root: Path) -> Path:
    bt_dir = sdk_root / "build-tools"
    zipalign_name = "zipalign" + host.exe_suffix
    if bt_dir.is_dir():
        for ver in sorted((d for d in bt_dir.iterdir() if d.is_dir()), reverse=True):
            if (ver / zipalign_name).is_file() and (ver / host.apksigner_name).is_file():
                return ver
    raise FileNotFoundError(f"build-tools with {zipalign_name} missing in {bt_dir}")


def package_app_zip(app: AppSpec, dest_zip: Path) -> None:
    dest_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for pkg_rel in app.package_dirs:
            pkg_dir = app.project_root / pkg_rel
            for path in sorted(pkg_dir.rglob("*")):
                if not path.is_file():
                    continue
                rel = path.relative_to(app.project_root)
                if "__pycache__" in rel.parts or path.suffix in {".pyc", ".pyo"}:
                    continue
                zf.write(path, rel.as_posix())


def stage_android_wheels(
    wheels: tuple[str, ...],
    cache_dir: Path,
    jni_libs: Path,
    ext_manifest: dict[str, str],
) -> tuple[list[tuple[str, bytes]], list[str]]:
    """Stage PEP 738 Android cp314 arm64 wheels (pure .py, C extensions, and *.libs/*.so)."""
    pure_files: list[tuple[str, bytes]] = []
    preload_libs: list[str] = []
    for spec in wheels:
        if spec.startswith(("http://", "https://")):
            fname = spec.rsplit("/", 1)[-1]
            whl_path = ensure_cached_file(cache_dir, fname, spec)
        else:
            whl_path = Path(spec).resolve()
        with zipfile.ZipFile(whl_path) as wzf:
            for arc in sorted(wzf.namelist()):
                if arc.endswith("/"):
                    continue
                parts = Path(arc).parts
                if not parts:
                    continue
                top = parts[0]
                if top.endswith((".dist-info", ".data")):
                    continue
                if "tests" in parts or "testing" in parts and arc.endswith(".so"):
                    continue
                if top.endswith(".libs") and (arc.endswith(".so") or ".so." in Path(arc).name):
                    libname = Path(arc).name
                    (jni_libs / libname).write_bytes(wzf.read(arc))
                    if libname not in preload_libs:
                        preload_libs.append(libname)
                    continue
                if arc.endswith(".so"):
                    base = Path(arc).name
                    if "_tests." in base:
                        continue
                    mod_leaf = base.split(".", 1)[0]
                    dotted = ".".join((*parts[:-1], mod_leaf))
                    renamed = f"libpyext_{dotted.replace('.', '_')}.so"
                    (jni_libs / renamed).write_bytes(wzf.read(arc))
                    ext_manifest[dotted] = renamed
                    continue
                if "__pycache__" in parts or arc.endswith((".pyc", ".pyo", ".a", ".h", ".hpp")):
                    continue
                pure_files.append((arc, wzf.read(arc)))
    # Ensure libc++_shared-* loads before BLAS/OpenBLAS helper libs
    preload_libs.sort(key=lambda n: (0 if "c++_shared" in n else 1, n))
    return pure_files, preload_libs


def package_pyside_py_zip(
    shiboken_zf: zipfile.ZipFile,
    pyside_zf: zipfile.ZipFile,
    dest_zip: Path,
    extra_dirs: tuple[str, ...],
    site_packages_dir: Path | None = None,
    wheel_pure_files: list[tuple[str, bytes]] | None = None,
) -> None:
    dest_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for arc in sorted(shiboken_zf.namelist()):
            if arc.startswith("shiboken6/") and arc.endswith((".py", ".pyi")):
                zf.writestr(arc, shiboken_zf.read(arc))
        for arc in sorted(pyside_zf.namelist()):
            if arc.startswith("PySide6/") and arc.endswith(".py"):
                zf.writestr(arc, pyside_zf.read(arc))
        if site_packages_dir is not None:
            for extra in extra_dirs:
                extra_dir = site_packages_dir / extra
                extra_file = site_packages_dir / f"{extra}.py"
                if extra_dir.is_dir():
                    for path in sorted(extra_dir.rglob("*")):
                        if not path.is_file():
                            continue
                        rel = path.relative_to(site_packages_dir)
                        if "__pycache__" in rel.parts or "tests" in rel.parts or path.suffix in {".pyc", ".pyo", ".pyd", ".so"}:
                            continue
                        zf.write(path, rel.as_posix())
                elif extra_file.is_file():
                    zf.write(extra_file, extra_file.name)
        for arc, blob in wheel_pure_files or ():
            zf.writestr(arc, blob)


def build_apk(
    *,
    kit_root: Path,
    host: HostSpec,
    app: AppSpec,
    cache_dir: Path,
    sdk_root: Path,
    ndk_dir: Path,
    out_apk: Path,
    build_dir: Path | None = None,
    keystore: Path | None = None,
    ks_alias: str = "androiddebugkey",
    ks_pass_env: str = "",
    key_pass_env: str = "",
    build_aab: bool = False,
    install_adb: bool = False,
    launch: bool = False,
) -> Path:
    jdk_home = find_jdk_home(host)
    cmake_exe, ninja_exe = find_cmake_and_ninja(host, sdk_root)
    gradle_cmd = find_gradle(host)
    build_tools = find_build_tools(host, sdk_root)

    pyside_whl = ensure_cached_file(
        cache_dir, "pyside6-6.12.1-6.12.1-cp310-abi3-android_aarch64.whl", PYSIDE_WHEEL_URL
    )
    shiboken_whl = ensure_cached_file(
        cache_dir, "shiboken6-6.12.1-6.12.1-cp310-abi3-android_aarch64.whl", SHIBOKEN_WHEEL_URL
    )
    chaquopy_arm64 = ensure_cached_file(
        cache_dir, "target-3.14.8-0-arm64-v8a.zip", CHAQUOPY_TARGET_URL
    )
    chaquopy_stdlib = ensure_cached_file(
        cache_dir, "target-3.14.8-0-stdlib.zip", CHAQUOPY_STDLIB_URL
    )

    work_dir = build_dir.resolve() if build_dir is not None else app.project_root / "build" / "pyside_android_native"
    py_stage = work_dir / "py_stage"
    gradle_dir = work_dir / "gradle_project"
    app_dir = gradle_dir / "app"
    main_dir = app_dir / "src" / "main"
    jni_libs = main_dir / "jniLibs" / "arm64-v8a"
    assets_dir = main_dir / "assets"
    libs_jar_dir = app_dir / "libs"
    pkg_rel = Path(*app.package_name.split("."))
    java_dir = main_dir / "java" / pkg_rel
    res_drawable = main_dir / "res" / "drawable"
    res_values = main_dir / "res" / "values"
    res_values_v31 = main_dir / "res" / "values-v31"
    res_mipmap = main_dir / "res" / "mipmap-xxxhdpi"

    for d in (py_stage, jni_libs, assets_dir, libs_jar_dir, java_dir, res_drawable, res_values, res_values_v31, res_mipmap):
        d.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(chaquopy_arm64) as czf:
        for member in czf.namelist():
            if member.startswith(("include/", "jniLibs/arm64-v8a/")):
                czf.extract(member, py_stage)
        py_inc = py_stage / "include" / "python3.14"
        py_lib = py_stage / "jniLibs" / "arm64-v8a" / "libpython3.14.so"
        for src_so in (py_stage / "jniLibs" / "arm64-v8a").glob("*.so"):
            shutil.copy2(src_so, jni_libs / src_so.name)
        ext_manifest: dict[str, str] = {}
        for member in sorted(czf.namelist()):
            if member.startswith("lib-dynload/arm64-v8a/") and member.endswith(".so"):
                mod_name = Path(member).name.split(".", 1)[0]
                renamed = f"libpydyn_{mod_name}.so"
                (jni_libs / renamed).write_bytes(czf.read(member))
                ext_manifest[mod_name] = renamed

    libcpp = (
        ndk_dir / "toolchains" / "llvm" / "prebuilt" / host.llvm_host
        / "sysroot" / "usr" / "lib" / "aarch64-linux-android" / "libc++_shared.so"
    )
    shutil.copy2(libcpp, jni_libs / "libc++_shared.so")

    with zipfile.ZipFile(shiboken_whl) as szf, zipfile.ZipFile(pyside_whl) as pzf:
        shutil.copy2(szf.extract("shiboken6/libshiboken6.abi3.so", py_stage), jni_libs / "libshiboken6.abi3.so")
        shutil.copy2(pzf.extract("PySide6/libpyside6.abi3.so", py_stage), jni_libs / "libpyside6.abi3.so")
        qt_lib_files = scan_transitive_qt_libs(pzf, ROOT_QT_LIBS)
        core_qt = ("libQt6Core_arm64-v8a.so", "libQt6Gui_arm64-v8a.so", "libQt6Widgets_arm64-v8a.so")
        ordered_qt = ["libc++_shared.so"] + [x for x in core_qt if x in qt_lib_files] + [x for x in qt_lib_files if x not in core_qt]
        for libname in qt_lib_files:
            (jni_libs / libname).write_bytes(pzf.read(f"PySide6/Qt/lib/{libname}"))
        for plugin_arc in QT_PLUGINS:
            if plugin_arc in pzf.namelist():
                (jni_libs / Path(plugin_arc).name).write_bytes(pzf.read(plugin_arc))
        for jar_arc in QT_JARS:
            if jar_arc in pzf.namelist():
                (libs_jar_dir / Path(jar_arc).name).write_bytes(pzf.read(jar_arc))
        for mod_name, arc in PYSIDE_EXTENSION_MODULES:
            zf = szf if arc.startswith("shiboken6/") else pzf
            renamed = f"libpyext_{mod_name.replace('.', '_')}.so"
            (jni_libs / renamed).write_bytes(zf.read(arc))
            ext_manifest[mod_name] = renamed
        wheel_pure_files, wheel_preload_libs = stage_android_wheels(
            app.android_wheels, cache_dir, jni_libs, ext_manifest
        )
        import sysconfig

        site_pkg = Path(sysconfig.get_paths()["purelib"])
        package_pyside_py_zip(
            szf,
            pzf,
            assets_dir / "pyside_py.zip",
            app.extra_site_packages,
            site_packages_dir=site_pkg,
            wheel_pure_files=wheel_pure_files,
        )

    jni_src = kit_root / "common" / "jni"
    cmake_build = work_dir / "cmake_arm64"
    cache_file = cmake_build / "CMakeCache.txt"
    if cache_file.is_file():
        cache_txt = cache_file.read_text(encoding="utf-8", errors="ignore")
        if ndk_dir.as_posix() not in cache_txt and str(ndk_dir) not in cache_txt:
            shutil.rmtree(cmake_build, ignore_errors=True)
    cmake_build.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            str(cmake_exe), "-G", "Ninja",
            f"-DCMAKE_MAKE_PROGRAM={ninja_exe}",
            f"-DCMAKE_TOOLCHAIN_FILE={ndk_dir / 'build' / 'cmake' / 'android.toolchain.cmake'}",
            "-DANDROID_ABI=arm64-v8a", "-DANDROID_PLATFORM=android-26", "-DANDROID_STL=c++_shared",
            "-DCMAKE_BUILD_TYPE=Release",
            f"-DAPP_LIB_NAME={app.lib_name}",
            f"-DPYTHON_INCLUDE_DIR={py_inc}",
            f"-DPYTHON_LIBRARY={py_lib}",
            "-S", str(jni_src), "-B", str(cmake_build),
        ],
        check=True,
    )
    subprocess.run([str(cmake_exe), "--build", str(cmake_build), "--config", "Release"], check=True)
    out_so = cmake_build / f"lib{app.lib_name}_arm64-v8a.so"
    shutil.copy2(out_so, jni_libs / out_so.name)

    shutil.copy2(chaquopy_stdlib, assets_dir / "python_stdlib.zip")
    package_app_zip(app, assets_dir / "app_code.zip")
    shutil.copy2(kit_root / "common" / "templates" / "bootstrap_android.py.tmpl", assets_dir / "bootstrap_android.py")
    (assets_dir / "ext_manifest.json").write_text(json.dumps(ext_manifest, indent=2, sort_keys=True), encoding="utf-8")
    (assets_dir / "app_meta.json").write_text(
        json.dumps(
            {"app_name": app.app_name, "entry": app.entry, "preload_libs": wheel_preload_libs},
            indent=2,
        ),
        encoding="utf-8",
    )
    stamp = hashlib.sha256(
        (assets_dir / "app_code.zip").read_bytes()
        + (assets_dir / "pyside_py.zip").read_bytes()
        + (assets_dir / "python_stdlib.zip").read_bytes()
        + (assets_dir / "bootstrap_android.py").read_bytes()
        + (assets_dir / "ext_manifest.json").read_bytes()
        + (assets_dir / "app_meta.json").read_bytes()
    ).hexdigest()[:16]
    (assets_dir / "build_stamp.txt").write_text(stamp + "\n", encoding="utf-8")

    bundled_libs = [
        "libsqlite3_python.so", "libcrypto_python.so", "libssl_python.so",
        "libpython3.14.so", "libpython3.so", "libshiboken6.abi3.so", "libpyside6.abi3.so",
    ]
    (res_values / "libs.xml").write_text(generate_libs_xml(ordered_qt, bundled_libs), encoding="utf-8")
    (res_values / "colors.xml").write_text(generate_colors_xml(), encoding="utf-8")
    (res_drawable / "splash_background.xml").write_text(generate_splash_xml(), encoding="utf-8")
    (res_drawable / "splash_icon.xml").write_text(generate_splash_icon_xml(), encoding="utf-8")
    (res_values / "styles.xml").write_text(generate_styles_xml(), encoding="utf-8")
    (res_values_v31 / "styles.xml").write_text(generate_styles_v31_xml(), encoding="utf-8")
    (main_dir / "AndroidManifest.xml").write_text(adapt_manifest(app), encoding="utf-8")

    act_tmpl = (kit_root / "common" / "templates" / "BootstrapActivity.java.tmpl").read_text(encoding="utf-8")
    act_java = (
        act_tmpl.replace("@PACKAGE_NAME@", app.package_name)
        .replace("@ACTIVITY_CLASS@", app.activity_class)
        .replace("@APP_NAME@", app.app_name)
    )
    (java_dir / f"{app.activity_class}.java").write_text(act_java, encoding="utf-8")
    if app.icon_path is not None and app.icon_path.is_file():
        shutil.copy2(app.icon_path, res_mipmap / "ic_launcher.png")

    (gradle_dir / "settings.gradle").write_text(
        f"pluginManagement {{ repositories {{ google(); mavenCentral(); gradlePluginPortal() }} }}\n"
        f"dependencyResolutionManagement {{ repositoriesMode.set(RepositoriesMode.PREFER_PROJECT); "
        f"repositories {{ google(); mavenCentral() }} }}\nrootProject.name = '{app.app_name}'\ninclude ':app'\n",
        encoding="utf-8",
    )
    (gradle_dir / "build.gradle").write_text("plugins {\n    id 'com.android.application' version '9.5.3' apply false\n}\n", encoding="utf-8")
    (gradle_dir / "gradle.properties").write_text("org.gradle.jvmargs=-Xmx2048m\nandroid.nonTransitiveRClass=true\n", encoding="utf-8")
    sdk_prop = str(sdk_root).replace("\\", "\\\\")
    (gradle_dir / "local.properties").write_text(f"sdk.dir={sdk_prop}\n", encoding="utf-8")
    (app_dir / "build.gradle").write_text(
        f"plugins {{ id 'com.android.application' }}\nandroid {{\n"
        f"  namespace = '{app.package_name}'\n"
        f"  compileSdk = 36\n"
        f"  buildToolsVersion = '{build_tools.name}'\n"
        f"  ndkVersion = '{ndk_dir.name}'\n"
        f"  enableKotlin = false\n"
        f"  defaultConfig {{ applicationId = '{app.package_name}'; minSdk = 26; targetSdk = 36; versionCode = {app.version_code}; versionName = '{app.version_name}'; ndk {{ abiFilters.addAll(['arm64-v8a']) }} }}\n"
        "  compileOptions { sourceCompatibility = JavaVersion.VERSION_17; targetCompatibility = JavaVersion.VERSION_17 }\n"
        "  packaging { jniLibs { useLegacyPackaging = true } }\n"
        "  androidResources { noCompress.addAll(['zip']) }\n"
        "  buildTypes { debug { minifyEnabled = false }; release { minifyEnabled = false } }\n}\n"
        "dependencies { implementation fileTree(dir: 'libs', include: ['*.jar']) }\n",
        encoding="utf-8",
    )

    is_release = keystore is not None
    genv = os.environ.copy()
    genv["JAVA_HOME"] = str(jdk_home)
    genv["ANDROID_HOME"] = str(sdk_root)
    genv["ANDROID_SDK_ROOT"] = str(sdk_root)
    genv["ANDROID_NDK_HOME"] = str(ndk_dir)

    if is_release:
        assert keystore is not None
        if not keystore.is_file():
            raise FileNotFoundError(f"Release keystore not found: {keystore}")
        ks_pass = os.environ.get(ks_pass_env, "") if ks_pass_env else ""
        key_pass = os.environ.get(key_pass_env, ks_pass) if key_pass_env else ks_pass
        if not ks_pass:
            raise ValueError(
                "Release signing requires --ks-pass-env pointing to a non-empty environment variable."
            )
        ks = keystore
        alias = ks_alias
    else:
        ks = Path.home() / ".android" / "debug.keystore"
        ks_pass = "android"
        key_pass = "android"
        alias = "androiddebugkey"
        if not ks.is_file():
            ks.parent.mkdir(parents=True, exist_ok=True)
            keytool = jdk_home / "bin" / ("keytool" + host.exe_suffix)
            subprocess.run(
                [
                    str(keytool), "-genkeypair", "-v", "-keystore", str(ks), "-storepass", "android",
                    "-alias", "androiddebugkey", "-keypass", "android", "-keyalg", "RSA", "-keysize", "2048",
                    "-validity", "10000", "-dname", "CN=Android Debug,O=Android,C=US",
                ],
                check=True,
            )

    out_apk.parent.mkdir(parents=True, exist_ok=True)
    if build_aab:
        gradle_task = "bundleRelease" if is_release else "bundleDebug"
        subprocess.run([str(gradle_cmd), gradle_task, "--no-daemon"], env=genv, cwd=gradle_dir, check=True)
        variant = "release" if is_release else "debug"
        raw_aab = app_dir / "build" / "outputs" / "bundle" / variant / f"app-{variant}.aab"
        shutil.copy2(raw_aab, out_apk)
        jarsigner = jdk_home / "bin" / ("jarsigner" + host.exe_suffix)
        subprocess.run(
            [
                str(jarsigner), "-sigalg", "SHA256withRSA", "-digestalg", "SHA-256",
                "-keystore", str(ks), "-storepass", ks_pass, "-keypass", key_pass,
                str(out_apk), alias,
            ],
            env=genv,
            check=True,
        )
        print(f"[AAB READY] {out_apk} ({out_apk.stat().st_size / (1024 * 1024):.1f} MB)")
        return out_apk

    gradle_task = "assembleRelease" if is_release else "assembleDebug"
    subprocess.run([str(gradle_cmd), gradle_task, "--no-daemon"], env=genv, cwd=gradle_dir, check=True)
    raw_apk = (
        app_dir / "build" / "outputs" / "apk" / "release" / "app-release-unsigned.apk"
        if is_release
        else app_dir / "build" / "outputs" / "apk" / "debug" / "app-debug.apk"
    )
    aligned_tmp = out_apk.with_suffix(".aligned.apk")
    subprocess.run([str(build_tools / ("zipalign" + host.exe_suffix)), "-f", "-P", "16", "4", str(raw_apk), str(aligned_tmp)], check=True)
    sign_cmd = [
        str(build_tools / host.apksigner_name), "sign", "--ks", str(ks),
        "--ks-key-alias", alias,
        "--ks-pass", f"pass:{ks_pass}", "--key-pass", f"pass:{key_pass}",
        "--out", str(out_apk), str(aligned_tmp),
    ]
    subprocess.run(sign_cmd, env=genv, check=True)
    aligned_tmp.unlink(missing_ok=True)
    print(f"[APK READY] {out_apk} ({out_apk.stat().st_size / (1024 * 1024):.1f} MB)")

    if install_adb:
        adb = sdk_root / "platform-tools" / ("adb" + host.exe_suffix)
        subprocess.run([str(adb), "install", "-r", str(out_apk)], check=True)
        if launch:
            subprocess.run([str(adb), "shell", "am", "force-stop", app.package_name], check=False)
            subprocess.run(
                [str(adb), "shell", "am", "start", "-n", f"{app.package_name}/{app.package_name}.{app.activity_class}"],
                check=True,
            )
    return out_apk


def cli_main(host: HostSpec, argv: list[str] | None = None) -> int:
    kit_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=f"Build PySide6 Android APK natively on {host.name}.")
    parser.add_argument("--project-root", required=True, help="Target Python application root directory")
    parser.add_argument("--package-name", required=True, help="Android applicationId (e.g. org.example.app)")
    parser.add_argument("--app-name", required=True, help="Human-readable application label")
    parser.add_argument("--lib-name", default=None, help="Native shared library base name (default: last segment)")
    parser.add_argument("--activity-class", default="MainPySideActivity", help="Java activity class name")
    parser.add_argument("--package-dir", action="append", dest="package_dirs", required=True, help="Python source dir under project root")
    parser.add_argument("--extra-site-package", action="append", dest="extra_site_packages", default=None, help="Pure-Python site-package to bundle from active venv")
    parser.add_argument("--android-wheel", action="append", dest="android_wheels", default=[], help="PEP 738 cp314 arm64-v8a Android wheel URL or local path")
    parser.add_argument("--entry", required=True, help="Python entrypoint module:callable (e.g. myapp.__main__:main)")
    parser.add_argument("--icon", default=None, help="PNG launcher icon path relative to project root or absolute")
    parser.add_argument("--manifest", default=None, help="Optional custom AndroidManifest.xml path")
    parser.add_argument("--version", default="1.0.0", help="App versionName (default: 1.0.0)")
    parser.add_argument("--version-code", type=int, default=1_000_000, help="Android versionCode")
    parser.add_argument("--abi", default="arm64-v8a", help="Target ABI tag (default: arm64-v8a)")
    parser.add_argument("--sdk", default=None, help="Android SDK path")
    parser.add_argument("--ndk", default=None, help="Android NDK version folder")
    parser.add_argument("--cache-dir", default=str(host.default_cache_dir), help="Download cache directory")
    parser.add_argument("--build-dir", default=None, help="Intermediate Gradle/CMake work directory")
    parser.add_argument("--keystore", default=None, help="Release keystore path (.jks / .keystore)")
    parser.add_argument("--ks-alias", default="release", help="Release key alias inside --keystore")
    parser.add_argument("--ks-pass-env", default="", help="Env var name holding keystore password")
    parser.add_argument("--key-pass-env", default="", help="Env var name holding key password (defaults to --ks-pass-env)")
    parser.add_argument("--aab", action="store_true", help="Build a Play Store Android App Bundle (.aab) instead of .apk")
    parser.add_argument("--out", default=None, help="Output APK or AAB path")
    parser.add_argument("--install", action="store_true", help="Install APK via adb")
    parser.add_argument("--launch", action="store_true", help="Launch activity via adb after install")
    args = parser.parse_args(argv)

    proj = Path(args.project_root).resolve()
    lib_name = args.lib_name or args.package_name.rsplit(".", 1)[-1]
    icon_p = (proj / args.icon) if args.icon and not Path(args.icon).is_absolute() else (Path(args.icon) if args.icon else None)
    manifest_p = (proj / args.manifest) if args.manifest and not Path(args.manifest).is_absolute() else (Path(args.manifest) if args.manifest else None)
    suffix = "aab" if args.aab else "apk"
    build_tag = "release" if args.keystore else "debug"
    out_apk = Path(args.out) if args.out else proj / "dist" / f"{args.app_name}-{args.version}-android-{args.abi}-{build_tag}.{suffix}"

    sdk_root = find_sdk_root(host, args.sdk)
    ndk_dir = find_ndk_dir(sdk_root, args.ndk)
    extra_pkgs = tuple(args.extra_site_packages) if args.extra_site_packages is not None else ("fontTools",)
    app = AppSpec(
        project_root=proj,
        package_name=args.package_name,
        app_name=args.app_name,
        lib_name=lib_name,
        activity_class=args.activity_class,
        package_dirs=tuple(args.package_dirs),
        entry=args.entry,
        icon_path=icon_p,
        manifest_path=manifest_p,
        extra_site_packages=extra_pkgs,
        android_wheels=tuple(args.android_wheels or ()),
        version_name=args.version,
        version_code=args.version_code,
    )
    build_apk(
        kit_root=kit_root,
        host=host,
        app=app,
        cache_dir=Path(args.cache_dir),
        sdk_root=sdk_root,
        ndk_dir=ndk_dir,
        out_apk=out_apk,
        build_dir=Path(args.build_dir) if args.build_dir else None,
        keystore=Path(args.keystore).resolve() if args.keystore else None,
        ks_alias=args.ks_alias,
        ks_pass_env=args.ks_pass_env,
        key_pass_env=args.key_pass_env,
        build_aab=args.aab,
        install_adb=args.install,
        launch=args.launch,
    )
    return 0
