import unittest
from backend.llm_cleaner import LLMCleaner

class TestFillerRemoval(unittest.TestCase):
    def setUp(self):
        self.cleaner = LLMCleaner()

    def test_strip_standalone_and_punctuated_uh(self):
        cases = [
            ("like uh you think like setting up one like default model best one uh that compares to your uh performance",
             "Like you think like setting up one like default model best one that compares to your performance"),
            ("Uh, I wanted to say that", "I wanted to say that"),
            ("uh we should go", "We should go"),
            ("I think that, uh, we should go", "I think that, we should go"),
            ("I think so, uh.", "I think so."),
            ("uh... what?", "What?"),
            ("...uh what?", "What?"),
            ("UM, UH, well, uhh, let's see", "Well, let's see"),
            ("whenever I say that UH in here", "Whenever I say that in here"),
        ]
        for raw, expected in cases:
            cleaned = self.cleaner.remove_filler_words(raw)
            self.assertEqual(cleaned, expected, f"Failed on raw: '{raw}'")

    def test_normalize_text_removes_fillers_even_without_llm(self):
        raw = "like uh you think like setting up one like default model best one uh that compares to your uh performance"
        normalized = self.cleaner.normalize_text(raw)
        self.assertNotIn(" uh ", f" {normalized.lower()} ")

    def test_preserves_legitimate_words_with_filler_substrings(self):
        legit_sentences = [
            "The summer number was under the hammer.",
            "Her brother gave her permission for the term.",
            "This error has no era.",
            "Hummer and drum are instruments.",
        ]
        for sentence in legit_sentences:
            cleaned = self.cleaner.remove_filler_words(sentence)
            self.assertEqual(cleaned, sentence)

if __name__ == "__main__":
    unittest.main()
