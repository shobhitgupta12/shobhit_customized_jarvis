"""Local, opt-in Markdown project notes. No file discovery or model write tool."""
from __future__ import annotations

import re
import sqlite3
import uuid
from datetime import datetime
from pathlib import PureWindowsPath

from automation.desktop import checked_path, safe_name


def note_request(text):
    save = re.fullmatch(r"(?:save (?:a )?project note|project note)(?:\s*:\s*|\s+)(.+)", text, re.I | re.S)
    if save:
        return "save", save[1].strip()
    if re.fullmatch(r"(?:show|list) (?:my )?project notes[.!?]*", text, re.I):
        return "list", ""
    if re.fullmatch(r"where did we leave off[.!?]*", text, re.I):
        return "resume", ""
    search = re.fullmatch(r"(?:find|search) project notes (?:for |about )?(.{1,150})", text, re.I)
    if search:
        return "search", search[1].strip()
    return None


def _valid_name(name):
    return (isinstance(name, str) and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9 _-]{0,47}", name)
            and safe_name(name) and not PureWindowsPath(name).is_reserved())


class Notebooks:
    def __init__(self, database, sensitive_terms):
        self.db = database
        self.root = database.path.absolute().parent
        self.sensitive = sensitive_terms
        with database.connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS projects (
                    id TEXT PRIMARY KEY, name TEXT UNIQUE COLLATE NOCASE NOT NULL
                );
                CREATE TABLE IF NOT EXISTS project_chats (
                    conversation_id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id)
                );
                INSERT OR IGNORE INTO project_chats(conversation_id, project_id)
                    SELECT id, id FROM projects;
                CREATE TABLE IF NOT EXISTS project_notes (
                    id INTEGER PRIMARY KEY, project TEXT NOT NULL, filename TEXT UNIQUE NOT NULL
                );
                CREATE INDEX IF NOT EXISTS project_notes_recent ON project_notes(project, id);
            """)

    def projects(self):
        with self.db.connection() as db:
            return [dict(r) for r in db.execute("SELECT id, name FROM projects ORDER BY name")]

    def project(self, key):
        with self.db.connection() as db:
            row = db.execute("SELECT name FROM projects WHERE id = ?", (key,)).fetchone()
        return row["name"] if row else None

    def project_id(self, conversation_id):
        with self.db.connection() as db:
            row = db.execute("SELECT project_id FROM project_chats WHERE conversation_id = ?",
                             (conversation_id,)).fetchone()
        return row["project_id"] if row else None

    def new_chat(self, project_id):
        if not self.project(project_id):
            raise ValueError("Unknown project.")
        key = str(uuid.uuid4())
        with self.db.connection() as db:
            db.execute("INSERT INTO project_chats(conversation_id, project_id) VALUES (?, ?)", (key, project_id))
        return key

    def chats(self, project_id):
        # Derive titles from saved messages only. Private and desktop commands
        # must never become a second, less protected copy of chat history.
        with self.db.connection() as db:
            rows = db.execute("""
                WITH threads AS (
                    SELECT m.conversation_id AS id, min(CASE WHEN m.role='user' THEN m.id END) AS first,
                           max(m.id) AS last
                    FROM messages m LEFT JOIN project_chats c ON c.conversation_id=m.conversation_id
                    WHERE c.project_id IS ?
                    GROUP BY m.conversation_id
                )
                SELECT t.id, substr(f.content, 1, 120) AS title, l.created_at AS updated
                FROM threads t JOIN messages l ON l.id=t.last LEFT JOIN messages f ON f.id=t.first
                ORDER BY t.last DESC
            """, (project_id,)).fetchall()
        items = []
        for row in rows:
            title = " ".join((row["title"] or "").split())
            if not title or self._sensitive(title):
                title = "Saved conversation"
            items.append({"id": row["id"], "title": title[:72], "updated": row["updated"]})
        return items

    def create(self, name):
        if not _valid_name(name) or self._sensitive(name) or name.casefold() == "general":
            raise ValueError("Choose a short project name using letters, numbers, spaces, - or _.")
        key = str(uuid.uuid4())
        try:
            with self.db.connection() as db:
                db.execute("INSERT INTO projects(id, name) VALUES (?, ?)", (key, name))
                db.execute("INSERT INTO project_chats(conversation_id, project_id) VALUES (?, ?)", (key, key))
        except sqlite3.IntegrityError:
            raise ValueError("That project already exists. Select it from the project menu.") from None
        return {"id": key, "name": name}

    def _sensitive(self, value):
        return any(term in value.casefold() for term in self.sensitive) or re.search(
            r"(?i)\b(?:bearer\s+\S+|sk-[\w-]{12,}|gh[pousr]_\w+|(?:token|secret|api[-_ ]?key)\s*[:=])", value)

    def save(self, key, text):
        name = self.project(key)
        if not _valid_name(name):
            raise ValueError("Choose a project first.")
        if not 1 <= len(text) <= 1000 or self._sensitive(text) or "\x00" in text:
            raise ValueError("Use 1–1,000 characters and leave out credentials and authentication codes.")
        folder = checked_path(self.root, self.root)
        for part in ("notebooks", name):
            folder = folder / part
            folder.mkdir(exist_ok=True)
            checked_path(folder, self.root)
        stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
        filename = f"{stamp}_{uuid.uuid4().hex}.md"
        # A note is always a new file. No project entry can replace a user file.
        with (folder / filename).open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(text + "\n")
        with self.db.connection() as db:
            db.execute("INSERT INTO project_notes(project, filename) VALUES (?, ?)", (key, filename))

    def read(self, key, query="", *, limit=5, context=False):
        name = self.project(key)
        if not _valid_name(name):
            return []
        with self.db.connection() as db:
            rows = db.execute("SELECT filename FROM project_notes WHERE project=? ORDER BY id DESC LIMIT 80",
                              (key,)).fetchall()
        words = set(re.findall(r"[\w-]{3,}", query.casefold())) - {
            "what", "the", "this", "about", "that", "and", "for", "how", "can", "with", "project"}
        matches = []
        for row in rows:
            filename = row["filename"]
            if not re.fullmatch(r"\d{4}-\d\d-\d\d_\d{6}_[0-9a-f]{32}\.md", filename):
                continue
            path = self.root / "notebooks" / name / filename
            try:
                checked_path(path, self.root, document=True, source_name=True)
                with path.open("rb") as stream:
                    raw = stream.read(4097)
                text = raw.decode("utf-8-sig").strip()
            except (OSError, ValueError):
                continue
            if not text or len(raw) > 4096 or len(text) > 1000 or self._sensitive(text) or "\x00" in text:
                continue
            folded = text.casefold()
            score = sum(word in folded for word in words)
            if query and query.casefold() in folded:
                score += 10
            if query and not score and (not context or matches):
                continue
            matches.append((score, {"date": filename[:10], "text": text}))
            if not query and len(matches) >= limit:
                break
        # Keep the latest checkpoint and prefer relevant notes for the remaining space.
        if context and matches:
            matches[0] = (float("inf"), matches[0][1])
        matches.sort(key=lambda pair: -pair[0])
        return [note for _, note in matches[:limit]]
