from cultureclubdb.scrape.arsef_pdf import index_rows

H = 792.0


def page(cols, wrap=None, page_number=True):
    """Synthetic index page: numbers right-aligned at each column's right edge (70, 245, 416), names start 4pt after them."""
    words = [(53, 98, 59, 71, "ARSEF"), (102, 151, 59, 71, "Number")]           # running header: above the body band
    for edge, rows in zip((70, 245, 416), cols):
        for i, (num, name) in enumerate(rows):
            top = 86 + 9 * i
            w = 5 * len(str(num))
            words.append((edge - w, edge, top, top + 8, str(num)))
            for j, part in enumerate(name.split(" ")):
                words.append((edge + 4 + 40 * j, edge + 40 + 40 * j, top, top + 8, part)) if name else None
    if page_number:
        words.append((298, 312, 741, 750.6, "572"))                            # page number sits low on the page, near the body
    return words


def test_index_rows_right_aligned_numbers_wrapped_names_and_page_number():
    c1 = [(n, "Beauveria bassiana") for n in range(1, 11)]
    c2 = [(n, "Metarhizium anisopliae sensu lato") for n in range(122, 132)]
    c3 = [(n, "Batkoa gigantea") for n in range(214, 224)]
    c2[3] = (125, "Arthrobotrys oligo- spora")
    c3[0] = (214, "")                                                          # a strain with no name in the PDF
    got = dict(index_rows(page([c1, c2, c3]), H))
    assert len(got) == 30
    assert got[1] == "Beauveria bassiana" and got[3] == "Beauveria bassiana"
    assert got[122] == "Metarhizium anisopliae sensu lato"
    assert got[125] == "Arthrobotrys oligospora"                               # hyphenated wrap rejoined
    assert got[214] == ""                                                      # blank stays blank (and does not swallow its neighbour)
    assert got[215] == "Batkoa gigantea"
    assert 572 not in got and got[223] == "Batkoa gigantea"                     # the page number is not a strain or a name suffix


def test_wide_numbers_stay_in_their_own_column():
    c1 = [(n, "Isaria farinosa") for n in range(9990, 10000)]
    c2 = [(n, "Isaria fumosorosea") for n in range(10100, 10110)]
    got = dict(index_rows(page([c1, c2], page_number=False), H))
    assert got[9995] == "Isaria farinosa" and got[10100] == "Isaria fumosorosea" and len(got) == 20
