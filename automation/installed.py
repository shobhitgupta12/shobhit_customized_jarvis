"""Match user-supplied launch requests against Windows registrations only."""
from __future__ import annotations

import re
from collections import defaultdict

from .corrections import Correction, _OPEN, _PREFIX, _nearest, _verb
from .desktop import APP_ALIASES, DesktopIntent


ALIASES = {
    "github": "GitHub Desktop", "docker": "Docker Desktop", "mongodb": "MongoDB Compass",
    "mysql workbench": "MySQL Workbench 8.0 CE", "windows settings": "Settings",
    "windows camera": "Camera", "windows task manager": "Task Manager",
    "solitaire": "Solitaire & Casual Games", "xbox app": "XBOX", "claude desktop": "Claude",
}
_NAME = re.compile(r"[^\W_][\w .&()+,-]{0,95}")
_UNSAFE = re.compile(
    r"\b(?:cmd|terminal|powershell|pwsh|bash|shell|run|setup|install|uninstall|password|"
    r"credentials?|admin|execute|script|elevated|command prompt|do not|never|don t|not|then|and|"
    r"or|type|send|delete|save|close|folder|file|repo|repository)\b", re.I)


def launch_query(message: str) -> str:
    """Accept one explicit app name, without paths, arguments or other instructions."""
    if len(message) > 150:
        return ""
    text = _PREFIX.sub("", message.lstrip()).strip().lower()
    text = re.sub(r"(?: for me| please)?[.!?]?$", "", text)
    text = " ".join(text.split())
    verb, _, rest = text.partition(" ")
    if text.startswith(("bring up ", "switch to ", "pull up ")):
        rest = text.split(" ", 2)[2]
    elif not _verb(verb, _OPEN):
        rest, _, verb = text.rpartition(" ")
        if not _verb(verb, ("open", "kholo")):
            return ""
        rest = rest.removesuffix(" ko")
    name = re.sub(r"^(?:the |my |app |application )", "", rest)
    if (not _NAME.fullmatch(name) or _UNSAFE.search(name) or name in {"note", "app", "apps"}
            or re.search(r"\.\.| -|\.(?:exe|bat|cmd|ps1|vbs|msi|com|lnk|url|js)\b", name)):
        return ""
    return name


def _compact(value):
    return "".join(c for c in value.casefold() if c.isalnum())


def inventory(result):
    """Never accept a command line, path, or executable from the app list."""
    if (result.get("verified") is not True or not isinstance(result.get("names"), list)
            or not isinstance(result.get("discovered", []), list)):
        raise ValueError("Unverified application list")
    records = defaultdict(list)
    for item in result.get("discovered", []):
        if not isinstance(item, dict) or set(item) != {"name", "registration"}:
            raise ValueError("Invalid application record")
        name, key = item["name"], item["registration"]
        if (not isinstance(name, str) or not _NAME.fullmatch(name) or _UNSAFE.search(name)
                or not isinstance(key, str) or not re.fullmatch("[a-f0-9]{64}", key)):
            continue
        records[name].append(key)
    return records


def matching_names(result, query):
    records = inventory(result)
    registered = {name for name in records if len(records[name]) == 1}
    registered.update(name for name in result["names"] if name in APP_ALIASES.values()
                      or name in ("Calculator", "Notepad", "File Explorer"))
    names = {name for name in registered if _compact(query) in _compact(name)}
    for alias, name in {**APP_ALIASES, **ALIASES}.items():
        if name in registered and _compact(query) in _compact(alias):
            names.add(name)
    return sorted(names, key=str.casefold)


def resolve_launch(message, result):
    """Return a bound intent and optionally a spelling check for one unique near match."""
    query = launch_query(message)
    if not query:
        raise LookupError("Give one installed application name.")
    records = inventory(result)
    exact = [name for name in records if _compact(query) == _compact(name)]
    if not exact:
        wanted = ALIASES.get(query, query.removesuffix(" app"))
        exact = [name for name in records if _compact(wanted) == _compact(name)]
    verb = _PREFIX.sub("", message.lstrip()).casefold().split()[0]
    repaired = verb not in (*_OPEN, "bring", "switch", "pull") and not re.search(
        r"\b(open|kholo)[.!?]*\s*$", message, re.I)
    if not exact:
        choices = {name.casefold(): name for name in records}
        near = _nearest(query, choices)
        if near:
            exact = [near]
            repaired = True
    if len(exact) != 1:
        matches = exact or matching_names(result, query)
        if matches:
            raise LookupError("Use the full app name. Matches include " + ", ".join(matches[:8]) + ".")
        raise LookupError("I couldn’t verify that app. Try “List apps” or “Open Applications folder”.")
    name = exact[0]
    if len(records[name]) != 1:
        raise LookupError("Multiple registrations share that name. Use “Open Applications folder” to choose.")
    intent = DesktopIntent("discovered_open", "installed", app_name=name, registration=records[name][0])
    return intent, Correction(intent, message, "Open " + name) if repaired else None
