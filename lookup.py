"""Offline word meanings read straight from the WordNet files (plain Python)."""
import os
import re
import sys
from functools import lru_cache

BASE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(BASE, "wordnet")

FILES = {"n": "noun", "v": "verb", "a": "adj", "r": "adv"}
NAMES = {"n": "noun", "v": "verb", "a": "adjective", "r": "adverb"}
ENDINGS = {
    "n": [("s", ""), ("ses", "s"), ("ves", "f"), ("xes", "x"), ("zes", "z"),
          ("ches", "ch"), ("shes", "sh"), ("men", "man"), ("ies", "y")],
    "v": [("s", ""), ("ies", "y"), ("es", "e"), ("es", ""), ("ed", "e"),
          ("ed", ""), ("ing", "e"), ("ing", "")],
    "a": [("er", ""), ("est", ""), ("er", "e"), ("est", "e")],
    "r": [],
}


def clean_word(text):
    """Return a single lowercase English word, or None."""
    text = text.strip().strip(".,;:!?\"'()[]{}“”‘’—–-…").replace("’", "'")
    if text.lower().endswith("'s"):
        text = text[:-2]
    if len(text) > 40 or not re.fullmatch(r"[A-Za-z]+(?:['-][A-Za-z]+)*", text):
        return None
    return text.lower()


def _lines(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as f:
        for line in f:
            if not line.startswith(" "):  # skip the licence header
                yield line.split()


@lru_cache(maxsize=None)
def _load():
    index, forms, counts = {}, {}, {}
    for pos, name in FILES.items():
        index[pos] = {p[0]: p[-int(p[2]):] for p in _lines("index." + name)}
        forms[pos] = {p[0]: p[1:] for p in _lines(name + ".exc")}
    for key, number, count in _lines("cntlist.rev"):
        lemma, rest = key.split("%")
        pos = {"1": "n", "2": "v", "3": "a", "4": "r", "5": "a"}[rest[0]]
        counts[lemma, pos, int(number)] = int(count)
    return index, forms, counts


def meanings(word, limit=2):
    """Return up to `limit` (part of speech, base word, definition), common first."""
    index, forms, counts = _load()
    found = []
    for pos in FILES:
        bases = [word] + forms[pos].get(word, [])
        bases += [word[:-len(old)] + new for old, new in ENDINGS[pos]
                  if word.endswith(old)]
        for base in dict.fromkeys(bases):
            for number, offset in enumerate(index[pos].get(base, []), 1):
                found.append((counts.get((base, pos, number), 0), pos, base, offset))
    found.sort(key=lambda item: item[0], reverse=True)

    results, seen = [], set()
    for _, pos, base, offset in found:
        if (pos, offset) in seen:
            continue
        seen.add((pos, offset))
        with open(os.path.join(DATA, "data." + FILES[pos]), "rb") as f:
            f.seek(int(offset))
            gloss = f.readline().decode("utf-8").split("|", 1)[1]
        results.append((NAMES[pos], base, gloss.split('; "')[0].strip(" ;\n")))
        if len(results) == limit:
            break
    return results
