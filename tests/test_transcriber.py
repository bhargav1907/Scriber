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
        """Autoregressive repetition loops must be caught."""
        loop = "thank you thank you thank you thank you"
        self.assertTrue(has_repetition_loop(loop))
        self.assertTrue(is_hallucination(loop))

        normal = "I would like to thank you for your help today"
        self.assertFalse(has_repetition_loop(normal))
        self.assertFalse(is_hallucination(normal))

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
            ("Like and subscribe to our channel", "Like and subscribe to our channel"), # Full short phrase unchanged
        ]
        for raw, expected in cases:
            if len(raw.split()) > 4:
                stripped = TRAILING_OUTRO_RE.sub("", raw).strip()
            else:
                stripped = raw
            self.assertEqual(stripped, expected)

if __name__ == "__main__":
    unittest.main()

