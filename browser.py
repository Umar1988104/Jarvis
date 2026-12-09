"""
Jarvis browser control (Selenium). Jarvis drives its OWN Chrome/Edge window so it can
really click, play and control videos instead of just opening search pages.
The window uses a separate profile stored in %LOCALAPPDATA%\\Jarvis (log in to YouTube
there once and it stays logged in). Nothing here touches your normal browser profile.
"""
import functools
import os
import re
import time
import urllib.parse
import webbrowser

PROFILE_ROOT = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "Jarvis")
_driver = None


def _norm(url):
    url = (url or "").strip()
    return url if re.match(r"^https?://", url) else "https://" + url


def _safe(fallback=None):
    """Never crash Jarvis: report problems as short text (and optionally fall back)."""
    def deco(fn):
        @functools.wraps(fn)
        def wrapper(*a, **k):
            try:
                return fn(*a, **k)
            except Exception as e:
                name = type(e).__name__
                print("[browser]", name, str(e)[:250])
                if fallback:
                    try:
                        return fallback(*a, **k)
                    except Exception:
                        pass
                if isinstance(e, ImportError):
                    return "Browser control needs the selenium package. Please run pip install selenium."
                if name == "TimeoutException":
                    return "I couldn't find that on the page in time."
                return f"I couldn't control the browser: {name}."
        return wrapper
    return deco


# ---------------- driver management ----------------
def _start():
    from selenium import webdriver
    errors = []
    for kind in ("chrome", "edge"):
        try:
            opts = webdriver.ChromeOptions() if kind == "chrome" else webdriver.EdgeOptions()
            opts.add_argument("--user-data-dir=" + os.path.join(PROFILE_ROOT, "profile_" + kind))
            for arg in ("--start-maximized", "--disable-notifications", "--no-first-run",
                        "--no-default-browser-check", "--disable-blink-features=AutomationControlled"):
                opts.add_argument(arg)
            opts.add_experimental_option("detach", True)
            opts.add_experimental_option("excludeSwitches", ["enable-automation"])
            opts.page_load_strategy = "eager"
            return webdriver.Chrome(options=opts) if kind == "chrome" else webdriver.Edge(options=opts)
        except Exception as e:
            errors.append(f"{kind}: {type(e).__name__}")
            print(f"[browser] could not start {kind}: {str(e)[:250]}")
    raise RuntimeError("; ".join(errors))


def _alive():
    global _driver
    if _driver is None:
        return None
    try:
        _driver.current_url
        return _driver
    except Exception:
        _driver = None
        return None


def _get():
    global _driver
    d = _alive()
    if d is None:
        _driver = _start()
        d = _driver
    return d


def state():
    """One line describing what's on screen; given to the LLM so it understands context."""
    d = _alive()
    if d is None:
        return "Browser: Jarvis's own browser window is not open yet."
    try:
        return f"Browser: Jarvis's own browser window is open on the page titled '{d.title[:80]}' ({d.current_url[:100]})."
    except Exception:
        return "Browser: Jarvis's own browser window is not open yet."


# ---------------- helpers ----------------
_VIDEO_JS = """
const out = [], seen = new Set();
for (const a of document.querySelectorAll('a[href*="/watch?v="]')) {
  const m = a.href.match(/[?&]v=([\\w-]{11})/);
  if (!m || seen.has(m[1])) continue;
  const r = a.getBoundingClientRect();
  if (r.width < 40 || r.height < 20 || !a.offsetParent) continue;
  seen.add(m[1]); out.push(a);
}
return out;
"""


def _video_links(d):
    return d.execute_script(_VIDEO_JS) or []


def _click_video(d, n):
    from selenium.webdriver.support.ui import WebDriverWait
    links = WebDriverWait(d, 12).until(lambda x: _video_links(x))
    n = max(1, int(n or 1))
    if n > len(links):
        return f"I can only see {len(links)} videos on this page."
    el = links[n - 1]
    d.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
    try:
        el.click()
    except Exception:
        d.execute_script("arguments[0].click();", el)
    WebDriverWait(d, 10).until(lambda x: "/watch" in x.current_url)
    time.sleep(1.5)
    title = re.sub(r"\s*-\s*YouTube\s*$", "", d.title or "").strip()[:100]
    return f"Playing {title}." if title else "Playing the video."


def _player_click(d, css):
    from selenium.webdriver.common.action_chains import ActionChains
    from selenium.webdriver.common.by import By
    try:  # hover the player so its controls become clickable
        ActionChains(d).move_to_element(d.find_element(By.CSS_SELECTOR, "video")).pause(0.3).perform()
    except Exception:
        pass
    for el in d.find_elements(By.CSS_SELECTOR, css):
        try:
            el.click()
            return True
        except Exception:
            try:
                d.execute_script("arguments[0].click();", el)
                return True
            except Exception:
                continue
    return False


# ---------------- public actions ----------------
def _fallback_open(url, *a, **k):
    webbrowser.open(_norm(url))
    return "I opened it in your default browser instead."


@_safe(fallback=_fallback_open)
def open_site(url):
    d = _get()
    d.get(_norm(url))
    return f"Opened {(d.title or url)[:60]}."


def _fallback_youtube(query, *a, **k):
    webbrowser.open("https://www.youtube.com/results?search_query=" + urllib.parse.quote(query))
    return "I opened the YouTube results in your default browser instead."


@_safe(fallback=_fallback_youtube)
def youtube_play(query, rank=1):
    d = _get()
    d.get("https://www.youtube.com/results?search_query=" + urllib.parse.quote(query))
    return _click_video(d, rank)


@_safe(fallback=_fallback_youtube)
def youtube_search(query):
    d = _get()
    d.get("https://www.youtube.com/results?search_query=" + urllib.parse.quote(query))
    return f"Showing YouTube results for {query}."


@_safe()
def play_nth_video(n=1):
    d = _alive()
    if d is None:
        return "No browser window is open yet."
    if "youtube.com" not in d.current_url:
        return "I don't see YouTube open right now."
    return _click_video(d, n)


@_safe()
def media_control(action, amount=None):
    from selenium.webdriver.common.by import By
    d = _alive()
    if d is None:
        return "No browser window is open yet."
    action = (action or "").lower()
    try:
        amount = float(amount) if amount not in (None, "") else None
    except (TypeError, ValueError):
        amount = None
    js = {
        "pause": "v.pause()", "play": "v.play()", "toggle": "v.paused ? v.play() : v.pause()",
        "mute": "v.muted = true", "unmute": "v.muted = false", "restart": "v.currentTime = 0",
        "forward": f"v.currentTime += {amount or 10}", "backward": f"v.currentTime -= {amount or 10}",
        "speed": f"v.playbackRate = {amount or 1}",
        "volume_up": "v.volume = Math.min(1, v.volume + 0.2)",
        "volume_down": "v.volume = Math.max(0, v.volume - 0.2)",
    }
    if action in js:
        r = d.execute_script("var v = document.querySelector('video'); if (!v) return 'novideo'; "
                             + js[action] + "; return 'ok';")
        return "There's no video on this page." if r == "novideo" else f"Done: {action}."
    buttons = {"fullscreen": ".ytp-fullscreen-button", "next": ".ytp-next-button",
               "captions": ".ytp-subtitles-button",
               "skip_ad": ".ytp-skip-ad-button, .ytp-ad-skip-button, .ytp-ad-skip-button-modern"}
    if action in buttons:
        if _player_click(d, buttons[action]):
            return f"Done: {action}."
        return "I couldn't find a skippable ad." if action == "skip_ad" else f"I couldn't find the {action} control."
    if action == "previous":
        d.back()
        return "Went back."
    return f"I don't know the media action {action}."


@_safe()
def browser_scroll(direction="down"):
    d = _alive()
    if d is None:
        return "No browser window is open yet."
    direction = (direction or "down").lower()
    script = {"down": "window.scrollBy(0, window.innerHeight*0.8)",
              "up": "window.scrollBy(0, -window.innerHeight*0.8)",
              "top": "window.scrollTo(0, 0)",
              "bottom": "window.scrollTo(0, document.body.scrollHeight)"}.get(direction)
    if not script:
        return "I can scroll up, down, to the top or to the bottom."
    d.execute_script(script)
    return f"Scrolled {direction}."


@_safe()
def browser_back():
    d = _alive()
    if d is None:
        return "No browser window is open yet."
    d.back()
    return "Went back."


@_safe()
def click_text(text):
    from selenium.webdriver.common.by import By
    d = _alive()
    if d is None:
        return "No browser window is open yet."
    lit = (text or "").replace("'", "").replace('"', "").lower().strip()
    if not lit:
        return "Tell me what to click."
    xp = ("//*[self::a or self::button or @role='button' or @role='link']"
          "[contains(translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'" + lit + "')]")
    for el in d.find_elements(By.XPATH, xp):
        if el.is_displayed():
            d.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
            try:
                el.click()
            except Exception:
                d.execute_script("arguments[0].click();", el)
            return f"Clicked {lit}."
    return "I couldn't find that on the page."


def close_browser():
    global _driver
    d = _alive()
    if d is None:
        return "The browser isn't open."
    try:
        d.quit()
    except Exception:
        pass
    _driver = None
    return "Closed the browser."
