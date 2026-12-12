from __future__ import annotations

import difflib
import json
import ctypes
import os
import re
import stat
import threading
import time
import unicodedata
import uuid
from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path, PureWindowsPath
from ctypes import wintypes
from typing import Any, Iterable


KNOWN_FOLDER_IDS = {
    "downloads": "374DE290-123F-4565-9164-39C4925E467B",
    "documents": "FDD39AD0-238F-46AF-ADB4-6C85480369C7",
    "desktop": "B4BFCC3A-DB2C-424C-B029-7FE99A87C641",
    "pictures": "33E28130-4E1E-4676-835A-98395C3BC3BB",
    "music": "4BD8D571-6D19-48D3-BE97-422220080E43",
    "videos": "18989B1D-99B5-455B-841C-AB7C74E4DDFC",
}


class _Guid(ctypes.Structure):
    _fields_ = [
        ("data1", ctypes.c_uint32),
        ("data2", ctypes.c_uint16),
        ("data3", ctypes.c_uint16),
        ("data4", ctypes.c_ubyte * 8),
    ]

    @classmethod
    def from_string(cls, value: str) -> _Guid:
        parsed = uuid.UUID(value)
        return cls(
            parsed.time_low,
            parsed.time_mid,
            parsed.time_hi_version,
            (ctypes.c_ubyte * 8).from_buffer_copy(parsed.bytes[8:]),
        )


def known_folder_path(scope: str) -> Path:
    if scope == "home":
        return Path.home()
    if scope == "workspace":
        return Path(__file__).resolve().parents[1] / "data" / "workspace"
    if scope not in KNOWN_FOLDER_IDS:
        raise ValueError("That folder is not an approved Windows Known Folder.")
    if os.name != "nt":
        raise OSError("Windows Known Folders are available only on Windows.")

    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    ole32 = ctypes.WinDLL("ole32", use_last_error=True)
    shell32.SHGetKnownFolderPath.argtypes = [
        ctypes.POINTER(_Guid),
        wintypes.DWORD,
        wintypes.HANDLE,
        ctypes.POINTER(ctypes.c_wchar_p),
    ]
    shell32.SHGetKnownFolderPath.restype = ctypes.c_long
    ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    ole32.CoTaskMemFree.restype = None
    folder_id = _Guid.from_string(KNOWN_FOLDER_IDS[scope])
    output = ctypes.c_wchar_p()
    result = shell32.SHGetKnownFolderPath(
        ctypes.byref(folder_id), 0, None, ctypes.byref(output)
    )
    if result != 0:
        raise OSError(result, "Windows could not resolve the approved folder.")
    try:
        if not output.value:
            raise OSError("Windows returned an empty Known Folder path.")
        return Path(output.value)
    finally:
        ole32.CoTaskMemFree(ctypes.cast(output, ctypes.c_void_p))


class TaskState(str, Enum):
    PENDING = "PENDING"
    PLANNING = "PLANNING"
    EXECUTING = "EXECUTING"
    VERIFYING = "VERIFYING"
    RECOVERING = "RECOVERING"
    WAITING_FOR_APPROVAL = "WAITING_FOR_APPROVAL"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


@dataclass(frozen=True)
class DesktopIntent:
    kind: str
    application: str = ""
    digits: str = ""
    text: str = ""
    expression: str = ""
    folder_name: str = ""
    folder_scope: str = ""
    followup: bool = False
    index: int = -1
    extension: str = ""
    app_name: str = ""
    registration: str = ""
    column: str = ""
    direction: str = ""


@dataclass
class DesktopSession:
    last_target_application: str = ""
    last_target_handle: int = 0
    last_directory: Path | None = None
    last_scope: str = ""
    previous_scope: str = ""
    last_intent: DesktopIntent | None = None
    last_result: str = ""
    last_verified_at: float = 0.0
    recovery_attempts: int = 0
    failed: DesktopIntent | None = None
    previous_directory: Path | None = None
    candidates: tuple[tuple[str, Path], ...] = ()
    repository_choices: bool = False
    related_files: tuple[tuple[str, Path], ...] = ()
    file_choices: tuple = ()
    candidates_until: float = 0
    task_id: str = ""
    requested_app: str = ""
    touched: float = 0
    lock: Any = field(default_factory=threading.RLock, repr=False)

    def expire(self):
        now = time.monotonic()
        if self.touched and now - self.touched > 300:
            self.__dict__.update(DesktopSession(lock=self.lock).__dict__)
        if self.candidates_until <= now:
            self.candidates = ()
            self.related_files = ()
            self.file_choices = ()
        if self.last_verified_at and now - self.last_verified_at > 300:
            self.last_target_application = ""
            self.last_target_handle = 0
            self.previous_directory = self.last_directory = None
            self.last_scope = self.previous_scope = ""
            self.failed = self.last_intent = None
        self.touched = now


class FolderSearchLimit(Exception):
    pass


def normalize_command(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text).casefold()
    substitutions = (
        (r"\b(?:calculator|calculater|calcuator|calcutor|calc)\b", "calculator"),
        (r"\bnotepadd?\b", "notepad"),
        (r"\b(?:khol(?:o|na)?|kholo|khollo|open\s+kar(?:o)?)\b", "open"),
        (r"\baur\b", "and"),
        (r"\b(?:type|likh|likho|likhna)\s+(?:kar(?:o)?\s+)?", "type "),
        (r"\b(?:likh|likho|likhna)\s*$", " type"),
        (r"\b(?:kar(?:o)?|please)\b", " "),
    )
    for pattern, replacement in substitutions:
        normalized = re.sub(pattern, replacement, normalized)
    normalized = re.sub(r"[^a-z0-9.+*/×÷-]+", " ", normalized)
    return re.sub(r"\s+", " ", normalized).strip()


APP_CATALOG = json.loads(Path(__file__).with_name("apps.json").read_text(encoding="utf8"))
APP_ALIASES = {alias.casefold(): app["name"] for app in APP_CATALOG
               for alias in [app["name"], *app["aliases"]]}

DESKTOP_ACTIONS = {
    **dict.fromkeys(("open_document", "open_file_path", "choose_file", "reveal_file",
                     "pc_health", "storage_review", "large_files"), "file_explorer"),
    "calculator_close": "calculator",
    "notepad_close": "notepad",
    "notepad_save_close": "notepad",
    "installed_open": "installed",
    "discovered_open": "installed",
    "apps_folder": "installed",
    "search_open": "windows_search",
    "sort_folder": "file_explorer",
    "find_files": "file_explorer",
    "show_matches": "file_explorer",
    **dict.fromkeys(("open_path", "open_repository", "find_repository", "list_repositories", "list_folders",
                     "parent_folder", "list_drives"), "file_explorer"),
    **dict.fromkeys(("calculator_open", "calculator_type", "calculator_calculate",
                     "calculator_clear", "calculator_append", "calculator_minimize",
                     "calculator_restore", "calculator_press"), "calculator"),
    **dict.fromkeys(("notepad_open", "notepad_type", "notepad_minimize", "notepad_restore"), "notepad"),
    **dict.fromkeys(("open_known_folder", "find_and_open_folder", "find_document",
                     "choose", "back", "reopen", "list_folder", "file_explorer_minimize",
                     "file_explorer_restore"), "file_explorer"),
}
NUMBER = r"[0-9]+(?:\.[0-9]+)?"
SCOPES = ("downloads", "documents", "desktop", "workspace")
PLACES = (*SCOPES, "home", "pictures", "music", "videos")
REPO = r"(?:git )?(?:repo|repository)"
DOCUMENTS = {".pdf", ".docx", ".xlsx", ".pptx", ".txt", ".rtf", ".jpg", ".jpeg", ".png",
             ".webp", ".gif", ".bmp", ".mp3", ".mp4", ".wav", ".mkv", ".webm", ".mov", ".flac"}
ARCHIVES = {".zip", ".7z", ".rar"}
SOURCE_NAMES = {".py", ".js", ".ts", ".jsx", ".tsx", ".html", ".css", ".md", ".java",
                ".c", ".cpp", ".h", ".hpp", ".go", ".rs", ".cs", ".sql", ".ipynb", ".toml"}


def local_path_text(value: str) -> str:
    """Validate a literal drive path before making any filesystem calls."""
    if value.startswith('"') and value.endswith('"'):
        value = value[1:-1]
    value = value.replace("/", "\\")
    if not re.fullmatch(r'[a-zA-Z]:\\[^:*?"<>|\x00-\x1f]{0,1021}', value):
        raise ValueError("Use an absolute local drive path.")
    parts = value[3:].removesuffix("\\").split("\\") if value[3:] else []
    if any(not part or not safe_name(part) or PureWindowsPath(part).is_reserved()
           or re.search(r"~[0-9]+(?:\.|$)", part) for part in parts):
        raise ValueError("Restricted path component.")
    return str(PureWindowsPath(value))


def local_drive_root(value: str) -> Path:
    drive = PureWindowsPath(local_path_text(value)).anchor
    if os.name != "nt" or ctypes.windll.kernel32.GetDriveTypeW(drive) not in (2, 3, 5, 6):
        raise ValueError("Local drive unavailable.")
    return Path(drive)


def local_drives() -> list[Path]:
    if os.name != "nt":
        return []
    mask = ctypes.windll.kernel32.GetLogicalDrives()
    return [Path(f"{chr(65+i)}:\\") for i in range(26) if mask & (1 << i)
            and ctypes.windll.kernel32.GetDriveTypeW(f"{chr(65+i)}:\\") in (2, 3, 5, 6)]


def is_repository(folder: Path) -> bool:
    # A worktree or submodule can use a .git file. Never follow its contents.
    try:
        info = (folder / ".git").lstat()
    except (FileNotFoundError, NotADirectoryError):
        return False
    return (not getattr(info, "st_file_attributes", 0) & 0x400
            and (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)))


def _sort_intent(n: str) -> DesktopIntent | None:
    scopes = "|".join(PLACES)
    sort = re.fullmatch(
        fr"(?:(?:open )?({scopes}) (?:and )?)?(?:sort|arrange|order) (?:the )?"
        fr"(?:(?:my )?(?:files|folder|this folder|it|them)(?: in )? ?)?(?:({scopes}) )?"
        r"(?:folder )?by (name|date modified|modified date|date|size|type)(?: (ascending|descending|newest first|oldest first|largest first|smallest first))?", n)
    if sort and not (sort[1] and sort[2]):
        column = "date" if "date" in sort[3] else sort[3]
        direction = "desc" if (sort[4] in {"descending", "newest first", "largest first"}
                               or not sort[4] and column in {"date", "size"}) else "asc"
        return DesktopIntent("sort_folder", "file_explorer", folder_scope=sort[1] or sort[2] or "",
                             column=column, direction=direction)
    return None


def _location_command(raw: str, normalized: str) -> DesktopIntent | None:
    """Keep Explorer paths and repo names out of conversational normalization."""
    app = "file_explorer"
    if normalized in {"list drives", "show drives", "list local drives", "show my drives"}:
        return DesktopIntent("list_drives", app)
    if normalized in {"go up", "go up one level", "open parent folder"}:
        return DesktopIntent("parent_folder", app)
    if normalized in {"open this repo", "open this repository", "open jarvis repo", "open jarvis repository"}:
        return DesktopIntent("open_repository", app, folder_scope="project")
    if normalized in {"open this folder", "open current folder"}:
        return DesktopIntent("reopen", app)
    text = raw.strip()
    choice = re.fullmatch(r"open (?:the )?(first|second|third|fourth|fifth|[1-5]) file[.!]?", text, re.I)
    if choice:
        word = choice[1].lower()
        index = int(word) - 1 if word.isdigit() else "first second third fourth fifth".split().index(word)
        return DesktopIntent("choose_file", app, index=index)
    if text.startswith(("\\", "//")):
        return DesktopIntent("blocked")
    drive = re.fullmatch(r"(?:open |list |show )?([a-z]):", text, re.I)
    if drive:
        kind = "list_folder" if text.lower().startswith(("show ", "list ")) else "open_path"
        return DesktopIntent(kind, app, folder_scope=drive[1].upper() + ":\\")
    # An explicit drive path consumes the entire suffix, including spaces.
    path = re.fullmatch(r'(.*?)("?[a-z]:[\\/].*)', text, re.I)
    if path:
        prefix = path[1].strip()
        if prefix and not re.match(r"^(?:open|reveal|list|show|browse|navigate|go|find|search|sort|arrange|order)\b", prefix, re.I):
            return None
        value = path[2]
        order = None
        if prefix.casefold() in {"sort", "arrange", "order"}:
            order = re.fullmatch(r"(.+) by (.+)", value, re.I)
            if not order:
                return DesktopIntent("blocked")
            value = order[1]
        try:
            location = local_path_text(value)
        except ValueError:
            return DesktopIntent("blocked")
        if prefix.lower() in {"reveal file", "show file", "open file", "open"}:
            ext = PureWindowsPath(location).suffix.lower()
            if ext in DOCUMENTS | SOURCE_NAMES | ARCHIVES:
                kind = "open_file_path" if prefix.lower().startswith("open") else "reveal_file"
                return DesktopIntent(kind, app, folder_scope=location)
            if prefix.lower() != "open":
                return DesktopIntent("blocked")
        if order:
            sort = _sort_intent("sort by " + order[2].casefold())
            if not sort or sort.folder_scope:
                return DesktopIntent("blocked")
            return DesktopIntent("sort_folder", app, folder_scope=location,
                                 column=sort.column, direction=sort.direction)
        if not prefix or re.fullmatch(r"(?:open|browse|go to|navigate to)(?: (?:the )?(?:folder|directory|path|drive))?", prefix, re.I):
            return DesktopIntent("open_path", app, folder_scope=location)
        if re.fullmatch(fr"open (?:the )?{REPO}", prefix, re.I):
            return DesktopIntent("open_repository", app, folder_scope=location)
        if re.fullmatch(r"(?:list|show)(?: files in)?", prefix, re.I):
            return DesktopIntent("list_folder", app, folder_scope=location)
        scoped = re.fullmatch(r"(.+?) (?:in|under|from)", prefix, re.I)
        if not scoped:
            return DesktopIntent("blocked")
        text = scoped[1]
    else:
        if re.search(r"[\\/:]|\.\.", text):
            return None
        text = re.sub(r" for me[.!?]*$", "", text, flags=re.I).rstrip(".!?")
        text = re.sub(r"(?<! in) here$", " in here", text, flags=re.I)
        match = re.fullmatch(fr"(.+?) (?:in|from|under|on) ({'|'.join(PLACES)}|here|this folder|my pc|this pc|[a-z] drive)", text, re.I)
        text, location = (match[1], match[2].casefold()) if match else (text, "")
        if location == "this folder":
            location = "here"
        if location.endswith(" drive"):
            location = location[0].upper() + ":\\"
        drive = re.fullmatch(r"(open|list|show) (?:drive ([a-z])|([a-z]) drive)", text, re.I)
        if drive and not location:
            return DesktopIntent("open_path" if drive[1].lower() == "open" else "list_folder",
                                 app, folder_scope=(drive[2] or drive[3]).upper() + ":\\")
        if not location:
            sort = _sort_intent(normalized.removesuffix(" for me"))
            if sort:
                return sort
    if re.fullmatch(r"(?:list|show) (?:folders|directories)", text, re.I) and location not in {"my pc", "this pc"}:
        return DesktopIntent("list_folders", app, folder_scope=location)
    if re.fullmatch(r"(?:list|find|show) (?:my |all )?(?:git )?(?:repos|repositories)", text, re.I):
        return DesktopIntent("list_repositories", app, folder_scope=location)
    command = re.fullmatch(r"(open|find|search(?: for)?) (.+)", text, re.I)
    if command:
        name = command[2]
        file_query = re.fullmatch(r"(?:my )?files? (?:named |called )?(.+)", name, re.I)
        filename = file_query[1] if file_query else name
        if filename.startswith('"') and filename.endswith('"'):
            filename = filename[1:-1]
        ext = PureWindowsPath(filename).suffix.lower()
        if (file_query and name.lower() not in {"file explorer", "file manager"}) or ext in DOCUMENTS | SOURCE_NAMES | ARCHIVES:
            if not safe_name(filename) or re.search(r'[<>*?|"]', filename) or len(filename) > 180:
                return DesktopIntent("blocked")
            kind = "open_document" if command[1].lower() == "open" else "find_files"
            return DesktopIntent(kind, app, folder_name=filename, folder_scope=location,
                                 extension=ext if ext in DOCUMENTS | SOURCE_NAMES | ARCHIVES else "")
        repo = re.fullmatch(fr"(?:(?:the |my )?{REPO}(?: named | called | )(.+)|(.+?) {REPO})", name, re.I)
        if repo:
            name = repo[1] or repo[2]
            kind = "find_repository"
        elif (location and location not in PLACES) or re.match(r"(?:folder|directory) ", name, re.I):
            files = re.fullmatch(r"(?:my )?files? (?:named |called )?(.+)", name, re.I)
            doc = re.fullmatch(r"(?:(.+?)[. ])?(pdf|docx|xlsx|pptx|txt|rtf)", name, re.I)
            if doc:
                return DesktopIntent("find_document", app, folder_name=doc[1] or "",
                                     folder_scope=location, extension="." + doc[2].lower())
            kind = "find_files" if files else "find_and_open_folder"
            name = files[1] if files else re.sub(r"^(?:folder|directory) | (?:folder|directory)$", "", name, flags=re.I)
        else:
            return None
        if len(name) > 100 or not safe_name(name) or re.search(r'[<>*?|"\x00-\x1f]', name):
            return DesktopIntent("blocked")
        return DesktopIntent(kind, app, folder_scope=location, folder_name=name)
    if path or re.match(r"^(open|find|list|show|search) (?:my |all )?(?:git )?(?:repos?|repositor(?:y|ies))\b", text, re.I):
        return DesktopIntent("blocked")
    return None


def _calculator_target(text: str) -> str:
    """Fold a redundant destination into one target without dropping extra actions."""
    if len(text) > 300 or "calc" not in text.casefold():
        return text
    suffix = re.fullmatch(
        r"(.+?)[\s,.!]+(?:please\s+)?(?:(?:do|perform|calculate|run|enter|type)\s+"
        r"(?:this|it|that|the (?:calculation|expression|above))\s+)?"
        r"(?:in|on|using|inside)\s+(?:the\s+)?(?:windows\s+)?(?:calculator|calc)"
        r"(?:\s+(?:app|application))?(?:\s+please)?[.!\s]*", text, re.I | re.S)
    if suffix and re.search(r"[0-9]", suffix[1]):
        command = suffix[1].strip()
        if re.match(r"^(?:(?:open|launch|start|use)\s+)?(?:the\s+)?(?:windows\s+)?(?:calculator|calc)\b", command, re.I):
            text = command
        elif re.match(r"^(?:type|enter|input|calculate|compute|put|punch|solve|work out|[0-9]+)\b", command, re.I):
            text = "calculator " + command
    return re.sub(r"^((?:(?:open|launch|start|use)\s+)?)(?:the\s+)?(?:windows\s+)?"
                  r"(calculator|calc)\s+(?:app|application)\b", r"\1\2", text, flags=re.I)


def route_command(text: str, session: DesktopSession) -> DesktopIntent | None:
    raw = re.sub(r"^(?:jarvis[ ,]+)?(?:please\s+)?(?:(?:can|could|would) you )?", "", text.lstrip(), flags=re.I)
    n = normalize_command(raw).strip(" .")
    if not n:
        return None
    if re.fullmatch(r"(?:stop|cancel)(?: (?:the |this |that )?task)?|ruk jao|bas karo", n):
        return DesktopIntent("stop")
    if n in {"status", "task status", "last task status"}:
        return DesktopIntent("status")
    if re.fullmatch(r"(?:check|show|review|open) (?:my )?(?:pc|pc health|pc care|laptop|system health|storage|disk space)", n):
        return DesktopIntent("pc_health", "file_explorer")
    if re.fullmatch(r"(?:check|show|find|list|look)(?: me)?(?: my (?:pc|laptop))?(?: for)?(?: my)? (?:malware|viruses|threats|malicious software|defender|unused apps|unused applications|bugs|errors|app errors|crashes)", n):
        section = "apps" if "unused" in n else "errors" if n.endswith(("bugs", "errors", "crashes")) else "security"
        return DesktopIntent("pc_health", "file_explorer", text=section)
    if re.fullmatch(r"(?:clean(?: up)?|clear|free up|review) (?:my )?(?:storage|disk|disk space|temp files|temporary files|junk files|space)", n):
        return DesktopIntent("storage_review", "file_explorer")
    if re.fullmatch(r"(?:find|show|list) (?:my |the )?(?:large|big|biggest|largest) files(?: on my pc)?", n):
        return DesktopIntent("large_files", "file_explorer")
    continuation = re.fullmatch(
        fr"(?:now|ab|abhi)\s+(?:(?:type|enter|input)\s+)?({NUMBER}(?:\s*[+*/×÷x-]\s*{NUMBER})?)",
        n,
    )
    if continuation:
        if session.last_target_application != "calculator" or not session.last_target_handle:
            return DesktopIntent("confirm_calculator")
        return route_command("type " + continuation[1], session)
    if n in {"you have not typed it", "you didn t type it", "you did not type it",
             "try again", "do it", "dobara karo"}:
        return DesktopIntent("recover")
    if re.match(r"^(?:how|why|when|where|should|could i|can i|if|explain)\b", n):
        return None
    # A quoted instruction, question or trailing second action cannot authorize a close.
    # Normalization drops punctuation and non-Latin text. Never drop a possible
    # qualifier (including negation) from an instruction that closes a window.
    close = (n.removesuffix(" for me")
             if re.fullmatch(r"[A-Za-z ,\t\r\n]+[.!?]*\s*", raw) else "")
    save_all = r"save (?:all(?: (?:the |my )?(?:files|tabs|documents))?|everything)"
    if re.fullmatch(fr"(?:(?:close|exit|quit) notepad and {save_all}|"
                    fr"{save_all} (?:in notepad )?(?:and|then|and then) close notepad|"
                    r"notepad (?:ko )?save (?:karke )?(?:and )?(?:band|close))", close):
        return DesktopIntent("notepad_save_close", "notepad")
    match = re.fullmatch(r"(?:close|exit|quit) (?:the )?(calculator|notepad)(?: app| window)?|"
                         r"(calculator|notepad) (?:ko )?(?:close|band)", close)
    if match:
        app = match[1] or match[2]
        return DesktopIntent(app + "_close", app)
    if re.match(r"^(?:close|quit|exit|force close|kill|save all)\b", n):
        return DesktopIntent("close_help")
    # Match command delimiters against the original string. The payload is opaque.
    note = re.fullmatch(
        r"(?:(?:open|launch|start)\s+notepadd?|notepadd?\s+(?:kholo|open))"
        r"[, ]+(?:(?:and|aur)\s+)?(.+)", raw, re.I | re.S)
    target_text = _calculator_target(raw)
    if note or (session.last_target_application == "notepad" and target_text == raw
                and not re.search(r" (?:in|into|on) calculator$", n) and
                re.match(r"^(?:type|write|isme|usme|likho)\b", raw, re.I)):
        clause = note[1] if note else re.sub(r"^(?:isme|usme)\s+", "", raw, flags=re.I)
        typed = re.fullmatch(r"(?:type|write|likho)(?: karo)?[ \t:](.*)", clause, re.I | re.S)
        if not typed:
            typed = re.fullmatch(r"(.+?)\s+(?:likho|type karo)[.! ]*", clause, re.I | re.S)
        if typed and typed[1].strip() and n not in {"type this", "usme likho"}:
            return DesktopIntent("notepad_type", "notepad", text=typed[1], followup=not note)
        return DesktopIntent("clarify")

    if n in {"open applications folder", "open apps folder", "open windows applications folder",
             "open apps", "open applications", "open all apps", "browse installed apps"}:
        return DesktopIntent("apps_folder", "installed")
    location_intent = _location_command(raw, n)
    if location_intent:
        return location_intent
    if target_text != raw:
        raw = target_text
        n = normalize_command(raw).strip(" .")
    # A pasted Markdown multiplication escape is safe only between digits.
    if re.search(r"[\\:]|\.\.", re.sub(r"(?<=\d)\\(?=\*\s*\d)", "", raw)):
        return DesktopIntent("blocked") if re.match(r"^(open|find|search|type|enter|launch|start|list|show|sort|browse|navigate|go)\b", n) else None
    n = n.replace("file explorer", "explorer")
    for alias, app in (("calculator", "calculator"), ("notepad", "notepad"), ("explorer", "file_explorer")):
        if re.fullmatch(fr"(?:minimi[sz]e {alias}|{alias} (?:ko )?minimi[sz]e)", n):
            return DesktopIntent(app + "_minimize", app)
        if re.fullmatch(fr"(?:(?:restore|switch to|bring up) {alias}|wapas {alias} open|{alias} (?:ko )?restore)", n):
            return DesktopIntent(app + "_restore", app)
        if re.fullmatch(fr"(?:(?:open|launch|start) {alias}|{alias} (?:ko )?open)", n):
            if alias == "explorer":
                return DesktopIntent("open_known_folder", app, folder_scope="downloads")
            return DesktopIntent(app + "_open", app)

    if n in {"open windows search", "open search", "open search bar", "open windows search bar",
             "search bar open", "windows search open"}:
        return DesktopIntent("search_open", "windows_search")
    if n in {"open file manager", "open my files", "file manager open"}:
        return DesktopIntent("open_known_folder", "file_explorer", folder_scope="downloads")
    launch = re.fullmatch(r"(?:(?:open|launch|start|bring up|switch to) (.+?)(?: app)?|(.+?) (?:ko )?open)", n)
    if launch:
        name = APP_ALIASES.get(launch[1] or launch[2])
        if name:
            return DesktopIntent("installed_open", "installed", app_name=name)
    if n in {"clear calculator", "calculator clear"}:
        return DesktopIntent("calculator_clear", "calculator")
    button = re.fullmatch(r"(?:press|click|hit) (zero|one|two|three|four|five|six|seven|eight|nine|[0-9]) (?:in|on) calculator", n)
    if button:
        names = "zero one two three four five six seven eight nine".split()
        digit = button[1] if button[1].isdigit() else str(names.index(button[1]))
        return DesktopIntent("calculator_press", "calculator", digits=digit)
    clause = re.sub(r"^(?:(?:open|launch|start) calculator|calculator(?: open)?) (?:and )?", "", n)
    clause = re.sub(r" (?:in|into|on) calculator$", "", clause)
    clause = re.sub(r" and tell me the answer$", "", clause)
    explicit = "calculator" in n.split()
    value = re.fullmatch(fr"(?:(?:isme|usme) )?(?:(type|enter|input|write|append) ({NUMBER})|({NUMBER}) (?:type|enter))", clause)
    if value:
        if not explicit and session.last_target_application != "calculator":
            return DesktopIntent("clarify")
        kind = "calculator_append" if value[1] == "append" else "calculator_type"
        return DesktopIntent(kind, "calculator", digits=value[2] or value[3], followup=not explicit)
    # "Type 24*28" requests a verified Calculator result. Only the full
    # two-operand grammar below may convert typed text into arithmetic.
    typed_expr = re.fullmatch(
        r"(?:(?:isme|usme) )?(?:(?:type|enter|input|write) (.+)|(.+) (?:type|enter))", clause
    )
    if typed_expr:
        if not explicit and session.last_target_application != "calculator":
            return DesktopIntent("clarify")
        expr = typed_expr[1] or typed_expr[2]
    else:
        expr = re.sub(r"^(?:calculate|compute|what is|what s) ", "", clause)
    for pattern, op in ((r"multiplied by|multiply by|times|guna|x|×", "*"),
                        (r"divided by|divide by|÷", "/"), ("plus", "+"), ("minus", "-")):
        expr = re.sub(pattern, op, expr)
    match = re.fullmatch(fr"({NUMBER})\s*([+*/-])\s*({NUMBER}|zero)", expr)
    if match:
        expression = f"{match[1]} {match[2]} {match[3].replace('zero', '0')}"
        if n.startswith(("what is ", "what s ")):
            return DesktopIntent("calculate", expression=expression)
        return DesktopIntent("calculator_calculate", "calculator", expression=expression,
                             followup=bool(typed_expr and not explicit))
    if typed_expr:
        return DesktopIntent("clarify")

    if (re.match(r"^(?:open|launch|start|find|search|list|navigate)\b", n) or n.endswith(" open")) and (
        re.search(r"[\\/:]|\.{2}", raw) or re.search(r"\.(?:cmd|bat|exe|ps1|vbs|lnk|url|msi|js)\b", raw, re.I)
    ):
        return DesktopIntent("blocked")

    explorer = "file_explorer"
    # Strip conversational suffixes only after handling literal typing.
    n = re.sub(r" for me$", "", n)
    reveal = re.fullmatch(
        r"(?:show|select|highlight) (?:the )?(?:matching )?(them|matches|files|pdfs)"
        fr"(?: in (explorer|{'|'.join(PLACES)}))?", n)
    if reveal:
        return DesktopIntent("show_matches", explorer,
                             folder_scope="" if reveal[2] in (None, "explorer") else reveal[2],
                             extension=".pdf" if reveal[1] == "pdfs" else "")
    if n == "show in explorer":
        return DesktopIntent("show_matches", explorer)
    if n in {"go back", "wapas jao"}:
        return DesktopIntent("back", explorer)
    if n in {"wahi folder open", "open that folder"}:
        return DesktopIntent("reopen", explorer)
    ordinal = re.fullmatch(r"(?:open )?(?:the )?(first|second|third|fourth|fifth)(?: one)?", n)
    if ordinal:
        return DesktopIntent("choose", explorer, index="first second third fourth fifth".split().index(ordinal[1]))
    scopes = "|".join(PLACES)
    search = re.fullmatch(fr"(?:find|search(?: for)?) (?:my )?files? (?:named |called )?(.+?) (?:in|from) ({scopes})", n)
    if search:
        return DesktopIntent("find_files", explorer, folder_scope=search[2], folder_name=search[1])
    if n in {"list files", "show files", "list this folder", "show my files"}:
        return DesktopIntent("list_folder", explorer)
    if n in {"list approved apps", "what apps can you open"} or re.fullmatch(
            r"(list|show) (?:me )?(?:all )?(?:my )?(?:installed )?(apps|applications|programs)", n):
        return DesktopIntent("catalog")
    app_search = re.fullmatch(r"(?:search apps for|find app|search(?: for)?) (.+)", n)
    if app_search and (app_search[1] in APP_ALIASES or n.startswith(("find app ", "search apps for "))):
        return DesktopIntent("catalog", folder_name=app_search[1])
    simple = re.fullmatch(fr"(open|list|show) (?:files in )?({scopes})(?: folder)?|({scopes}) (?:folder )?open", n)
    if simple:
        return DesktopIntent("list_folder" if simple[1] in {"list", "show"} else "open_known_folder",
                             explorer, folder_scope=simple[2] or simple[3])
    scoped = re.fullmatch(fr"(?:open|find|search(?: for)?) (.+?) (?:from|in|under) ({scopes})", n)
    reverse = re.fullmatch(fr"(?:open )?({scopes}) (?:me|mein|and find|and open) (.+?)(?: open)?", n)
    general = re.fullmatch(r"(?:open|find|search(?: for)?) (.+(?:folder|directory|pdf|docx|xlsx|txt|rtf|pptx)|handouts?)", n)
    if not general:
        general = re.fullmatch(r"(.+ (?:folder|directory)) open", n)
    if scoped or reverse or general:
        name, scope = ((scoped[1], scoped[2]) if scoped else
                       (reverse[2], reverse[1]) if reverse else (general[1], ""))
        if " and " in name or len(name) > 100:
            return DesktopIntent("clarify")
        name = re.sub(r"^(?:a |the |my )| (?:folder|directory)$", "", name)
        doc = re.fullmatch(r"(?:(.+?)[. ])?(pdf|docx|xlsx|txt|rtf|pptx)", name)
        return DesktopIntent("find_document" if doc else "find_and_open_folder", explorer,
                             folder_scope=scope, folder_name=(doc[1] or "") if doc else name,
                             extension="." + doc[2] if doc else "")
    if re.match(r"^(?:open|type|enter|launch|start|switch to|append|isme|usme|press|click|run|delete|install|send|upload|rename|move|save|overwrite|download|execute|email|transfer|search the web|google)\b", n):
        return DesktopIntent("clarify")
    terms = re.fullmatch(r"(?:search for|find files named|search) ([a-z0-9 .-]{2,80})", n)
    if terms and not re.search(r"\b(?:web|online|google|internet|app|apps|and|then|from|in)\b", terms[1]):
        return DesktopIntent("find_files", explorer, folder_name=terms[1])
    if re.match(r"^(?:search|find|sort|arrange) ", n):
        return DesktopIntent("search_help")
    return None


def calculator_candidate(text: str) -> tuple[DesktopIntent, str] | None:
    """Bind the only possible action and operands before asking about phrasing."""
    text = _calculator_target(text.strip())
    if len(text) > 240 or not re.fullmatch(r"[a-zA-Z0-9 \t.,+*/×÷!-]+", text):
        return None
    raw = re.sub(r"[ \t]+", " ", text.strip().casefold()).rstrip(".! ")
    raw = re.sub(r"^(?:jarvis[, ]+)?(?:please )?(?:(?:can|could|would) you )?", "", raw)
    app = r"(?:calculator|calc)"
    if not re.match(fr"^(?:(?:open|launch|start|use) (?:the )?{app}\b|{app}\b|(?:put|enter|type|calculate|solve|work out)\b.* (?:on|in|using|into) (?:the )?{app}$)", raw):
        return None
    if len(re.findall(fr"\b{app}\b", raw)) != 1:
        return None
    match = re.search(fr"(?<!\S)({NUMBER})(?:\s*(times|multiplied by|divided by|plus|minus|[x+*/×÷-])\s*({NUMBER}))?(?!\S)", raw)
    if not match or any(len(n.replace(".", "")) > 16 for n in (match[1], match[3] or "")):
        return None
    remaining = raw[:match.start()] + " " + raw[match.end():]
    # Positive command vocabulary excludes other applications, negations,
    # secondary actions, residual numbers and injected instructions.
    vocabulary = set((
        "open start launch use using the calculator calc and in on into for me please "
        "can could you put punch key type enter input show display do solve calculate "
        "work out give answer result to of this that number sum product quick quickly "
        "just kindly now go ahead with get find evaluate run through arithmetic "
        "kholo khol kar karo do aur isko mein me ye iska jawab batao daal dalo likho"
    ).split())
    words = set(remaining.replace(",", " ").split())
    verbs = {"put", "punch", "key", "type", "enter", "input", "show", "display", "do",
             "solve", "calculate", "work", "give", "evaluate", "run", "daal", "dalo", "likho", "batao"}
    if not words <= vocabulary or not words & verbs:
        return None
    if match[2]:
        candidate = route_command("calculate " + match[0], DesktopSession())
        if not candidate or candidate.kind != "calculator_calculate":
            return None
        marker = "EXPRESSION"
    else:
        candidate = DesktopIntent("calculator_type", "calculator", digits=match[1])
        marker = "NUMBER"
    return candidate, raw[:match.start()] + marker + raw[match.end():]


def _normalize_name(value: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKC", value).casefold() if c.isalnum())


def _folder_match_score(query: str, name: str) -> int:
    if name.casefold() == query.casefold():
        return 6
    target, candidate = _normalize_name(query), _normalize_name(name)
    if not candidate or not target:
        return 0
    if candidate == target:
        return 5
    if candidate + "s" == target or target + "s" == candidate:
        return 4
    if candidate.startswith(target):
        return 3
    if len(target) >= 3 and target in candidate:
        return 2
    if (len(target) >= 5 and abs(len(target) - len(candidate)) <= 2
            and difflib.SequenceMatcher(a=target, b=candidate).ratio() >= 0.85):
        return 1
    return 0


def safe_name(name: str) -> bool:
    return (bool(name) and not name.startswith(".") and not name.endswith((" ", "."))
            and name.casefold() not in {"$recycle.bin", "system volume information", "programdata",
                                        "user data", "login data", "vault", "protect", "sam"}
            and not re.search(r"[\\/:]|password|credential|private.?key|secret|token|wallet|^appdata$|^cookies$", name, re.I)
            and not any(ord(c) < 32 for c in name))


def checked_path(path: Path, root: Path, *, document=False, source_name=False) -> Path:
    if (not root.is_absolute() or str(root).startswith(("\\\\", "//"))
            or ".." in path.parts or ".." in root.parts or ":" in str(path)[len(path.drive):]):
        raise ValueError("Invalid location.")
    parts = path.relative_to(root).parts
    if not all(safe_name(x) for x in parts):
        raise ValueError("Restricted location.")
    for item in (*reversed(path.parents), path):
        info = item.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ValueError("Links and redirected entries are excluded.")
    if document:
        extensions = DOCUMENTS | SOURCE_NAMES | ARCHIVES if source_name else DOCUMENTS
        if (not path.is_file() or path.suffix.casefold() not in extensions or info.st_nlink != 1
                or getattr(info, "st_file_attributes", 0) & 0x1006):
            raise ValueError("Invalid document.")
    elif not path.is_dir():
        raise ValueError("Invalid directory.")
    # Each existing component was inspected without following links. Resolve
    # only at the action boundary, not for each visited search directory.
    path.resolve(strict=True).relative_to(root.resolve(strict=True))
    return path


def _search(query, roots, *, documents=False, extension="", max_entries=10000,
            max_depth=10, max_dirs=750, seconds=4, cancel=None, alternatives=False,
            related_files=None, repositories=False, broad=False):
    if (not query and not extension and not repositories) or (query and not safe_name(query)):
        return [], True
    deadline = time.monotonic() + seconds
    approved = tuple(dict.fromkeys(roots))
    queue = deque((root, root, 0) for root in approved)
    visited = set()
    matches = {}
    related = {}
    complete = True
    entries = dirs = 0

    def check():
        if cancel and cancel.is_set():
            raise InterruptedError("Search cancelled.")
        if entries > max_entries or dirs > max_dirs or time.monotonic() >= deadline:
            raise FolderSearchLimit("Search limit reached. Narrow the location.")

    while queue:
        directory, root, depth = queue.popleft()
        if directory in visited:
            continue
        visited.add(directory)
        dirs += 1
        try:
            check()
            if depth == 0:
                checked_path(directory, root)
                if repositories and is_repository(directory):
                    score = _folder_match_score(query, directory.name) if query else 6
                    if score:
                        matches[directory] = score
            else:
                # Recheck each component, including the approved root, before descending.
                current = directory
                while True:
                    info = current.lstat()
                    if not stat.S_ISDIR(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
                        raise ValueError("Directory changed during search.")
                    if current == root:
                        break
                    current = current.parent
            with os.scandir(directory) as scan:
                for entry in scan:
                    entries += 1
                    check()
                    if not safe_name(entry.name) or ((broad or repositories) and entry.name.casefold() in {
                        "windows", "program files", "program files (x86)", "node_modules",
                        "__pycache__", "venv", "windowsapps", "recovery", "perflogs",
                    }):
                        continue
                    info = entry.stat(follow_symlinks=False)
                    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x1406:
                        continue
                    candidate = Path(entry.path)
                    if stat.S_ISDIR(info.st_mode):
                        if depth < max_depth:
                            queue.append((candidate, root, depth + 1))
                        else:
                            complete = False
                        if documents or repositories:
                            if repositories:
                                score = _folder_match_score(query, entry.name) if query else 6
                                if score and is_repository(candidate):
                                    matches[candidate] = score
                            continue
                        name = entry.name
                    elif ((documents or related_files is not None) and stat.S_ISREG(info.st_mode)
                          and (candidate.suffix.lower() in DOCUMENTS or
                               (documents and candidate.suffix.lower() in SOURCE_NAMES | ARCHIVES))
                          and (not extension or candidate.suffix.lower() == extension)):
                        name = candidate.stem
                        if not documents:
                            # Keep only strong filename suggestions. They never count as folders.
                            score = _folder_match_score(query, name)
                            if score >= 2 and candidate.lstat().st_nlink == 1:
                                related[candidate] = score
                            continue
                    else:
                        continue
                    if documents and query.casefold().endswith(candidate.suffix.casefold()):
                        name = candidate.name
                    score = _folder_match_score(query, name) if query else 6
                    if score:
                        matches[candidate] = score
        except FolderSearchLimit:
            if not matches and not related:
                raise
            complete = False
            break
        except InterruptedError:
            raise
        except PermissionError:
            if depth == 0 and not broad:
                raise
            complete = False
        except (OSError, ValueError):
            complete = False
    if not matches and related_files is not None:
        for candidate in sorted(related, key=lambda p: (-related[p], len(p.parts), str(p).casefold()))[:5]:
            if cancel and cancel.is_set():
                raise InterruptedError("Search cancelled.")
            root = next(r for r in approved if candidate.is_relative_to(r))
            try:
                related_files.append(checked_path(candidate, root, document=True))
            except (OSError, ValueError):
                complete = False
    if not matches:
        return [], complete
    best = max(matches.values())
    minimum = min(best, 3) if alternatives else best
    ordered = sorted((p for p in matches if matches[p] >= minimum),
                     key=lambda p: (-matches[p], str(p).casefold()))
    validated = []
    for candidate in ordered[:10]:
        if cancel and cancel.is_set():
            raise InterruptedError("Search cancelled.")
        try:
            root = next(r for r in approved if candidate.is_relative_to(r))
            checked_path(candidate, root, document=documents, source_name=documents)
            if not repositories or is_repository(candidate):
                validated.append(candidate)
        except (OSError, ValueError):
            complete = False
    return validated, complete


def find_matching_folders(query: str, roots: Iterable[Path], **options):
    return _search(query, roots, **options)


def find_matching_documents(query: str, roots: Iterable[Path], **options):
    return _search(query, roots, documents=True, **options)
