"""Audio analysis with local models; runs in its own venv .venv-analysis (see README).

Usage: python analyse_audio.py <audio file> [ffmpeg path]  → one JSON line on stdout.
       python analyse_audio.py --align <remote> <local> [ffmpeg path]  → offset and drift as one JSON line.
A run asks through workers.py, which keeps this process up: models load on first use and stay in memory.
Each model is optional: if it is missing or fails, only its field is missing.
- PANNs (AudioSet sound events), model from zenodo
- Brouhaha (speech, SNR, C50 reverb), checkpoint from its GitHub repo
- DNSMOS (speech quality 1-5), ONNX model from microsoft/DNS-Challenge
- WeSpeaker ResNet34 (voice fingerprints, who speaks when), ONNX export from sherpa-onnx's GitHub releases
"""
import functools
import json
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

CACHE = Path.home() / ".cache" / "avmapper"
MODELS = {
    "class_labels_indices.csv": "http://storage.googleapis.com/us_audioset/youtube_corpus/v1/csv/class_labels_indices.csv",
    "Cnn14_mAP=0.431.pth": "https://zenodo.org/record/3987831/files/Cnn14_mAP%3D0.431.pth?download=1",
    "brouhaha.ckpt": "https://raw.githubusercontent.com/marianne-m/brouhaha-vad/main/models/best/checkpoints/best.ckpt",
    "sig_bak_ovr.onnx": "https://raw.githubusercontent.com/microsoft/DNS-Challenge/master/DNSMOS/DNSMOS/sig_bak_ovr.onnx",
    "wespeaker_resnet34.onnx": "https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/"
                               "wespeaker_en_voxceleb_resnet34_LM.onnx",
}


def model(name: str, folder: Path = CACHE) -> Path:
    path = folder / name
    if not path.exists():
        folder.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".part")
        urllib.request.urlretrieve(MODELS[name], tmp)
        tmp.rename(path)
    return path


# Loaded once per process. A model that fails to load is tried again with the next recording.
@functools.cache
def tagger():
    panns_dir = Path.home() / "panns_data"  # panns_inference expects both exactly there
    model("class_labels_indices.csv", panns_dir)
    model("Cnn14_mAP=0.431.pth", panns_dir)
    from panns_inference import AudioTagging
    return AudioTagging(device="cpu")


@functools.cache
def speech_pipeline():
    from brouhaha.pipeline import RegressiveActivityDetectionPipeline
    from pyannote.audio import Model
    net = Model.from_pretrained(str(model("brouhaha.ckpt")), strict=False)
    return RegressiveActivityDetectionPipeline(segmentation=net)


@functools.cache
def onnx(name: str):
    import onnxruntime as ort
    return ort.InferenceSession(str(model(name)))


def panns(audio_path: str) -> tuple[list, list]:
    import librosa
    import numpy as np
    tag = tagger()  # first: it fetches the label file that the next import reads
    from panns_inference.config import labels
    audio, _ = librosa.load(audio_path, sr=32000, mono=True, duration=600)
    scores, _ = tag.inference(audio[None, :])
    tags = sorted([(lb, round(float(x), 3)) for lb, x in zip(labels, scores[0]) if x >= 0.02], key=lambda x: -x[1])
    # where it sounds like, every 30 s: [start_s, best environment class, score], for "first inside, then outside"
    step = 30 * 32000
    chunks = [audio[i:i + step] for i in range(0, len(audio) - step // 2, step)] if len(audio) > 2 * step else []
    scenes, moments = [], []
    if chunks:
        chunks[-1] = np.pad(chunks[-1], (0, step - len(chunks[-1])))
        per, _ = tag.inference(np.stack(chunks))
        env = [i for i, lb in enumerate(labels) if lb.startswith(("Inside,", "Outside,"))]
        for k, row in enumerate(per):
            best = max(env, key=lambda i: row[i])
            scenes.append([k * 30, labels[best], round(float(row[best]), 3)])
            # what else is clearly audible in these 30 s, so a heads-up (siren, wind) sits at the right spot
            moments += [[k * 30, labels[i], round(float(row[i]), 3)] for i in np.argsort(row)[::-1][:3] if row[i] >= 0.1]
    return tags, scenes, moments


def brouhaha(audio_path: str) -> dict:
    import numpy as np
    out = speech_pipeline()({"uri": "x", "audio": audio_path})
    speech = [(round(s.start, 2), round(s.end, 2)) for s in out["annotation"].itersegments()]
    snr, c50 = np.asarray(out["snr"]), np.asarray(out["c50"])
    # average over speech frames only: pauses distort SNR and C50
    import soundfile as sf
    step = sf.info(audio_path).duration / len(snr) if len(snr) else 0.0
    mask = np.zeros(len(snr), dtype=bool)
    for a, b in speech:
        mask[int(a / step):int(b / step) + 1] = True
    if not mask.any():
        return {"speech": [], "snr_db": None, "c50_db": None}
    # where it is worst: the 10 s stretch of speech with the lowest SNR and the lowest C50 (most reverb)
    win = max(1, int(10 / step)) if step else 1
    starts = [i for i in range(0, len(snr), win) if mask[i:i + win].sum() >= win // 2]

    def worst(x):
        return round(min(starts, key=lambda i: x[i:i + win][mask[i:i + win]].mean()) * step, 1) if starts else None
    return {"speech": speech, "snr_db": round(float(snr[mask].mean()), 1), "c50_db": round(float(c50[mask].mean()), 1),
            "snr_worst_s": worst(snr), "c50_worst_s": worst(c50)}


def dnsmos(audio_path: str, speech: list | None) -> dict | None:
    import librosa
    import numpy as np
    audio, sr = librosa.load(audio_path, sr=16000, mono=True)
    if speech:  # rate speech passages only
        audio = np.concatenate([audio[int(a * sr):int(b * sr)] for a, b in speech])
    win = int(9.01 * sr)
    if len(audio) < sr * 3:
        return None
    if len(audio) < win:
        audio = np.pad(audio, (0, win - len(audio)), mode="wrap")
    sess = onnx("sig_bak_ovr.onnx")
    starts = range(0, len(audio) - win + 1, sr)[:600]  # shortcut: at most 600 windows, enough for one score
    raw = np.array([sess.run(None, {"input_1": audio[s:s + win][None, :].astype("float32")})[0][0] for s in starts])
    sig, bak, ovr = raw.mean(axis=0)
    # polynomial correction from dnsmos_local.py (not personalized)
    fit = lambda c, x: float(np.poly1d(c)(x))  # noqa: E731
    return {"sig": round(fit([-0.08397278, 1.22083953, 0.0052439], sig), 2),
            "bak": round(fit([-0.13166888, 1.60915514, -0.39604546], bak), 2),
            "ovr": round(fit([-0.06766283, 1.11546468, 0.04602535], ovr), 2)}


def fbank(audio):
    """80-band log mel features the Kaldi way (25 ms frames, 10 ms hop, Povey window), mean-normalized, as WeSpeaker expects."""
    import librosa
    import numpy as np
    x = audio * 32768  # trained on int16-scaled samples
    frames = librosa.util.frame(x, frame_length=400, hop_length=160, axis=0).copy()
    frames -= frames.mean(axis=1, keepdims=True)
    frames[:, 1:] -= 0.97 * frames[:, :-1]
    frames[:, 0] *= 0.03
    win = (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(400) / 399)) ** 0.85
    power = np.abs(np.fft.rfft(frames * win, n=512)) ** 2
    mel = librosa.filters.mel(sr=16000, n_fft=512, n_mels=80, fmin=20, fmax=8000, htk=True, norm=None)
    feats = np.log(np.maximum(power @ mel.T, 1e-10))
    return feats - feats.mean(axis=0)


VOICE_WIN, VOICE_HOP = 1.5, 0.75  # seconds per voice fingerprint window, and step


def voices(audio_path: str, speech: list | None, max_windows: int = 4000) -> list:
    """Who speaks when, inside one file: a voice fingerprint every 0.75 s of speech, grouped into voices.
    Returns [{seconds, spans, vec}] sorted by speaking time; vec is the voice's 256-dim fingerprint."""
    import librosa
    import numpy as np
    from scipy.cluster.hierarchy import fcluster, linkage
    audio, sr = librosa.load(audio_path, sr=16000, mono=True)
    if not speech:  # no Brouhaha: plain energy-based voice activity
        speech = [(a / sr, b / sr) for a, b in librosa.effects.split(audio, top_db=35)]
    starts = [t for a, b in speech for t in np.arange(a, max(a + 0.01, b - VOICE_WIN + 0.01), VOICE_HOP) if b - a >= 1.0]
    if len(starts) < 3:
        return []
    starts = starts[::-(-len(starts) // max_windows)]  # shortcut: thin out very long files evenly; fine for who-is-who
    sess = onnx("wespeaker_resnet34.onnx")
    vecs = []
    for t in starts:
        chunk = audio[int(t * sr):int((t + VOICE_WIN) * sr)]
        e = sess.run(None, {"feats": fbank(chunk)[None].astype("float32")})[0][0]
        vecs.append(e / (np.linalg.norm(e) + 1e-9))
    vecs = np.array(vecs)
    # average linkage on cosine distance: windows closer than this are the same voice
    labels = fcluster(linkage(vecs, method="average", metric="cosine"), t=VOICE_SPLIT, criterion="distance")
    total = len(starts) * VOICE_HOP
    out = []
    for k in set(labels):
        idx = np.flatnonzero(labels == k)
        seconds = len(idx) * VOICE_HOP
        if seconds < 3 or seconds < 0.03 * total:  # stray windows (laughs, noise) are no voice of their own
            continue
        spans = []
        for i in idx:
            a, b = float(starts[i]), float(starts[i]) + VOICE_WIN
            if spans and a <= spans[-1][1]:
                spans[-1][1] = b
            else:
                spans.append([a, b])
        c = vecs[idx].mean(axis=0)
        out.append({"seconds": round(seconds, 1), "spans": [[round(a, 2), round(b, 2)] for a, b in spans],
                    "vec": [round(float(x), 4) for x in c / np.linalg.norm(c)], "pitch_hz": pitch(audio, sr, spans)})
    return sorted(out, key=lambda v: -v["seconds"])


def pitch(audio, sr: int, spans: list, max_s: float = 30) -> float | None:
    """Median speaking pitch (F0) of one voice over its first max_s seconds, via pYIN. None if too little voiced audio."""
    import librosa
    import numpy as np
    clip = np.concatenate([audio[int(a * sr):int(b * sr)] for a, b in spans])[:int(max_s * sr)]
    if len(clip) < sr:
        return None
    f0, voiced, _ = librosa.pyin(clip, fmin=60, fmax=400, sr=sr, frame_length=1024)
    f0 = f0[voiced & ~np.isnan(f0)]
    return round(float(np.median(f0)), 1) if len(f0) >= 20 else None


VOICE_SPLIT = 0.7  # cosine distance between 1.5 s windows; measured: same voice ~0.4, different ~1.0


def _wav(source: str, ffmpeg: str) -> str:
    # uniform 16 kHz mono WAV, so all models can read M4A, Opus and the like
    tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    tmp.close()
    subprocess.run([ffmpeg, "-v", "error", "-y", "-i", source, "-ac", "1", "-ar", "16000", tmp.name],
                   check=True, stderr=subprocess.PIPE)
    return tmp.name


def envelope(audio_path: str):
    """Loudness curve at 100 Hz (10 ms), log scale, zero mean and unit spread: what two recordings of one talk share."""
    import numpy as np
    import soundfile as sf
    audio, _ = sf.read(audio_path, dtype="float32")
    n = len(audio) // 160
    env = np.log10((audio[:n * 160].reshape(n, 160) ** 2).mean(axis=1) + 1e-8)
    return (env - env.mean()) / (env.std() + 1e-9)


def _lag(x, y) -> int:
    """Shift s (in frames) with x[t] ≈ y[t + s], by FFT cross-correlation."""
    import numpy as np
    n = 1 << (len(x) + len(y)).bit_length()
    c = np.fft.irfft(np.fft.rfft(y, n) * np.conj(np.fft.rfft(x, n)), n)
    s = int(np.argmax(c))
    return s if s < n - len(x) else s - n


def _corr(x, y, s: int) -> float:
    import numpy as np
    a, b = (x, y[s:]) if s >= 0 else (x[-s:], y)
    m = min(len(a), len(b))
    return float(np.corrcoef(a[:m], b[:m])[0, 1]) if m > 100 else 0.0


def align(remote: str, local: str, chunk_s: float = 300) -> dict:
    """Double-ender: where the local recording sits in the remote one (offset_s: local[t] = remote[t + offset_s])
    and how far the two clocks drift apart, from the first and the last few minutes of the local file.
    Resolution is one 10 ms frame, so drift is exact to about 10 ms over the length of the file."""
    x, y = envelope(local), envelope(remote)
    n = int(chunk_s * 100)
    head = _lag(x[:n], y)
    match = _corr(x[:n], y, head)
    out = {"offset_s": round(head / 100, 2), "match": round(match, 2), "drift_ms_per_h": None}
    if len(x) > 3 * n:  # long enough to measure drift between start and end
        tail_at = len(x) - n
        win = y[max(0, tail_at + head - 200):tail_at + head + n + 200]  # search ±2 s around the expected spot
        tail = _lag(x[tail_at:], win) + max(0, tail_at + head - 200) - tail_at
        out["drift_ms_per_h"] = round((tail - head) * 10 / (tail_at / 100 / 3600))
    return out


def main(source: str, ffmpeg: str = "ffmpeg") -> dict:
    wav = _wav(source, ffmpeg)
    try:
        return _analyse(wav, {"errors": {}})
    finally:
        Path(wav).unlink(missing_ok=True)


def _analyse(audio_path: str, result: dict) -> dict:
    try:
        result["tags"], result["scenes"], result["moments"] = panns(audio_path)
    except Exception as exc:
        result["errors"]["tags"] = repr(exc)[:200]
    for key, fn in [("brouhaha", lambda: brouhaha(audio_path))]:
        try:
            result[key] = fn()
        except Exception as exc:
            result["errors"][key] = repr(exc)[:200]
    speech = (result.get("brouhaha") or {}).get("speech")
    for key, fn in [("dnsmos", lambda: dnsmos(audio_path, speech)), ("voices", lambda: voices(audio_path, speech))]:
        try:
            result[key] = fn()
        except Exception as exc:
            result["errors"][key] = repr(exc)[:200]
    return result


def answer(*args: str) -> dict:
    """One question from workers.py or the command line, see usage above."""
    if args[0] != "--align":
        return main(*args[:2])
    ff = args[3] if len(args) > 3 else "ffmpeg"
    a, b = _wav(args[1], ff), _wav(args[2], ff)
    try:
        return align(a, b)
    finally:
        Path(a).unlink(missing_ok=True)
        Path(b).unlink(missing_ok=True)


if __name__ == "__main__":
    print(json.dumps(answer(*sys.argv[1:])))
