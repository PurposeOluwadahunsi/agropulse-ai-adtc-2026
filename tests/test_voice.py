"""
Voice input and output with fake devices.

No microphone, speaker, Whisper model or speech engine is used, so these tests
prove how failures and clean-up are handled, not that speech is recognised.
"""

import sys
import threading
import time
import types

import pytest

from voice import stt, tts


# ── Speech to text ────────────────────────────────────────────────

@pytest.fixture
def ready(monkeypatch):
    monkeypatch.setattr(stt, "check_ready", lambda language: None)


@pytest.mark.parametrize("outcome, expected", [
    ("my birds are coughing",       ("my birds are coughing", None)),
    ("",                            ("", "No speech detected. Please try again.")),
    (RuntimeError("FFmpeg failed"), ("", "FFmpeg failed")),
    (ValueError("secret detail"),   ("", "Voice input failed. Please type your observations instead.")),
], ids=["success", "silence", "known error", "unexpected error"])
def test_recording_is_always_deleted(tmp_path, monkeypatch, ready, outcome, expected):
    wav, other = tmp_path / "rec.wav", tmp_path / "someone_elses.wav"
    wav.write_bytes(b"audio"); other.write_bytes(b"audio")

    def transcribe(path, language):
        assert wav.exists()
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr(stt, "record_audio", lambda seconds: str(wav))
    monkeypatch.setattr(stt, "transcribe", transcribe)
    assert stt.record_and_transcribe() == expected
    assert not wav.exists()
    assert other.exists()


@pytest.fixture
def microphone(monkeypatch, tmp_path):
    np = pytest.importorskip("numpy")
    device = {"name": "Mic", "max_input_channels": 1, "hostapi": 0, "default_samplerate": 16000}
    fake = types.SimpleNamespace(
        level=0.5,
        query_devices=lambda i=None: device if i is not None else [device],
        query_hostapis=lambda i: {"name": "ALSA"},
    )
    fake.rec = lambda frames, **k: np.full((frames, 1), fake.level, dtype="float32")
    monkeypatch.setitem(sys.modules, "sounddevice", fake)
    monkeypatch.setattr(stt.tempfile, "tempdir", str(tmp_path))
    return fake


def test_recording_is_private_and_valid(microphone, tmp_path):
    wavfile = pytest.importorskip("scipy.io.wavfile")
    path = stt.record_audio(1)
    rate, audio = wavfile.read(path)
    assert (rate, len(audio)) == (16000, 16000)
    if sys.platform != "win32":
        assert (tmp_path / path).stat().st_mode & 0o077 == 0


def test_no_file_is_left_when_saving_fails(microphone, tmp_path, monkeypatch):
    wavfile = pytest.importorskip("scipy.io.wavfile")

    def full(*args):
        raise OSError("disk full")
    monkeypatch.setattr(wavfile, "write", full)
    with pytest.raises(OSError):
        stt.record_audio(1)
    assert list(tmp_path.glob("*.wav")) == []


def test_silent_microphone_is_reported(microphone):
    pytest.importorskip("scipy")
    microphone.level = 0.0
    with pytest.raises(RuntimeError, match="No usable microphone"):
        stt.record_audio(1)


def _whisper(monkeypatch, tmp_path, downloaded):
    fake = types.SimpleNamespace(
        _MODELS={"base": "https://host/x/base.pt"},
        load_model=lambda *a, **k: types.SimpleNamespace(transcribe=lambda *a, **k: {"text": " hello "}))
    monkeypatch.setitem(sys.modules, "whisper", fake)
    monkeypatch.setitem(sys.modules, "sounddevice", types.SimpleNamespace())
    monkeypatch.setattr(stt, "MODELS_DIR", tmp_path)
    monkeypatch.setattr(stt, "WHISPER_MODEL_SIZE", "base")
    monkeypatch.setattr(stt, "_whisper_model", None)
    monkeypatch.setattr(stt.shutil, "which", lambda name: "/usr/bin/ffmpeg")
    if downloaded:
        (tmp_path / "base.pt").write_bytes(b"x")


def test_missing_model_is_reported_before_recording_and_not_downloaded(monkeypatch, tmp_path):
    _whisper(monkeypatch, tmp_path, downloaded=False)
    monkeypatch.setattr(stt, "record_audio", lambda s: pytest.fail("recorded without a model"))
    text, error = stt.record_and_transcribe()
    assert text == "" and "whisper.load_model" in error
    with pytest.raises(RuntimeError, match="has not been downloaded"):
        stt._get_model()


def test_ready_and_transcribe(monkeypatch, tmp_path):
    _whisper(monkeypatch, tmp_path, downloaded=True)
    assert stt.check_ready("en") is None
    wav = tmp_path / "a.wav"; wav.write_bytes(b"x")
    assert stt.transcribe(str(wav), "yo") == "hello"


def test_igbo_is_refused_before_recording(monkeypatch):
    monkeypatch.setattr(stt, "record_audio", lambda s: pytest.fail("recorded"))
    assert "does not support" in stt.record_and_transcribe(language="ig")[1]


def test_missing_ffmpeg_and_packages(monkeypatch, tmp_path):
    _whisper(monkeypatch, tmp_path, downloaded=True)
    monkeypatch.setitem(sys.modules, "sounddevice", None)
    assert "voice package is missing" in stt.check_ready()
    monkeypatch.setattr(stt.shutil, "which", lambda name: None)
    assert "FFmpeg" in stt.check_ready()


# ── Text to speech ────────────────────────────────────────────────

@pytest.fixture
def engine(monkeypatch):
    state = types.SimpleNamespace(active=0, most=0, spoken=[], created=0, fail=False)

    class Engine:
        def setProperty(self, *args): pass
        def say(self, text): self.text = text
        def runAndWait(self):
            state.active += 1
            state.most = max(state.most, state.active)
            time.sleep(0.02)
            state.active -= 1
            if state.fail:
                raise OSError("no speaker")
            state.spoken.append(self.text)

    def init():
        state.created += 1
        time.sleep(0.01)
        return Engine()

    monkeypatch.setitem(sys.modules, "pyttsx3", types.SimpleNamespace(init=init))
    monkeypatch.setattr(tts, "_engine", None)
    return state


def _finish():
    for thread in threading.enumerate():
        if thread is not threading.current_thread() and thread.daemon and "_run" in thread.name:
            thread.join(3)


def test_replies_never_overlap(engine):
    callers = [threading.Thread(target=tts.speak, args=(f"reply {i}",)) for i in range(6)]
    for t in callers: t.start()
    for t in callers: t.join(5)
    assert engine.most == 1
    assert engine.created == 1
    assert len(engine.spoken) == 6


def test_background_speech_failure_is_contained(engine):
    engine.fail = True
    assert tts.speak("hello", block=False) is None
    _finish()
    engine.fail = False
    assert tts.speak("again") is None
    assert engine.spoken == ["again"]


def test_missing_engine_is_a_message(monkeypatch):
    monkeypatch.setitem(sys.modules, "pyttsx3", None)
    monkeypatch.setattr(tts, "_engine", None)
    assert "not installed" in tts.speak("hello")
    assert not tts.is_available()


def test_nothing_to_say(engine):
    assert tts.speak("  ") == "No text to speak."
