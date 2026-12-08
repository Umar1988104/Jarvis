"""
Jarvis actions: plain functions that DO something on the laptop and return a short
text result. Both the fast rule-based skills and the LLM brain call these.
Add new abilities here (Phase 4+).
"""
import datetime
import os
import re
import subprocess
import urllib.parse
import webbrowser

import psutil
import requests

NOTES_FILE = "jarvis_notes.txt"
DEFAULT_CITY = "New Delhi"   # used when you ask for weather without a city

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


def get_time():
    return "It's " + datetime.datetime.now().strftime("%I:%M %p").lstrip("0") + "."


def get_date():
    return "Today is " + datetime.datetime.now().strftime("%A, %d %B %Y") + "."


def get_time_and_date():
    return get_time() + " " + get_date()


def open_target(name):
    name = re.sub(r"^(the|my)\s+", "", (name or "").strip(" .").lower())
    if name in APPS:
        os.system(APPS[name])
        return f"Opened {name}."
    if name in SITES:
        webbrowser.open(SITES[name])
        return f"Opened {name}."
    return f"I don't know how to open {name} yet."


def open_website(url):
    url = (url or "").strip()
    if not url:
        return "No address given."
    if not re.match(r"^https?://", url):
        url = "https://" + url
    webbrowser.open(url)
    return f"Opened {url}."


def play_youtube(query):
    webbrowser.open("https://www.youtube.com/results?search_query=" + urllib.parse.quote(query))
    return f"Searching YouTube for {query}."


def google_search(query):
    webbrowser.open("https://www.google.com/search?q=" + urllib.parse.quote(query))
    return f"Searching Google for {query}."


def save_note(text):
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    with open(NOTES_FILE, "a", encoding="utf-8") as f:
        f.write(f"[{stamp}] {text}\n")
    return "Noted."


def read_notes():
    if not os.path.exists(NOTES_FILE):
        return "You have no notes yet."
    with open(NOTES_FILE, encoding="utf-8") as f:
        lines = f.read().strip().splitlines()[-5:]
    if not lines:
        return "You have no notes yet."
    return "Your latest notes: " + ". ".join(re.sub(r"^\[.*?\]\s*", "", l) for l in lines)


def _press_key(code, times=5):
    script = f"$w=New-Object -ComObject WScript.Shell; 1..{times} | ForEach-Object {{ $w.SendKeys([char]{code}) }}"
    subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True)


def set_volume(action):
    action = (action or "").lower()
    if action == "up":
        _press_key(175)
        return "Volume increased."
    if action == "down":
        _press_key(174)
        return "Volume decreased."
    _press_key(173, 1)
    return "Toggled mute."


def system_status():
    cpu = psutil.cpu_percent(interval=1)
    ram = psutil.virtual_memory().percent
    msg = f"CPU is at {cpu:.0f} percent and memory is at {ram:.0f} percent."
    batt = psutil.sensors_battery()
    if batt:
        msg += f" Battery is at {batt.percent:.0f} percent" + (", charging." if batt.power_plugged else ".")
    return msg


# ---- weather (free, no API key: Open-Meteo) ----
def _weather_words(code):
    if code == 0:
        return "clear sky"
    if code in (1, 2):
        return "partly cloudy"
    if code == 3:
        return "overcast"
    if code in (45, 48):
        return "foggy"
    if 51 <= code <= 57:
        return "drizzle"
    if 61 <= code <= 67 or 80 <= code <= 82:
        return "rain"
    if 71 <= code <= 77 or code in (85, 86):
        return "snow"
    if code >= 95:
        return "a thunderstorm"
    return "unsettled weather"


def get_weather(city=None):
    city = (city or DEFAULT_CITY).strip()
    try:
        g = requests.get("https://geocoding-api.open-meteo.com/v1/search",
                         params={"name": city, "count": 1}, timeout=8).json()
        if not g.get("results"):
            return f"I couldn't find a place called {city}."
        place = g["results"][0]
        w = requests.get("https://api.open-meteo.com/v1/forecast", params={
            "latitude": place["latitude"], "longitude": place["longitude"],
            "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code",
            "timezone": "auto"}, timeout=8).json()["current"]
        return (f"{place['name']}: {_weather_words(w['weather_code'])}, "
                f"{w['temperature_2m']:.0f} degrees Celsius, feels like {w['apparent_temperature']:.0f}, "
                f"humidity {w['relative_humidity_2m']} percent.")
    except Exception:
        return "I couldn't fetch the weather right now."
