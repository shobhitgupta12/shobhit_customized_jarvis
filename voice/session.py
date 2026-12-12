"""Single-owner, in-memory command queue for a user-started microphone session."""
from collections import deque
import contextlib
import json
import re
import subprocess
import threading
import time
import uuid

from . import listen


def pause_phrase(text):
    words = re.sub(r"[.,!?।…\s]+", " ", text.casefold()).strip()
    return bool(re.fullmatch(
        r"(?:(?:hey )?(?:jarvis|जार्विस) )?(?:please )?"
        r"(?:(?:stop|pause|cancel)(?: listening| live(?: mode| commands)?| everything| now| task)?|"
        r"ruk jao|bas karo|रुक जाओ|बस करो|स्टॉप)(?: (?:please|jarvis))?", words))


class LiveSession:
    LEASE = 15
    LIMIT = 5

    def __init__(self, speech):
        self.speech = speech
        self.lock = speech._lock
        self.process = None
        self.session = None
        self.queue = deque()
        self.active = None
        self.notice = ""
        self.state = "paused"
        self.level = 0
        self.quiet_after = 0

    def start(self, conversation, language, device):
        if (language not in listen.LANGUAGES or not isinstance(device, str)
                or not re.fullmatch(r"default|[0-9]{1,4}", device) or not listen.available()):
            raise ValueError("Choose a local Whisper language and microphone for live commands.")
        with self.lock:
            if self.process or self.speech._capture_process or self.speech._speaker_process:
                raise ValueError("Finish the current microphone session or playback first.")
            process = subprocess.Popen(
                listen.command("--live", language, device), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, text=True, encoding="utf8",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            self.process = process
            self.session = str(uuid.uuid4())
            self.conversation = conversation
            self.state, self.notice, self.level = "starting", "", 0
            self.heartbeat = self.last_audio = time.monotonic()
            for target in (self._collect, self._watch):
                threading.Thread(target=target, args=(process,), daemon=True).start()
            return self.session

    def _watch(self, process):
        while True:
            time.sleep(1)
            with self.lock:
                if process is not self.process:
                    return
                now = time.monotonic()
                if now - self.heartbeat > self.LEASE or now - self.last_audio > 35:
                    self.pause("Connection or microphone timed out.")
                    return

    def _collect(self, process):
        try:
            for line in process.stdout:
                event = json.loads(line)
                with self.lock:
                    if self.process is not process:
                        return
                    self.last_audio = time.monotonic()
                    state = event["state"]
                    if state in {"listening", "transcribing"}:
                        self.state = state
                    elif state == "level":
                        self.level = event["level"]
                    elif state == "recognized":
                        text = event["result"].strip()
                        if pause_phrase(text):
                            self.pause("Paused by voice.")
                            return
                        if not self.speech._speaker_process and event["started"] > self.quiet_after:
                            self._enqueue(text)
                    elif state == "unclear":
                        self.notice = "Unclear speech skipped. Please repeat."
                    elif state == "error":
                        self.pause(event["error"])
                        return
        except (OSError, ValueError, TypeError, KeyError):
            pass
        finally:
            with self.lock:
                if self.process is process:
                    self.pause("Live microphone disconnected.")
            process.stdout.close()
            with contextlib.suppress(OSError):
                process.stdin.close()
            process.wait()

    def pause(self, reason="Live commands paused.", session=None):
        with self.lock:
            if not self.process or (session is not None and session != self.session):
                return
            self.state, self.notice = "paused", reason
            self.queue.clear()
            if self.active:
                self.active[1].set()
                self.active = None
            process, self.process = self.process, None
            with contextlib.suppress(OSError):
                process.terminate()
            if self.speech._speaker_process:
                self.speech.stop_speaking()

    def check(self, session):
        if not session or session != self.session or not self.process:
            raise ValueError("This live session has ended.")

    def _enqueue(self, text):
        if not text:
            return
        if len(self.queue) >= self.LIMIT:
            self.pause("Queue full. Pending commands cleared.")
            return
        self.notice = ""
        self.queue.append({"id": str(uuid.uuid4()), "text": text})

    def submit(self, session, text):
        with self.lock:
            self.check(session)
            if not isinstance(text, str) or not text.strip() or len(text) > 16000:
                raise ValueError("Enter a command first.")
            if pause_phrase(text):
                self.pause()
            else:
                self._enqueue(text)

    def poll(self, session):
        with self.lock:
            if not session or session != self.session:
                raise ValueError("This live session has ended.")
            self.heartbeat = time.monotonic()
            head = self.queue[0] if self.queue and not self.active else None
            return {"state": self.state, "level": self.level, "notice": self.notice,
                    "stop_only": bool(self.speech._speaker_process or self.heartbeat < self.quiet_after),
                    "pending": len(self.queue), "next": head}

    def claim(self, session, key, message, conversation, cancelled):
        with self.lock:
            self.check(session)
            if (self.active or not self.queue or self.conversation != conversation
                    or self.queue[0] != {"id": key, "text": message}):
                raise ValueError("Live command no longer pending.")
            self.queue.popleft()
            self.active = (key, cancelled)

    def finish(self, key):
        with self.lock:
            if self.active and self.active[0] == key:
                self.active = None

    def playback_ended(self):
        # Block audio captured during playback even if transcription finishes later.
        if self.process:
            self.quiet_after = time.monotonic() + .65
