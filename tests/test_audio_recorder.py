import unittest
from unittest.mock import patch, MagicMock
import numpy as np
from backend.audio_recorder import AudioRecorder

class TestAudioRecorder(unittest.TestCase):
    def test_recorder_initialization(self):
        rec = AudioRecorder(sample_rate=16000)
        self.assertEqual(rec.sample_rate, 16000)
        self.assertFalse(rec.recording)
        self.assertEqual(len(rec.audio_chunks), 0)

    def test_audio_callback_level_and_accumulation(self):
        rec = AudioRecorder(sample_rate=16000)
        levels = []
        rec.level_callback = lambda lvl: levels.append(lvl)
        rec.recording = True

        # Simulate incoming audio block
        block = (np.sin(np.linspace(0, 10, 1024)) * 0.1).astype(np.float32).reshape(-1, 1)
        rec._audio_callback(block, 1024, None, None)

        self.assertEqual(len(rec.audio_chunks), 1)
        self.assertGreater(len(levels), 0)
        self.assertGreater(levels[0], 0.0)

    def test_process_audio_resampling(self):
        rec = AudioRecorder(sample_rate=16000)
        # Simulate recording at 48000 Hz for 1 second (48000 samples)
        rec.active_sample_rate = 48000
        rec.audio_chunks = [np.ones((48000, 1), dtype=np.float32) * 0.5]

        audio_np, filepath = rec._process_audio()
        self.assertIsNotNone(audio_np)
        # Should be resampled to 16000 samples
        self.assertEqual(len(audio_np), 16000)

    def test_device_query(self):
        devices = AudioRecorder.get_input_devices()
        self.assertIsInstance(devices, dict)
        self.assertIn("devices", devices)
        self.assertIn("default_name", devices)

    def test_native_coreaudio_detection(self):
        from backend.audio_recorder import get_coreaudio_default_input_name, get_coreaudio_device_count
        name = get_coreaudio_default_input_name()
        self.assertTrue(name is None or isinstance(name, str))
        count = get_coreaudio_device_count()
        self.assertTrue(count is None or isinstance(count, int))

    def test_check_for_device_changes(self):
        # First call initializes baseline
        has_changed, info = AudioRecorder.check_for_device_changes()
        self.assertIsInstance(has_changed, bool)
        self.assertIsInstance(info, dict)

        # Subsequent call with identical CoreAudio state returns False and empty dict without querying PortAudio
        has_changed_2, info_2 = AudioRecorder.check_for_device_changes()
        self.assertFalse(has_changed_2)
        self.assertEqual(info_2, {})

    def test_silence_stderr_context_manager(self):
        import sys
        from backend.audio_recorder import silence_stderr
        # Verify silence_stderr context manager executes and restores stderr cleanly
        original_fd = sys.stderr.fileno()
        with silence_stderr():
            pass
        self.assertEqual(sys.stderr.fileno(), original_fd)

    def test_silence_c_output_context_manager(self):
        import sys
        from backend.audio_recorder import silence_c_output
        orig_out = sys.stdout.fileno()
        orig_err = sys.stderr.fileno()
        with silence_c_output(stdout=True, stderr=True):
            pass
        self.assertEqual(sys.stdout.fileno(), orig_out)
        self.assertEqual(sys.stderr.fileno(), orig_err)

    @patch("backend.audio_recorder.threading.Thread")
    def test_process_audio_zero_trimming(self, mock_thread):
        rec = AudioRecorder(sample_rate=16000)
        rec.active_sample_rate = 16000
        # 8000 samples of pure zeros (0.5s) followed by audio signal starting immediately > 0.003
        zeros = np.zeros((8000, 1), dtype=np.float32)
        signal = np.full((8000, 1), 0.2, dtype=np.float32)
        rec.audio_chunks = [zeros, signal]

        audio_np, _ = rec._process_audio()
        self.assertIsNotNone(audio_np)
        # Should trim leading zeros but keep 120ms (1920 samples) pre-roll: 8000 + 1920 = 9920 samples
        self.assertEqual(len(audio_np), 9920)

    def test_hardware_sync_event_trigger(self):
        rec = AudioRecorder(sample_rate=16000)
        self.assertFalse(rec._first_audio_event.is_set())

        # Zero block should not set the event
        zero_block = np.zeros((1024, 1), dtype=np.float32)
        rec._audio_callback(zero_block, 1024, None, None)
        self.assertFalse(rec._first_audio_event.is_set())

        # Non-zero block triggers the event
        signal_block = (np.ones((1024, 1), dtype=np.float32) * 0.05)
        rec._audio_callback(signal_block, 1024, None, None)
        self.assertTrue(rec._first_audio_event.is_set())

    def test_recorder_close_resets_state(self):
        rec = AudioRecorder(sample_rate=16000)
        rec.active_device_id = 2
        rec.close()
        self.assertIsNone(rec.active_device_id)
        self.assertIsNone(rec.stream)
        self.assertFalse(rec.recording)

    def test_invalid_stream_pointer_recovery(self):
        """Regression test for [PaErrorCode -9988] Invalid stream pointer on audio device switch."""
        from unittest.mock import MagicMock, patch
        rec = AudioRecorder(sample_rate=16000)
        
        # Simulate an invalidated warm stream (e.g. after Bluetooth disconnect or CoreAudio device switch)
        bad_stream = MagicMock()
        type(bad_stream).active = property(lambda self: (_ for _ in ()).throw(Exception("Invalid stream pointer [PaErrorCode -9988]")))
        rec.stream = bad_stream
        rec.active_device_id = 999

        # When start() runs, it must gracefully discard the bad stream pointer without crashing
        with patch("backend.audio_recorder.sd.InputStream") as mock_input_stream, \
             patch.object(rec._first_audio_event, "wait"):
            mock_stream_instance = MagicMock()
            mock_stream_instance.active = True
            mock_input_stream.return_value = mock_stream_instance

            ok = rec.start()
            self.assertTrue(ok)
            # Wait for detached teardown daemon thread using condition polling
            import time
            deadline = time.time() + 1.0
            while not bad_stream.abort.called and time.time() < deadline:
                time.sleep(0.005)
            bad_stream.abort.assert_called()
            bad_stream.close.assert_called()
            self.assertTrue(rec.recording)
        
        rec.close()

    @patch("backend.audio_recorder.threading.Thread")
    def test_process_audio_trailing_zero_trimming(self, mock_thread):
        """Ensures dead digital zeros at the end of recording are trimmed while retaining 250ms post-roll."""
        rec = AudioRecorder(sample_rate=16000)
        rec.active_sample_rate = 16000
        # 16000 samples of active speech followed by 32000 samples (2s) of pure zeros
        speech = np.full((16000, 1), 0.2, dtype=np.float32)
        trailing_zeros = np.zeros((32000, 1), dtype=np.float32)
        rec.audio_chunks = [speech, trailing_zeros]

        audio_np, _ = rec._process_audio()
        self.assertIsNotNone(audio_np)
        # 16000 speech samples + 250ms (4000 samples) post-roll = 20000 samples
        self.assertEqual(len(audio_np), 20000)

    def test_refresh_skips_during_teardown_and_nonblocking_cache(self):
        """refresh_devices() must skip Pa_Terminate while teardown is active, and get_input_devices() must not deadlock when _sd_lock is held."""
        import threading
        # 1. Active teardown must block refresh_devices from calling sd._terminate()
        orig_teardowns = AudioRecorder._active_teardowns
        AudioRecorder._active_teardowns = 1
        try:
            with patch("backend.audio_recorder.sd._terminate") as mock_term:
                AudioRecorder.refresh_devices()
                mock_term.assert_not_called()
        finally:
            AudioRecorder._active_teardowns = orig_teardowns

        # 2. If _sd_lock is held by another thread, get_input_devices() must return cached devices without hanging
        AudioRecorder._cached_devices = {"devices": [{"id": 99, "name": "CachedMic"}], "default_name": "CachedMic", "default_id": 99}
        lock_acquired = threading.Event()
        release_lock = threading.Event()

        def _hold_lock():
            with AudioRecorder._sd_lock:
                lock_acquired.set()
                release_lock.wait(timeout=3.0)

        t = threading.Thread(target=_hold_lock, daemon=True)
        t.start()
        lock_acquired.wait(timeout=1.0)
        try:
            res = AudioRecorder.get_input_devices(force_refresh=False)
            self.assertEqual(res["default_name"], "CachedMic")
        finally:
            release_lock.set()
            t.join(timeout=1.0)

    def test_start_prefers_native_samplerate_and_lock_timeout(self):
        """start() should open at device's native sample rate first (avoids AUHAL SRC deadlock) and fail fast if _sd_lock is stuck."""
        import threading
        from unittest.mock import MagicMock

        rec = AudioRecorder(sample_rate=16000)
        with patch("backend.audio_recorder.get_coreaudio_default_input_name", return_value="MacBook Pro Microphone"), \
             patch("backend.audio_recorder.sd.query_devices", return_value={"index": 2, "name": "MacBook Pro Microphone", "default_samplerate": 48000.0}), \
             patch("backend.audio_recorder.sd.InputStream") as mock_stream, \
             patch.object(rec._first_audio_event, "wait"):
            mock_inst = MagicMock()
            mock_inst.active = True
            mock_stream.return_value = mock_inst
            ok = rec.start()
            self.assertTrue(ok)
            self.assertEqual(mock_stream.call_args.kwargs["samplerate"], 48000)
            self.assertEqual(rec.active_sample_rate, 48000)
        rec.close()

        # If _sd_lock is held by another thread, start() must fail fast instead of hanging indefinitely
        lock_acquired = threading.Event()
        release_lock = threading.Event()

        def _hold():
            with AudioRecorder._sd_lock:
                lock_acquired.set()
                release_lock.wait(timeout=3.0)

        t = threading.Thread(target=_hold, daemon=True)
        t.start()
        lock_acquired.wait(timeout=1.0)
        try:
            self.assertFalse(rec.start())
        finally:
            release_lock.set()
            t.join(timeout=1.0)

if __name__ == "__main__":
    unittest.main()
