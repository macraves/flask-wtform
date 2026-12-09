"""Regression tests for case OC013 (storage-app-user leftovers).

All storage goes to pytest ``tmp_path``; OMDb and ``input`` are mocked, so
the real registry, STORAGE folder and API are never touched.
"""
import builtins
import csv
import json

import pytest

import ioput
import movie_user_app as app
import movies_storage as ms
from storage import StorageCsv, StorageError, StorageJson


@pytest.fixture(params=[StorageJson, StorageCsv], ids=["json", "csv"])
def storage(request, tmp_path):
    """Return an empty storage of each kind rooted in tmp_path."""
    return request.param(str(tmp_path / "user"))


def _write_raw_movie(storage_obj, title, year, rating, poster="http://x/a.jpg"):
    """Write a raw movie record directly to disk, bypassing app validation."""
    if isinstance(storage_obj, StorageJson):
        with open(storage_obj._file_path, "w", encoding="utf-8") as fh:
            json.dump(
                {title: {"Year": year, "imdbRating": rating, "Poster": poster}},
                fh,
            )
    else:
        with open(storage_obj._file_path, "w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(
                fh, fieldnames=["Title", "Year", "imdbRating", "Poster"]
            )
            writer.writeheader()
            writer.writerow(
                {
                    "Title": title,
                    "Year": year,
                    "imdbRating": rating,
                    "Poster": poster,
                }
            )


# --- Step 1.3.1: ioput.read_number warnings --------------------------------


def test_read_int_shows_integer_warning_on_invalid_input(monkeypatch, capsys):
    """read_int prints the integer warning, not INVALID ENTRY, on bad input."""
    answers = iter(["not-an-int", "42"])
    monkeypatch.setattr(builtins, "input", lambda prompt="": next(answers))
    assert ioput.read_int("n: ") == 42
    out = capsys.readouterr().out
    assert "Please enter a integer number" in out
    assert "INVALID ENTRY" not in out


def test_read_float_shows_float_warning_on_invalid_input(monkeypatch, capsys):
    """read_float prints the float warning, not INVALID ENTRY, on bad input."""
    answers = iter(["not-a-float", "7.5"])
    monkeypatch.setattr(builtins, "input", lambda prompt="": next(answers))
    assert ioput.read_float("r: ") == 7.5
    out = capsys.readouterr().out
    assert "Please enter a float number" in out
    assert "INVALID ENTRY" not in out


def test_read_number_unknown_converter_shows_invalid_entry(monkeypatch, capsys):
    """Control: non-int/float converter falls back to INVALID ENTRY."""
    answers = iter(["bad", "ok"])
    monkeypatch.setattr(builtins, "input", lambda prompt="": next(answers))

    def custom_parser(text):
        if text == "bad":
            raise ValueError("nope")
        return text

    assert ioput.read_number("v: ", custom_parser) == "ok"
    assert "!!!!INVALID ENTRY!!!!" in capsys.readouterr().out


# --- Step 1.3.1: hand-edited non-numeric rating in Sort / Stat / List ------


@pytest.mark.parametrize("bad_rating", ["N/A", "abc", "", "nan", "inf"])
def test_sort_non_numeric_rating_raises_function_error(
    storage, monkeypatch, bad_rating
):
    """Hand-edited bad rating raises FunctionErrors in Sort, not ValueError."""
    _write_raw_movie(storage, "Alien", "1979", bad_rating)
    monkeypatch.setattr(builtins, "input", lambda prompt="": "asc")
    with pytest.raises(ms.FunctionErrors, match="Alien"):
        ms.get_sort_movies(storage)


@pytest.mark.parametrize(
    "bad_rating", [None, True, False, ["8.0"], pytest.param(10**400, id="overflow")]
)
def test_sort_json_non_numeric_type_raises_function_error(
    tmp_path, monkeypatch, bad_rating
):
    """Hand-edited JSON null/bool/list rating raises FunctionErrors in Sort."""
    store = StorageJson(str(tmp_path / "user"))
    _write_raw_movie(store, "Alien", "1979", bad_rating)
    monkeypatch.setattr(builtins, "input", lambda prompt="": "desc")
    with pytest.raises(ms.FunctionErrors, match="Alien"):
        ms.get_sort_movies(store)


@pytest.mark.parametrize("bad_rating", ["N/A", "abc", "", "nan", "inf"])
def test_stat_non_numeric_rating_raises_function_error(storage, bad_rating):
    """Hand-edited bad rating raises FunctionErrors in Stat, not ValueError."""
    _write_raw_movie(storage, "Alien", "1979", bad_rating)
    with pytest.raises(ms.FunctionErrors, match="Alien"):
        ms.get_stat_movies(storage)


@pytest.mark.parametrize(
    "bad_rating", [None, True, False, {"v": 8}, pytest.param(10**400, id="overflow")]
)
def test_stat_json_non_numeric_type_raises_function_error(tmp_path, bad_rating):
    """Hand-edited JSON null/bool/dict rating raises FunctionErrors in Stat."""
    store = StorageJson(str(tmp_path / "user"))
    _write_raw_movie(store, "Alien", "1979", bad_rating)
    with pytest.raises(ms.FunctionErrors, match="Alien"):
        ms.get_stat_movies(store)


def test_list_movies_handles_non_numeric_rating_without_raising(storage):
    """Control: List does not parse imdbRating as float and prints it safely."""
    _write_raw_movie(storage, "Alien", "1979", "N/A")
    out = app.MovieApp(storage).list_movies()
    assert "Alien" in out and "N/A" in out


# --- Step 1.3.1: CSV / JSON update_movie rating conversion -----------------


def test_csv_update_movie_stores_converted_float_rating(tmp_path):
    """StorageCsv.update_movie converts numeric rating to float like JSON."""
    store = StorageCsv(str(tmp_path / "user"))
    store.add_movie("Alien", "1979", 8.5, "http://x/a.jpg")
    store.update_movie("Alien", "9")
    assert store.list_movies()["Alien"]["imdbRating"] == "9.0"


@pytest.mark.parametrize(
    "bad_rating",
    ["N/A", "bad", "", None, True, "nan", "inf", pytest.param(10**400, id="overflow")],
)
def test_update_movie_rejects_invalid_rating_without_corrupting_file(
    storage, bad_rating
):
    """Both storages raise StorageError on invalid rating and keep old value."""
    storage.add_movie("Alien", "1979", 8.5, "http://x/a.jpg")
    with pytest.raises(StorageError):
        storage.update_movie("Alien", bad_rating)
    assert float(storage.list_movies()["Alien"]["imdbRating"]) == 8.5


# --- Step 1.3.2: poster URL scheme and N/A validation ----------------------


@pytest.mark.parametrize("bad_poster", ["N/A", "n/a", " N/A ", None, "", 123])
def test_html_replaces_na_or_missing_poster_with_empty_src(bad_poster):
    """OMDb N/A or empty/None poster renders as src='', not src='N/A'."""
    html_out = ms.create_movies_list_html(
        {"Alien": {"Year": "1979", "Poster": bad_poster}}
    )
    assert 'src=""' in html_out
    assert 'src="N/A"' not in html_out
    assert 'src="None"' not in html_out


def test_html_handles_missing_poster_key():
    """A movie record without a Poster key renders src='' without KeyError."""
    html_out = ms.create_movies_list_html({"Alien": {"Year": "1979"}})
    assert 'src=""' in html_out


@pytest.mark.parametrize(
    "bad_url",
    [
        "javascript:alert(1)",
        "JAVASCRIPT:alert(1)",
        "data:image/svg+xml,<svg/>",
        "file:///etc/passwd",
        "ftp://example.com/a.jpg",
        "//evil.example/a.jpg",
        "relative/poster.jpg",
        "http:///no-host",
        "http://[invalid",
        "http://a]b/x.jpg",
        "https://[1::2::3]/a.jpg",
        "http://:80/a.jpg",
        "http://user:pass@/a.jpg",
        "http://   /a.jpg",
        "http://example.com:notaport/a.jpg",
    ],
)
def test_html_rejects_non_http_poster_schemes(bad_url):
    """Only http:// and https:// URLs with a host are emitted in img src."""
    html_out = ms.create_movies_list_html(
        {"Alien": {"Year": "1979", "Poster": bad_url}}
    )
    assert 'src=""' in html_out


@pytest.mark.parametrize(
    "url,expected",
    [
        ("http://example.com/a.jpg", 'src="http://example.com/a.jpg"'),
        (
            "https://m.media-amazon.com/a.jpg?w=300&h=400",
            'src="https://m.media-amazon.com/a.jpg?w=300&amp;h=400"',
        ),
        ("HTTPS://Example.COM/a.jpg", 'src="HTTPS://Example.COM/a.jpg"'),
    ],
)
def test_html_keeps_valid_http_and_https_poster_urls(url, expected):
    """Control: valid http(s) poster URLs are preserved and HTML-escaped."""
    html_out = ms.create_movies_list_html(
        {"Alien": {"Year": "1979", "Poster": url}}
    )
    assert expected in html_out


@pytest.mark.parametrize(
    "bad_poster", ["N/A", None, "javascript:alert(1)", "file:///etc/passwd"]
)
def test_add_movie_normalizes_invalid_or_na_poster_to_empty_string(
    storage, monkeypatch, bad_poster
):
    """Add stores '' instead of OMDb 'N/A' or a non-http(s) poster URL."""
    record = {
        "Title": "Alien",
        "Year": "1979",
        "imdbRating": "8.5",
        "Poster": bad_poster,
        "Response": "True",
    }
    monkeypatch.setattr(ms, "get_by_name", lambda name: dict(record))
    monkeypatch.setattr(builtins, "input", lambda prompt="": "alien")
    assert "added successfully" in app.MovieApp(storage).add_movie()
    assert storage.list_movies()["Alien"]["Poster"] == ""


def test_add_movie_keeps_valid_https_poster(storage, monkeypatch):
    """Control: Add keeps a valid https:// poster URL unchanged."""
    url = "https://m.media-amazon.com/images/a.jpg"
    record = {
        "Title": "Alien",
        "Year": "1979",
        "imdbRating": "8.5",
        "Poster": url,
        "Response": "True",
    }
    monkeypatch.setattr(ms, "get_by_name", lambda name: dict(record))
    monkeypatch.setattr(builtins, "input", lambda prompt="": "alien")
    assert "added successfully" in app.MovieApp(storage).add_movie()
    assert storage.list_movies()["Alien"]["Poster"] == url


def test_read_int_and_float_ranged_show_type_warnings(monkeypatch, capsys):
    """read_int_ranged and read_float_ranged inherit the right type warnings."""
    int_answers = iter(["bad", "3"])
    monkeypatch.setattr(builtins, "input", lambda prompt="": next(int_answers))
    assert ioput.read_int_ranged("n: ", 1, 5) == 3
    out = capsys.readouterr().out
    assert "Please enter a integer number" in out
    assert "INVALID ENTRY" not in out

    float_answers = iter(["bad", "2.5"])
    monkeypatch.setattr(builtins, "input", lambda prompt="": next(float_answers))
    assert ioput.read_float_ranged("r: ", 0.0, 10.0) == 2.5
    out = capsys.readouterr().out
    assert "Please enter a float number" in out
    assert "INVALID ENTRY" not in out


def test_sort_and_stat_reject_non_dict_json_movie_entry(tmp_path, monkeypatch):
    """A hand-edited JSON file with a non-dict movie value raises FunctionErrors."""
    store = StorageJson(str(tmp_path / "user"))
    with open(store._file_path, "w", encoding="utf-8") as fh:
        json.dump({"Alien": "corrupt"}, fh)
    monkeypatch.setattr(builtins, "input", lambda prompt="": "asc")
    with pytest.raises(ms.FunctionErrors, match="Alien"):
        ms.get_sort_movies(store)
    with pytest.raises(ms.FunctionErrors, match="Alien"):
        ms.get_stat_movies(store)


def test_format_movie_data_rejects_overflow_rating():
    """format_movie_data raises AppError on an oversized integer rating."""
    movie = {
        "Title": "Alien",
        "Year": "1979",
        "imdbRating": 10**400,
        "Poster": "https://example.com/a.jpg",
    }
    with pytest.raises(app.AppError):
        app.MovieApp.format_movie_data(movie)
