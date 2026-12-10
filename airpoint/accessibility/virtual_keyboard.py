"""Gesture-controlled on-screen keyboard with a real text model.

The keyboard is pure logic (no Qt) so it can be unit tested, with word
suggestions from a small local frequency list. It supports letters, digits,
punctuation, modifiers via sticky shift, and navigation/editing keys.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)

LOWER_ROWS = [
    list("qwertyuiop"),
    list("asdfghjkl"),
    ["shift"] + list("zxcvbnm") + ["backspace"],
    ["sym", "space", "comma", "period", "enter"],
]
UPPER_ROWS = [[c.upper() for c in row] if all(len(k) == 1 for k in row) else row
              for row in (LOWER_ROWS[0], LOWER_ROWS[1])] + [
    ["shift"] + [c.upper() for c in LOWER_ROWS[2][1:-1]] + ["backspace"],
    LOWER_ROWS[3],
]
SYMBOL_ROWS = [
    list("1234567890"),
    list("-/:;()$&@\""),
    ["shift"] + list(".,?!'") + ["backspace"],
    ["abc", "space", "comma", "period", "enter"],
]
NAV_KEYS = ["left", "right", "up", "down", "home", "end", "delete"]

PRINTABLE = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 .,;:!?'\"-/_()$&@=+#*%[]{}<>\\|~^`")


@dataclass
class KeyPress:
    key: str
    inserted: str = ""
    action: str = ""      # "insert" | "backspace" | "delete" | "enter" | "nav" | "layout" | "modifier"
    layout: str = "lower"


class VirtualKeyboard:
    """Holds the text buffer and applies key presses.

    The buffer is deliberately bounded so a long hands-free session cannot grow
    memory without limit; the oldest text is trimmed first.
    """

    def __init__(self, max_length: int = 4000) -> None:
        self.max_length = max(8, int(max_length))
        self.text: str = ""
        self.caret: int = 0
        self.layout: str = "lower"
        self.shift: bool = False
        self.rows: list[list[str]] = [list(r) for r in LOWER_ROWS]
        self.suggestions: list[str] = []
        self._suggestor = None

    # ------------------------------------------------------------------
    def attach_suggestor(self, suggestor) -> None:
        self._suggestor = suggestor
        self._refresh_suggestions()

    def press(self, key: str) -> KeyPress:
        if key == "shift":
            self.shift = not self.shift
            self.layout = "upper" if self.shift and self.layout == "lower" else "lower" if not self.shift and self.layout == "upper" else self.layout
            self._rebuild_rows()
            return KeyPress(key, action="modifier", layout=self.layout)
        if key in ("sym", "abc"):
            self.layout = "symbols" if key == "sym" else "lower"
            self.shift = False
            self._rebuild_rows()
            return KeyPress(key, action="layout", layout=self.layout)
        if key == "backspace":
            if self.caret > 0:
                self.text = self.text[: self.caret - 1] + self.text[self.caret:]
                self.caret -= 1
            self._refresh_suggestions()
            return KeyPress(key, action="backspace", layout=self.layout)
        if key == "delete":
            self.text = self.text[: self.caret] + self.text[self.caret + 1:]
            self._refresh_suggestions()
            return KeyPress(key, action="delete", layout=self.layout)
        if key == "enter":
            self._insert("\n")
            return KeyPress(key, "\n", action="enter", layout=self.layout)
        if key == "space":
            self._insert(" ")
            self._refresh_suggestions()
            return KeyPress(key, " ", action="insert", layout=self.layout)
        if key == "comma":
            self._insert(",")
            return KeyPress(key, ",", action="insert", layout=self.layout)
        if key == "period":
            self._insert(".")
            return KeyPress(key, ".", action="insert", layout=self.layout)
        if key in NAV_KEYS:
            self._navigate(key)
            return KeyPress(key, action="nav", layout=self.layout)
        if key == "tab":
            self._insert("    ")
            return KeyPress(key, "    ", action="insert", layout=self.layout)
        if len(key) == 1:
            ch = key.upper() if self.shift and self.layout == "upper" else key
            self._insert(ch)
            if self.shift:
                self.shift = False
                self.layout = "lower"
                self._rebuild_rows()
            self._refresh_suggestions()
            return KeyPress(key, ch, action="insert", layout=self.layout)
        log.debug("unhandled virtual key %r", key)
        return KeyPress(key, action="nav", layout=self.layout)

    def _insert(self, ch: str) -> None:
        self.text = self.text[: self.caret] + ch + self.text[self.caret:]
        self.caret += len(ch)
        if len(self.text) > self.max_length:
            overflow = len(self.text) - self.max_length
            self.text = self.text[overflow:]
            self.caret = max(0, self.caret - overflow)

    def _navigate(self, key: str) -> None:
        if key == "left":
            self.caret = max(0, self.caret - 1)
        elif key == "right":
            self.caret = min(len(self.text), self.caret + 1)
        elif key == "home":
            self.caret = 0
        elif key == "end":
            self.caret = len(self.text)
        elif key == "up":
            line_start = self.text.rfind("\n", 0, self.caret) + 1
            prev_line_end = line_start - 1
            prev_start = self.text.rfind("\n", 0, max(0, prev_line_end)) + 1 if prev_line_end > 0 else 0
            offset = self.caret - line_start
            self.caret = min(prev_line_end, prev_start + offset) if prev_line_end >= 0 else 0
        elif key == "down":
            line_end = self.text.find("\n", self.caret)
            if line_end == -1:
                self.caret = len(self.text)
                return
            next_start = line_end + 1
            next_end = self.text.find("\n", next_start)
            if next_end == -1:
                next_end = len(self.text)
            line_start = self.text.rfind("\n", 0, self.caret) + 1
            offset = self.caret - line_start
            self.caret = min(next_end, next_start + offset)

    def _rebuild_rows(self) -> None:
        if self.layout == "symbols":
            self.rows = [list(r) for r in SYMBOL_ROWS]
        elif self.layout == "upper":
            self.rows = [list(r) for r in UPPER_ROWS]
        else:
            self.rows = [list(r) for r in LOWER_ROWS]

    def _refresh_suggestions(self) -> None:
        if self._suggestor is None:
            return
        prefix = self._current_word()
        self.suggestions = self._suggestor.suggest(prefix, limit=4)

    def _current_word(self) -> str:
        start = self.caret
        while start > 0 and self.text[start - 1].isalpha():
            start -= 1
        return self.text[start: self.caret]

    def apply_suggestion(self, word: str) -> str:
        """Replace the current word prefix with a suggestion."""
        prefix = self._current_word()
        start = self.caret - len(prefix)
        self.text = self.text[:start] + word + " " + self.text[self.caret:]
        self.caret = start + len(word) + 1
        self._refresh_suggestions()
        return word

    def clear(self) -> None:
        self.text = ""
        self.caret = 0
        self.suggestions = []

    def as_dict(self) -> dict:
        return {
            "text": self.text,
            "caret": self.caret,
            "layout": self.layout,
            "shift": self.shift,
            "rows": self.rows,
            "suggestions": self.suggestions,
        }


class WordSuggestor:
    """Prefix suggestions from a bundled frequency-ordered word list.

    Entirely local; the list is a few hundred common English words (~4 KB), and
    typed words are added to a bounded session vocabulary.
    """

    def __init__(self, words: list[str] | None = None, max_session_words: int = 500) -> None:
        self.words: list[str] = words if words is not None else load_word_list()
        self._session: list[str] = []
        self._max_session = max_session_words

    def suggest(self, prefix: str, limit: int = 4) -> list[str]:
        prefix = (prefix or "").lower()
        if not prefix:
            return []
        out: list[str] = []
        for word in self.words:
            if word.startswith(prefix) and word != prefix and word not in out:
                out.append(word)
                if len(out) >= limit:
                    return out
        for word in self._session:
            if word.startswith(prefix) and word != prefix and word not in out:
                out.append(word)
                if len(out) >= limit:
                    break
        return out

    def learn(self, word: str) -> None:
        word = word.strip().lower()
        if len(word) < 2 or not word.isalpha() or word in self.words:
            return
        if word in self._session:
            self._session.remove(word)
        self._session.insert(0, word)
        del self._session[self._max_session:]


def load_word_list() -> list[str]:
    path = Path(__file__).resolve().parents[2] / "assets" / "words_common.txt"
    try:
        words = [w.strip() for w in path.read_text(encoding="utf-8").splitlines() if w.strip()]
        return words or _FALLBACK
    except OSError:
        log.debug("word list not found at %s; using fallback", path)
        return _FALLBACK


_FALLBACK = [
    "the", "and", "for", "you", "that", "with", "have", "this", "not", "are",
    "but", "from", "they", "will", "would", "there", "their", "what", "about",
    "which", "when", "make", "like", "time", "just", "know", "take", "people",
    "into", "year", "your", "good", "some", "could", "them", "other", "than",
    "then", "look", "only", "come", "over", "think", "also", "back", "after",
    "work", "first", "well", "even", "want", "because", "these", "give", "most",
    "help", "please", "thanks", "hello", "airpoint", "computer", "window", "open",
]
