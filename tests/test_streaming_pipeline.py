import unittest
import asyncio
import numpy as np
from backend.streaming_transcriber import StreamingTranscriber

class MockTranscriber:
    def __init__(self, output="hello world"):
        self.output = output

    def transcribe(self, audio_source, custom_vocabulary=None):
        return self.output

class MockCleaner:
    async def cleanup(self, raw_text, mode="general", custom_vocabulary=None, word_replacements=None, app_name=None):
        return raw_text.capitalize()

    def normalize_text(self, text, custom_vocabulary=None, word_replacements=None, app_name=None):
        return text

class TestStreamingPipeline(unittest.TestCase):
    def test_streaming_transcriber_initialization(self):
        st = StreamingTranscriber(
            transcriber=MockTranscriber(),
            cleaner=MockCleaner(),
        )
        self.assertIsNotNone(st.transcriber)
        self.assertIsNotNone(st.cleaner)

    def test_silence_detection(self):
        st = StreamingTranscriber(
            transcriber=MockTranscriber("Thank you."),
            cleaner=MockCleaner(),
            custom_vocabulary=["Claude", "Antigravity", "Scriber"],
        )
        self.assertTrue(st._is_silence_or_hallucination("Thank you."))
        self.assertTrue(st._is_silence_or_hallucination("[music]"))
        self.assertTrue(st._is_silence_or_hallucination("!"))
        self.assertTrue(st._is_silence_or_hallucination("..."))
        self.assertTrue(st._is_silence_or_hallucination("?"))
        self.assertTrue(st._is_silence_or_hallucination("Vocabulary,"))
        self.assertTrue(st._is_silence_or_hallucination("Vocabulary: Claude, Antigravity, Scriber."))
        self.assertFalse(st._is_silence_or_hallucination("Testing the dictation pipeline"))
        self.assertFalse(st._is_silence_or_hallucination("This is amazing!"))
        self.assertFalse(st._is_silence_or_hallucination("Please transcribe this audio clip for me"))
        self.assertFalse(st._is_silence_or_hallucination("I want to paste the transcribed text over there"))
        self.assertFalse(st._is_silence_or_hallucination("We need to add closed captions to the video"))

    def test_finalize_execution_success(self):
        st = StreamingTranscriber(
            transcriber=MockTranscriber("scriber test"),
            cleaner=MockCleaner(),
            llm_enabled=False,
        )
        audio = np.zeros(16000, dtype=np.float32)
        result = asyncio.run(st.finalize(audio, auto_paste=False))
        self.assertEqual(result["raw_text"], "scriber test")
        self.assertEqual(result["cleaned_text"], "scriber test")
        self.assertGreaterEqual(result["whisper_ms"], 0)
        self.assertEqual(result["llm_ms"], 0)
        self.assertGreaterEqual(result["total_ms"], 0)

    def test_finalize_silence_filtering(self):
        st = StreamingTranscriber(
            transcriber=MockTranscriber("Thanks for watching!"),
            cleaner=MockCleaner(),
        )
        audio = np.zeros(16000, dtype=np.float32)
        result = asyncio.run(st.finalize(audio, auto_paste=False))
        # Must be discarded before delivery
        self.assertEqual(result["raw_text"], "")
        self.assertEqual(result["cleaned_text"], "")

    def test_repetition_loop_detection(self):
        from backend.transcriber import has_repetition_loop
        loop_sample = "Anwaran Kivar, Gowtam, LLM, Omniroute, Gowtam, LLM, Omniroute, Gowtam, LLM, Omniroute, Gowtam, LLM"
        self.assertTrue(has_repetition_loop(loop_sample))
        normal_sample = "All the useful skills like read what we have over there in Superpower Skills."
        self.assertFalse(has_repetition_loop(normal_sample))

    def test_repetition_loop_filtered_in_silence_or_hallucination(self):
        st = StreamingTranscriber(
            transcriber=MockTranscriber(),
            cleaner=MockCleaner(),
        )
        loop_sample = "Anwaran Kivar, Gowtam, LLM, Omniroute, Gowtam, LLM, Omniroute, Gowtam, LLM, Omniroute"
        self.assertTrue(st._is_silence_or_hallucination(loop_sample))

    def test_initial_prompt_formatting(self):
        from backend.transcriber import Transcriber
        tr = Transcriber()
        prompt_default = tr._build_initial_prompt(None)
        self.assertIsNotNone(prompt_default)
        self.assertIn("?", prompt_default)
        self.assertIn("!", prompt_default)

        prompt_vocab = tr._build_initial_prompt(["Scriber", "Claude", "Apple Silicon"])
        self.assertIsNotNone(prompt_vocab)
        self.assertIn("?", prompt_vocab)
        self.assertIn("!", prompt_vocab)
        self.assertIn("Scriber", prompt_vocab)
        self.assertIn("Claude", prompt_vocab)
        self.assertFalse(prompt_vocab.startswith("Vocabulary:"))

if __name__ == "__main__":
    unittest.main()
