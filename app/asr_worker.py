import json
import sys
from faster_whisper import WhisperModel

def main():
    if len(sys.argv) != 3:
        raise SystemExit("Usage: asr_worker.py AUDIO_PATH MODEL")
    audio_path, model_name = sys.argv[1], sys.argv[2]
    model = WhisperModel(model_name, device="cpu", compute_type="int8")
    segments, info = model.transcribe(
        audio_path,
        beam_size=5,
        vad_filter=True,
        condition_on_previous_text=False
    )
    text = "".join(s.text for s in segments).strip()
    print(json.dumps({
        "text": text,
        "language": info.language,
        "language_probability": info.language_probability,
        "model": model_name
    }, ensure_ascii=False))

if __name__ == "__main__":
    main()
