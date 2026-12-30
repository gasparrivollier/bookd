import pytest

from bookd.goodreads import ImportFileError, clean_review, parse_export, search_title

HEADER = (
    "Book Id,Title,Author,Author l-f,Additional Authors,ISBN,ISBN13,My Rating,Average Rating,"
    "Publisher,Binding,Number of Pages,Year Published,Original Publication Year,Date Read,"
    "Date Added,Bookshelves,Bookshelves with positions,Exclusive Shelf,My Review,Spoiler,"
    "Private Notes,Read Count,Owned Copies"
)


def csv_bytes(*rows: str, bom=True, eol="\r\n") -> bytes:
    text = eol.join([HEADER, *rows]) + eol
    return (("\ufeff" if bom else "") + text).encode()


DUNE = (
    '234,"Dune (Dune, #1)",Frank Herbert,"Herbert, Frank",,"=""0441172717""","=""9780441172719""",'
    '5,4.25,Ace,Paperback,604,2005,1965,2024/03/15,2023/12/01,"sci-fi, favs",,read,'
    '"<b>Brutal</b><br/>Lo&nbsp;amé &amp; mucho",,,1,0'
)
TOREAD = (
    '77,"El Aleph",Jorge Luis Borges,"Borges, Jorge Luis",,"=""""","=""""",0,4.4,,,,1949,1949,,'
    "2024/01/02,to-read,,to-read,,,,0,0"
)
READING = (
    "88,Rayuela: edición crítica,Julio Cortázar,,,,,3,4,,,,1963,1963,,2022/05/05,,"
    "currently-reading,,,,0,0"
)
CUSTOM = "99,Otro,Alguien,,,,,0,3,,,,2000,2000,,2020/01/01,favs,,my-custom-shelf,,,,0,0"


def test_parses_a_normal_export_with_bom_and_crlf():
    rows = parse_export(csv_bytes(DUNE, TOREAD, READING))
    assert [r.goodreads_id for r in rows] == ["234", "77", "88"]
    dune = rows[0]
    assert dune.title == "Dune (Dune, #1)" and dune.author == "Frank Herbert"
    assert dune.isbn13 == "9780441172719" and dune.isbn10 == "0441172717"
    assert dune.shelf == "read" and dune.half_stars == 10 and dune.year == 1965
    assert dune.read_on == "2024-03-15" and dune.added_on == "2023-12-01"
    assert dune.review == "Brutal\nLo amé & mucho"


def test_empty_isbn_zero_rating_and_missing_dates_become_none():
    aleph = parse_export(csv_bytes(TOREAD))[0]
    assert (aleph.isbn13, aleph.isbn10, aleph.half_stars, aleph.read_on) == (None, None, None, None)
    assert aleph.shelf == "to-read" and aleph.added_on == "2024-01-02" and aleph.review is None


def test_works_without_bom_and_with_lf():
    assert len(parse_export(csv_bytes(DUNE, bom=False, eol="\n"))) == 1


def test_unknown_shelves_are_kept_for_the_importer_to_skip():
    assert parse_export(csv_bytes(CUSTOM))[0].shelf == "my-custom-shelf"


def test_rows_without_a_title_are_dropped():
    blank = ",,,,,,,,,,,,,,,,,,read,,,,,"
    assert len(parse_export(csv_bytes(DUNE, blank))) == 1


@pytest.mark.parametrize(
    "raw,fragment",
    [
        (b"", "vac"),
        (b"\xff\xfe\x00bad", "leer"),
        (b"a,b\n1,2\n", "Goodreads"),
        (b"x" * (5 * 1024 * 1024 + 1), "5 MB"),
    ],
)
def test_bad_files_raise_friendly_spanish_errors(raw, fragment):
    with pytest.raises(ImportFileError) as err:
        parse_export(raw)
    assert fragment in str(err.value)


def test_too_many_rows_is_rejected():
    rows = [DUNE.replace("234,", f"{i},", 1) for i in range(5001)]
    with pytest.raises(ImportFileError) as err:
        parse_export(csv_bytes(*rows))
    assert "5000" in str(err.value)


def test_clean_review_strips_html_and_limits_length():
    assert clean_review("<p>Hola</p>mundo") == "Hola\nmundo"
    assert clean_review("uno<br>dos") == "uno\ndos"
    assert clean_review("   ") is None and clean_review(None) is None
    assert len(clean_review("a" * 6000)) == 5000


def test_search_title_drops_series_and_subtitle():
    assert search_title("Dune (Dune, #1)") == "Dune"
    assert search_title("Rayuela: edición crítica") == "Rayuela"
    assert search_title("(Sin título)") == "(Sin título)"


@pytest.mark.parametrize(
    "cell,expected",
    [("4.0", 8), ("3.5", 7), ("4.5", 9), ("5", 10), ("5.0", 10), ("1", 2), ("0", None),
     ("0.0", None), ("", None), ("abc", None), ("6", None), ("-2", None)],
)  # fmt: skip
def test_my_rating_accepts_goodreads_decimals(cell, expected):
    header = "Title,Author,My Rating,Exclusive Shelf\n"
    rows = parse_export(f"{header}Dune,Frank Herbert,{cell},read\n".encode())
    assert rows[0].half_stars == expected
