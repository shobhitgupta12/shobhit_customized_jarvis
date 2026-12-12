"""Build narrowly scoped spelling suggestions before consulting local Ollama."""
from __future__ import annotations

import re
from dataclasses import dataclass

from .desktop import APP_ALIASES, NUMBER, PLACES, DesktopIntent, DesktopSession, route_command


@dataclass(frozen=True)
class Correction:
    intent: DesktopIntent
    wording: str       # Only command words and placeholders go to the model.
    suggestion: str

    @property
    def display(self) -> str:
        return {
            "calculator_calculate": "Calculate the expression in Calculator",
            "calculator_type": "Enter your number in Calculator",
            "notepad_type": "Type your text in Notepad",
            "find_and_open_folder": "Open the requested folder",
            "find_repository": "Open the requested repository",
            "find_files": f"Find matching files in {self.intent.folder_scope.title()}",
        }.get(self.intent.kind, self.suggestion)


_OPEN = ("open", "launch", "start", "kholo")
_CALCULATE = ("calculate", "compute", "solve")
_VERBS = (*_OPEN, "minimize", "restore", "sort", "list", "show", "find", "search", *_CALCULATE)
_TYPE = ("type", "enter", "input", "write", "likho")
_WINDOWS = {"calculator": "Calculator", "calc": "Calculator", "notepad": "Notepad",
            "explorer": "File Explorer", "file explorer": "File Explorer"}
_PLACES = {p: p.title() for p in PLACES}
_TARGETS = {
    **APP_ALIASES, **_WINDOWS, **_PLACES,
    "file manager": "File Explorer", "search": "Windows Search",
    "search bar": "Windows Search", "windows search": "Windows Search",
    "windows search bar": "Windows Search",
}
_ALLOWED = {
    "calculator_open", "calculator_type", "calculator_calculate", "notepad_open",
    "notepad_type", "installed_open", "search_open", "open_known_folder",
    "list_folder", "list_folders", "list_repositories", "sort_folder", "find_and_open_folder",
    "find_repository", "find_files",
    "calculator_minimize", "calculator_restore", "notepad_minimize",
    "notepad_restore", "file_explorer_minimize", "file_explorer_restore",
}
_PREFIX = re.compile(
    r"^(?:jarvis[, ]+)?(?:(?:please|plese|plz|pls|kindly|(?:can|could|would) (?:you|u))\s+){0,2}",
    re.I | re.ASCII,
)
_VALUE = re.compile(fr"({NUMBER})(?:[ \t]*(?:[+*/×÷x-]|\\\*|times|plus|minus)[ \t]*({NUMBER}))?", re.I | re.ASCII)


def _distance(word: str, target: str) -> int:
    """Small edit distance counting an adjacent transposition as one typo."""
    if word == target:
        return 0
    if min(len(word), len(target)) < 3 or abs(len(word) - len(target)) > 2:
        return 3
    previous = list(range(len(target) + 1))
    before = []
    for i, a in enumerate(word, 1):
        row = [i]
        for j, b in enumerate(target, 1):
            cost = min(row[-1] + 1, previous[j] + 1, previous[j-1] + (a != b))
            if i > 1 and j > 1 and word[i-2] == b and a == target[j-2]:
                cost = min(cost, before[j-2] + 1)
            row.append(cost)
        before, previous = previous, row
    return previous[-1]


def _nearest(phrase: str, choices: dict[str, str]) -> str | None:
    """Require a unique destination. Short names allow transpositions only."""
    if phrase in choices:
        return choices[phrase]
    if not re.fullmatch(r"[a-z]+(?: [a-z]+){0,3}", phrase) or len(phrase) > 32:
        return None
    words = phrase.split()
    best, matches = 3, set()
    for alias, name in choices.items():
        parts = alias.split()
        if len(parts) != len(words):
            continue
        cost = 0
        for word, target in zip(words, parts):
            if min(len(word), len(target)) <= 4 and sorted(word) != sorted(target):
                break
            cost += _distance(word, target)
        else:
            if cost <= best and cost <= (2 if len(alias) >= 8 else 1):
                if cost < best:
                    best, matches = cost, set()
                matches.add(name)
    return next(iter(matches)) if len(matches) == 1 else None


def _verb(word: str, choices: tuple[str, ...]) -> str | None:
    # Keep short everyday words such as "pen", "oven" and "lost" out of routing.
    if word in choices:
        return word
    if word in {"pen", "oven", "often", "lost", "shot", "star", "soft", "short", "last", "list"}:
        return None
    matches = [v for v in choices if (word[:1] == v[:1] or word[:2] == v[1::-1])
               and _distance(word, v) == 1]
    return matches[0] if len(matches) == 1 else None


def _bind(command: str, wording: str, suggestion: str = "") -> Correction | None:
    # No session-dependent input, path, save or close action can be proposed.
    intent = route_command(command, DesktopSession())
    if not intent or intent.kind not in _ALLOWED or intent.followup:
        return None
    return Correction(intent, wording, suggestion or command)


def _numeric(prefix: str, payload: str, *, expression_only=False, suffix="") -> Correction | None:
    value = re.sub(r"(?: for me| please)?[.!?]?$", "", payload.strip(), flags=re.I)
    match = _VALUE.fullmatch(value)
    if not match or (expression_only and not match[2]):
        return None
    if any(len(n.replace(".", "")) > 16 for n in match.groups() if n):
        return None
    marker = "EXPRESSION" if match[2] else "NUMBER"
    return _bind("Open Calculator and type " + value, prefix + " " + marker + suffix,
                 "Open Calculator and type " + marker)


def looks_like_typo(message: str) -> bool:
    """Keep malformed imperatives out of ordinary chat, including literal payloads."""
    first = re.split(r"\s+", _PREFIX.sub("", message.lstrip()), maxsplit=1)[0].lower()
    return first.isascii() and first.isalpha() and bool(
        _verb(first, _OPEN) or first in {"clsoe", "colse", "clse", "srot", "tyep", "tpye"})


def correction_candidate(message: str) -> Correction | None:
    """Called only after exact routing and existing Calculator aliases miss."""
    raw = _PREFIX.sub("", message.lstrip())
    # Split at one delimiter. Everything after it is literal, even trailing spaces.
    typed = re.fullmatch(
        r"([a-z]+)[ \t]+(?:(?:my|the) )?([a-z]+)[, \t]+"
        r"(?:(and then|and|adn|aur|then)[ \t]+)?([a-z]+)[ \t:](.+)", raw, re.I | re.S | re.ASCII)
    if typed and _verb(typed[1].lower(), _OPEN):
        app = _nearest(typed[2].lower(), _WINDOWS)
        action = _verb(typed[4].lower(), (*_TYPE, *_CALCULATE))
        prefix = raw[:typed.end(4)]
        if app == "Notepad" and action in _TYPE and typed[5].strip():
            return _bind("Open Notepad and type " + typed[5], prefix + " TEXT",
                         "Open Notepad and type TEXT")
        if app == "Calculator" and action:
            return _numeric(prefix, typed[5], expression_only=action in _CALCULATE)
    if len(raw) > 140 or not raw.replace("×", "*").replace("÷", "/").isascii():
        return None
    words = re.sub(r"[!?.]$", "", " ".join(raw.lower().split()))
    words = re.sub(r" (?:for me|please|pls|plz)$", "", words)
    first, _, rest = words.partition(" ")
    if _verb(first, _TYPE):
        value, _, app = rest.rpartition(" in ")
        if value and _nearest(app, _WINDOWS) == "Calculator":
            return _numeric(first, value, suffix=" in " + app)
        return None
    verb = _verb(first, _VERBS)
    if words.startswith(("pull up ", "bring up ")):
        verb, rest = "open", words.split(" ", 2)[2]
    elif not verb and _verb(words.split(" ")[-1], ("open", "kholo")):
        verb, rest = "open", words.rpartition(" ")[0].removesuffix(" ko")
    if not verb or not rest:
        return None
    rest = re.sub(r"^(?:my|the) ", "", rest)
    if verb in _CALCULATE:
        return _numeric(first, rest, expression_only=True)
    if verb in {"find", "search"}:
        query = re.fullmatch(r"(?:for )?files? named ([a-z0-9-]{2,50}) in ([a-z]+)", rest)
        if query and (place := _nearest(query[2], _PLACES)):
            return _bind(f"Find files named {query[1]} in {place}",
                         f"{first} files named NAME in {query[2]}", f"Find files named NAME in {place}")
        return None
    if verb == "sort":
        scope, _, column = rest.partition(" by ")
        place = _nearest(scope, _PLACES)
        keys = {c: c for c in ("name", "date", "size", "type", "date modified")}
        key = _nearest(column, {**keys, "sze": "size"})
        return _bind(f"Sort {place} by {key}", words) if place and key else None
    if verb in {"list", "show"}:
        choices = (*PLACES, "folders", "repos", "repositories")
        name = _nearest(rest, {c: c for c in choices})
        return _bind("List " + name, words) if name else None
    if verb in _OPEN:
        named = re.fullmatch(r"([a-z][a-z0-9_-]{1,49}) (folder|repo|repository)", rest)
        if named:
            name, kind = named.groups()
            if kind == "folder" and (place := _nearest(name, _PLACES)):
                return _bind("Open " + place, words)
            if name in {"no", "not", "never", "any", "some", "that", "this", "all", "another"}:
                return None
            return _bind(f"Open {name} {kind}", words.replace(name + " " + kind, "NAME " + kind),
                         f"Open NAME {kind}")
        target = _nearest(rest.removesuffix(" app"), _TARGETS)
        return _bind("Open " + target, words) if target else None
    target = _nearest(rest, _WINDOWS)
    return _bind(f"{verb.title()} {target}", words) if target else None
