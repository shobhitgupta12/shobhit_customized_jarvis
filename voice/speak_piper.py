from __future__ import annotations

import json
import sys
import tempfile
import wave
import winsound
from pathlib import Path

from piper_tts import PiperVoice, SynthesisConfig


MODEL_PATH = Path(__file__).resolve().parent / "models" / "en_US-hifi_tts_92-medium.onnx"


def main() -> int:
    audio_path: Path | None = None
    try:
        request = json.load(sys.stdin)
        text = request.get("text")
        rate = request.get("rate")
        volume = request.get("volume")
        if not isinstance(text, str) or not text.strip() or len(text) > 4000:
            raise ValueError("Speech text must be between 1 and 4000 characters.")
        if type(rate) is not int or not -5 <= rate <= 5:
            raise ValueError("Speech rate must be between -5 and 5.")
        if type(volume) is not int or not 0 <= volume <= 100:
            raise ValueError("Speech volume must be between 0 and 100.")
        if not MODEL_PATH.is_file():
            raise FileNotFoundError("The installed Piper voice model was not found.")

        voice = PiperVoice.load(str(MODEL_PATH))
        config = SynthesisConfig(
            length_scale=max(0.5, min(2.0, 1.0 - rate * 0.1)),
            volume=volume / 100,
            sentence_silence=0.15,
        )
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as audio_file:
            audio_path = Path(audio_file.name)
        with wave.open(str(audio_path), "wb") as wav_file:
            voice.synthesize_wav(text.strip(), wav_file, syn_config=config)
        winsound.PlaySound(str(audio_path), winsound.SND_FILENAME)
        return 0
    except (OSError, ValueError, RuntimeError, TypeError, json.JSONDecodeError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    finally:
        if audio_path is not None:
            audio_path.unlink(missing_ok=True)


if __name__ == "__main__":
    raise SystemExit(main())
