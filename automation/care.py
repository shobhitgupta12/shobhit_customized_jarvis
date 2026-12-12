"""Read-only Windows diagnostics and narrowly scoped temporary file cleanup."""
import codecs
import ctypes
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import secrets
import shutil
import stat
import subprocess
import threading
import time

from .desktop import checked_path, known_folder_path, local_drives, local_drive_root, safe_name, DOCUMENTS, ARCHIVES


DAY = 86400
USER_ASSIST = (r"Software\Microsoft\Windows\CurrentVersion\Explorer\UserAssist"
               r"\{CEBFF5CD-ACE2-4F4F-9178-9926F41749EA}\Count")


def launch_times():
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, USER_ASSIST) as key:
        for i in range(winreg.QueryInfoKey(key)[1]):
            label, data, kind = winreg.EnumValue(key, i)
            if kind == winreg.REG_BINARY and len(data) == 72:
                yield codecs.decode(label, "rot13"), int.from_bytes(data[60:68], "little") / 1e7 - 11644473600


def infrequent_apps(apps, running, launches, now):
    # An absent timestamp says nothing about use. Only match exact registered paths.
    running = {name.casefold() for name in running}
    latest = {}
    folders = {"{6d809377-6af0-444b-8957-a3773f02200e}": "ProgramFiles",
               "{7c5a40ef-a0fb-4bfc-874a-c0f2e0b9fa8e}": "ProgramFiles(x86)",
               "{f1b32785-6fba-4fcf-9d55-7b8e7f157091}": "LOCALAPPDATA"}
    for label, stamp in launches:
        path = label.casefold()
        prefix, _, rest = path.partition("\\")
        if prefix in folders and os.getenv(folders[prefix]):
            path = os.environ[folders[prefix]].casefold() + "\\" + rest
        if stamp > 0:
            latest[path] = max(latest.get(path, 0), stamp)
    by_app = {}
    for app in apps:
        path = PureWindowsPath(app["path"])
        stamp = latest.get(str(path).casefold())
        if path.stem.casefold() in running or not stamp:
            stamp = now
        name = app["name"]
        by_app[name] = max(by_app.get(name, 0), stamp)
    return [{"name": name, "days": int((now - stamp) // DAY)}
            for name, stamp in sorted(by_app.items(), key=lambda item: item[1])
            if now - stamp >= 90 * DAY][:10]


def disk_space():
    drives = []
    for drive in local_drives():
        if ctypes.windll.kernel32.GetDriveTypeW(str(drive)) != 3:
            continue
        try:
            total, _, free = shutil.disk_usage(drive)
            drives.append(dict(name=drive.drive, free=free, total=total, low=free < total * .10))
        except OSError:
            continue
    return drives


def summarize(raw, drives, unused):
    active, enabled = raw.get("active"), raw.get("realtime")
    detections, faults = raw.get("detections"), raw.get("faults")
    security = ["Defender real-time protection " + {None: "unavailable", True: "on", False: "off"}[enabled],
                "Active threats unavailable" if active is None else f"{active} active threats reported",
                "Detection history unavailable" if detections is None else
                f"{len(detections)}{'+' if len(detections) == 100 else ''} detection events in 7 days"]
    if detections:
        security.append("Latest detection on " + detections[0]["day"])
    errors = ["Application error log unavailable"] if faults is None else [
        f"{len(faults)}{'+' if len(faults) == 100 else ''} crashes or hangs recorded in 7 days"]
    names = [f["app"] for f in faults or []]
    for name in sorted(dict.fromkeys(names), key=names.count, reverse=True)[:15]:
        events = [f for f in faults if f["app"] == name]
        errors.append(f"{name} · {len(events)} · latest {events[0]['day']}")
    apps = (["Launch history unavailable"] if unused is None else
            [f"{a['name']} · {a['days']} days ago" for a in unused] or
            ["No matched apps with a recorded launch at least 90 days ago"])
    alerts = {}
    if enabled is not True or active != 0 or detections is None or detections:
        alerts["Defender"] = (enabled, active, [d["id"] for d in detections or []])
    if faults is None or faults:
        alerts["App errors"] = [f["id"] for f in faults or []]
    if unused:
        alerts["App review"] = [a["name"] for a in unused]
    if any(d["low"] for d in drives):
        alerts["Low storage"] = [d["name"] for d in drives if d["low"]]
    return dict(security=security, errors=errors, apps=apps, drives=drives, alerts=list(alerts),
                fingerprint=hashlib.sha256(json.dumps(alerts).encode()).hexdigest()[:20],
                checked=int(time.time()))


def collect(powershell):
    raw = {}
    try:
        result = subprocess.run([powershell(), "-NoProfile", "-NonInteractive", "-File",
                                 str(Path(__file__).with_name("pc_health.ps1"))],
                                capture_output=True, timeout=20, check=True, encoding="utf8",
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        raw = json.loads(result.stdout)
    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError):
        pass
    unused = None
    if raw.get("apps") and raw.get("running"):
        try:
            unused = infrequent_apps(raw["apps"], raw["running"], launch_times(), time.time())
        except (OSError, ImportError, ValueError):
            pass
    return summarize(raw, disk_space(), unused)


def large_files(cancel=None):
    """Bounded metadata-only walk. A listed file can only be revealed."""
    found = {}
    deadline = time.monotonic() + 4
    remaining = 12000
    queue = []
    partial = False
    for scope in ("downloads", "desktop", "documents", "videos", "pictures", "music"):
        try:
            root = known_folder_path(scope)
            queue.append((root, local_drive_root(str(root)), 0))
        except (OSError, ValueError):
            partial = True
    for directory, root, depth in queue:
        try:
            checked_path(directory, root)
            with os.scandir(directory) as items:
                for entry in items:
                    remaining -= 1
                    if remaining < 0 or time.monotonic() > deadline or (cancel and cancel.is_set()):
                        partial = True
                        break
                    if not safe_name(entry.name) or entry.name.lower() in {"node_modules", "venv", "__pycache__"}:
                        continue
                    info = entry.stat(follow_symlinks=False)
                    if getattr(info, "st_file_attributes", 0) & 0x1406 or stat.S_ISLNK(info.st_mode):
                        continue
                    path = Path(entry.path)
                    if stat.S_ISDIR(info.st_mode):
                        if depth < 5 and len(queue) < 600:
                            queue.append((path, root, depth + 1))
                        else:
                            partial = True
                    elif info.st_size >= 10 * 1024**2 and path.suffix.lower() in DOCUMENTS | ARCHIVES:
                        checked_path(path, root, document=True, source_name=True)
                        found[path] = info.st_size
                else:
                    continue
                break
        except (ValueError, OSError):
            partial = True
    return {"partial": partial, "large": [{"path": str(p), "size": size}
            for p, size in sorted(found.items(), key=lambda pair: -pair[1])[:10]]}


def identity(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def temp_root():
    root = Path(os.environ["LOCALAPPDATA"]) / "Temp"
    if root != Path.home() / "AppData" / "Local" / "Temp":
        raise ValueError("Nonstandard temporary folder.")
    local_drive_root(str(Path.home()))
    return checked_path(root, root)


def eligible(path):
    if (path.parent != temp_root() or path.suffix.lower() != ".tmp" or not safe_name(path.name)
            or not path.name.isprintable() or len(path.name) > 120):
        raise ValueError("Ineligible file.")
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or not info.st_ino or info.st_nlink != 1
            or getattr(info, "st_file_attributes", 0) & 0x1407 or not info.st_size
            or max(info.st_ctime, info.st_mtime) > time.time() - 7 * DAY):
        raise ValueError("Ineligible file.")
    return identity(info)


def remove_verified(path, expected):
    """Delete via the exclusively held handle, never a re-resolved filename."""
    import msvcrt
    from ctypes import wintypes
    if eligible(path) != expected:
        raise ValueError("File changed.")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    create.restype = wintypes.HANDLE
    # DELETE | READ_ATTRIBUTES, exclusive, OPEN_EXISTING, OPEN_REPARSE_POINT.
    handle = create(str(path), 0x10080, 0, None, 3, 0x200000, None)
    if handle == wintypes.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY)
    except OSError:
        kernel.CloseHandle(wintypes.HANDLE(handle))
        raise
    try:
        info = os.fstat(fd)
        if (identity(info) != expected or info.st_nlink != 1 or not stat.S_ISREG(info.st_mode)
                or eligible(path) != expected):
            raise ValueError("File changed.")
        delete = ctypes.c_ubyte(1)
        if not kernel.SetFileInformationByHandle(wintypes.HANDLE(handle), 4, ctypes.byref(delete), 1):
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        os.close(fd)
    try:
        path.lstat()
    except FileNotFoundError:
        return
    raise ValueError("Deletion unverified.")


def cleanup_target(preview, ids):
    if (not isinstance(preview, str) or len(preview) != 32 or not isinstance(ids, list)
            or not 1 <= len(ids) <= 12 or any(not isinstance(i, str) or len(i) != 16 for i in ids)
            or len(set(ids)) != len(ids)):
        raise ValueError("Choose files from a fresh preview.")
    return ":".join([preview, *sorted(ids)])


class Care:
    def __init__(self, powershell):
        self.powershell = powershell
        self.health_lock = threading.Lock()
        self.cleanup_lock = threading.Lock()
        self.report = None
        self.preview = None

    def health(self, refresh=False):
        with self.health_lock:
            if not self.report or time.monotonic() - self.checked > (30 if refresh else 300):
                self.report = collect(self.powershell)
                self.checked = time.monotonic()
            return self.report

    def review(self):
        with self.cleanup_lock:
            self.preview = None
            candidates = []
            try:
                with os.scandir(temp_root()) as items:
                    for index, item in enumerate(items):
                        if index >= 2000:
                            break
                        if item.name.lower().endswith(".tmp"):
                            try:
                                path = Path(item.path)
                                candidates.append((path, eligible(path)))
                            except (ValueError, OSError):
                                continue
            except (KeyError, ValueError, OSError) as exc:
                raise ValueError("Temporary folder unavailable.") from exc
            files = {secrets.token_hex(8): pair for pair in
                     sorted(candidates, key=lambda pair: -pair[1][2])[:12]}
            token = secrets.token_hex(16)
            self.preview = (token, time.monotonic() + 300, files)
            return {"preview": token, "files": [
                {"id": key, "name": p.name, "size": stamp[2],
                 "days": int((time.time() - stamp[3] / 1e9) // DAY)}
                for key, (p, stamp) in files.items()]}

    def clean(self, token, ids, allowed):
        cleanup_target(token, ids)
        with self.cleanup_lock:
            if not self.preview or self.preview[0] != token or self.preview[1] <= time.monotonic():
                raise ValueError("Preview expired. Review temporary files again.")
            files = self.preview[2]
            self.preview = None
            if any(key not in files for key in ids):
                raise ValueError("Unknown selection.")
            removed = []
            for key in ids:
                if not allowed():
                    break
                try:
                    remove_verified(*files[key])
                    removed.append(key)
                except (OSError, ValueError):
                    continue
            return {"removed": removed}
