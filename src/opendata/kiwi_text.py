"""Shared text normalisation for KIWI open-data inputs.

The KIWI disc stores text as ISO-8859-1. Everything we emit is uppercased and
guaranteed Latin-1 encodable: characters outside Latin-1 are transliterated
(NFKD + strip combining marks, plus a small table of typographic punctuation),
and anything still unencodable is dropped.
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import unicodedata

_PUNCT = {
    "‘": "'", "’": "'", "‚": "'", "‛": "'", "ʼ": "'",
    "“": '"', "”": '"', "„": '"',
    "–": "-", "—": "-", "‒": "-", "−": "-", "‐": "-", "‑": "-",
    "…": "...", " ": " ", " ": " ", " ": " ", "​": "",
    "Œ": "OE", "œ": "OE", "Ł": "L", "ł": "L", "ı": "I",
    "№": "NO", "™": "", "®": "",
}


def latin1_upper(s):
    """Uppercase, collapse whitespace, transliterate to ISO-8859-1."""
    if not s:
        return ""
    out = []
    for ch in s.upper():
        if ch in _PUNCT:
            out.append(_PUNCT[ch])
            continue
        try:
            ch.encode("latin-1")
            out.append(ch)
            continue
        except UnicodeEncodeError:
            pass
        dec = "".join(c for c in unicodedata.normalize("NFKD", ch)
                      if not unicodedata.combining(c))
        try:
            dec.encode("latin-1")
            out.append(dec.upper())
        except UnicodeEncodeError:
            pass  # drop (emoji, CJK, ...)
    # strip control chars, collapse whitespace
    s = "".join(c for c in "".join(out) if c >= " " and not ("\x7f" <= c <= "\x9f"))
    return " ".join(s.split())

