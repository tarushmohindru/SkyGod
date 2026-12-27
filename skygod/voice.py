"""Hold-to-talk speech input. Speech becomes text on this computer, not in the cloud."""
import numpy as np

RATE = 16000
INVENTED = ("you", "thank you", "thanks for watching", "bye")   # Whisper hears these in noise


class Microphone:
    def __init__(self, model="base.en"):
        import sounddevice
        from faster_whisper import WhisperModel
        self.sounddevice = sounddevice
        self.model = WhisperModel(model, device="cpu", compute_type="int8")
        self.stream = None
        self.parts = []

    def start(self):
        self.parts = []
        self.stream = self.sounddevice.InputStream(
            samplerate=RATE, channels=1, dtype="float32",
            callback=lambda data, *_: self.parts.append(data[:, 0].copy()))
        self.stream.start()

    def finish(self):
        """Stop the recording and return the words. Slow: call it on a worker thread."""
        if not self.stream:
            return ""
        self.stream.stop()
        self.stream.close()
        self.stream = None
        audio = np.concatenate(self.parts) if self.parts else np.zeros(0, np.float32)
        if len(audio) < RATE * 0.3 or np.abs(audio).max() < 0.01:
            return ""  # too short or silent; Whisper invents words from silence
        segments, _ = self.model.transcribe(
            audio, beam_size=1, condition_on_previous_text=False)
        text = " ".join(s.text.strip() for s in segments).strip()
        return "" if text.lower().strip(" .!") in INVENTED else text
