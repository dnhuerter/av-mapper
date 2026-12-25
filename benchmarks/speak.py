"""German test voices with Kartoffel-TinyVoca (CC-BY-4.0); runs in its own venv .venv-voices through workers.py,
nothing imports it. The first call downloads the model (about 60 MB) into the Hugging Face cache."""
import functools
import sys
import wave

REPO = "SebastianBodza/Kartoffel-TinyVoca-Small"
VERSION = "8999dbabae6f518ec075b91fc05e408ffce8c69a"  # v0.6; the repo contains code that runs here, so never "latest"
PAUSE = 0.6  # seconds after every passage


@functools.cache
def model():
    from huggingface_hub import snapshot_download
    folder = snapshot_download(REPO, revision=VERSION, ignore_patterns=["examples/*", "onnx/*"])
    sys.path.insert(0, folder)
    from kartoffel_tinyvoca_v6 import KartoffelTinyVocaV6
    return KartoffelTinyVocaV6.from_pretrained(folder)


def answer(passages: list, out: str) -> None:
    """Write [[voice, text], ...] as one mono WAV."""
    import numpy as np
    voice_model = model()
    rate = voice_model.sample_rate
    parts = [part for voice, text in passages
             for part in (voice_model.synthesize(text, voice=voice), np.zeros(int(PAUSE * rate), dtype=np.float32))]
    with wave.open(out, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(rate)
        audio.writeframes((np.concatenate(parts) * 32767).astype("<i2").tobytes())
