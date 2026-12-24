"""Transcription with Whisper; runs in its own venv .venv-whisper through workers.py, nothing imports it.

mlx_whisper keeps the model in memory between calls, so it loads once per run.
"""


def answer(audio_path: str, model_repo: str) -> list:
    """Timed text of one recording: [{start, end, text, no_speech_prob, words}]. words are Whisper's
    raw pieces [[start, piece], ...], word_times.attach turns them into one start per word."""
    import av
    import mlx_whisper
    import numpy as np
    chunks = []
    with av.open(audio_path) as container:
        stream = next((s for s in container.streams if s.type == "audio"), None)
        if stream is not None:
            resampler = av.AudioResampler(format="flt", layout="mono", rate=16000)
            for frame in container.decode(stream):
                for r_frame in resampler.resample(frame):
                    chunks.append(np.asarray(r_frame.to_ndarray(), dtype=np.float32).reshape(-1))
    audio_16k = np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)
    res = mlx_whisper.transcribe(audio_16k, path_or_hf_repo=model_repo, language="de", word_timestamps=True)
    return [{"start": float(s.get("start", 0.0) or 0.0), "end": float(s.get("end", 0.0) or 0.0),
             "text": str(s.get("text", "") or "").strip(), "no_speech_prob": float(s.get("no_speech_prob", 0.0) or 0.0),
             "words": [[float(w["start"]), w["word"]] for w in s.get("words") or []]}
            for s in res.get("segments") or []]
