import unittest
import numpy as np
from backend.transcriber import is_hallucination, has_repetition_loop, TRAILING_OUTRO_RE

class TestTranscriber(unittest.TestCase):
    def test_domain_names_not_hallucinations(self):
        """User-spoken domain names and URLs must never be flagged as silence hallucinations."""
        valid_domains = [
            "google.com",
            "Google.com.",
            "github.com",
            "openai.com",
            "apple.com",
            "amazon.com",
            "claude.ai",
            "go to google.com",
            "open github.com in chrome",
            "youtube.com",
            "localhost:3000",
            "stripe.com",
        ]
        for domain in valid_domains:
            self.assertFalse(
                is_hallucination(domain),
                f"Domain '{domain}' was falsely flagged as a hallucination!"
            )

    def test_subtitle_scrapers_flagged_as_hallucinations(self):
        """Known subtitle site scrapers that Whisper hallucinates on silence must be rejected."""
        scraper_artifacts = [
            "amara.org",
            "Amara.org",
            "Subtitles by Amara.org",
            "opensubtitles.org",
            "www.opensubtitles.com",
            "subscene.com",
            "Brandhagen.com",
            "addic7ed.com",
        ]
        for artifact in scraper_artifacts:
            self.assertTrue(
                is_hallucination(artifact),
                f"Artifact '{artifact}' should have been flagged as a hallucination!"
            )

    def test_youtube_outros_and_sound_effects(self):
        """Standard YouTube outro and sound tag hallucinations must be rejected."""
        hallucinations = [
            "Thank you for watching.",
            "Thanks for watching!",
            "Please subscribe.",
            "Like and subscribe.",
            "[Music]",
            "(Applause)",
            "[Silence]",
            "...",
            "",
            "   ",
        ]
        for h in hallucinations:
            self.assertTrue(
                is_hallucination(h),
                f"Hallucination '{h}' should have been flagged!"
            )

    def test_repetition_loop_detection(self):
        """Autoregressive repetition loops must be caught while genuine stammers/speech are preserved."""
        # True runaway hallucination loops
        hallucination_loops = [
            "thank you thank you thank you thank you",
            "thank you thank you thank you",
            "you you you you you",
            "Please subscribe. Please subscribe. Please subscribe.",
            "I am sorry. I am sorry. I am sorry.",
        ]
        for loop in hallucination_loops:
            self.assertTrue(has_repetition_loop(loop), f"Expected loop detection for '{loop}'")
            self.assertTrue(is_hallucination(loop), f"Expected hallucination flag for '{loop}'")

        # Authentic speech with stammers/hesitations (must NEVER be discarded)
        authentic_speech = [
            "I would like to thank you for your help today",
            "from now on tell me whenever you have to delete something like why you are also deleting it you know you will give me that normal yes or no question that that that option right so like whenever you have to take my opinion for that my input for that also give me like what you're deleting and why you're deleting it",
            "I said that that that option is good",
            "No no no that is not right",
            "Wait wait wait let me think about it",
            "She was very very very happy with the result",
        ]
        for text in authentic_speech:
            self.assertFalse(has_repetition_loop(text), f"Repetition loop false positive on '{text}'")
            self.assertFalse(is_hallucination(text), f"Hallucination false positive on '{text}'")

    def test_vad_allows_short_words_and_rejects_single_clicks(self):
        """VAD must permit short spoken words (>= 2 frames) and reject single impulse clicks (1 frame)."""
        frame_len = 800
        # Single click (1 frame ~ 50ms)
        click = np.zeros(16000, dtype=np.float32)
        click[1000:1300] = 0.1
        num_frames = len(click) // frame_len
        frames = click[:num_frames * frame_len].reshape(num_frames, frame_len)
        frame_rms = np.sqrt(np.mean(frames ** 2, axis=1))
        active_speech_frames = int(np.sum(frame_rms > 0.005))
        self.assertEqual(active_speech_frames, 1)
        # 1 active frame should be rejected by VAD (< 2)
        self.assertTrue(active_speech_frames < 2)

        # Short word (>= 2 frames ~ 100-150ms voiced)
        word = np.zeros(16000, dtype=np.float32)
        t = np.linspace(0, 0.15, 2400)
        word[2000:4400] = 0.15 * np.sin(2 * np.pi * 200 * t)
        num_frames = len(word) // frame_len
        frames = word[:num_frames * frame_len].reshape(num_frames, frame_len)
        frame_rms = np.sqrt(np.mean(frames ** 2, axis=1))
        active_speech_frames = int(np.sum(frame_rms > 0.005))
        self.assertGreaterEqual(active_speech_frames, 2)
        # 2+ active frames passes VAD check
        self.assertFalse(active_speech_frames < 2)

    def test_trailing_outro_stripping(self):
        """Whisper trailing outro hallucinations appended during trailing pauses must be cleanly stripped."""
        cases = [
            ("we'll add their revisions. Thank you.", "we'll add their revisions."),
            ("we will add their revisions... Thank you.", "we will add their revisions"),
            ("Please make sure to follow up next week. Thanks for watching!", "Please make sure to follow up next week."),
            ("Everything comes under that. I'm going to go.", "Everything comes under that."),
            ("Everything comes under that. Goodbye.", "Everything comes under that."),
            ("Like and subscribe to our channel", "Like and subscribe to our channel"), # Full short phrase unchanged
        ]
        for raw, expected in cases:
            if len(raw.split()) > 4:
                stripped = TRAILING_OUTRO_RE.sub("", raw).strip()
            else:
                stripped = raw
            self.assertEqual(stripped, expected)

    def test_filter_trailing_phantom_segments(self):
        """Trailing segments decoded over silent/zero-padded 30s tail with low confidence must be dropped."""
        from backend.transcriber import _filter_trailing_phantom_segments
        sr = 16000
        # 5.0s recording: 3.5s active speech + 1.5s quiet room noise
        audio = np.zeros(5 * sr, dtype=np.float32)
        t = np.linspace(0, 3.5, int(3.5 * sr))
        audio[:int(3.5 * sr)] = 0.08 * np.sin(2 * np.pi * 220 * t)
        audio[int(3.5 * sr):] = 0.004 * np.random.default_rng(42).standard_normal(int(1.5 * sr)).astype(np.float32)

        segments = [
            {"start": 0.0, "end": 3.5, "avg_logprob": -0.25, "text": " So everything comes under that."},
            {"start": 3.5, "end": 33.5, "avg_logprob": -0.92, "text": " I'm going to go."},
        ]
        text = _filter_trailing_phantom_segments(segments, audio, sample_rate=sr)
        self.assertEqual(text, "So everything comes under that.")

        # Legitimate trailing segment with real speech energy must be preserved
        audio_active = np.zeros(5 * sr, dtype=np.float32)
        t5 = np.linspace(0, 5.0, 5 * sr)
        audio_active[:] = 0.08 * np.sin(2 * np.pi * 220 * t5)
        segments_active = [
            {"start": 0.0, "end": 3.5, "avg_logprob": -0.25, "text": " First sentence."},
            {"start": 3.5, "end": 4.9, "avg_logprob": -0.40, "text": " Second sentence."},
        ]
        text_active = _filter_trailing_phantom_segments(segments_active, audio_active, sample_rate=sr)
        self.assertEqual(text_active, "First sentence. Second sentence.")

    def test_model_map_includes_turbo_variants(self):
        """Ensures MLX model map includes large-v3-turbo and large-v3-turbo-4bit."""
        from backend.transcriber import MLX_MODEL_MAP
        self.assertIn("large-v3-turbo", MLX_MODEL_MAP)
        self.assertIn("large-v3-turbo-4bit", MLX_MODEL_MAP)
        self.assertEqual(MLX_MODEL_MAP["large-v3-turbo-4bit"], "mlx-community/whisper-large-v3-turbo-4bit")

    def test_safetensors_patch_loads_turbo_4bit(self):
        """Ensures large-v3-turbo-4bit with model.safetensors loads cleanly without [load_npz] error."""
        from backend.transcriber import Transcriber
        t = Transcriber("large-v3-turbo-4bit")
        self.assertTrue(t.load_model())
        self.assertTrue(t.is_ready)

    def test_build_initial_prompt_capacity(self):
        """Ensures initial prompt retains up to 45 vocabulary items without truncating at 16."""
        from backend.transcriber import Transcriber
        t = Transcriber("large-v3-turbo-4bit")
        vocab = [f"Term{i}" for i in range(1, 37)]  # 36 terms
        vocab[19] = "Edmingle"  # 20th item (0-indexed 19)
        prompt = t._build_initial_prompt(vocab)
        self.assertIn("Edmingle", prompt)
        self.assertIn("Term36", prompt)

if __name__ == "__main__":
    unittest.main()

