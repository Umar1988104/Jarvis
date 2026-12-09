"""
Jarvis voice.
  OUTPUT: natural neural voices via edge-tts (free) - British English + Hindi,
          played with Windows' built-in MCI player (no extra packages).
          Falls back to the offline pyttsx3 voice if edge-tts fails.
  INPUT : Groq Whisper (free tier) - understands Hindi, English and Hinglish in one pass.
          Falls back to Google's free recogniser if Groq is unavailable.
"""
import asyncio
import ctypes
import os
import re
import sys
import tempfile
import time
import uuid

import requests
import speech_recognition as sr

try:
    import edge_tts
except ImportError:
    edge_tts = None

NAME = "Jarvis"

# ---------------- VOICE SETTINGS ----------------
VOICE_EN = "en-GB-RyanNeural"      # British male, very Jarvis. Other options: en-IN-PrabhatNeural, en-US-GuyNeural
VOICE_HI = "hi-IN-MadhurNeural"    # Hindi male. Female option: hi-IN-SwaraNeural
TTS_RATE = "+5%"                   # speaking speed, e.g. "+0%", "+15%", "-10%"

STT_MODEL = "whisper-large-v3-turbo"   # more accurate but slower: "whisper-large-v3"
STT_LANGUAGE = None                    # None = auto-detect. Force with "en" or "hi" if it guesses wrong.
STT_URL = "https://api.groq.com/openai/v1/audio/transcriptions"
STT_PROMPT = ("Jarvis. Voice commands to a laptop assistant in English, Hindi or Hinglish: "
              "Jarvis, YouTube kholo. Pehla video chalao. Chrome open karo. Volume kam karo. "
              "Play the first video. Open YouTube.")
# Things Whisper invents when it hears silence/noise
HALLUCINATIONS = {"thank you", "thanks for watching", "thanks", "you", "bye", "uh", "um", "hmm"}


# ---------------- OUTPUT ----------------
_edge_fail_count = 0
_edge_disabled_until = 0.0
_fallback_engine = None


def is_hindi(text):
    dev = len(re.findall(r"[\u0900-\u097F]", text))
    letters = len(re.findall(r"[A-Za-z\u0900-\u097F]", text))
    return letters > 0 and dev / letters > 0.3


def pick_voice(text):
    return VOICE_HI if is_hindi(text) else VOICE_EN


async def _synth(text, voice, path):
    await edge_tts.Communicate(text, voice, rate=TTS_RATE).save(path)


def _play_mp3(path):
    winmm = ctypes.windll.winmm
    alias = "jarvis_voice"
    winmm.mciSendStringW(f"close {alias}", None, 0, 0)
    if winmm.mciSendStringW(f'open "{path}" type mpegvideo alias {alias}', None, 0, 0) != 0:
        raise RuntimeError("Windows could not open the audio file")
    try:
        winmm.mciSendStringW(f"play {alias} wait", None, 0, 0)
    finally:
        winmm.mciSendStringW(f"close {alias}", None, 0, 0)


def _offline_speak(text):
    global _fallback_engine
    try:
        import pyttsx3
        if _fallback_engine is None:
            _fallback_engine = pyttsx3.init()
            _fallback_engine.setProperty("rate", 175)
        _fallback_engine.say(text)
        _fallback_engine.runAndWait()
    except Exception as e:
        print("[tts] offline voice failed:", e)


def speak(text):
    global _edge_fail_count, _edge_disabled_until
    text = (text or "").strip()
    if not text:
        return
    print(f"{NAME}: {text}")
    if edge_tts and sys.platform == "win32" and time.time() >= _edge_disabled_until:
        path = os.path.join(tempfile.gettempdir(), f"jarvis_{uuid.uuid4().hex}.mp3")
        try:
            asyncio.run(_synth(text, pick_voice(text), path))
            _play_mp3(path)
            _edge_fail_count = 0
            return
        except Exception as e:
            _edge_fail_count += 1
            print("[tts] edge-tts failed, using offline voice:", str(e)[:150])
            if _edge_fail_count >= 2:           # probably offline: stop trying for a minute
                _edge_disabled_until = time.time() + 60
        finally:
            try:
                os.remove(path)
            except OSError:
                pass
    _offline_speak(text)


# ---------------- INPUT ----------------
recognizer = sr.Recognizer()
recognizer.dynamic_energy_threshold = True
recognizer.pause_threshold = 1.0        # allows a short pause mid-sentence
recognizer.non_speaking_duration = 0.6


def calibrate():
    with sr.Microphone() as source:
        print("Calibrating for background noise (stay quiet for a second)...")
        recognizer.adjust_for_ambient_noise(source, duration=1.5)


def _transcribe_groq(audio):
    """Returns text, '' (heard nothing useful) or None (service unavailable)."""
    key = os.environ.get("GROQ_API_KEY", "").strip()
    if not key:
        return None
    wav = audio.get_wav_data(convert_rate=16000, convert_width=2)
    data = {"model": STT_MODEL, "response_format": "verbose_json", "temperature": "0", "prompt": STT_PROMPT}
    if STT_LANGUAGE:
        data["language"] = STT_LANGUAGE
    try:
        r = requests.post(STT_URL, headers={"Authorization": f"Bearer {key}"},
                          files={"file": ("speech.wav", wav, "audio/wav")}, data=data, timeout=20)
    except requests.RequestException:
        return None
    if r.status_code != 200:
        print("[stt] Groq error", r.status_code, r.text[:150])
        return None
    j = r.json()
    text = (j.get("text") or "").strip()
    segs = j.get("segments") or []
    if segs and sum(s.get("no_speech_prob", 0) for s in segs) / len(segs) > 0.6:
        return ""
    if text.lower().strip(" .!?,") in HALLUCINATIONS:
        return ""
    return text


def _transcribe_google(audio):
    try:
        return recognizer.recognize_google(audio, language="en-IN")
    except sr.UnknownValueError:
        return ""
    except sr.RequestError:
        print("[stt] Google recogniser unreachable")
        return ""


def listen():
    with sr.Microphone() as source:
        print("Listening...")
        try:
            audio = recognizer.listen(source, timeout=8, phrase_time_limit=15)
        except sr.WaitTimeoutError:
            return ""
    seconds = len(audio.frame_data) / (audio.sample_rate * audio.sample_width)
    if seconds < 0.5:
        return ""
    text = _transcribe_groq(audio)
    if text is None:
        text = _transcribe_google(audio)
    return text.strip().lower()
