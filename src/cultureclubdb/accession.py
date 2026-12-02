"""NRRL accession normalization. The JS normalizer in site/ must pass the same vectors (tests/vectors/nrrl_ids.tsv).

Canonical form: ``NRRL:{prefix}-{number}{suffix}`` or ``NRRL:{number}{suffix}``. The prefix is kept because namespaces
never merge by number: bare 1234, Y-1234 and B-1234 are different strains.
"""
import re
import unicodedata
from typing import NamedTuple, Optional

# Closed set, from the Phase 0 survey of the three public catalogs and the 2014 export.
PREFIXES = frozenset({"A", "Y", "YB", "B", "HD", "NRS", "ISP", "BD", "F", "WC", "S", "L"})
_RX = re.compile(r"^(?:(?P<prefix>[A-Z]{1,3})[\s-]*)?(?P<num>\d+)(?P<suffix>[A-Z0-9()\-]*(?: [A-Z][A-Z0-9]*)*)$")


class Accession(NamedTuple):
    prefix: str
    number: int
    suffix: str

    @property
    def canonical(self):
        return f"NRRL:{self.prefix + '-' if self.prefix else ''}{self.number}{self.suffix}"

    @property
    def sort_key(self):
        return (self.prefix, self.number, self.suffix)


def clean(raw):
    s = unicodedata.normalize("NFKC", str(raw)).replace("–", "-").replace("—", "-").replace("−", "-")
    s = re.sub(r"\s+", " ", s).strip().upper()
    return re.sub(r"^NRRL[\s:_-]*", "", s)


def parse(raw) -> Optional[Accession]:
    """Parse or return None. A prefix outside PREFIXES is a failure (strict, closed set)."""
    m = _RX.match(clean(raw))
    if not m or (m["prefix"] and m["prefix"] not in PREFIXES):
        return None
    return Accession(m["prefix"] or "", int(m["num"]), m["suffix"].replace(" ", ""))


def normalize(raw) -> str:
    """Canonical string, or ValueError (build time: an unknown form must fail loudly)."""
    a = parse(raw)
    if a is None:
        raise ValueError(f"unparseable NRRL accession: {raw!r}")
    return a.canonical
