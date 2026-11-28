import pytest

from talksign import SentenceSplitter


def feed(s: SentenceSplitter, chunks):
    out = []
    for c in chunks:
        out += s.push(c)
    return out


def test_basic_terminators():
    s = SentenceSplitter()
    assert feed(s, ["Hello there. How", " are you? Great", "! Wait…", " ok\nnext"]) == [
        "Hello there.",
        "How are you?",
        "Great!",
        "Wait…",
        "ok",
    ]
    assert s.flush() == "next"
    assert s.flush() is None


def test_token_by_token():
    s = SentenceSplitter()
    text = "Hi! I am fine. Thanks"
    assert feed(s, list(text)) == ["Hi!", "I am fine."]
    assert s.pending == " Thanks"


def test_decimals_and_abbreviations():
    s = SentenceSplitter()
    assert feed(s, ["It costs 3", ".", "5 dollars. Ask Dr. Who, e.g. now. Done"]) == [
        "It costs 3.5 dollars.",
        "Ask Dr. Who, e.g. now.",
    ]
    assert s.flush() == "Done"


def test_closing_quotes_and_runs():
    s = SentenceSplitter()
    assert feed(s, ['He said "stop!" Then?! fine']) == ['He said "stop!"', "Then?!"]


def test_max_chars_cuts_at_space():
    s = SentenceSplitter(max_chars=20)
    out = feed(s, ["one two three four five six seven eight"])
    assert all(len(x) <= 20 for x in out) and out[0] == "one two three four"
    assert " ".join(out + [s.flush() or ""]).split() == "one two three four five six seven eight".split()


def test_long_word_hard_cut_and_punct_only():
    s = SentenceSplitter(max_chars=10)
    assert feed(s, ["x" * 25]) == ["x" * 10, "x" * 10]
    s2 = SentenceSplitter()
    assert feed(s2, ["... !!! ", "\n\n"]) == []
    with pytest.raises(ValueError):
        SentenceSplitter(max_chars=3)
