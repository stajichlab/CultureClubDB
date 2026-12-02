from pathlib import Path

import pytest

from cultureclubdb.accession import normalize

VECTORS = Path(__file__).parent / "vectors" / "nrrl_ids.tsv"


def cases():
    out = []
    for ln in VECTORS.read_text(encoding="utf-8").splitlines():
        raw, _, exp = ln.partition("\t")
        out.append(pytest.param(raw, exp, id=repr(raw)))
    return out


@pytest.mark.parametrize("raw,expected", cases())
def test_vectors(raw, expected):
    if expected == "ERROR":
        with pytest.raises(ValueError):
            normalize(raw)
    else:
        assert normalize(raw) == expected
