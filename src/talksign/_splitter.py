"""Sentence splitter for streamed text (LLM tokens, TTS text chunks)."""

from __future__ import annotations

__all__ = ["SentenceSplitter"]

_TERMINATORS = ".!?…\n"
_CLOSERS = "\"'”’)]»"
_ABBREVIATIONS = frozenset({"mr", "mrs", "ms", "dr", "prof", "st", "vs", "etc", "e.g", "i.e", "jr", "sr", "no"})


class SentenceSplitter:
    """Cuts streamed text into sentences.

    A sentence ends at ``. ! ? …`` or a newline. A ``.`` between digits (``3.5``) is not a cut, and a
    terminator at the very end of the buffered text right after a digit waits for the next chunk.
    Text longer than ``max_chars`` is cut at the last space before the limit. :meth:`flush` returns
    whatever is left (the caller also flushes after a pause with no new text).
    """

    def __init__(self, max_chars: int = 120) -> None:
        if max_chars < 8:
            raise ValueError("max_chars must be at least 8")
        self.max_chars = max_chars
        self._buf = ""

    @property
    def pending(self) -> str:
        """Text received but not yet returned as a sentence."""
        return self._buf

    def push(self, text: str) -> list[str]:
        """Adds a chunk; returns the sentences it completed (possibly none)."""
        if text:
            self._buf += text
        out: list[str] = []
        while True:
            cut = self._find_cut()
            if cut is None:
                break
            piece, self._buf = self._buf[:cut], self._buf[cut:]
            _add(out, piece)
        return out

    def flush(self) -> str | None:
        """Returns the remaining text as a sentence (or ``None`` if there is nothing to sign)."""
        piece, self._buf = self._buf, ""
        out: list[str] = []
        _add(out, piece)
        return out[0] if out else None

    def clear(self) -> None:
        self._buf = ""

    def _find_cut(self) -> int | None:
        buf = self._buf
        n = len(buf)
        i = 0
        while i < n:
            ch = buf[i]
            if ch in _TERMINATORS:
                if ch == "." and 0 < i and buf[i - 1].isdigit():
                    if i + 1 < n and buf[i + 1].isdigit():
                        i += 1
                        continue
                    if i + 1 == n:
                        return self._length_cut()  # "3." may still become "3.5"
                if ch == "." and _word_before(buf, i).lower() in _ABBREVIATIONS:
                    i += 1
                    continue
                end = i + 1
                while end < n and (buf[end] in _TERMINATORS or buf[end] in _CLOSERS) and buf[end] != "\n":
                    end += 1
                if ch != "\n" and end < n and not buf[end].isspace():
                    # "e.g" / "U.S" style: only cut when followed by whitespace or the end.
                    i = end
                    continue
                return end
            if i >= self.max_chars:
                return self._length_cut()
            i += 1
        return self._length_cut()

    def _length_cut(self) -> int | None:
        if len(self._buf) <= self.max_chars:
            return None
        space = self._buf.rfind(" ", 0, self.max_chars + 1)
        return space + 1 if space > 0 else self.max_chars


def _word_before(buf: str, i: int) -> str:
    j = i
    while j > 0 and not buf[j - 1].isspace():
        j -= 1
    return buf[j:i]


def _add(out: list[str], piece: str) -> None:
    s = " ".join(piece.split())
    if any(c.isalnum() for c in s):
        out.append(s)
