"""
Scriber — Whisper Transcription Engine
Uses Apple Silicon MLX (Metal GPU) for ultra-fast sub-second transcription on Mac,
with graceful fallback to faster-whisper (CTranslate2).
"""

import os
import re
import wave
import threading
import numpy as np

try:
    import mlx_whisper
    HAS_MLX = True

    def _patch_mlx_whisper_safetensors():
        """
        Defense-in-depth: Patch mlx_whisper loader to support 'model.safetensors'
        in addition to 'weights.safetensors'.
        Hugging Face MLX models (such as mlx-community/whisper-large-v3-turbo-4bit) use
        'model.safetensors'. mlx_whisper's default load_model hardcodes 'weights.safetensors'
        and erroneously falls back to 'weights.npz', throwing:
        ValueError: [load_npz] Input must be a zip file or a file-like object that can be opened with zipfile.ZipFile
        """
        import sys
        import json
        from pathlib import Path
        import mlx.core as mx
        import mlx.nn as nn
        from mlx.utils import tree_unflatten
        from huggingface_hub import snapshot_download

        try:
            from mlx_whisper import whisper

            def patched_load_model(path_or_hf_repo: str, dtype: mx.Dtype = mx.float32) -> whisper.Whisper:
                model_path = Path(path_or_hf_repo)
                if not model_path.exists():
                    model_path = Path(snapshot_download(repo_id=path_or_hf_repo))

                with open(str(model_path / "config.json"), "r") as f:
                    config = json.loads(f.read())
                    config.pop("model_type", None)
                    quantization = config.pop("quantization", None)

                model_args = whisper.ModelDimensions(**config)

                wf = model_path / "weights.safetensors"
                if not wf.exists() and (model_path / "model.safetensors").exists():
                    wf = model_path / "model.safetensors"
                    try:
                        symlink_target = model_path / "weights.safetensors"
                        if not symlink_target.exists():
                            symlink_target.symlink_to(wf.name)
                    except Exception:
                        pass
                elif not wf.exists():
                    wf = model_path / "weights.npz"

                weights = mx.load(str(wf))
                model = whisper.Whisper(model_args, dtype)

                if quantization is not None:
                    class_predicate = (
                        lambda p, m: isinstance(m, (nn.Linear, nn.Embedding))
                        and f"{p}.scales" in weights
                    )
                    nn.quantize(model, **quantization, class_predicate=class_predicate)

                weights = tree_unflatten(list(weights.items()))
                model.update(weights)
                mx.eval(model.parameters())
                return model

            if "mlx_whisper.load_models" in sys.modules:
                sys.modules["mlx_whisper.load_models"].load_model = patched_load_model
            if "mlx_whisper.transcribe" in sys.modules:
                sys.modules["mlx_whisper.transcribe"].load_model = patched_load_model
        except Exception as e:
            print(f"[Scriber] Could not patch mlx_whisper loader: {e}")

    _patch_mlx_whisper_safetensors()

except ImportError:
    HAS_MLX = False

try:
    from faster_whisper import WhisperModel
    HAS_FASTER_WHISPER = True
except ImportError:
    HAS_FASTER_WHISPER = False

try:
    from needle.agent.whistle import Whistle as CactusWhistle
    HAS_CACTUS_WHISTLE = True
except ImportError:
    HAS_CACTUS_WHISTLE = False


# Map friendly model size names to MLX Hugging Face repos
MLX_MODEL_MAP = {
    "large-v3-turbo": "mlx-community/whisper-large-v3-turbo",
    "large-v3-turbo-4bit": "mlx-community/whisper-large-v3-turbo-4bit",
    "whisper-large-v3-turbo-4bit": "mlx-community/whisper-large-v3-turbo-4bit",
    "large-v3": "mlx-community/whisper-large-v3-turbo",
    "distil-large-v3": "mlx-community/distil-whisper-large-v3",
    "whisper-distil-large-v3": "mlx-community/distil-whisper-large-v3",
    "medium": "mlx-community/whisper-medium",
    "small": "mlx-community/whisper-small",
    "base": "mlx-community/whisper-base",
    "tiny": "mlx-community/whisper-tiny",
}

# Comprehensive compiled regex patterns targeting Whisper silence/noise hallucinations
# (closed caption credits, YouTube outros, subtitle scrapers, sound effect tags, web domains)
HALLUCINATION_PATTERNS = [
    # Subtitle / Closed Captioning / Transcriber credits (e.g. "Subtitles by Amara.org", "Transcribed by Otter")
    re.compile(r"(?i)^\s*(subtitles?|closed\s+caption(s|ing)?|captions?|transcribed?)\s+(by|from|courtesy of)\b.*$"),
    re.compile(r"(?i)^\s*(subtitles?|closed\s+caption(s|ing)?|captions?)\s*[.!]?\s*$"),
    # Subtitle scraper domains specifically (e.g. Amara.org, opensubtitles, brandhagen.com)
    re.compile(r"(?i)^\s*(?:subtitles?\s+(?:by|from)\s+)?(?:www\.)?(?:amara\.org|opensubtitles\.(?:org|com)|subscene\.com|addic7ed\.com|tvsubtitles\.net|titlovi\.com|podnapisi\.net|brandhagen\.com|yify-subtitles\.(?:org|com))\s*[.!]?\s*$"),
    # Outros & YouTube artifact phrases when isolated
    re.compile(r"(?i)^\s*(thank\s+you\s+for\s+watching|thanks\s+for\s+watching|thank\s+you\s+for\s+listening|thanks\s+for\s+listening|please\s+subscribe|like\s+and\s+subscribe|see\s+you\s+(in\s+the\s+)?next\s+(video|time)|all\s+rights\s+reserved|copyright)\s*[.!]?\s*$"),
    # Isolated gratitude or greetings when they make up the whole phrase
    re.compile(r"(?i)^\s*(thank\s+you(\s+(very|so)\s+much)?|thanks|you|bye|goodbye|welcome)\s*[.!]?\s*$"),
    # Reaction / Sound effect hallucinations
    re.compile(r"(?i)^\s*(\[|\()? *(music|applause|silence|blank_audio|laughter|cheering|scream|screaming|gasp|sigh|cough|groan|yawn) *(\]|\))? *[!.]?\s*$"),
    re.compile(r"(?i)^\s*(scream|screaming|gasp|sigh|laughter|laughing|chuckle|applause|music)\s*[!.]?\s*$"),
    # Isolated prompt prefix / vocabulary echo
    re.compile(r"(?i)^\s*vocabulary\s*[:.,]?\s*$"),
]

# Pattern matching trailing outro hallucinations appended by Whisper onto real speech during trailing silence
TRAILING_OUTRO_RE = re.compile(
    r"(?i)(?:\s*(?:\.{2,}|…)?\s*(?:thank\s+you(?:\s+(?:very|so)\s+much)?|thanks(?:\s+for\s+watching)?|please\s+subscribe|like\s+and\s+subscribe|i(?:'m|\s+am)\s+going\s+to\s+go|goodbye|bye(?:\s+bye)?|see\s+you(?:\s+(?:next\s+time|later|soon))?|take\s+care)[.!]?\s*)$"
)


def _filter_trailing_phantom_segments(
    segments: list[dict],
    audio_np: np.ndarray,
    sample_rate: int = 16000,
) -> str:
    """
    Drop trailing Whisper segments hallucinated over a quiet ambient tail or 30s zero-padded window.
    Preserves authentic trailing speech with real vocal energy or high decoder confidence.
    """
    if not segments:
        return ""
    kept = list(segments)
    audio_duration = len(audio_np) / float(sample_rate) if audio_np.size > 0 else 0.0
    overall_rms = float(np.sqrt(np.mean(audio_np ** 2))) if audio_np.size > 0 else 0.0

    while len(kept) > 1:
        last = kept[-1]
        start = float(last.get("start", 0.0))
        end = float(last.get("end", 0.0))
        avg_logprob = float(last.get("avg_logprob", 0.0))

        start_idx = max(0, min(len(audio_np), int(start * sample_rate)))
        tail_audio = audio_np[start_idx:]
        tail_rms = float(np.sqrt(np.mean(tail_audio ** 2))) if tail_audio.size > 0 else 0.0

        is_padded_low_conf = end > audio_duration + 2.0 and avg_logprob < -0.70
        is_quiet_tail_low_conf = tail_rms < max(0.012, overall_rms * 0.35) and avg_logprob < -0.60

        if is_padded_low_conf or is_quiet_tail_low_conf:
            print(
                f"[Scriber] 🧹 Dropped trailing phantom segment: {last.get('text', '').strip()!r} "
                f"(end={end:.2f}s vs audio={audio_duration:.2f}s, avg_logprob={avg_logprob:.3f}, tail_rms={tail_rms:.4f})"
            )
            kept.pop()
            continue
        break

    return " ".join(s.get("text", "").strip() for s in kept if s.get("text", "").strip()).strip()


def has_repetition_loop(text: str) -> bool:
    """
    Robust token-based n-gram repetition detector:
    Detects if an utterance is trapped in a runaway autoregressive repetition loop.
    A true hallucination loop either:
    1. Consists predominantly (>= 40% of words) of consecutive repetitions of a phrase, OR
    2. Has a phrase repeating to an extreme count (single word >= 6 times, multi-word >= 4 times, or span >= 10 words).

    Natural stammers, emphasis, or hesitations (e.g. "that that that", "no no no", "very very very")
    in a larger substantive sentence are NOT hallucination loops.
    """
    if not text or not text.strip():
        return False
    tokens = [w.lower().strip() for w in re.split(r'[^\w]+', text) if w.strip()]
    n = len(tokens)
    if n < 3:
        return False

    for k in range(1, 8):  # phrase lengths 1 through 7 words
        min_repeats = 5 if k == 1 else 3
        for i in range(n - k * min_repeats + 1):
            target = tokens[i:i+k]
            repeats = 1
            idx = i + k
            while idx + k <= n and tokens[idx:idx+k] == target:
                repeats += 1
                idx += k
                if repeats >= min_repeats:
                    span_words = k * repeats
                    # Repetition dominates utterance (>= 40% of words) or has repeated extensively:
                    if span_words / n >= 0.4 or (k == 1 and repeats >= 6) or (k >= 2 and repeats >= 4) or span_words >= 10:
                        return True
    return False


def is_hallucination(text: str, custom_vocabulary: list[str] | None = None) -> bool:
    """
    Multi-layer defense against Whisper hallucinations during silence, noise, or pauses:
    1. Rejects empty or purely non-alphanumeric punctuation output.
    2. Matches closed-caption credits, URLs, YouTube outros, and sound effect artifacts via regex.
    3. Detects prompt prefix echoes and n-gram repetition loops.
    4. Guards multi-word authentic human speech (>7 words) from false-positive discarding.
    """
    if not text or not text.strip():
        return True

    stripped = text.strip()

    # Reject autoregressive repetition loops (e.g. "thank you thank you thank you")
    if has_repetition_loop(stripped):
        return True

    # Reject non-alphanumeric punctuation (e.g. "!", "...", ".", "?", etc.)
    if not re.search(r"[a-zA-Z0-9]", stripped):
        return True

    # Check custom vocabulary prompt echoing
    if custom_vocabulary:
        words = [w.strip().lower() for w in re.split(r'[,.\s:;]+', stripped) if w.strip()]
        vocab_set = {w.strip().lower() for v in custom_vocabulary for w in v.split()} | {"vocabulary"}
        if words == ["vocabulary"]:
            return True
        if words and all(w in vocab_set for w in words) and len(set(words)) >= max(2, len(vocab_set) * 0.5):
            return True

    # If the text is multi-word authentic human speech (> 7 words) and not a repetition loop,
    # it is genuine speech and must never be falsely discarded by silence credit patterns.
    if len(stripped.split()) > 7:
        return False

    # Check compiled regex patterns for isolated short silence hallucinations
    for p in HALLUCINATION_PATTERNS:
        if p.search(stripped):
            return True

    return False


class Transcriber:
    def __init__(self, model_size: str = "large-v3-turbo"):
        self.model_size = model_size
        self.model: WhisperModel | None = None
        self._lock = threading.Lock()
        self._loading = False
        self._use_mlx = False
        self.cpu_threads = max(4, min(8, (os.cpu_count() or 6)))

    @property
    def is_ready(self) -> bool:
        return (self._use_mlx or self.model is not None) and not self._loading

    def load_model(self, model_size: str | None = None) -> bool:
        """
        Load and pre-warm the Whisper model in unified memory.
        Prioritizes Apple Silicon Metal GPU via MLX.
        """
        if model_size:
            self.model_size = model_size

        self._loading = True
        try:
            with self._lock:
                # 0. Cactus Whistle (Ultra-lightweight ~16.9MB CPU engine)
                if self.model_size == "cactus-whistle":
                    if HAS_CACTUS_WHISTLE:
                        print("[Scriber] ⚡ Loading Cactus Whistle engine (~16.9 MB) ...")
                        self.model = CactusWhistle()
                        self._use_mlx = False
                        print("[Scriber] ✓ Cactus Whistle engine ready!")
                        return True
                    else:
                        print("[Scriber] Cactus Whistle not installed, falling back to MLX Whisper...")

                # 1. Try Apple Silicon MLX GPU
                if HAS_MLX and self.model_size in MLX_MODEL_MAP:
                    repo = MLX_MODEL_MAP[self.model_size]
                    print(f"[Scriber] ⚡ Pre-warming Apple Silicon Metal GPU Whisper: '{repo}' ...")
                    # Run a warm-up dummy pass on silence so model weights reside in Metal GPU memory
                    dummy_pcm = np.zeros(16000, dtype=np.float32)
                    mlx_whisper.transcribe(
                        dummy_pcm,
                        path_or_hf_repo=repo,
                        language="en",
                        temperature=0.0,
                        condition_on_previous_text=False,
                        word_timestamps=False,
                        fp16=True,
                    )
                    self._use_mlx = True
                    print(f"[Scriber] ✓ Metal GPU Whisper model '{self.model_size}' pre-warmed & ready in unified memory!")
                    return True

                # 2. Fallback to faster-whisper CPU
                if HAS_FASTER_WHISPER:
                    print(f"[Scriber] ⚡ Loading faster-whisper CPU model: '{self.model_size}' (int8, threads={self.cpu_threads}) ...")
                    self.model = WhisperModel(
                        self.model_size,
                        device="auto",
                        compute_type="int8",
                        cpu_threads=self.cpu_threads,
                    )
                    self._use_mlx = False
                    print(f"[Scriber] ✓ faster-whisper model '{self.model_size}' loaded successfully.")
                    return True

            return False
        except Exception as e:
            print(f"[Scriber] Failed to load Whisper model: {e}")
            # Try CPU fallback if MLX failed
            if HAS_FASTER_WHISPER and self.model is None:
                try:
                    self.model = WhisperModel(self.model_size, device="auto", compute_type="int8", cpu_threads=self.cpu_threads)
                    self._use_mlx = False
                    return True
                except Exception:
                    pass
            return False
        finally:
            self._loading = False

    def _build_initial_prompt(self, custom_vocabulary: list[str] | None = None) -> str:
        """
        Build an expressive conversational conditioning prompt for Whisper.
        Primes the decoder's cross-attention layers with natural sentence boundaries,
        commas, question marks (?), and exclamation points (!) while seeding custom vocabulary.
        Prevents raw run-on sentences and flat declarative periods without adding latency.
        """
        valid_terms = [v.strip() for v in custom_vocabulary if isinstance(v, str) and v.strip()] if custom_vocabulary else []
        if valid_terms:
            terms_slice = valid_terms[:45]
            return f"Hello! How are you? Let's discuss {', '.join(terms_slice)}. Is that right? Yes, absolutely!"
        return "Hello! How are you doing? Let's check: is that right? Yes, absolutely! Well, let's proceed."

    def transcribe(self, audio_source: str | np.ndarray, custom_vocabulary: list[str] | None = None) -> str:
        """
        Transcribe an in-memory numpy float32 array or audio WAV file path to text
        using Apple Silicon Metal GPU (MLX) or greedy CPU search.
        Conditioned on custom vocabulary to recognize proper nouns accurately.
        """
        if not self.is_ready:
            self.load_model()

        with self._lock:
            # 1. Resolve audio source to float32 numpy array
            if isinstance(audio_source, np.ndarray):
                audio_np = audio_source.astype(np.float32)
            elif isinstance(audio_source, str):
                try:
                    with wave.open(audio_source, "rb") as wf:
                        frames = wf.readframes(wf.getnframes())
                        audio_np = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
                except Exception as e:
                    print(f"[Scriber] Could not read audio file '{audio_source}': {e}")
                    return ""
            else:
                return ""

            if audio_np.size == 0:
                return ""

            # Energy gate: check if audio is near-silence / ambient floor
            max_amp = float(np.max(np.abs(audio_np)))
            rms = float(np.sqrt(np.mean(audio_np ** 2)))
            if max_amp < 0.010 or rms < 0.0020:
                print(f"[Scriber] 🔇 Audio signal below voice threshold (max_amp={max_amp:.4f}, rms={rms:.4f}), skipping.")
                return ""

            # Frame-based Voice Activity Detection (50ms frames = 800 samples at 16kHz)
            # Rejects instantaneous non-speech clicks/pops (1 frame ~ 50ms) while allowing short words (>= 100ms)
            frame_len = 800
            num_frames = len(audio_np) // frame_len
            if num_frames > 0:
                frames = audio_np[:num_frames * frame_len].reshape(num_frames, frame_len)
                frame_rms = np.sqrt(np.mean(frames ** 2, axis=1))
                active_speech_frames = int(np.sum(frame_rms > 0.0030))
                active_ratio = active_speech_frames / num_frames
                if active_speech_frames < 2 or (num_frames > 40 and active_speech_frames < 3 and active_ratio < 0.02):
                    print(f"[Scriber] 🔇 Insufficient sustained voice activity (active_frames={active_speech_frames}, ratio={active_ratio:.3f}), skipping.")
                    return ""

            initial_prompt = self._build_initial_prompt(custom_vocabulary)

            # 2. Apple Silicon MLX Metal GPU path (~0.4 - 0.7s)
            if self._use_mlx and self.model_size in MLX_MODEL_MAP:
                repo = MLX_MODEL_MAP[self.model_size]
                try:
                    res = mlx_whisper.transcribe(
                        audio_np,
                        path_or_hf_repo=repo,
                        language="en",
                        temperature=0.0,
                        condition_on_previous_text=False,
                        initial_prompt=initial_prompt,
                        word_timestamps=False,
                        no_speech_threshold=0.60,
                        compression_ratio_threshold=2.2,
                        fp16=True,
                    )
                    segments = res.get("segments") or []
                    raw = _filter_trailing_phantom_segments(segments, audio_np) if segments else res.get("text", "").strip()

                    # Strip any accidental prompt prefix echo
                    if raw.lower().startswith("vocabulary:"):
                        raw = raw[11:].strip()
                    elif raw.lower().startswith("vocabulary,"):
                        raw = raw[11:].strip()

                    # Defense-in-depth: if prompt triggered an autoregressive repetition loop,
                    # re-decode immediately with initial_prompt=None to recover authentic speech
                    if has_repetition_loop(raw) and initial_prompt is not None:
                        print("[Scriber] ⚠️ Detected Whisper repetition loop. Re-decoding without prompt...")
                        try:
                            res_retry = mlx_whisper.transcribe(
                                audio_np,
                                path_or_hf_repo=repo,
                                language="en",
                                temperature=0.0,
                                condition_on_previous_text=False,
                                initial_prompt=None,
                                word_timestamps=False,
                                no_speech_threshold=0.60,
                                compression_ratio_threshold=2.2,
                                fp16=True,
                            )
                            retry_segs = res_retry.get("segments") or []
                            raw = _filter_trailing_phantom_segments(retry_segs, audio_np) if retry_segs else res_retry.get("text", "").strip()
                        except Exception as e_retry:
                            print(f"[Scriber] Recovery re-decode warning: {e_retry}")

                    # 1. Strip any single-word repetitive stammers (e.g. "that that that" -> "that")
                    cleaned = re.sub(r"(\b\w+\b)(?:[,\s]+\1\b){2,}", r"\1", raw, flags=re.IGNORECASE).strip()

                    # 2. Strip trailing silence/outro hallucinations (e.g. "... Thank you.") appended onto multi-word speech
                    if len(cleaned.split()) > 4:
                        stripped_outro = TRAILING_OUTRO_RE.sub("", cleaned).strip()
                        if stripped_outro:
                            cleaned = stripped_outro

                    # 3. Comprehensive anti-hallucination check
                    if is_hallucination(cleaned, custom_vocabulary):
                        if cleaned:
                            print(f"[Scriber] ⚠️ Discarded silence/noise hallucination: '{cleaned}'")
                        return ""

                    return cleaned
                except Exception as e:
                    print(f"[Scriber] MLX transcription warning ({e}), falling back to CPU...")

            # 3. Cactus Whistle CPU inference
            if HAS_CACTUS_WHISTLE and isinstance(self.model, CactusWhistle):
                try:
                    res = self.model.transcribe(audio_np)
                    raw = (res.get("text") or "").strip()
                    if is_hallucination(raw, custom_vocabulary):
                        return ""
                    return raw
                except Exception as e:
                    print(f"[Scriber] Cactus Whistle transcription warning ({e})")
                    return ""

            # 4. faster-whisper CPU fallback
            if self.model and hasattr(self.model, "transcribe"):
                segments, _ = self.model.transcribe(
                    audio_np,
                    language="en",
                    beam_size=1,
                    best_of=1,
                    temperature=0.0,
                    condition_on_previous_text=False,
                    initial_prompt=initial_prompt,
                    without_timestamps=True,
                    vad_filter=True,
                    vad_parameters=dict(
                        min_silence_duration_ms=400,
                        speech_pad_ms=150,
                    ),
                )
                raw = " ".join(seg.text.strip() for seg in segments).strip()
                if raw.lower().startswith("vocabulary:"):
                    raw = raw[11:].strip()
                elif raw.lower().startswith("vocabulary,"):
                    raw = raw[11:].strip()
                cleaned = re.sub(r"(\b\w+\b)(?:[,\s]+\1\b){2,}", r"\1", raw, flags=re.IGNORECASE).strip()
                if len(cleaned.split()) > 4:
                    stripped_outro = TRAILING_OUTRO_RE.sub("", cleaned).strip()
                    if stripped_outro:
                        cleaned = stripped_outro
                if is_hallucination(cleaned, custom_vocabulary):
                    return ""
                return cleaned

        return ""
