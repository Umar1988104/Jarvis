"""
JARVIS - Phase 1 + 2 (v1.1)
Free stack: SpeechRecognition (Google free web STT) + pyttsx3 (offline TTS).

v1.1 changes:
- Wake word is OFF by default (REQUIRE_WAKE_WORD = False) so it just works.
- Fuzzy wake-word matching (catches "javed", "javis", "travis", ...).
- Once woken, Jarvis stays awake for AWAKE_SECONDS (no need to repeat the name).
- Skills match even with filler words ("can you open youtube", "please play ...").
- More apps added (telegram, whatsapp, spotify, word, excel, ...).
- Prints why a sentence was ignored.
"""
import datetime
import difflib
import os
import random
import re
import subprocess
import time
import urllib.parse
import webbrowser

import psutil
import pyttsx3
import speech_recognition as sr

# ---------------- CONFIG ----------------
NAME = "Jarvis"
USER = "Umar"
REQUIRE_WAKE_WORD = False         # True = only react after you say "Jarvis"
AWAKE_SECONDS = 30                # after wake word, stay awake this long
NOTES_FILE = "jarvis_notes.txt"
SPEECH_LANG = "en-IN"             # use "en-US" if recognition feels off

# Things Google often hears instead of "jarvis"
WAKE_VARIANTS = {
    "jarvis", "javed", "javis", "jarves", "jarwis", "jarvish", "jarvi",
    "travis", "jarvin", "jarvas", "jarvice", "jarvic",
}

APPS = {
    "chrome": "start chrome",
    "notepad": "start notepad",
    "calculator": "start calc",
    "command prompt": "start cmd",
    "cmd": "start cmd",
    "file explorer": "start explorer",
    "explorer": "start explorer",
    "paint": "start mspaint",
    "settings": "start ms-settings:",
    "task manager": "start taskmgr",
    "camera": "start microsoft.windows.camera:",
    "telegram": "start tg:",
    "whatsapp": "start whatsapp:",
    "spotify": "start spotify:",
    "word": "start winword",
    "excel": "start excel",
    "powerpoint": "start powerpnt",
    "vs code": "code",
    "visual studio code": "code",
    "code": "code",
}
SITES = {
    "youtube": "https://www.youtube.com",
    "google": "https://www.google.com",
    "github": "https://github.com",
    "gmail": "https://mail.google.com",
    "linkedin": "https://www.linkedin.com",
    "claude": "https://claude.ai",
    "whatsapp web": "https://web.whatsapp.com",
}
JOKES = [
    "Why do programmers prefer dark mode? Because light attracts bugs.",
    "I would tell you a UDP joke, but you might not get it.",
    "There are 10 kinds of people: those who understand binary and those who don't.",
    "A SQL query walks into a bar, walks up to two tables and asks: can I join you?",
]

# ---------------- VOICE OUTPUT ----------------
engine = pyttsx3.init()
engine.setProperty("rate", 175)
for v in engine.getProperty("voices"):
    if "david" in v.name.lower():  # deeper male Windows voice, if installed
        engine.setProperty("voice", v.id)
        break


def speak(text):
    print(f"{NAME}: {text}")
    engine.say(text)
    engine.runAndWait()


# ---------------- VOICE INPUT ----------------
recognizer = sr.Recognizer()
recognizer.dynamic_energy_threshold = True
recognizer.pause_threshold = 0.8


def calibrate():
    with sr.Microphone() as source:
        print("Calibrating for background noise (stay quiet for a second)...")
        recognizer.adjust_for_ambient_noise(source, duration=1)


def listen():
    with sr.Microphone() as source:
        print("Listening...")
        try:
            audio = recognizer.listen(source, timeout=8, phrase_time_limit=12)
        except sr.WaitTimeoutError:
            return ""
    try:
        return recognizer.recognize_google(audio, language=SPEECH_LANG).lower()
    except sr.UnknownValueError:
        return ""
    except sr.RequestError:
        speak("I can't reach the speech service. Please check your internet.")
        return ""


# ---------------- SKILLS ----------------
def greeting():
    h = datetime.datetime.now().hour
    return "Good morning" if h < 12 else "Good afternoon" if h < 17 else "Good evening"


def skill_time(cmd):
    speak("It's " + datetime.datetime.now().strftime("%I:%M %p").lstrip("0"))


def skill_date(cmd):
    speak("Today is " + datetime.datetime.now().strftime("%A, %d %B %Y"))


def skill_play(cmd):
    m = re.search(r"\bplay (.+?)(?: on youtube)?$", cmd)
    query = m.group(1) if m else cmd
    speak(f"Searching YouTube for {query}")
    webbrowser.open("https://www.youtube.com/results?search_query=" + urllib.parse.quote(query))


def skill_open(cmd):
    m = re.search(r"\b(?:open|launch)\s+(.+)", cmd)
    target = (m.group(1) if m else cmd).strip(" .")
    target = re.sub(r"^(the|my)\s+", "", target)
    if target in APPS:
        speak(f"Opening {target}")
        os.system(APPS[target])
    elif target in SITES:
        speak(f"Opening {target}")
        webbrowser.open(SITES[target])
    else:
        speak(f"I don't know how to open {target} yet.")


def skill_search(cmd):
    m = re.search(r"\b(?:search|google|look up)(?: for)? (.+)", cmd)
    query = m.group(1) if m else cmd
    speak(f"Searching Google for {query}")
    webbrowser.open("https://www.google.com/search?q=" + urllib.parse.quote(query))


def skill_note(cmd):
    m = re.search(r"(?:take a note|note down|note|remember)(?: that)? (.+)", cmd)
    if not m:
        speak("What should I note down?")
        return
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    with open(NOTES_FILE, "a", encoding="utf-8") as f:
        f.write(f"[{stamp}] {m.group(1)}\n")
    speak("Noted.")


def skill_read_notes(cmd):
    if not os.path.exists(NOTES_FILE):
        speak("You have no notes yet.")
        return
    with open(NOTES_FILE, encoding="utf-8") as f:
        lines = f.read().strip().splitlines()[-5:]
    if not lines:
        speak("You have no notes yet.")
        return
    speak("Your latest notes are. " + ". ".join(re.sub(r"^\[.*?\]\s*", "", l) for l in lines))


def _press_key(code, times=5):
    script = f"$w=New-Object -ComObject WScript.Shell; 1..{times} | ForEach-Object {{ $w.SendKeys([char]{code}) }}"
    subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True)


def skill_volume(cmd):
    if "up" in cmd or "increase" in cmd:
        _press_key(175)
        speak("Volume up.")
    elif "down" in cmd or "decrease" in cmd or "lower" in cmd:
        _press_key(174)
        speak("Volume down.")
    else:
        _press_key(173, 1)
        speak("Toggled mute.")


def skill_status(cmd):
    cpu = psutil.cpu_percent(interval=1)
    ram = psutil.virtual_memory().percent
    msg = f"CPU is at {cpu:.0f} percent and memory is at {ram:.0f} percent."
    batt = psutil.sensors_battery()
    if batt:
        msg += f" Battery is at {batt.percent:.0f} percent" + (", charging." if batt.power_plugged else ".")
    speak(msg)


def skill_joke(cmd):
    speak(random.choice(JOKES))


def skill_intro(cmd):
    speak(f"I am {NAME}, your personal assistant, built by {USER}. I am still learning.")


def skill_hello(cmd):
    speak(f"Hello {USER}. How can I help?")


# (regex pattern, function) - checked in order, first match wins
SKILLS = [
    (r"\b(what'?s the time|what time|current time|time now|tell me the time)\b", skill_time),
    (r"\b(date|what day|today'?s day)\b", skill_date),
    (r"\bplay\b", skill_play),
    (r"\b(open|launch)\b", skill_open),
    (r"\b(read|show) (my )?notes\b", skill_read_notes),
    (r"\b(take a note|note down|remember)\b|^note\b", skill_note),
    (r"\b(search|google|look up)\b", skill_search),
    (r"\b(volume|mute|unmute)\b", skill_volume),
    (r"\b(system status|battery|cpu|ram|how is my (pc|laptop|system))\b", skill_status),
    (r"\bjoke\b", skill_joke),
    (r"\b(who are you|your name|introduce yourself)\b", skill_intro),
    (r"^(hello|hi|hey|good morning|good evening)\b", skill_hello),
]
EXIT_WORDS = ("goodbye", "good bye", "shut down", "exit", "go to sleep", "stop listening")
FILLERS = ("can you", "could you", "please", "let's get started", "lets get started", "hey", "ok", "okay")


def clean(cmd):
    cmd = cmd.strip(" ,.!?")
    changed = True
    while changed:
        changed = False
        for f in FILLERS:
            if cmd.startswith(f + " "):
                cmd = cmd[len(f):].strip(" ,.!?")
                changed = True
    return cmd


def handle(cmd):
    cmd = clean(cmd)
    if any(w in cmd for w in EXIT_WORDS):
        speak(f"Goodbye {USER}. Powering down.")
        return "exit"
    for pattern, func in SKILLS:
        if re.search(pattern, cmd):
            func(cmd)
            return None
    speak("I don't have a skill for that yet. My brain upgrade is coming in the next phase.")
    return None


# ---------------- WAKE WORD ----------------
def is_wake(word):
    word = word.strip(" ,.!?")
    if not word:
        return False
    if word in WAKE_VARIANTS:
        return True
    return difflib.SequenceMatcher(None, word, "jarvis").ratio() >= 0.75


def extract_command(text):
    """Return (command, woke). Removes the wake word from the sentence if present."""
    text = text.replace("jar vis", "jarvis")
    words = text.split()
    for i, w in enumerate(words):
        if is_wake(w):
            after = " ".join(words[i + 1:]).strip(" ,.!?")
            before = " ".join(words[:i]).strip(" ,.!?")
            return (after or before), True
    return text.strip(), False


def main():
    calibrate()
    speak(f"{greeting()}, {USER}. {NAME} is online.")
    awake_until = 0.0
    while True:
        text = listen()
        if not text:
            continue
        print(f"You: {text}")
        cmd, woke = extract_command(text)
        now = time.time()
        if REQUIRE_WAKE_WORD:
            if woke:
                awake_until = now + AWAKE_SECONDS
            elif now > awake_until:
                print("(ignored - say 'Jarvis' first)")
                continue
            else:
                awake_until = now + AWAKE_SECONDS
        if not cmd:
            speak("Yes?")
            cmd = listen()
            if not cmd:
                continue
            print(f"You: {cmd}")
        if handle(cmd) == "exit":
            break


if __name__ == "__main__":
    main()
