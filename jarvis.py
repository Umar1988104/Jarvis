"""
JARVIS v3 - natural voice (English + Hindi), Whisper hearing, smart browser control,
free LLM brain with tools, and memory.

Flow for every command:
  1. Exit words are handled locally.
  2. Short, unambiguous commands ("what's the time", "open youtube") run instantly.
  3. Everything else goes to the LLM brain, which sees what's on screen and calls tools.
  4. If the brain is unavailable (no key / no internet), basic rule skills still work.
"""
import datetime
import difflib
import random
import re
import sys
import time

try:  # let the console print Hindi without crashing
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import actions
import browser
from brain import Brain
from voice import calibrate, listen, speak

# ---------------- CONFIG ----------------
NAME = "Jarvis"
USER = "Umar"
REQUIRE_WAKE_WORD = False         # True = only react after you say "Jarvis"
AWAKE_SECONDS = 30
FAST_WORDS = 6                    # short commands up to this many words try instant rules first

WAKE_VARIANTS = {
    "jarvis", "javed", "javis", "jarves", "jarwis", "jarvish", "jarvi",
    "travis", "jarvin", "jarvas", "jarvice", "jarvic",
    "जार्विस", "जारविस", "जर्विस", "जार्वीस", "जरवीस",
}
JOKES = [
    "Why do programmers prefer dark mode? Because light attracts bugs.",
    "I would tell you a UDP joke, but you might not get it.",
    "There are 10 kinds of people: those who understand binary and those who don't.",
    "A SQL query walks into a bar, walks up to two tables and asks: can I join you?",
]

EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200d]+")


def for_speech(text):
    """Strip markdown / emojis so the voice doesn't read symbols (Hindi text is kept)."""
    text = text.replace("\u2019", "'").replace("\u2018", "'")
    text = re.sub(r"[*_`#>|~]+", "", text)
    text = EMOJI_RE.sub(" ", text)
    return re.sub(r"\s+", " ", text).strip()


# ---------------- BRAIN + TOOLS ----------------
brain = Brain(USER, NAME, context_provider=browser.state)


def open_anything(name):
    key = re.sub(r"^(the|my)\s+", "", (name or "").strip(" .").lower())
    if key in actions.SITES:          # websites open in Jarvis's controllable browser
        return browser.open_site(actions.SITES[key])
    return actions.open_target(key)   # desktop apps


def register_tools():
    obj = lambda props, req=(): {"type": "object", "properties": props, "required": list(req)}
    s = {"type": "string"}
    n = {"type": "number"}
    reg = brain.register_tool

    reg("open_app", "Open a desktop app or a well-known website.",
        obj({"name": {"type": "string", "enum": sorted(set(actions.APPS) | set(actions.SITES))}}, ["name"]),
        lambda name: open_anything(name))
    reg("open_website", "Open any website address in Jarvis's browser (use when open_app has no match).",
        obj({"url": s}, ["url"]), lambda url: browser.open_site(url))
    reg("youtube_play", "Search YouTube for a song/video by name and START PLAYING a result. rank=1 is the top result.",
        obj({"query": s, "rank": n}, ["query"]), lambda query, rank=1: browser.youtube_play(query, rank))
    reg("youtube_search", "Show YouTube search results WITHOUT playing anything.",
        obj({"query": s}, ["query"]), lambda query: browser.youtube_search(query))
    reg("play_nth_video", "Click and play the Nth video visible on the YouTube page that is already on screen "
        "(1 = first). Use for 'play the first video', 'play the third one'.",
        obj({"n": n}, ["n"]), lambda n=1: browser.play_nth_video(n))
    reg("media_control", "Control the video playing in the browser.",
        obj({"action": {"type": "string", "enum": [
            "pause", "play", "toggle", "mute", "unmute", "fullscreen", "skip_ad", "next", "previous",
            "forward", "backward", "speed", "restart", "volume_up", "volume_down", "captions"]},
             "amount": {"type": "number", "description": "seconds for forward/backward, rate for speed"}}, ["action"]),
        lambda action, amount=None: browser.media_control(action, amount))
    reg("browser_scroll", "Scroll the current browser page.",
        obj({"direction": {"type": "string", "enum": ["down", "up", "top", "bottom"]}}, ["direction"]),
        lambda direction="down": browser.browser_scroll(direction))
    reg("browser_click_text", "Click a link or button on the current page by its visible text.",
        obj({"text": s}, ["text"]), lambda text: browser.click_text(text))
    reg("browser_back", "Go back to the previous page in the browser.", obj({}), lambda: browser.browser_back())
    reg("close_browser", "Close Jarvis's browser window.", obj({}), lambda: browser.close_browser())
    reg("google_search", "Search Google in the user's default browser.",
        obj({"query": s}, ["query"]), lambda query: actions.google_search(query))
    reg("get_time_and_date", "Get the laptop's current local time and date.", obj({}), lambda: actions.get_time_and_date())
    reg("get_weather", "Get the current weather for a city. Omit city for the user's home city.",
        obj({"city": s}), lambda city=None: actions.get_weather(city))
    reg("set_volume", "Change the LAPTOP's system volume (not the video's volume).",
        obj({"action": {"type": "string", "enum": ["up", "down", "mute"]}}, ["action"]),
        lambda action: actions.set_volume(action))
    reg("system_status", "Report CPU, memory and battery status of the laptop.", obj({}), lambda: actions.system_status())
    reg("save_note", "Save a note to the user's notes file.", obj({"text": s}, ["text"]), lambda text: actions.save_note(text))
    reg("read_notes", "Read back the user's latest notes.", obj({}), lambda: actions.read_notes())


register_tools()


# ---------------- FAST RULE SKILLS (instant) ----------------
# A skill returns False when it decides NOT to handle the command (it then falls through to the brain).
def skill_time(cmd): speak(actions.get_time())
def skill_date(cmd): speak(actions.get_date())


def skill_open(cmd):
    m = re.search(r"\b(?:open|launch)\s+(.+)", cmd)
    key = re.sub(r"^(the|my)\s+", "", (m.group(1) if m else "").strip(" ."))
    if key not in actions.APPS and key not in actions.SITES:
        return False                   # unknown target -> let the brain figure it out
    speak(open_anything(key))


def skill_play_offline(cmd):
    m = re.search(r"\bplay (.+?)(?: on youtube)?$", cmd)
    speak(actions.play_youtube(m.group(1) if m else cmd))


def skill_search_offline(cmd):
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


FAST_SKILLS = [
    (r"\b(what'?s the time|what time|current time|time now|tell me the time)\b", skill_time),
    (r"\b(what'?s the date|today'?s date|what day|today'?s day)\b", skill_date),
    (r"\b(reset|clear|forget) (the |our )?(chat|conversation)\b", skill_reset),
    (r"\bweather\b", skill_weather),
    (r"^(open|launch)\b", skill_open),
    (r"\b(read|show) (my )?notes\b", skill_read_notes),
    (r"\b(take a note|note down)\b|^note\b", skill_note),
    (r"\b(volume|mute|unmute)\b", skill_volume),
    (r"\b(system status|battery|cpu|ram|how is my (pc|laptop|system))\b", skill_status),
    (r"\bjoke\b", skill_joke),
    (r"\b(who are you|your name|introduce yourself)\b", skill_intro),
    (r"^(hello|hi|hey|good morning|good evening)\b", skill_hello),
]
# Only used when the brain is unavailable (these are too context-blind to trust otherwise)
OFFLINE_SKILLS = [
    (r"\bplay\b", skill_play_offline),
    (r"\b(search|google|look up)\b", skill_search_offline),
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


def run_rules(cmd, offline=False):
    for pattern, func in FAST_SKILLS + (OFFLINE_SKILLS if offline else []):
        if re.search(pattern, cmd):
            if func(cmd) is False:
                continue
            return True
    return False


def handle(cmd):
    cmd = clean(cmd)
    if re.search(EXIT_RE, cmd) or cmd in ("exit", "quit", "shut down"):
        speak(f"Goodbye {USER}. Powering down.")
        return "exit"

    is_compound = re.search(r"\b(and|then|also)\b", cmd) is not None   # multi-step -> brain
    if (len(cmd.split()) <= FAST_WORDS and not is_compound) or not brain.available:
        if run_rules(cmd, offline=not brain.available):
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
        if run_rules(cmd, offline=True):
            return None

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
        print("[info] GROQ_API_KEY not found - basic mode (rule skills, Google speech recognition).")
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
