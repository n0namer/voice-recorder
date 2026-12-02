#!/usr/bin/env python3
"""Portable Stargrad Voice workstation/device setup assistant.

Safe by default: diagnostics, tests and build are read-only with respect to phones.
Installation uses adb install -r only; it never uninstalls or clears application data.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Optional

PACKAGE = "com.stargrad.voice"
APP_NAME = "Stargrad Voice"
ROOT = Path(__file__).resolve().parents[1]
APK_REL = Path("app/build/outputs/apk/debug/app-debug.apk")
REPORT_DIR = ROOT / "reports" / "device-setup"


def say(message: str = "") -> None:
    print(message, flush=True)


def ask(prompt: str) -> str:
    """Read operator input; treat closed/non-interactive stdin as an explicit safe abort."""
    try:
        return input(prompt)
    except EOFError:
        say("Ввод недоступен. Шаг не подтверждён; безопасно останавливаюсь.")
        return "q"


def run(args: list[str], *, cwd: Optional[Path] = None, env=None,
        timeout: Optional[int] = 1800, check: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(
        args, cwd=str(cwd or ROOT), env=env, text=True, encoding="utf-8",
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        timeout=timeout, errors="replace", check=check
    )


def command_exists(name: str) -> Optional[str]:
    return shutil.which(name)


def find_sdk() -> Optional[Path]:
    configured = os.environ.get("ANDROID_SDK_ROOT") or os.environ.get("ANDROID_HOME")
    if configured and Path(configured).is_dir():
        return Path(configured)
    local = ROOT / "local.properties"
    if local.is_file():
        for line in local.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("sdk.dir="):
                value = line.split("=", 1)[1].strip().replace("\\", "\\\\").replace("\\\\:", ":")
                candidate = Path(value)
                if candidate.is_dir():
                    return candidate
    if os.name == "nt":
        candidate = Path(os.environ.get("LOCALAPPDATA", "")) / "Android" / "Sdk"
        if candidate.is_dir():
            return candidate
    return None


def find_adb() -> Optional[str]:
    found = command_exists("adb")
    if found:
        return found
    sdk = find_sdk()
    if sdk:
        candidate = sdk / "platform-tools" / ("adb.exe" if os.name == "nt" else "adb")
        if candidate.is_file():
            return str(candidate)
    if os.name == "nt" and Path("C:/adb/adb.exe").is_file():
        return "C:/adb/adb.exe"
    return None


def short_windows_path(path: Path) -> Optional[Path]:
    if os.name != "nt":
        return path
    try:
        import ctypes
        get_short = ctypes.windll.kernel32.GetShortPathNameW
        get_short.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint]
        get_short.restype = ctypes.c_uint
        buf = ctypes.create_unicode_buffer(32768)
        size = get_short(str(path), buf, len(buf))
        if size and size < len(buf):
            candidate = Path(buf.value)
            if candidate.exists() and str(candidate).isascii():
                return candidate
    except Exception:
        pass
    return None


def make_junction(link: Path, target: Path) -> bool:
    """Create an ASCII Windows junction without touching the target."""
    if os.name != "nt":
        return False
    if link.exists():
        try:
            resolved = link.resolve()
            if resolved == target.resolve():
                return True
        except Exception:
            pass
        return False
    link.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        ["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(target)],
        text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        errors="replace"
    )
    return result.returncode == 0 and link.exists()


def gradle_safe_paths() -> tuple[Path, Path]:
    """Return (project path, GRADLE_USER_HOME) with ASCII paths on Windows.

    Gradle 8.14.3's Windows test-worker @argfile can fail to load
    GradleWorkerMain when generated classpath paths contain non-ASCII profile
    names. ASCII junctions avoid that launcher/argfile encoding failure.
    """
    if os.name != "nt":
        return ROOT, Path(os.environ.get("GRADLE_USER_HOME", Path.home() / ".gradle"))

    project = ROOT
    gradle_home = Path(os.environ.get("GRADLE_USER_HOME", Path.home() / ".gradle"))
    base = Path(os.environ.get("PUBLIC", r"C:\Users\Public")) / "StargradVoice"
    suffix = hashlib.sha1(str(ROOT).encode("utf-8")).hexdigest()[:8]
    if not str(project).isascii():
        alias = base / "worktrees" / suffix
        if make_junction(alias, ROOT):
            project = alias
        else:
            project = short_windows_path(ROOT) or ROOT
    if not str(gradle_home).isascii():
        alias = base / "gradle-homes" / suffix
        if gradle_home.exists() and make_junction(alias, gradle_home):
            gradle_home = alias
        elif not gradle_home.exists():
            alias.mkdir(parents=True, exist_ok=True)
            gradle_home = alias
        else:
            gradle_home = short_windows_path(gradle_home) or gradle_home
    if not str(project).isascii() or not str(gradle_home).isascii():
        raise RuntimeError(
            "Gradle на Windows не может безопасно запустить test worker из пути с кириллицей. "
            "Не удалось создать ASCII junction. Переместите checkout в каталог без кириллицы "
            "или создайте junction с правами текущего пользователя."
        )
    return project, gradle_home


def gradle_env() -> tuple[dict, Path]:
    project, home = gradle_safe_paths()
    env = os.environ.copy()
    env["GRADLE_USER_HOME"] = str(home)
    env.setdefault("JAVA_TOOL_OPTIONS", "-Dfile.encoding=UTF-8")
    return env, project


def gradle_command(project: Path) -> list[str]:
    if os.name == "nt":
        wrapper = project / "gradlew.bat"
        return [str(wrapper)]
    wrapper = project / "gradlew"
    return ["bash", str(wrapper)]


def gradle(task: str) -> tuple[int, str]:
    env, project = gradle_env()
    args = gradle_command(project) + [
        task, "--daemon", "--max-workers=1", "--no-watch-fs",
        "--console=plain"
    ]
    say(f"\n> {' '.join(args)}")
    chunks: list[str] = []
    process = subprocess.Popen(
        args, cwd=str(project), env=env, text=True, encoding="utf-8",
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, errors="replace",
        bufsize=1
    )
    assert process.stdout is not None
    for line in process.stdout:
        chunks.append(line)
        print(line, end="", flush=True)
    code = process.wait()
    return code, "".join(chunks)


def report_path(serial: str = "workstation") -> Path:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    safe_serial = re.sub(r"[^A-Za-z0-9_.-]+", "_", serial)
    return REPORT_DIR / f"{stamp}-{safe_serial}.json"


def adb_devices(adb: str) -> list[tuple[str, str, str]]:
    result = run([adb, "devices", "-l"], timeout=30)
    devices = []
    for line in result.stdout.splitlines()[1:]:
        line = line.strip()
        if not line or line.startswith("*"):
            continue
        parts = line.split()
        if len(parts) >= 2:
            devices.append((parts[0], parts[1], " ".join(parts[2:])))
    return devices


def adb_call(adb: str, serial: str, *args: str, timeout: int = 30) -> str:
    result = run([adb, "-s", serial, *args], timeout=timeout)
    if result.returncode != 0:
        return f"[exit {result.returncode}] {result.stdout.strip()}"
    return result.stdout.strip()


def getprop(adb: str, serial: str, key: str) -> str:
    return adb_call(adb, serial, "shell", "getprop", key)


def open_device_settings(adb: str, serial: str, action: str, data: Optional[str] = None) -> str:
    args = ["shell", "am", "start", "-a", action]
    if data:
        args.extend(["-d", data])
    return adb_call(adb, serial, *args)


def installed_package(adb: str, serial: str) -> tuple[bool, str, str]:
    out = adb_call(adb, serial, "shell", "dumpsys", "package", PACKAGE)
    if "Unable to find package" in out or not out or out.startswith("[exit"):
        return False, "", out
    name = re.search(r"versionName=([^\s]+)", out)
    code = re.search(r"versionCode=(\d+)", out)
    version = name.group(1) if name else "unknown"
    if code:
        version += f" (code {code.group(1)})"
    return True, version, out


def recording_service_is_active(adb: str, serial: str) -> bool:
    """Return true only when Android reports an active microphone capture.

    A foreground RecordingService can intentionally remain alive in standby with
    the microphone released. Updating in that state is safe; updating while an
    AudioRecord/MediaRecorder client is active would truncate the current segment.
    Fail closed if this Android build does not expose the expected dump section.
    """
    audio = adb_call(adb, serial, "shell", "dumpsys", "audio")
    match = re.search(
        r"RecordActivityMonitor dump time:[^\r\n]*\r?\n(.*?)\r?\n\s*Audio event log:",
        audio,
        re.DOTALL,
    )
    if not match:
        say("STOP: Android microphone state could not be verified; installation is blocked.")
        return True
    active_clients = match.group(1).strip()
    if active_clients:
        say("STOP: Android reports an active microphone client; installation is blocked.")
        return True
    return False


def granted(out: str, permission: str) -> Optional[bool]:
    match = re.search(re.escape(permission) + r":\s*granted=(true|false)", out)
    if match:
        return match.group(1) == "true"
    return None


def device_diagnostics(adb: str, serial: Optional[str] = None) -> dict:
    selected = None
    while selected is None:
        devices = adb_devices(adb)
        say("\n=== ADB DEVICES ===")
        for item in devices:
            say(f"{item[0]}  {item[1]}  {item[2]}")
        if serial:
            selected = next((d for d in devices if d[0] == serial), None)
        else:
            ready = [d for d in devices if d[1] == "device"]
            if len(ready) == 1:
                selected = ready[0]
            elif len(ready) > 1:
                say("Подключено несколько телефонов:")
                for d in ready:
                    say(f"  {d[0]} — {d[2]}")
                serial = ask("Введи serial нужного телефона (Q — выход): ").strip()
                if serial.lower() == "q":
                    return {"status": "NEEDS_SERIAL", "devices": devices}
                continue
            elif any(d[1] == "unauthorized" for d in devices):
                say("Телефон виден, но ещё не авторизован.")
                say("На телефоне включи USB debugging и подтверди RSA fingerprint.")
            else:
                say("Телефон не обнаружен. Подключи его USB-кабелем и включи USB debugging.")
        if selected is None:
            answer = ask("Исправь подключение и нажми Enter для повторной проверки (Q — выход): ").strip()
            if answer.lower() == "q":
                state = "UNAUTHORIZED" if any(d[1] == "unauthorized" for d in devices) else "NO_DEVICE"
                return {"status": state, "devices": devices}
            continue
        if selected[1] != "device":
            say(f"ADB state: {selected[1]}. Подтверди RSA или переподключи USB.")
            selected = None
            answer = ask("Нажми Enter после исправления (Q — выход): ").strip()
            if answer.lower() == "q":
                return {"status": "UNAUTHORIZED", "serial": serial, "devices": devices}

    serial = selected[0]
    manufacturer = getprop(adb, serial, "ro.product.manufacturer")
    model = getprop(adb, serial, "ro.product.model")
    release = getprop(adb, serial, "ro.build.version.release")
    sdk = getprop(adb, serial, "ro.build.version.sdk")
    fingerprint = getprop(adb, serial, "ro.build.fingerprint")
    package_ok, version, package_dump = installed_package(adb, serial)
    upload_probe_available = package_ok and "SetupUploadProbeReceiver" in package_dump
    mic = granted(package_dump, "android.permission.RECORD_AUDIO") if package_ok else None
    notifications = granted(package_dump, "android.permission.POST_NOTIFICATIONS") if package_ok else None
    if package_ok and (mic is False or notifications is False):
        while mic is False or notifications is False:
            missing = []
            if mic is False:
                missing.append("микрофон")
            if notifications is False and str(sdk).isdigit() and int(sdk) >= 33:
                missing.append("уведомления")
            say("Нужно разрешить: " + ", ".join(missing))
            say("Открываю настройки Stargrad Voice. Включи нужные разрешения.")
            say(open_device_settings(
                adb, serial, "android.settings.APPLICATION_DETAILS_SETTINGS",
                f"package:{PACKAGE}"
            ))
            answer = ask("Вернись сюда и нажми Enter для перепроверки (S — пропустить): ").strip().lower()
            if answer in ("s", "q"):
                break
            package_ok, version, package_dump = installed_package(adb, serial)
            mic = granted(package_dump, "android.permission.RECORD_AUDIO") if package_ok else None
            notifications = granted(package_dump, "android.permission.POST_NOTIFICATIONS") if package_ok else None
    whitelist = adb_call(adb, serial, "shell", "dumpsys", "deviceidle", "whitelist")
    battery_ignored = PACKAGE in whitelist
    if package_ok and not battery_ignored:
        say("Открываю настройки оптимизации батареи. Найди Stargrad Voice и разреши работу без ограничений, если настройка доступна.")
        say(open_device_settings(adb, serial, "android.settings.IGNORE_BATTERY_OPTIMIZATION_SETTINGS"))
        answer = ask("Вернись сюда и нажми Enter для перепроверки (S — пропустить): ").strip().lower()
        if answer not in ("s", "q"):
            whitelist = adb_call(adb, serial, "shell", "dumpsys", "deviceidle", "whitelist")
            battery_ignored = PACKAGE in whitelist
    storage = adb_call(adb, serial, "shell", "df", "-h", "/data")

    say("\n=== DEVICE ===")
    say(f"Устройство: {manufacturer} {model}".strip())
    say(f"Android: {release} (SDK {sdk})")
    say(f"Serial: {serial}")
    say(f"Package: {'installed ' + version if package_ok else 'not installed'}")
    say(f"Debug Drive probe: {'AVAILABLE' if upload_probe_available else 'NOT AVAILABLE'}")
    say(f"RECORD_AUDIO: {'GRANTED' if mic else ('NOT GRANTED' if mic is False else 'N/A')}")
    if str(sdk).isdigit() and int(sdk) >= 33:
        say(f"POST_NOTIFICATIONS: {'GRANTED' if notifications else ('NOT GRANTED' if notifications is False else 'N/A')}")
    say(f"Battery optimization exemption: {'YES' if battery_ignored else 'NOT CONFIRMED'}")
    say("Storage:")
    say(storage or "not available")
    if mic is False:
        say("ACTION: открой настройки приложения и разреши микрофон.")
    if notifications is False:
        say("ACTION: разреши уведомления приложения.")
    if not battery_ignored:
        say("ACTION: проверь ограничения батареи/фоновой работы для Stargrad Voice.")
    compatible = not (str(sdk).isdigit() and int(sdk) < 31)
    if not compatible:
        say("BLOCKER: Android ниже minSdk 31; эта сборка на устройстве не установится.")
    notifications_ok = not (str(sdk).isdigit() and int(sdk) >= 33) or notifications is True
    local_ready = package_ok and mic is True and notifications_ok and battery_ignored and compatible
    say(f"LOCAL CONFIGURATION: {'READY' if local_ready else 'ACTION REQUIRED'}")
    say(f"DRIVE UPLOAD PROBE: {'AVAILABLE (requires Google Drive sign-in)' if upload_probe_available else 'NOT AVAILABLE in this installed build'}")
    return {
        "status": "CONNECTED" if compatible else "INCOMPATIBLE_ANDROID",
        "local_configuration_ready": local_ready,
        "serial": serial, "manufacturer": manufacturer,
        "model": model, "android_release": release, "sdk": sdk,
        "fingerprint": fingerprint, "package_installed": package_ok,
        "debug_upload_probe_available": upload_probe_available,
        "package_version": version, "record_audio_granted": mic,
        "post_notifications_granted": notifications,
        "battery_optimization_exempt": battery_ignored, "storage": storage,
    }


def count_tests() -> dict:
    root = ROOT / "app" / "build" / "test-results" / "testDebugUnitTest"
    totals = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0, "suites": 0}
    if not root.exists():
        return totals
    for xml_file in root.glob("TEST-*.xml"):
        try:
            node = ET.parse(xml_file).getroot()
            totals["tests"] += int(node.attrib.get("tests", 0))
            totals["failures"] += int(node.attrib.get("failures", 0))
            totals["errors"] += int(node.attrib.get("errors", 0))
            totals["skipped"] += int(node.attrib.get("skipped", 0))
            totals["suites"] += 1
        except (ET.ParseError, OSError, ValueError):
            continue
    return totals


def build_checks() -> dict:
    say("\n=== WORKSTATION CHECK ===")
    say(f"OS: {platform.platform()}")
    say(f"Python: {sys.version.split()[0]}")
    say(f"Repository: {ROOT}")
    java = command_exists("java")
    adb = find_adb()
    say(f"Java: {java or 'NOT FOUND'}")
    say(f"ADB: {adb or 'NOT FOUND'}")
    if java:
        j = run([java, "-version"], timeout=20)
        say(j.stdout.strip())
    wrapper = ROOT / ("gradlew.bat" if os.name == "nt" else "gradlew")
    say(f"Gradle wrapper: {'OK' if wrapper.is_file() else 'MISSING'}")
    sdk_configured = find_sdk() is not None
    say(f"Android SDK path: {'CONFIGURED' if sdk_configured else 'NOT CONFIRMED'}")
    return {"os": platform.platform(), "python": sys.version.split()[0],
            "java": java, "adb": adb, "gradle_wrapper": wrapper.is_file(),
            "android_sdk_configured": sdk_configured}


def apk_signer(apk: Path) -> Optional[str]:
    sdk = find_sdk()
    candidates = []
    if sdk:
        build_tools = sdk / "build-tools"
        if build_tools.exists():
            for folder in sorted(build_tools.iterdir(), reverse=True):
                tool = folder / ("apksigner.bat" if os.name == "nt" else "apksigner")
                if tool.is_file():
                    candidates.append(tool)
    if not candidates:
        return None
    result = run([str(candidates[0]), "verify", "--print-certs", str(apk)], timeout=60)
    if result.returncode != 0:
        raise RuntimeError("apksigner не смог проверить APK: " + result.stdout)
    match = re.search(r"Signer #1 certificate SHA-256 digest:\s*([0-9a-fA-F:]+)", result.stdout)
    return match.group(1).upper() if match else None


def installed_signer(adb: str, serial: str) -> Optional[str]:
    paths = adb_call(adb, serial, "shell", "pm", "path", PACKAGE)
    match = re.search(r"package:(\S+)", paths)
    if not match:
        return None
    with __import__("tempfile").TemporaryDirectory(prefix="stargrad-apk-") as tmp:
        pulled = Path(tmp) / "installed-base.apk"
        result = run([adb, "-s", serial, "pull", match.group(1), str(pulled)], timeout=120)
        if result.returncode != 0 or not pulled.exists():
            raise RuntimeError("Не удалось безопасно прочитать установленный APK для проверки подписи.")
        return apk_signer(pulled)


def install_apk(adb: str, serial: str) -> bool:
    apk = ROOT / APK_REL
    if not apk.is_file():
        say("APK не найден. Сначала выполни сборку.")
        return False
    if recording_service_is_active(adb, serial):
        say("STOP: Stargrad Voice сейчас записывает. Не обновляю приложение, чтобы не оборвать текущий сегмент.")
        say("Дождись завершения записи/сегмента и повтори установку. Файлы .part мастер не удаляет.")
        return False
    target_signer = apk_signer(apk)
    if not target_signer:
        say("STOP: apksigner недоступен или подпись APK не подтверждена. Установка отменена.")
        return False
    say("ВНИМАНИЕ: текущий артефакт — Debug APK, не Release-сборка.")
    installed, version, _ = installed_package(adb, serial)
    if installed:
        current_signer = installed_signer(adb, serial)
        if target_signer and current_signer and target_signer != current_signer:
            say("STOP: подпись APK отличается от установленной. Обновление запрещено.")
            say("Приложение и локальные записи не изменены.")
            return False
        if not target_signer or not current_signer:
            say("STOP: не удалось подтвердить совпадение подписей. Установка отменена.")
            return False
        say(f"Текущая версия: {version}; подпись совпадает.")
    else:
        say("Приложение ещё не установлено. Будет выполнена первичная установка.")
    sha = hashlib.sha256(apk.read_bytes()).hexdigest().upper()
    say(f"APK SHA256: {sha}")
    say("Выполняю adb install -r. Данные приложения не очищаются.")
    result = run([adb, "-s", serial, "install", "-r", str(apk)], timeout=300)
    say(result.stdout.strip())
    if result.returncode != 0 or "Success" not in result.stdout:
        say("Установка не подтверждена.")
        return False
    installed2, version2, _ = installed_package(adb, serial)
    signer2 = installed_signer(adb, serial) if installed2 else None
    ok = installed2 and signer2 == target_signer
    say(f"Readback package: {version2 if installed2 else 'MISSING'}")
    say(f"Signature readback: {'MATCH' if ok else 'NOT VERIFIED'}")
    return bool(ok)


def drive_upload_test(adb: str, serial: str) -> dict:
    """Trigger the debug-only synthetic Drive upload probe and wait for remote readback."""
    action = "com.stargrad.voice.DEBUG_UPLOAD_PROBE"
    component = f"{PACKAGE}/.debug.SetupUploadProbeReceiver"
    for attempt in range(2):
        nonce = uuid.uuid4().hex[:12]
        say(f"\nDrive upload probe: nonce={nonce}")
        broadcast = run([
            adb, "-s", serial, "shell", "am", "broadcast",
            "-a", action, "-n", component, "--es", "nonce", nonce,
        ], timeout=90)
        say(broadcast.stdout.strip())
        if broadcast.returncode != 0 or "Permission Denial" in broadcast.stdout or "Error:" in broadcast.stdout:
            return {"status": "BROADCAST_FAILED", "nonce": nonce, "detail": broadcast.stdout[-1200:]}

        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            logs = run([
                adb, "-s", serial, "logcat", "-d", "-v", "brief", "-s", "SetupUploadProbe:I",
            ], timeout=30)
            matching = [line for line in logs.stdout.splitlines() if nonce in line and "RESULT=" in line]
            if matching:
                line = matching[-1]
                say(line)
                if "RESULT=PASS_CLEANUP_PENDING" in line:
                    return {"status": "PASS_CLEANUP_PENDING", "nonce": nonce, "log": line}
                if "RESULT=PASS" in line:
                    return {"status": "PASS", "nonce": nonce, "log": line}
                if "RESULT=AUTH_REQUIRED" in line:
                    if attempt == 0:
                        say("Google Drive ещё не авторизован. Открой приложение, подключи Google Drive и вернись сюда.")
                        say("Внимание: открытие приложения может запустить запись согласно расписанию.")
                        answer = ask("Нажми Enter после входа, S — пропустить upload test: ").strip().lower()
                        if answer == "s":
                            return {"status": "SKIPPED_AUTH_REQUIRED", "nonce": nonce}
                        break
                    return {"status": "AUTH_REQUIRED", "nonce": nonce, "log": line}
                if "RESULT=FAILED" in line:
                    return {"status": "FAILED", "nonce": nonce, "log": line}
            time.sleep(3)
        else:
            return {"status": "TIMEOUT", "nonce": nonce}
    return {"status": "AUTH_REQUIRED"}


def write_report(data: dict, serial: str = "workstation") -> Path:
    path = report_path(serial)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def run_tests() -> bool:
    result_dir = ROOT / "app" / "build" / "test-results" / "testDebugUnitTest"
    if result_dir.exists():
        shutil.rmtree(result_dir)
    code, output = gradle(":app:testDebugUnitTest")
    counts = count_tests()
    if counts["tests"] == 0:
        say("Unit tests: NOT EXECUTED — Gradle failed before producing test results.")
    else:
        say(f"Unit tests: {counts['tests']} total, {counts['failures']} failures, "
            f"{counts['errors']} errors, {counts['skipped']} skipped.")
    return code == 0 and counts["tests"] > 0 and counts["failures"] == 0 and counts["errors"] == 0


def build_apk() -> bool:
    code, _ = gradle(":app:assembleDebug")
    apk = ROOT / APK_REL
    if code == 0 and apk.is_file():
        say(f"APK: {apk}")
        say(f"Size: {apk.stat().st_size:,} bytes")
        say(f"SHA256: {hashlib.sha256(apk.read_bytes()).hexdigest().upper()}")
        return True
    return False



def source_fingerprint() -> str:
    """Hash only build inputs, excluding generated output and local secrets."""
    digest = hashlib.sha256()
    candidates = []
    for base in (ROOT / "app" / "src", ROOT / "gradle", ROOT / "tests"):
        if base.exists():
            candidates.extend(x for x in base.rglob("*") if x.is_file())
    for name in ("settings.gradle.kts", "build.gradle.kts", "gradle.properties",
                 "gradle/libs.versions.toml", "gradlew", "gradlew.bat"):
        item = ROOT / name
        if item.is_file():
            candidates.append(item)
    scripts_dir = ROOT / "scripts"
    if scripts_dir.exists():
        item = scripts_dir / "stargrad_voice_setup.py"
        if item.is_file():
            candidates.append(item)
    for item in sorted(set(candidates)):
        relative = item.relative_to(ROOT).as_posix().encode("utf-8")
        digest.update(relative)
        digest.update(item.read_bytes())
    return digest.hexdigest().upper()


def write_local_validation(marker: Path, fingerprint: str, apk: Path) -> None:
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(json.dumps({
        "timestamp": dt.datetime.now().isoformat(),
        "source_fingerprint": fingerprint,
        "apk_sha256": hashlib.sha256(apk.read_bytes()).hexdigest().upper(),
        "unit_tests": "PASS",
        "build": "PASS",
    }, ensure_ascii=False, indent=2), encoding="utf-8")


def local_validation_is_current(marker: Path, fingerprint: str, apk: Path) -> bool:
    if not marker.is_file() or not apk.is_file():
        return False
    try:
        record = json.loads(marker.read_text(encoding="utf-8"))
        return (
            record.get("source_fingerprint") == fingerprint
            and record.get("apk_sha256") == hashlib.sha256(apk.read_bytes()).hexdigest().upper()
            and record.get("unit_tests") == "PASS"
            and record.get("build") == "PASS"
        )
    except (OSError, ValueError, TypeError):
        return False


def local_validation_cycle() -> bool:
    say("\n=== ЛОКАЛЬНЫЕ ТЕСТЫ И СБОРКА ===")
    fingerprint = source_fingerprint()
    tests_ok = run_tests()
    if not tests_ok:
        say("FAIL: Unit Tests. APK не собираю и маркер проверки не обновляю.")
        return False
    build_ok = build_apk()
    apk = ROOT / APK_REL
    if not build_ok or not apk.is_file():
        say("FAIL: Debug APK build.")
        return False
    write_local_validation(REPORT_DIR / "local-validation.json", fingerprint, apk)
    say("LOCAL VALIDATION: PASS. Этот исходный код и этот APK отмечены проверенными.")
    return True


def winget_install(package_id: str) -> bool:
    winget = command_exists("winget")
    if not winget:
        say("winget недоступен. Автоматическая установка пакетов невозможна.")
        return False
    say(f"Устанавливаю {package_id} через winget...")
    result = run([
        winget, "install", "--id", package_id, "--exact", "--silent",
        "--accept-package-agreements", "--accept-source-agreements",
    ], timeout=1800)
    say(result.stdout[-5000:])
    return result.returncode == 0


def prepare_workstation() -> bool:
    say("\n=== ПОДГОТОВКА КОМПЬЮТЕРА ===")
    checks = build_checks()

    def versions() -> tuple[bool, bool, bool]:
        java_ok = False
        if checks.get("java"):
            result = run([checks["java"], "-version"], timeout=20)
            java_ok = "17." in result.stdout or '"17' in result.stdout
        return java_ok, bool(checks.get("adb")), bool(checks.get("android_sdk_configured"))

    java_ok, adb_ok, sdk_ok = versions()
    say(f"Python: {sys.version.split()[0]} — OK")
    say(f"Java 17: {'OK' if java_ok else 'MISSING / WRONG VERSION'}")
    say(f"ADB: {'OK' if adb_ok else 'MISSING'}")
    say(f"Android SDK: {'CONFIGURED' if sdk_ok else 'MISSING'}")

    if os.name == "nt" and command_exists("winget"):
        if not java_ok:
            winget_install("EclipseAdoptium.Temurin.17.JDK")
        if not sdk_ok:
            winget_install("Google.AndroidStudio")
        checks = build_checks()
        java_ok, adb_ok, sdk_ok = versions()

    if not java_ok or not adb_ok or not sdk_ok:
        say("\nЧто ещё нужно сделать:")
        if not java_ok:
            say("- Установить JDK 17; затем перезапустить мастер.")
        if not sdk_ok:
            say("- Открыть Android Studio и завершить First Run Setup: Android SDK + SDK Platform Tools.")
        elif not adb_ok:
            say("- Проверить Android SDK Platform Tools (adb) в SDK Manager.")
        say("- Подключить телефон, включить USB debugging и подтвердить RSA fingerprint.")
    return java_ok and adb_ok and sdk_ok and checks.get("gradle_wrapper", False)


def mobile_setup_cycle() -> bool:
    """Install/check a phone without rerunning local tests on every device."""
    say("\n=== УСТАНОВКА И ПРОВЕРКА ТЕЛЕФОНА ===")
    adb = find_adb()
    if not adb:
        say("BLOCKED: ADB не найден. Сначала выполни «Подготовить новый компьютер».")
        return False

    fingerprint = source_fingerprint()
    apk = ROOT / APK_REL
    marker = REPORT_DIR / "local-validation.json"
    if not local_validation_is_current(marker, fingerprint, apk):
        say("BLOCKED: локальные тесты/сборка не подтверждены для текущего кода и APK.")
        say("Один раз выполни пункт «Локальные тесты и сборка», затем вернись сюда.")
        return False
    say("Локальная проверка исходников и APK актуальна — повторно тесты не запускаю.")

    device = device_diagnostics(adb)
    if device.get("status") != "CONNECTED":
        say(f"BLOCKED: телефон не готов к ADB ({device.get('status')}).")
        return False
    serial = device["serial"]

    installed, version, _ = installed_package(adb, serial)
    if not installed or not device.get("debug_upload_probe_available"):
        say("Устанавливаю проверенный Debug APK (adb install -r, без очистки данных).")
        if not install_apk(adb, serial):
            return False
    else:
        say(f"Приложение уже установлено: {version}; проверяю подпись и обновление.")
        if not install_apk(adb, serial):
            return False

    device = device_diagnostics(adb, serial)
    if not device.get("local_configuration_ready"):
        say("BLOCKED: сначала нужно завершить разрешения и исключение из оптимизации батареи.")
        return False

    say("Открой приложение и подключи Google Drive, если ещё не подключён.")
    say("Мастер не запускает экран записи автоматически: это может начать реальную запись.")
    result = drive_upload_test(adb, serial)
    say(f"Drive upload/readback: {result.get('status')}")
    if result.get("status") not in ("PASS", "PASS_CLEANUP_PENDING"):
        return False
    say("ПРОВЕРКА ТЕЛЕФОНА: PASS — проверен синтетический upload/readback.")
    say("Примечание: это проверяет Drive-транспорт; реальная аудиозапись и фоновый сценарий требуют отдельного E2E-теста.")
    return True


def interactive() -> int:
    say("\nSTARGRAD VOICE — МАСТЕР УСТАНОВКИ")
    say(f"Project: {ROOT}")
    say("[1] Подготовить новый компьютер")
    say("[2] Установить и проверить телефон")
    say("[3] Локальные тесты и сборка")
    say("[0] Выход")
    choice = ask("\nВыбери действие [Enter = 2, установка телефона]: ").strip() or "2"
    if choice == "0":
        return 0
    data = {"timestamp": dt.datetime.now().isoformat(), "project": str(ROOT)}
    if choice == "1":
        success = prepare_workstation()
        data["workstation_ready"] = success
    elif choice == "2":
        success = mobile_setup_cycle()
        data["mobile_setup_passed"] = success
    elif choice == "3":
        success = local_validation_cycle()
        data["local_validation_passed"] = success
    else:
        say("Неизвестный пункт.")
        return 2
    path = write_report(data)
    say(f"\nОтчёт: {path}")
    return 0 if success else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=APP_NAME + " setup assistant")
    parser.add_argument("--doctor", action="store_true", help="проверить компьютер и телефон")
    parser.add_argument("--test", action="store_true", help="запустить unit tests")
    parser.add_argument("--build", action="store_true", help="собрать debug APK")
    parser.add_argument("--install", action="store_true", help="установить APK через adb install -r")
    parser.add_argument("--upload-test", action="store_true", help="проверить Drive upload + remote readback")
    parser.add_argument("--serial", help="ADB serial при нескольких телефонах")
    parser.add_argument("--full", action="store_true", help="doctor + tests + build + safe install + Drive probe")
    args = parser.parse_args()
    if not any((args.doctor, args.test, args.build, args.install, args.upload_test, args.full)):
        return interactive()

    data = {"timestamp": dt.datetime.now().isoformat(), "project": str(ROOT)}
    if args.doctor or args.full or args.install or args.upload_test:
        data["workstation"] = build_checks()
        adb = data["workstation"]["adb"]
        if adb:
            data["device"] = device_diagnostics(adb, args.serial)
        else:
            say("ADB не найден.")
            data["device"] = {"status": "ADB_MISSING"}
    ok = True
    if args.doctor:
        device = data.get("device", {})
        ok = device.get("status") == "CONNECTED" and device.get("local_configuration_ready", False)
    if args.test or args.full:
        data["unit_tests_passed"] = run_tests()
        ok = ok and data["unit_tests_passed"]
    tests_ok = data.get("unit_tests_passed", True)
    if args.build or args.full:
        if args.full and not tests_ok:
            say("Сборка пропущена: Unit Tests не прошли.")
            data["apk_build_passed"] = False
            ok = False
        else:
            data["apk_build_passed"] = build_apk()
            ok = ok and data["apk_build_passed"]
    if args.install or args.full:
        adb = find_adb()
        device = data.get("device", {})
        if not adb or device.get("status") != "CONNECTED":
            say("Установка невозможна: нет авторизованного телефона.")
            ok = False
        elif args.full and not data.get("apk_build_passed", False):
            say("Установка пропущена: текущая сборка не прошла проверки.")
            ok = False
        else:
            data["install_passed"] = install_apk(adb, device["serial"])
            ok = ok and data["install_passed"]
            if data["install_passed"]:
                data["post_install_device"] = device_diagnostics(adb, device["serial"])
                local_ready = data["post_install_device"].get("local_configuration_ready", False)
                ok = ok and local_ready
                say("Открой приложение и подключи Google Drive. Мастер не запускает приложение автоматически, чтобы не начать запись без твоего ведома.")
                if (args.full or args.upload_test) and local_ready:
                    data["drive_upload"] = drive_upload_test(adb, device["serial"])
                    ok = ok and data["drive_upload"]["status"] in ("PASS", "PASS_CLEANUP_PENDING")
                elif args.full or args.upload_test:
                    data["drive_upload"] = {"status": "SKIPPED_LOCAL_CONFIG"}
    if args.upload_test and not args.full and not args.install:
        adb = find_adb()
        device = data.get("device", {})
        if not adb or device.get("status") != "CONNECTED" or not device.get("package_installed") or not device.get("debug_upload_probe_available"):
            say("Upload test невозможен: нужна установленная Debug-сборка с probe receiver.")
            ok = False
        else:
            data["drive_upload"] = drive_upload_test(adb, device["serial"])
            ok = ok and data["drive_upload"]["status"] in ("PASS", "PASS_CLEANUP_PENDING")
    if args.full and data.get("unit_tests_passed") and data.get("apk_build_passed"):
        write_local_validation(REPORT_DIR / "local-validation.json", source_fingerprint(), ROOT / APK_REL)
    if args.full:
        say(f"\nDRIVE UPLOAD TEST: {data.get('drive_upload', {}).get('status', 'NOT RUN')}")
    serial = data.get("device", {}).get("serial", "workstation")
    path = write_report(data, serial)
    say(f"\nОтчёт: {path}")
    return 0 if ok else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        say("\nОстановлено пользователем. Данные телефона не затронуты.")
        raise SystemExit(130)
    except Exception as exc:
        say(f"\nERROR: {exc}")
        raise SystemExit(1)
