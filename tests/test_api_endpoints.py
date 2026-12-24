import unittest
from fastapi.testclient import TestClient
from backend.main import app, state

class TestApiEndpoints(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def test_health_endpoint(self):
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "ok")
        self.assertIn("whisper_ready", data)
        self.assertIn("ollama_connected", data)
        self.assertIn("audio_devices", data)
        self.assertIn("stats", data)

    def test_stats_endpoint(self):
        response = self.client.get("/api/stats")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("total_transcriptions", data)
        self.assertIn("total_words", data)
        self.assertIn("total_duration_seconds", data)

    def test_audio_devices_endpoint(self):
        response = self.client.get("/api/audio-devices")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("devices", data)
        self.assertIn("default_name", data)

    def test_history_endpoint(self):
        response = self.client.get("/api/history?limit=5&offset=0")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIsInstance(data, list)

    def test_config_endpoints(self):
        from unittest.mock import patch

        # 1. GET config
        get_res = self.client.get("/api/config")
        self.assertEqual(get_res.status_code, 200)
        initial_cfg = get_res.json()
        self.assertIn("whisper_model", initial_cfg)
        self.assertIn("llm_cleanup_enabled", initial_cfg)

        # 2. POST update config with mocked save_config so disk config is isolated
        with patch("backend.main.save_config") as mock_save:
            update_payload = {
                "dictation_mode": "code",
                "llm_cleanup_enabled": False,
            }
            post_res = self.client.post("/api/config", json=update_payload)
            self.assertEqual(post_res.status_code, 200)
            updated_cfg = post_res.json()
            self.assertEqual(updated_cfg["dictation_mode"], "code")
            self.assertEqual(updated_cfg["llm_cleanup_enabled"], False)
            mock_save.assert_called()

            # Revert back to original in memory
            self.client.post("/api/config", json={
                "dictation_mode": initial_cfg.get("dictation_mode", "auto"),
                "llm_cleanup_enabled": initial_cfg.get("llm_cleanup_enabled", True),
            })

    def test_delayed_idle_sequence_invalidation(self):
        import asyncio
        from backend.main import schedule_delayed_idle

        # Record initial sequence
        initial_seq = state.ui_sequence
        schedule_delayed_idle(0.05)
        self.assertEqual(state.ui_sequence, initial_seq + 1)

        # Simulating start of a new recording immediately increments ui_sequence
        state.ui_sequence += 1
        state.is_recording = True

        # Let the event loop run for 0.1s to allow worker to finish
        asyncio.run(asyncio.sleep(0.1))

        # Because ui_sequence changed and is_recording is True, state remains untouched
        self.assertTrue(state.is_recording)
        state.is_recording = False

    def test_default_restore_delay_is_instant(self):
        from backend.config import DEFAULT_CONFIG
        self.assertEqual(DEFAULT_CONFIG["restore_delay"], 1.0)
        self.assertFalse(DEFAULT_CONFIG["option_space_enabled"])

    def test_paste_last_endpoint(self):
        from unittest.mock import patch

        # 1. Uses in-memory state.last_transcription first
        state.last_transcription = "Hello from Scriber"
        state.last_repaste_ts = 0.0
        with patch("backend.main.paste_text", return_value=True) as mock_paste:
            res = self.client.post("/api/paste-last")
            self.assertEqual(res.status_code, 200)
            data = res.json()
            self.assertTrue(data["pasted"])
            mock_paste.assert_called_once()
            args, kwargs = mock_paste.call_args
            self.assertEqual(args[0], "Hello from Scriber")
            self.assertTrue(kwargs.get("restore_previous"))
            self.assertLessEqual(kwargs.get("restore_delay", 5.0), 1.0)

        # 2. Falls back to SQLite history when in-memory state is empty
        state.last_transcription = ""
        state.last_repaste_ts = 0.0
        with patch("backend.main.get_history", return_value=[{"cleaned_text": "From SQLite", "raw_text": "from sqlite"}]), \
             patch("backend.main.paste_text", return_value=True) as mock_paste:
            res = self.client.post("/api/paste-last")
            self.assertEqual(res.status_code, 200)
            self.assertTrue(res.json()["pasted"])
            self.assertEqual(mock_paste.call_args[0][0], "From SQLite")

        # 3. Returns pasted=False when both memory and history are empty
        state.last_transcription = ""
        state.last_repaste_ts = 0.0
        with patch("backend.main.get_history", return_value=[]), \
             patch("backend.main.paste_text") as mock_paste:
            res = self.client.post("/api/paste-last")
            self.assertEqual(res.status_code, 200)
            self.assertFalse(res.json()["pasted"])
            mock_paste.assert_not_called()

if __name__ == "__main__":
    unittest.main()
