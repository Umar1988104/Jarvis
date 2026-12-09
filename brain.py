"""
Jarvis brain: free Groq LLM API + tool calling + persistent memory (SQLite).
Needs the environment variable GROQ_API_KEY. Without it Jarvis runs in basic mode.
"""
import datetime
import json
import os
import sqlite3

import requests

API_URL = "https://api.groq.com/openai/v1/chat/completions"
# Tried in order; if one is rate-limited or retired, the next one is used.
MODELS = ["openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.6-27b"]
DB_FILE = "jarvis_memory.db"
MAX_HISTORY = 12          # last N chat messages kept for context
MAX_TOOL_ROUNDS = 5


class Brain:
    def __init__(self, user_name, assistant_name="Jarvis", context_provider=None):
        self.context_provider = context_provider  # returns a line about what is on screen
        self.user = user_name
        self.name = assistant_name
        self.key = os.environ.get("GROQ_API_KEY", "").strip()
        self.available = bool(self.key)
        self.tools = {}       # name -> (schema, function)
        self.history = []
        self.preferred = MODELS[0]
        self._init_db()
        self.register_tool(
            "remember_fact",
            "Save a lasting fact about the user (preference, project, birthday, etc.) when they ask you to remember something.",
            {"type": "object", "properties": {
                "key": {"type": "string", "description": "short label, e.g. 'favorite language'"},
                "value": {"type": "string", "description": "the fact"}},
             "required": ["key", "value"]},
            self.remember_fact)
        self.register_tool(
            "forget_fact",
            "Delete a saved fact about the user.",
            {"type": "object", "properties": {"key": {"type": "string"}}, "required": ["key"]},
            self.forget_fact)

    # ---------- memory ----------
    def _init_db(self):
        with sqlite3.connect(DB_FILE) as db:
            db.execute("CREATE TABLE IF NOT EXISTS facts (key TEXT PRIMARY KEY, value TEXT, updated TEXT)")

    def remember_fact(self, key, value):
        with sqlite3.connect(DB_FILE) as db:
            db.execute("INSERT OR REPLACE INTO facts VALUES (?, ?, ?)",
                       (key.strip().lower(), value.strip(), datetime.datetime.now().isoformat(timespec="seconds")))
        return f"Saved: {key} = {value}"

    def forget_fact(self, key):
        with sqlite3.connect(DB_FILE) as db:
            n = db.execute("DELETE FROM facts WHERE key = ?", (key.strip().lower(),)).rowcount
        return "Forgotten." if n else "I had nothing saved under that name."

    def facts_text(self):
        with sqlite3.connect(DB_FILE) as db:
            rows = db.execute("SELECT key, value FROM facts ORDER BY updated DESC LIMIT 50").fetchall()
        return "\n".join(f"- {k}: {v}" for k, v in rows) or "(nothing saved yet)"

    # ---------- tools ----------
    def register_tool(self, name, description, parameters, func):
        schema = {"type": "function",
                  "function": {"name": name, "description": description, "parameters": parameters}}
        self.tools[name] = (schema, func)

    def _run_tool(self, call):
        name = call["function"]["name"]
        try:
            args = json.loads(call["function"].get("arguments") or "{}")
        except json.JSONDecodeError:
            args = {}
        entry = self.tools.get(name)
        if not entry:
            return f"Unknown tool {name}."
        try:
            result = str(entry[1](**args))
        except Exception as e:  # report to the model instead of crashing
            result = f"Tool error: {e}"
        print(f"[tool] {name}({args}) -> {result}")
        return result

    # ---------- LLM ----------
    def _system_prompt(self):
        now = datetime.datetime.now()
        ctx = ""
        if self.context_provider:
            try:
                ctx = str(self.context_provider())
            except Exception:
                ctx = ""
        return (
            f"You are {self.name}, a voice assistant running on {self.user}'s Windows laptop, "
            f"in the style of Jarvis from Iron Man: calm, polite, quietly witty, never rambling. "
            f"Address the user as {self.user}. "
            "LANGUAGE: reply in the language the user used. If they speak Hindi or Hinglish, reply in natural Hindi "
            "written in Devanagari script (keep app and brand names like YouTube or Chrome in English letters). "
            "Otherwise reply in English. "
            "The user's words come from speech recognition and may contain small mistakes or mixed Hindi and English; "
            "work out the most likely intended command. "
            "Your replies are SPOKEN ALOUD, so use one to three short sentences of plain text: "
            "no markdown, no lists, no emojis, no code blocks. "
            "Use the provided tools to act, then confirm briefly in your own words. "
            "Never claim an action happened unless a tool result confirmed it; if a tool reports a problem, say so plainly. "
            "If asked for something your tools cannot do, say so briefly. "
            "BROWSER CONTEXT: the line below says what is currently open in your own browser window. "
            "'Play the first video', 'play the second one', 'pehla video chalao' refer to videos already on screen: "
            "use play_nth_video, NOT a new search. "
            "'Play <song or video name>' means youtube_play. Use media_control for pause, resume, skip ad, fullscreen, "
            "forward, backward, speed, mute and video volume. Use browser_scroll, browser_click_text and browser_back to "
            "navigate the current page. "
            "If a request is genuinely ambiguous, ask one short clarifying question instead of guessing. "
            "When the user asks you to remember something about them, call remember_fact. "
            f"Current date and time: {now.strftime('%A, %d %B %Y, %I:%M %p')}.\n"
            f"{ctx}\n"
            f"What you know about {self.user}:\n{self.facts_text()}"
        )

    def _chat(self, messages):
        headers = {"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"}
        order = [self.preferred] + [m for m in MODELS if m != self.preferred]
        last_err = "unknown error"
        for model in order:
            payload = {"model": model, "messages": messages, "temperature": 0.6,
                       "max_completion_tokens": 1024}
            if self.tools:
                payload["tools"] = [s for s, _ in self.tools.values()]
                payload["tool_choice"] = "auto"
            if model.startswith("openai/gpt-oss"):
                payload["reasoning_effort"] = "low"
            try:
                r = requests.post(API_URL, headers=headers, json=payload, timeout=30)
            except requests.RequestException as e:
                raise ConnectionError(str(e))
            if r.status_code == 200:
                self.preferred = model
                return r.json()["choices"][0]["message"]
            last_err = f"{model}: HTTP {r.status_code} {r.text[:200]}"
            print("[brain]", last_err)
            if r.status_code == 401:
                raise PermissionError("API key rejected")
            if r.status_code in (400, 404, 429, 500, 503):
                continue  # try the next model
            break
        raise RuntimeError(last_err)

    def ask(self, text):
        messages = [{"role": "system", "content": self._system_prompt()}] + self.history
        messages.append({"role": "user", "content": text})
        reply = None
        for _ in range(MAX_TOOL_ROUNDS):
            msg = self._chat(messages)
            calls = msg.get("tool_calls")
            if calls:
                messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls})
                for c in calls:
                    messages.append({"role": "tool", "tool_call_id": c["id"], "content": self._run_tool(c)})
                continue
            reply = (msg.get("content") or "").strip()
            break
        if reply is None:
            reply = "I'm having trouble finishing that one."
        elif not reply:
            reply = "Done."
        self.history += [{"role": "user", "content": text}, {"role": "assistant", "content": reply}]
        self.history = self.history[-MAX_HISTORY:]
        return reply

    def reset_conversation(self):
        self.history = []
