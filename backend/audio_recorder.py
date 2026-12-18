"""
Scriber — Microphone Audio Recorder
Records audio from the selected (or dynamically resolved system default) input device.
Saves recordings as 16 kHz mono WAV files for Whisper.
"""

import time
import wave
import numpy as np
import sounddevice as sd
try:
    from backend.config import APP_DIR
except ImportError:
    from config import APP_DIR


import os
import sys
import threading
import ctypes
import ctypes.util
from contextlib import contextmanager

@contextmanager
def silence_c_output(stdout: bool = True, stderr: bool = True):
    """Temporarily redirect OS-level file descriptors 1 (stdout) and/or 2 (stderr) to /dev/null.
    Silences low-level C library output (such as PortAudio AUHAL DBUG printf to stdout
    and CoreAudio stderr warnings) from polluting the terminal or IDE stream.
    """
    saved_stdout = None
    saved_stderr = None
    try:
        if stdout:
            sys.stdout.flush()
            stdout_fd = sys.stdout.fileno()
            saved_stdout = os.dup(stdout_fd)
            devnull_out = os.open(os.devnull, os.O_WRONLY)
            os.dup2(devnull_out, stdout_fd)
            os.close(devnull_out)
        if stderr:
            sys.stderr.flush()
            stderr_fd = sys.stderr.fileno()
            saved_stderr = os.dup(stderr_fd)
            devnull_err = os.open(os.devnull, os.O_WRONLY)
            os.dup2(devnull_err, stderr_fd)
            os.close(devnull_err)
    except Exception:
        pass

    try:
        yield
    finally:
        if saved_stdout is not None:
            try:
                sys.stdout.flush()
                os.dup2(saved_stdout, sys.stdout.fileno())
                os.close(saved_stdout)
            except Exception:
                pass
        if saved_stderr is not None:
            try:
                sys.stderr.flush()
                os.dup2(saved_stderr, sys.stderr.fileno())
                os.close(saved_stderr)
            except Exception:
                pass

def silence_stderr():
    """Backwards-compatible wrapper redirecting both C stdout and stderr to silence PortAudio C logging."""
    return silence_c_output(stdout=True, stderr=True)

_coreaudio = None
try:
    _coreaudio_path = ctypes.util.find_library('CoreAudio')
    if _coreaudio_path:
        _coreaudio = ctypes.cdll.LoadLibrary(_coreaudio_path)
except Exception:
    pass

class AudioObjectPropertyAddress(ctypes.Structure):
    _fields_ = [
        ('mSelector', ctypes.c_uint32),
        ('mScope', ctypes.c_uint32),
        ('mElement', ctypes.c_uint32),
    ]

def get_coreaudio_default_input_name() -> str | None:
    """Query macOS CoreAudio directly in <0.1ms for the real-time default input device name."""
    if not _coreaudio:
        return None
    try:
        # kAudioHardwarePropertyDefaultInputDevice = 'dIn ' (0x64496e20)
        addr = AudioObjectPropertyAddress(
            int.from_bytes(b'dIn ', 'big'),
            int.from_bytes(b'glob', 'big'),
            0
        )
        dev_id = ctypes.c_uint32()
        sz = ctypes.c_uint32(ctypes.sizeof(dev_id))
        err = _coreaudio.AudioObjectGetPropertyData(
            1,  # kAudioObjectSystemObject
            ctypes.byref(addr),
            0,
            None,
            ctypes.byref(sz),
            ctypes.byref(dev_id)
        )
        if err != 0 or dev_id.value == 0:
            return None

        # kAudioObjectPropertyName = 'name' (0x6e616d65)
        buf = ctypes.create_string_buffer(256)
        sz = ctypes.c_uint32(256)
        name_addr = AudioObjectPropertyAddress(
            int.from_bytes(b'name', 'big'),
            int.from_bytes(b'glob', 'big'),
            0
        )
        err = _coreaudio.AudioObjectGetPropertyData(
            dev_id.value,
            ctypes.byref(name_addr),
            0,
            None,
            ctypes.byref(sz),
            buf
        )
        if err == 0:
            return buf.value.decode('utf-8', errors='ignore')
    except Exception:
        pass
    return None

def get_coreaudio_device_count() -> int | None:
    """Query total audio device count in CoreAudio directly in <0.1ms."""
    if not _coreaudio:
        return None
    try:
        # kAudioHardwarePropertyDevices = 'dev#'
        addr = AudioObjectPropertyAddress(
            int.from_bytes(b'dev#', 'big'),
            int.from_bytes(b'glob', 'big'),
            0
        )
        sz = ctypes.c_uint32()
        err = _coreaudio.AudioObjectGetPropertyDataSize(
            1,
            ctypes.byref(addr),
            0,
            None,
            ctypes.byref(sz)
        )
        if err == 0:
            return sz.value // ctypes.sizeof(ctypes.c_uint32)
    except Exception:
        pass
    return None


class AudioRecorder:
    _is_any_recording: bool = False
    _last_devices_signature: tuple | None = None
    _last_ca_default: str | None = None
    _last_ca_count: int | None = None
    _sd_lock = threading.RLock()
    _teardown_lock = threading.Lock()
    _active_teardowns: int = 0
    _cached_devices: dict = {"devices": [], "default_name": "Unknown", "default_id": None}

    def __init__(self, sample_rate: int = 16000, channels: int = 1, device: int | str | None = None):
        self.sample_rate = sample_rate
        self.active_sample_rate = sample_rate
        self.channels = channels
        self.device = device
        self.active_device_id = None
        self.recording = False
        self.audio_chunks: list[np.ndarray] = []
        self.stream: sd.InputStream | None = None
        self.start_time: float = 0
        self.level_callback = None  # Called with (float) audio level 0..1
        self._first_audio_event = threading.Event()
        self._idle_timer: threading.Timer | None = None

    def set_device(self, device: int | str | None) -> None:
        """Update selected input device."""
        if device != self.device:
            self.close()
            self.device = device
            print(f"[Scriber] Audio input device set to: {device if device is not None else 'System Default'}")

    @staticmethod
    def _teardown_stream_async(stream_obj) -> None:
        """Teardown a PortAudio stream safely in a detached daemon thread without blocking caller or holding locks.
        Prevents PortAudio FinishStoppingStream vs CoreAudio com.apple.audio.IOThread.client mutual mutex deadlock.
        """
        if not stream_obj:
            return

        with AudioRecorder._teardown_lock:
            AudioRecorder._active_teardowns += 1

        def _worker():
            try:
                try:
                    if getattr(stream_obj, "active", False):
                        stream_obj.stop()
                except Exception:
                    pass
                try:
                    stream_obj.abort()
                except Exception:
                    pass
                try:
                    stream_obj.close()
                except Exception:
                    pass
            finally:
                with AudioRecorder._teardown_lock:
                    AudioRecorder._active_teardowns = max(0, AudioRecorder._active_teardowns - 1)

        threading.Thread(target=_worker, daemon=True).start()

    def close(self) -> None:
        """Cleanly close any active or warm standby stream (called on device switch or shutdown).
        State fields are cleared immediately under lock; stream teardown runs detached in a daemon thread.
        """
        old_stream = None
        with self._sd_lock:
            if self._idle_timer:
                self._idle_timer.cancel()
                self._idle_timer = None
            if self.stream:
                old_stream = self.stream
                self.stream = None
            self.active_device_id = None
            self.recording = False
            AudioRecorder._is_any_recording = False

        if old_stream:
            AudioRecorder._teardown_stream_async(old_stream)

    @classmethod
    def refresh_devices(cls) -> None:
        """Force PortAudio to re-enumerate CoreAudio devices so newly connected Bluetooth/USB devices appear.
        Skips Pa_Terminate if a recording or async stream teardown is active (prevents CoreAudio HAL deadlock).
        """
        if cls._is_any_recording or cls._active_teardowns > 0:
            return
        if not cls._sd_lock.acquire(timeout=0.8):
            return
        try:
            with silence_stderr():
                try:
                    sd._terminate()
                    sd._initialize()
                except Exception as e:
                    print(f"[Scriber] Could not refresh sounddevice: {e}")
        finally:
            cls._sd_lock.release()

    @classmethod
    def get_cached_input_devices(cls) -> dict:
        """Return the last successfully enumerated device dict without acquiring PortAudio locks."""
        return cls._cached_devices

    @classmethod
    def get_input_devices(cls, force_refresh: bool = False) -> dict:
        """Return dict with available devices and currently active system default device info."""
        if force_refresh and not cls._is_any_recording and cls._active_teardowns == 0:
            cls.refresh_devices()

        if not cls._sd_lock.acquire(timeout=0.8):
            return cls._cached_devices
        try:
            devices = []
            default_name = "Unknown"
            default_idx = None
            with silence_stderr():
                try:
                    default_info = sd.query_devices(kind="input")
                    default_name = default_info.get("name", "Unknown")
                    default_idx = default_info.get("index", None)
                except Exception as e:
                    print(f"[Scriber] Could not query default input device: {e}")

                try:
                    raw_devices = sd.query_devices()
                    for idx, dev in enumerate(raw_devices):
                        if dev.get("max_input_channels", 0) > 0:
                            devices.append({
                                "id": idx,
                                "name": dev["name"],
                                "channels": dev["max_input_channels"],
                                "default_samplerate": int(dev.get("default_samplerate", 16000)),
                                "is_default": (idx == default_idx),
                            })
                except Exception as e:
                    print(f"[Scriber] Error querying input devices: {e}")

            result = {
                "devices": devices,
                "default_name": default_name,
                "default_id": default_idx,
            }
            if devices or default_name != "Unknown":
                cls._cached_devices = result
            return result
        finally:
            cls._sd_lock.release()

    @classmethod
    def check_for_device_changes(cls) -> tuple[bool, dict]:
        """Check if devices or default input changed via native CoreAudio in <0.1ms.
        If CoreAudio default input device or device count changed, forces PortAudio re-enumeration.
        Returns (has_changed, current_devices_dict).
        """
        if cls._is_any_recording:
            return False, {}

        ca_default = get_coreaudio_default_input_name()
        ca_count = get_coreaudio_device_count()

        # Initial baseline capture on first poll
        if cls._last_ca_default is None and cls._last_ca_count is None:
            cls._last_ca_default = ca_default
            cls._last_ca_count = ca_count
            info = cls.get_input_devices(force_refresh=False)
            cls._last_devices_signature = (info.get("default_name"), tuple(d["name"] for d in info.get("devices", [])))
            return False, info

        needs_refresh = False
        if ca_default is not None and ca_default != cls._last_ca_default:
            needs_refresh = True
        if ca_count is not None and ca_count != cls._last_ca_count:
            needs_refresh = True

        if needs_refresh:
            cls._last_ca_default = ca_default
            cls._last_ca_count = ca_count
            info = cls.get_input_devices(force_refresh=True)
            cls._last_devices_signature = (info.get("default_name"), tuple(d["name"] for d in info.get("devices", [])))
            return True, info

        # If CoreAudio is unavailable (None), fallback to PortAudio signature comparison
        if ca_default is None and ca_count is None:
            info = cls.get_input_devices(force_refresh=False)
            sig = (info.get("default_name"), tuple(d["name"] for d in info.get("devices", [])))
            if sig != cls._last_devices_signature:
                cls._last_devices_signature = sig
                return True, info
            return False, info

        # Devices and default input did not change: Zero PortAudio queries needed!
        return False, {}

    def start(self) -> bool:
        """Start recording from the microphone. Returns True on success, False on failure."""
        if self.recording:
            return True

        if not self._sd_lock.acquire(timeout=1.5):
            print("[Scriber] ⚠️ Audio device lock busy, skipping start.")
            return False
        try:
            # Cancel standby idle timer if running
            if self._idle_timer:
                self._idle_timer.cancel()
                self._idle_timer = None

            # Dynamically resolve target device
            target_device = self.device
            device_label = "System Default"
            dev_sr = None

            with silence_c_output():
                if target_device is None or target_device == "default":
                    # Ensure PortAudio matches CoreAudio's native real-time default input before opening stream
                    ca_default = get_coreaudio_default_input_name()
                    try:
                        def_info = sd.query_devices(kind="input")
                        if ca_default and def_info.get("name") != ca_default:
                            AudioRecorder.refresh_devices()
                            def_info = sd.query_devices(kind="input")
                        target_device = def_info.get("index", None)
                        device_label = f"System Default ({def_info.get('name', 'Unknown')})"
                        dev_sr = int(def_info.get("default_samplerate", 16000))
                    except Exception as e:
                        print(f"[Scriber] Warning: could not query real-time default input: {e}")
                        target_device = None
                else:
                    try:
                        info = sd.query_devices(target_device, kind="input")
                        device_label = info.get("name", str(target_device))
                        dev_sr = int(info.get("default_samplerate", 16000))
                        target_device = info.get("index", target_device)
                    except Exception:
                        # Retry once with PortAudio refresh in case device (e.g. AirPods/Bluetooth) just connected
                        try:
                            AudioRecorder.refresh_devices()
                            info = sd.query_devices(target_device, kind="input")
                            device_label = info.get("name", str(target_device))
                            dev_sr = int(info.get("default_samplerate", 16000))
                            target_device = info.get("index", target_device)
                        except Exception as e:
                            print(f"[Scriber] Warning: specified device '{target_device}' not found ({e}), falling back to System Default")
                            try:
                                def_info = sd.query_devices(kind="input")
                                target_device = def_info.get("index", None)
                                device_label = f"System Default ({def_info.get('name', 'Unknown')})"
                                dev_sr = int(def_info.get("default_samplerate", 16000))
                            except Exception:
                                target_device = None

            # ⚡ 1. Safely check if an active warm standby stream already exists on this exact device
            is_warm_active = False
            stale_stream = None
            if self.stream is not None:
                try:
                    is_warm_active = bool(self.stream.active)
                except Exception as e:
                    # Stream pointer was invalidated by CoreAudio (e.g. Bluetooth connection/disconnection or sleep/wake)
                    print(f"[Scriber] ⚠️ Warm stream invalidated by audio device change ({e}), discarding.")
                    is_warm_active = False
                    stale_stream = self.stream
                    self.stream = None
                    self.active_device_id = None

            if is_warm_active and self.active_device_id == target_device:
                self.audio_chunks = []
                self.start_time = time.time()
                self.recording = True
                AudioRecorder._is_any_recording = True
                print(f"[Scriber] ⚡ Reusing warm audio stream on: '{device_label}' (0ms startup latency)")
                return True

            # If an old stream is active on a different device or closed, teardown asynchronously
            if self.stream:
                stale_stream = self.stream
                self.stream = None
                self.active_device_id = None

            if stale_stream:
                AudioRecorder._teardown_stream_async(stale_stream)

            self.audio_chunks = []
            self.start_time = time.time()
            self.active_sample_rate = self.sample_rate
            self._first_audio_event.clear()

            print(f"[Scriber] 🎙️ Opening microphone stream on: '{device_label}' (device_id={target_device})")

            # Open at hardware native rate (dev_sr) first to avoid macOS CoreAudio AUHAL sample-rate
            # converter AudioUnitGetProperty calls inside IOWorkLoop (prevents ABBA teardown deadlock).
            # _process_audio() cleanly resamples to 16 kHz via scipy.signal.resample_poly.
            opened = False
            candidates = []
            if dev_sr:
                candidates.append(dev_sr)
            if self.sample_rate not in candidates:
                candidates.append(self.sample_rate)
            for fallback_sr in (48000, 44100):
                if fallback_sr not in candidates:
                    candidates.append(fallback_sr)

            with silence_c_output():
                for sr in candidates:
                    try:
                        self.stream = sd.InputStream(
                            device=target_device,
                            samplerate=sr,
                            channels=self.channels,
                            dtype="float32",
                            callback=self._audio_callback,
                            blocksize=1024,
                        )
                        self.recording = True
                        AudioRecorder._is_any_recording = True
                        self.stream.start()
                        self.active_sample_rate = sr
                        self.active_device_id = target_device
                        opened = True
                        break
                    except Exception:
                        self.stream = None
                        self.active_device_id = None
                        self.recording = False
                        AudioRecorder._is_any_recording = False
                        continue

            # If opening failed, force PortAudio to re-enumerate devices and try one more time
            # This handles Bluetooth SCO devices (Bose, AirPods, etc.) that just finished connecting
            if not opened:
                AudioRecorder.refresh_devices()
                with silence_c_output():
                    for sr in candidates:
                        try:
                            self.stream = sd.InputStream(
                                device=target_device,
                                samplerate=sr,
                                channels=self.channels,
                                dtype="float32",
                                callback=self._audio_callback,
                                blocksize=1024,
                            )
                            self.recording = True
                            AudioRecorder._is_any_recording = True
                            self.stream.start()
                            self.active_sample_rate = sr
                            self.active_device_id = target_device
                            opened = True
                            break
                        except Exception:
                            self.stream = None
                            self.active_device_id = None
                            self.recording = False
                            AudioRecorder._is_any_recording = False
                            continue

            if not opened:
                print(f"[Scriber] ❌ Failed to open microphone stream on device '{device_label}'. Please verify microphone permissions in macOS System Settings → Privacy & Security → Microphone.")
                self.recording = False
                AudioRecorder._is_any_recording = False
                return False
        finally:
            self._sd_lock.release()

        # 🛡️ 2. Acoustic Hardware Synchronization (performed outside lock to prevent blocking event loop):
        # External Bluetooth devices (AirPods, Bose, etc.) negotiate SCO audio links over 500-900ms.
        # Wait until CoreAudio delivers the first non-zero audio chunk before confirming start,
        # ensuring UI state and start chime align with physical audio capture.
        # Any audio frames arriving during this synchronization are safely accumulated in self.audio_chunks!
        self._first_audio_event.wait(timeout=0.85)

        self.start_time = time.time()
        return True

    def stop(self) -> tuple[np.ndarray | None, float, str | None]:
        """Stop recording. Returns (audio_np, duration_seconds, filepath)."""
        if not self.recording and not self.stream:
            return None, 0.0, None

        self.recording = False
        AudioRecorder._is_any_recording = False
        duration = time.time() - self.start_time if self.start_time else 0

        # Keep stream in warm standby for 25 seconds of inactivity before closing.
        # This allows rapid follow-up dictations with 0ms latency while allowing
        # Bluetooth headphones to return to high-quality A2DP stereo playback afterwards.
        acquired = self._sd_lock.acquire(timeout=0.5)
        if acquired:
            try:
                if self._idle_timer:
                    self._idle_timer.cancel()

                def _standby_timeout():
                    to_close = None
                    if self._sd_lock.acquire(timeout=0.5):
                        try:
                            if not self.recording and self.stream:
                                to_close = self.stream
                                self.stream = None
                                self.active_device_id = None
                        finally:
                            self._sd_lock.release()
                    if to_close:
                        AudioRecorder._teardown_stream_async(to_close)

                self._idle_timer = threading.Timer(25.0, _standby_timeout)
                self._idle_timer.daemon = True
                self._idle_timer.start()
            finally:
                self._sd_lock.release()

        audio_np, filepath = self._process_audio()
        return audio_np, duration, filepath

    def get_duration(self) -> float:
        """Get current recording duration in seconds."""
        if self.recording and self.start_time:
            return time.time() - self.start_time
        return 0.0

    def _audio_callback(self, indata, frames, time_info, status):
        """Called by sounddevice for each audio block."""
        if status:
            print(f"[Scriber] ⚠️ PortAudio stream status: {status}")

        # Detect active acoustic data from hardware to unblock cold-start synchronization
        max_val = float(np.max(np.abs(indata)))
        if max_val > 1e-5:
            self._first_audio_event.set()

        if not self.recording:
            return

        self.audio_chunks.append(indata.copy())

        # Report audio level to the UI
        if self.level_callback:
            rms = float(np.sqrt(np.mean(indata ** 2)))
            # Normalize to 0..1 range (amplify since speech is usually quiet)
            level = min(rms * 8.0, 1.0)
            self.level_callback(level)

    def _process_audio(self) -> tuple[np.ndarray | None, str | None]:
        """Concatenate recorded chunks, resample to 16kHz, filter, normalize, and asynchronously persist WAV."""
        if not self.audio_chunks:
            return None, None

        audio = np.concatenate(self.audio_chunks, axis=0).flatten()
        self.audio_chunks = []

        # 1. Resample to 16 kHz with anti-aliasing filter
        if self.active_sample_rate != self.sample_rate and len(audio) > 0:
            try:
                from math import gcd
                from scipy import signal
                orig_sr = int(round(self.active_sample_rate))
                targ_sr = int(round(self.sample_rate))
                g = gcd(targ_sr, orig_sr)
                up = targ_sr // g
                down = orig_sr // g
                audio = signal.resample_poly(audio, up, down).astype(np.float32)
            except Exception as e:
                target_len = int(round(len(audio) * self.sample_rate / self.active_sample_rate))
                audio = np.interp(
                    np.linspace(0, len(audio), target_len, endpoint=False),
                    np.arange(len(audio)),
                    audio,
                ).astype(np.float32)

        # 2. Trim initial and trailing digital zero padding (from Bluetooth squelch / noise-gate drops / disconnected links)
        # Uses 1e-4 threshold to specifically target dead digital zeros without cutting off human speech, pauses, or room ambience.
        # Retain generous 120ms pre-roll and 250ms post-roll so speech boundaries are never clipped.
        nonzero_indices = np.where(np.abs(audio) > 1e-4)[0]
        if len(nonzero_indices) > 0:
            if nonzero_indices[0] > 0:
                pre_roll_samples = int(0.12 * self.sample_rate)  # 120ms pre-roll
                trim_start = max(0, nonzero_indices[0] - pre_roll_samples)
                if trim_start > 0:
                    audio = audio[trim_start:]
                    nonzero_indices = np.where(np.abs(audio) > 1e-4)[0]

            if len(nonzero_indices) > 0 and nonzero_indices[-1] < len(audio) - 1:
                post_roll_samples = int(0.25 * self.sample_rate)  # 250ms post-roll
                trim_end = min(len(audio), nonzero_indices[-1] + post_roll_samples + 1)
                if trim_end < len(audio):
                    audio = audio[:trim_end]

        # 2. DC Offset Removal (zero-center the waveform)
        audio = audio - np.mean(audio)

        # 3. High-Pass Filter (> 95 Hz) to eliminate fan hum, wind turbulence buffeting, and low-frequency rumble
        try:
            from scipy import signal
            sos = signal.butter(4, 95, "hp", fs=self.sample_rate, output="sos")
            audio = signal.sosfilt(sos, audio).astype(np.float32)
        except Exception as e:
            print(f"[Scriber] High-pass filter warning: {e}")

        # 4. Smart Peak Gain Normalization
        # Automatically boosts quiet microphones (like Bluetooth open-earbuds) to Whisper's ideal sweet spot
        max_val = float(np.max(np.abs(audio)))
        if max_val > 1e-4:
            target_peak = 0.85  # ~ -1.4 dBFS
            gain = min(target_peak / max_val, 12.0)  # Max +21.5 dB boost to prevent noise amplification
            audio = audio * gain
            print(f"[Scriber] 🎚️ Audio cleaned & normalized (peak: {max_val:.3f} → {np.max(np.abs(audio)):.3f}, gain: {gain:.2f}x)")

        filepath = APP_DIR / "last_recording.wav"

        # 5. Non-blocking asynchronous WAV save in a background daemon thread
        def _save_wav_async(audio_data: np.ndarray, path, channels: int, rate: int):
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                audio_int16 = (np.clip(audio_data, -1.0, 1.0) * 32767).astype(np.int16)
                with wave.open(str(path), "w") as wf:
                    wf.setnchannels(channels)
                    wf.setsampwidth(2)  # 16-bit
                    wf.setframerate(rate)
                    wf.writeframes(audio_int16.tobytes())
            except Exception as ex:
                print(f"[Scriber] Async WAV save error: {ex}")

        threading.Thread(
            target=_save_wav_async,
            args=(audio.copy(), filepath, self.channels, self.sample_rate),
            daemon=True,
        ).start()

        return audio, str(filepath)
