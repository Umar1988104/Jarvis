"""
JARVIS v2 - voice + fast skills + free LLM brain (Groq) + tools + memory.

Flow for every command:
  1. Exit words are handled locally.
  2. Short commands that match a rule ("open chrome", "what's the time") run instantly.
  3. Everything else goes to the LLM brain, which can call your laptop tools.
  4. If the brain is unavailable (no key / no internet), rule skills still work.
"""
import datetime
import difflib
import random
import re
import time

import pyttsx3
import speech_recognition as sr

import actions
from brain import Brain

# ---------------- CONFIG ----------------
NAME = "Jarvis"
USER = "Umar"
REQUIRE_WAKE_WORD = False         # True = only react after you say "Jarvis"
AWAKE_SECONDS = 30
SPEECH_LANG = "en-IN"             # use "en-US" if recognition feels off
FAST_WORDS = 6                    # commands up to this many words try the instant rules first

WAKE_VARIANTS = {
    "jarvis", "javed", "javis", "jarves", "jarwis", "jarvish", "jarvi",
    "travis", "jarvin", "jarvas", "jarvice", "jarvic",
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
    if "david" in v.name.lower():
        engine.setProperty("voice", v.id)
        break


def speak(text):
    print(f"{NAME}: {text}")
    engine.say(text)
    engine.runAndWait()


def for_speech(text):
    """Strip markdown / emojis so the voice doesn't read symbols."""
    text = text.replace("\u2019", "'").replace("\u2018", "'")
    text = re.sub(r"[*_`#>|]+", "", text)
    text = re.sub(r"[^\x00-\x7F]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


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


# ---------------- BRAIN + TOOLS ----------------
brain = Brain(USER, NAME)


def register_tools():
    obj = lambda props, req=(): {"type": "object", "properties": props, "required": list(req)}
    s = {"type": "string"}
    brain.register_tool(
        "open_app", "Open an app or well-known site on the laptop.",
        obj({"name": {"type": "string", "enum": sorted(set(actions.APPS) | set(actions.SITES))}}, ["name"]),
        lambda name: actions.open_target(name))
    brain.register_tool(
        "open_website", "Open any website in the browser (use when open_app has no match).",
        obj({"url": s}, ["url"]), lambda url: actions.open_website(url))
    brain.register_tool(
        "play_youtube", "Search YouTube for a song, video or topic and open the results.",
        obj({"query": s}, ["query"]), lambda query: actions.play_youtube(query))
    brain.register_tool(
        "google_search", "Search Google in the browser.",
        obj({"query": s}, ["query"]), lambda query: actions.google_search(query))
    brain.register_tool(
        "get_time_and_date", "Get the laptop's current local time and date.",
        obj({}), lambda: actions.get_time_and_date())
    brain.register_tool(
        "get_weather", "Get the current weather for a city. Omit city for the user's home city.",
        obj({"city": s}), lambda city=None: actions.get_weather(city))
    brain.register_tool(
        "set_volume", "Change the laptop's volume.",
        obj({"action": {"type": "string", "enum": ["up", "down", "mute"]}}, ["action"]),
        lambda action: actions.set_volume(action))
    brain.register_tool(
        "system_status", "Report CPU, memory and battery status of the laptop.",
        obj({}), lambda: actions.system_status())
    brain.register_tool(
        "save_note", "Save a note to the user's notes file.",
        obj({"text": s}, ["text"]), lambda text: actions.save_note(text))
    brain.register_tool(
        "read_notes", "Read back the user's latest notes.",
        obj({}), lambda: actions.read_notes())


register_tools()


# ---------------- FAST RULE SKILLS (instant, work offline) ----------------
def skill_time(cmd): speak(actions.get_time())
def skill_date(cmd): speak(actions.get_date())


def skill_play(cmd):
    m = re.search(r"\bplay (.+?)(?: on youtube)?$", cmd)
    speak(actions.play_youtube(m.group(1) if m else cmd))


def skill_open(cmd):
    m = re.search(r"\b(?:open|launch)\s+(.+)", cmd)
    speak(actions.open_target(m.group(1) if m else cmd))


def skill_search(cmd):
    m = re.search(r"\b(?:search|google|look up)(?: for)? (.+)", cmd)
    speak(actions.google_search(m.group(1) if m else cmd))


def skill_note(cmd):
    m = re.search(r"(?:take a note|note down|note)(?: that)? (.+)", cmd)
    speak(actions.save_note(m.group(1)) if m else "What should I note down?")


def skill_read_notes(cmd): speak(actions.read_notes())


def skill_volume(cmd):
    action = "up" if ("up" in cmd or "increase" in cmd) else \
             "down" if ("down" in cmd or "decrease" in cmd or "lower" in cmd) else "mute"
    speak(actions.set_volume(action))


def skill_status(cmd): speak(actions.system_status())


def skill_weather(cmd):
    m = re.search(r"weather (?:in|at|for) (.+)", cmd)
    speak(actions.get_weather(m.group(1) if m else None))


def skill_joke(cmd): speak(random.choice(JOKES))
def skill_intro(cmd): speak(f"I am {NAME}, your personal assistant, built by {USER}. I am still learning.")
def skill_hello(cmd): speak(f"Hello {USER}. How can I help?")


def skill_reset(cmd):
    brain.reset_conversation()
    speak("Conversation cleared.")


SKILLS = [
    (r"\b(what'?s the time|what time|current time|time now|tell me the time)\b", skill_time),
    (r"\b(what'?s the date|today'?s date|what day|today'?s day)\b", skill_date),
    (r"\b(reset|clear|forget) (the |our )?(chat|conversation)\b", skill_reset),
    (r"\bweather\b", skill_weather),
    (r"\bplay\b", skill_play),
    (r"\b(open|launch)\b", skill_open),
    (r"\b(read|show) (my )?notes\b", skill_read_notes),
    (r"\b(take a note|note down)\b|^note\b", skill_note),
    (r"\b(search|google|look up)\b", skill_search),
    (r"\b(volume|mute|unmute)\b", skill_volume),
    (r"\b(system status|battery|cpu|ram|how is my (pc|laptop|system))\b", skill_status),
    (r"\bjoke\b", skill_joke),
    (r"\b(who are you|your name|introduce yourself)\b", skill_intro),
    (r"^(hello|hi|hey|good morning|good evening)\b", skill_hello),
]
EXIT_RE = r"\b(goodbye|good bye|shut down jarvis|power down|go to sleep|stop listening)\b"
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


def run_rules(cmd):
    for pattern, func in SKILLS:
        if re.search(pattern, cmd):
            func(cmd)
            return True
    return False


def handle(cmd):
    cmd = clean(cmd)
    if re.search(EXIT_RE, cmd) or cmd in ("exit", "quit", "shut down"):
        speak(f"Goodbye {USER}. Powering down.")
        return "exit"

    is_compound = re.search(r"\b(and|then|also)\b", cmd) is not None  # multi-step -> let the brain handle it
    if (len(cmd.split()) <= FAST_WORDS and not is_compound) or not brain.available:
        if run_rules(cmd):
            return None

    if brain.available:
        try:
            speak(for_speech(brain.ask(cmd)))
            return None
        except PermissionError:
            speak("My brain key was rejected. Please check the Groq API key.")
        except ConnectionError:
            speak("I can't reach my brain. Check your internet.")
        except Exception as e:
            print("[brain error]", e)
            speak("My brain had a problem with that one.")

    if not run_rules(cmd):
        speak("I don't have a skill for that right now.")
    return None


# ---------------- WAKE WORD ----------------
def greeting():
    h = datetime.datetime.now().hour
    return "Good morning" if h < 12 else "Good afternoon" if h < 17 else "Good evening"


def is_wake(word):
    word = word.strip(" ,.!?")
    if not word:
        return False
    return word in WAKE_VARIANTS or difflib.SequenceMatcher(None, word, "jarvis").ratio() >= 0.75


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
    if not brain.available:
        print("[info] GROQ_API_KEY not found - running in basic mode (rule skills only).")
        speak("I'm in basic mode because my brain key is missing.")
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
