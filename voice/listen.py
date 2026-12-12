"""Offline Whisper worker for push-to-talk and explicit live sessions."""
from __future__ import annotations

import json
import os
import sys
import ctypes
import queue
import time
from functools import lru_cache
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


RATE = 16000
LIMIT = 25
RUNTIME = Path(__file__).parent / "whisper-runtime" / "Scripts" / "python.exe"
LANGUAGES = ("en", "auto", "hi")
VOCABULARY = (
    "Hello Shobhit. Jarvis on Windows. Calculator, Notepad, Google Chrome, File Explorer, "
    "Handout folder, Downloads, Documents, Windows Search, VS Code, CLion, and Ollama."
)


def model_path():
    snapshots = Path.home() / ".cache/huggingface/hub/models--Systran--faster-whisper-base/snapshots"
    files = ("config.json", "tokenizer.json", "vocabulary.txt", "model.bin")
    return next((p for p in snapshots.glob("*") if all((p / f).is_file() for f in files)), None)


def available():
    return RUNTIME.is_file() and model_path() is not None


def command(*args):
    return [str(RUNTIME), "-I", "-B", "-X", "utf8", str(Path(__file__).resolve()), *args]


def microphones():
    import sounddevice as sd
    # Each physical input appears in several Windows audio APIs. MME also
    # resamples microphones that don't natively support 16 kHz.
    hosts = sd.query_hostapis()
    return {str(d["index"]): d["name"] for d in sd.query_devices()
            if d["max_input_channels"] and hosts[d["hostapi"]]["name"] == "MME"
            and not d["name"].startswith("Microsoft Sound Mapper")}


def input_options():
    import sounddevice as sd
    devices = microphones()
    return {"microphones": devices, "default_input": devices.get(str(sd.default.device[0]), "")}


def emit(state, **extra):
    print(json.dumps(dict(state=state, **extra)), flush=True)


def speech_bounds(raw):
    import numpy as np
    from faster_whisper.vad import get_speech_timestamps
    audio = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768
    regions = get_speech_timestamps(audio, threshold=0.42, min_speech_duration_ms=160,
                                    min_silence_duration_ms=600, speech_pad_ms=240)
    return audio, regions


def end_of_phrase(raw):
    audio, regions = speech_bounds(raw)
    return bool(regions and len(audio) - regions[-1]["end"] >= 1.25 * RATE)


def finish_requested():
    # A blocking stdin read on Windows can stall native library initialization.
    # Peek at the control pipe between frames. A broken pipe ends capture too.
    import msvcrt
    handle = ctypes.c_void_p(msvcrt.get_osfhandle(sys.stdin.fileno()))
    count = ctypes.c_ulong()
    if not ctypes.windll.kernel32.PeekNamedPipe(handle, None, 0, None, ctypes.byref(count), None):
        raise BrokenPipeError("Voice session ended")
    return count.value > 0


def record(device):
    import sounddevice as sd
    raw = bytearray()
    with ThreadPoolExecutor(max_workers=1) as detector:
        check = None
        with sd.RawInputStream(samplerate=RATE, channels=1, dtype="int16", device=device,
                               blocksize=RATE // 10, latency=0.3) as stream:
            emit("listening")
            for tick in range(1, LIMIT * 10 + 1):
                block, overflow = stream.read(RATE // 10)
                if overflow:
                    raise RuntimeError("Audio dropped")
                raw.extend(block)
                if tick % 2 == 0:
                    peak = max(map(abs, memoryview(block).cast("h")))
                    emit("level", level=round(100 * (peak / 32768) ** 0.5))
                if finish_requested():
                    break
                if check and check.done():
                    if check.result():
                        break
                    check = None
                if check is None and tick % 4 == 0:
                    check = detector.submit(end_of_phrase, bytes(raw))
        emit("transcribing")
    return bytes(raw)


@lru_cache(maxsize=1)
def load_model():
    from faster_whisper import WhisperModel
    directory = model_path()
    if directory is None:
        raise FileNotFoundError("Missing Whisper Base")
    return WhisperModel(str(directory), device="cpu", compute_type="int8",
                        cpu_threads=3, local_files_only=True)


def transcribe(raw, language, *, live=False):
    if len(raw) < RATE // 2:
        return ""
    audio, regions = speech_bounds(raw)
    if not regions:
        return ""
    # Keep internal pauses intact. Never concatenate unrelated fragments.
    audio = audio[regions[0]["start"]:regions[-1]["end"]]
    model = load_model()
    segments, _ = model.transcribe(
        audio, language=None if language == "auto" else language, task="transcribe",
        initial_prompt=VOCABULARY if language == "en" and not live else None,
        beam_size=3 if live else 5, temperature=0.0, condition_on_previous_text=False,
    )
    parts = []
    for segment in segments:
        if (segment.avg_logprob < -1.0 or segment.no_speech_prob > 0.65
                or segment.compression_ratio > 2.4):
            return ""
        parts.append(segment.text)
    text = "".join(parts).strip()
    return text if len(text) <= 4000 else ""


def live_phrases(blocks):
    """Keep short pre-roll in silence and never dispatch a truncated utterance."""
    raw = bytearray()
    for tick, (stamp, block) in enumerate(blocks, 1):
        raw.extend(block)
        if tick % 2:
            continue
        peak = max(map(abs, memoryview(block).cast("h")))
        emit("level", level=round(100 * (peak / 32768) ** 0.5))
        if len(raw) < RATE * 2 * .6:
            continue
        audio, regions = speech_bounds(raw)
        if not regions:
            del raw[:-2 * RATE]
        elif len(audio) - regions[-1]["end"] >= .56 * RATE:
            start = stamp - (len(audio) - regions[0]["start"]) / RATE
            yield start, bytes(raw)
            raw.clear()
        elif len(audio) >= LIMIT * RATE:
            emit("error", error="That instruction was too long. Resume with shorter phrases.")
            return


def run_live(device, language):
    import sounddevice as sd
    load_model()
    speech_bounds(bytes(2 * RATE))  # Warm up VAD before opening the mic.
    pending = queue.Queue(maxsize=70)
    dropped = False

    def receive(data, frames, timing, status):
        nonlocal dropped
        try:
            if status.input_overflow:
                dropped = True
            pending.put_nowait((time.monotonic(), bytes(data)))
        except queue.Full:
            dropped = True

    def blocks():
        while not finish_requested():
            block = pending.get(timeout=3)
            if dropped:
                raise RuntimeError("Audio dropped")
            yield block

    with sd.RawInputStream(samplerate=RATE, channels=1, dtype="int16", device=device,
                           blocksize=RATE // 10, latency=0.2, callback=receive):
        emit("listening")
        for start, raw in live_phrases(blocks()):
            emit("transcribing")
            text = transcribe(raw, language, live=True)
            if dropped:
                raise RuntimeError("Audio dropped")
            if text:
                emit("recognized", result=text, started=start)
            else:
                emit("unclear")
            emit("listening")


def main():
    os.environ.update(HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1", OMP_NUM_THREADS="3")
    if sys.argv[1:] == ["--devices"]:
        print(json.dumps(input_options()))
        return
    live = sys.argv[1] == "--live"
    language, device = sys.argv[2:] if live else sys.argv[1:]
    if language not in LANGUAGES:
        raise ValueError("Invalid language")
    try:
        if device != "default" and device not in microphones():
            raise ValueError("Disconnected microphone")
        if live:
            run_live(None if device == "default" else int(device), language)
            return
        raw = record(None if device == "default" else int(device))
    except Exception:
        emit("error", error="Check Windows microphone access and the selected input, then try again.")
        return
    try:
        text = transcribe(raw, language)
        if text:
            emit("recognized", result=text)
        else:
            emit("error", error="I couldn’t hear that clearly. Check the microphone or try speaking again.")
    except Exception:
        emit("error", error="Whisper could not transcribe the audio. Try Windows dictation in Settings.")


if __name__ == "__main__":
    main()
