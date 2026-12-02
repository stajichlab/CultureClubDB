"""Country normalization. The raw value is always kept by the caller (`country_raw`); only a clean display value is produced.

Steps: drop parentheticals and trailing years/notes (`Panama(1944)`, `USA 2006`, `US()`, `Japan?`), then map known variants,
ISO-2 codes (the patent catalog) and typos through schema/countries.tsv. Anything not in the table is returned cleaned, not guessed.
`CH` is Switzerland (the patent depositors are Sandoz, Ciba and Hoffmann-La Roche, Basel). `Columbia` is read as Colombia (assumption).
"""
import re
from pathlib import Path

SCHEMA = Path(__file__).resolve().parents[2] / "schema"


def load_table(path=None):
    rows = (path or SCHEMA / "countries.tsv").read_text(encoding="utf-8").splitlines()[1:]
    return {a: c for a, c in (ln.split("\t") for ln in rows if ln)}


def clean_country(s):
    s = re.sub(r"\([^)]*\)", "", s)               # (1944), (Nov 2014), ()
    s = re.sub(r"[\s,\-]*\d{4}\s*$", "", s)       # trailing year: "Nepal 1999", "USA, 1990", "-1976"
    s = re.sub(r"\?+\s*$", "", s)                 # "Japan?"
    return s.strip(" ,-")


def normalize_country(raw, table):
    c = clean_country(str(raw).strip())
    if not re.search(r"[A-Za-z]", c):
        return ""
    hit = table.get(c.lower())
    if hit is not None:
        return "" if hit == "(unknown)" else hit
    return c
