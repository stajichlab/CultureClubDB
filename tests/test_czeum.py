import email.message
from pathlib import Path

import pytest

from cultureclubdb.scrape import czeum_mhtml as cz


def make_card(sid, rec_id="", genus="", species="", order="", substrate="", collector="", country="", img=""):
    rec_id = rec_id or sid
    href = f'https://czeum.herb.lsa.umich.edu/?page_id=254&amp;recordid={rec_id}' if rec_id else ""
    link_html = f'<a href="{href}"><h2>{sid}</h2></a>' if href else f'<h2>{sid}</h2>'
    img_src = img or "https://czeum.herb.lsa.umich.edu/images/CZEUM_logo.jpg"
    return (
        f'<li class="card-detail">'
        f'{link_html}'
        f'<div class="card headline"><img class="card-image" alt="image" src="{img_src}"></div>'
        f'<div class="detail-list">'
        f'<p>Genus: {genus}</p>'
        f'<p>Species: {species}</p>'
        f'<p>Order: {order}</p>'
        f'<p>Substrate/Host: {substrate}</p>'
        f'<p>Collector: {collector}</p>'
        f'<p>Country: {country}</p>'
        f'</div>'
        f'</li>'
    )


def make_page(*cards):
    return (
        '<!DOCTYPE html><html><body>'
        '<div id="display-gallery">'
        '<ul id="gallery_ul" class="flex cards">'
        + "".join(cards)
        + '</ul></div></body></html>'
    )


def write_mhtml(path, html):
    m = email.message.EmailMessage()
    m.set_content(html, subtype="html")
    m.add_related(b"\xff\xd8\xff\xe0", "image", "jpeg", cid="img1")
    path.write_bytes(m.as_bytes())


def test_cards_happy_path_and_placeholders():
    html = make_page(
        make_card("JEL0005", genus="Geranomyces", species="variabilis", order="Spizellomycetales",
                  substrate="pollen", collector="Joyce E. Longcore", country="USA"),
        make_card("AF06", rec_id="AF06", genus="no data", species="-", order="Rhizophydiales",
                  substrate="unknown", collector="Allen Meyer", country="Bolivia"),
        make_card("AF11", rec_id="AF11", genus="", species="", order="Lobulomycetales",
                  substrate="n/a", collector="Allen  \n  Meyer", country="Peru"),
    )
    rows, n = cz.parse_cards(html)
    assert n == 3
    assert len(rows) == 3

    r0 = rows[0]
    assert r0["strain_id"] == "JEL0005"
    assert r0["record_id"] == "JEL0005"
    assert r0["name"] == "Geranomyces variabilis"
    assert r0["genus"] == "Geranomyces"
    assert r0["species"] == "variabilis"
    assert r0["order"] == "Spizellomycetales"
    assert r0["substrate"] == "pollen"
    assert r0["collector"] == "Joyce E. Longcore"
    assert r0["country"] == "USA"

    r1 = rows[1]
    assert r1["strain_id"] == "AF06"
    assert r1["genus"] == ""       # "no data" placeholder cleaned
    assert r1["species"] == ""     # "-" placeholder cleaned
    assert r1["name"] == ""
    assert r1["order"] == "Rhizophydiales"
    assert r1["substrate"] == ""   # "unknown" placeholder cleaned
    assert r1["country"] == "Bolivia"

    r2 = rows[2]
    assert r2["strain_id"] == "AF11"
    assert r2["collector"] == "Allen Meyer"  # whitespace collapsed
    assert r2["substrate"] == ""             # "n/a" placeholder cleaned


def test_template_rows_and_empty_id_skipped():
    html = make_page(
        make_card("JEL0005", genus="Geranomyces", species="variabilis"),
        make_card("", genus="Unknown", species="sp"),
        make_card("{{ item.strain_id }}", genus="{{ item.genus }}", species="{{ item.species }}"),
    )
    rows, n = cz.parse_cards(html)
    assert n == 3
    assert len(rows) == 1
    assert rows[0]["strain_id"] == "JEL0005"


def test_duplicates_across_cards_fill_gaps():
    # Card 1 has genus/species, Card 2 for same strain has order and country
    card1 = make_card("UM802", genus="Chytridium", species="sphaerocarpum")
    card2 = make_card("UM802", order="Chytridiales", country="USA")
    html = make_page(card1, card2)
    rows, n = cz.parse_cards(html)
    assert n == 2
    assert len(rows) == 1
    r = rows[0]
    assert r["strain_id"] == "UM802"
    assert r["name"] == "Chytridium sphaerocarpum"
    assert r["genus"] == "Chytridium"
    assert r["order"] == "Chytridiales"
    assert r["country"] == "USA"


def test_merge_across_lists():
    list1 = [{"strain_id": "AF16", "name": "Geranomyces variabilis", "genus": "Geranomyces", "species": "variabilis",
              "record_id": "AF16", "order": "", "substrate": "", "collector": "", "country": ""}]
    list2 = [{"strain_id": "AF16", "name": "", "genus": "", "species": "", "record_id": "",
              "order": "Spizellomycetales", "substrate": "pollen", "collector": "", "country": "USA"},
             {"strain_id": "AF03", "name": "", "genus": "", "species": "", "record_id": "AF03",
              "order": "", "substrate": "", "collector": "", "country": ""}]
    merged = cz.merge([list1, list2])
    assert len(merged) == 2
    by_id = {r["strain_id"]: r for r in merged}
    assert by_id["AF16"]["genus"] == "Geranomyces"
    assert by_id["AF16"]["order"] == "Spizellomycetales"
    assert by_id["AF16"]["substrate"] == "pollen"
    assert by_id["AF16"]["country"] == "USA"
    assert by_id["AF03"]["strain_id"] == "AF03"


def test_layout_change_raises_value_error():
    with pytest.raises(ValueError, match="layout may have changed"):
        cz.parse_cards("<html><body><p>Unrelated page with no gallery or cards</p></body></html>")


def test_reading_both_html_and_mhtml(tmp_path):
    card = make_card("JEL0005", genus="Geranomyces", species="variabilis")
    html_content = make_page(card)

    # 1. Plain HTML file
    html_file = tmp_path / "page.html"
    html_file.write_text(html_content, encoding="utf-8")
    assert "JEL0005" in cz.html_from_file(html_file)

    # 2. MHTML file
    mhtml_file = tmp_path / "page.mhtml"
    write_mhtml(mhtml_file, html_content)
    assert "JEL0005" in cz.html_from_file(mhtml_file)

    # 3. Invalid MHTML without text/html
    empty_mhtml = tmp_path / "bad.mhtml"
    m = email.message.EmailMessage()
    m.set_content(b"\x00\x01", maintype="application", subtype="octet-stream")
    empty_mhtml.write_bytes(m.as_bytes())
    with pytest.raises(ValueError, match="no text/html part"):
        cz.html_from_file(empty_mhtml)


def test_cli_writes_sorted_csv_and_exit_codes(tmp_path):
    p1 = tmp_path / "1.mhtml"
    p2 = tmp_path / "2.html"
    # p1 has JEL0005 and AF16
    write_mhtml(p1, make_page(
        make_card("JEL0005", genus="Geranomyces", species="variabilis"),
        make_card("AF16", genus="Geranomyces", species="variabilis"),
    ))
    # p2 has AF03 and extra info for AF16
    p2.write_text(make_page(
        make_card("AF03"),
        make_card("AF16", order="Spizellomycetales", country="USA"),
    ), encoding="utf-8")

    out_csv = tmp_path / "czeum.csv"
    assert cz.main(["--mhtml", str(p1), str(p2), "--out", str(out_csv)]) == 0

    lines = out_csv.read_text(encoding="utf-8").splitlines()
    assert lines[0] == ",".join(cz.COLUMNS)
    # Check sorting: AF03, AF16, JEL0005
    strains = [line.split(",")[0] for line in lines[1:]]
    assert strains == ["AF03", "AF16", "JEL0005"]

    # Check AF16 gap fill from p2
    af16_line = [l for l in lines if l.startswith("AF16,")][0]
    assert "Spizellomycetales" in af16_line
    assert "USA" in af16_line

    # Test exit code 2 when page has gallery layout but 0 strain cards
    empty_page = tmp_path / "empty.html"
    empty_page.write_text(make_page(), encoding="utf-8")
    assert cz.main(["--mhtml", str(empty_page), "--out", str(tmp_path / "empty.csv")]) == 2

    # Test exit code 2 on layout error
    broken_page = tmp_path / "broken.html"
    broken_page.write_text("<html><body>no gallery here</body></html>", encoding="utf-8")
    assert cz.main(["--mhtml", str(broken_page), "--out", str(tmp_path / "broken.csv")]) == 2
