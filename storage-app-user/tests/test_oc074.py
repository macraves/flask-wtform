"""Regression tests for case OC074 (storage-app-user unrelated bugs).

All storage goes to pytest ``tmp_path``; OMDb and ``input`` are mocked, so
the real registry, STORAGE folder and API are never touched.
"""
import builtins
import os

import pytest

import movie_user_app as app
import movies_storage as ms
from storage import StorageCsv, StorageError, StorageJson


@pytest.fixture(params=[StorageJson, StorageCsv], ids=["json", "csv"])
def storage(request, tmp_path):
    """Return an empty storage of each kind rooted in tmp_path."""
    return request.param(str(tmp_path / "user"))


@pytest.mark.parametrize("bad_name", ["", " ", "   ", "\t\n", None])
def test_read_movie_name_rejects_empty_or_non_string_without_looping(bad_name):
    """read_movie_name raises AppError immediately on empty/whitespace/None."""
    with pytest.raises(app.AppError, match="Please do not leave empty"):
        app.MovieApp.read_movie_name(bad_name)


def test_read_movie_name_strips_and_title_cases_valid_input():
    """Control: valid movie name is stripped and title-cased."""
    assert app.MovieApp.read_movie_name("  the matrix  ") == "The Matrix"


def test_movie_app_operations_reject_blank_movie_name(storage, monkeypatch):
    """add_movie, delete_movie and update_movie reject blank names without mutating storage."""
    storage.add_movie("Alien", "1979", 8.5, "https://example.com/a.jpg")
    before = storage.list_movies()

    monkeypatch.setattr(builtins, "input", lambda prompt="": "   ")
    monkeypatch.setattr(
        ms,
        "get_by_name",
        lambda name: pytest.fail("get_by_name should not be called on blank input"),
    )

    movie_app = app.MovieApp(storage)
    with pytest.raises(app.AppError, match="Please do not leave empty"):
        movie_app.add_movie()
    with pytest.raises(app.AppError, match="Please do not leave empty"):
        movie_app.delete_movie("   ")
    with pytest.raises(app.AppError, match="Please do not leave empty"):
        movie_app.update_movie("   ", 8.0)

    assert storage.list_movies() == before


def test_csv_add_movie_on_zero_byte_file_writes_header_and_row(tmp_path):
    """StorageCsv.add_movie handles a 0-byte CSV file, then appends and rejects duplicates."""
    csv_path = tmp_path / "user.csv"
    csv_path.write_text("", encoding="utf-8")

    store = StorageCsv(str(tmp_path / "user"))
    assert os.path.getsize(store._file_path) == 0

    store.add_movie("Alien", "1979", 8.5, "https://example.com/a.jpg")
    assert store.list_movies() == {
        "Alien": {
            "Year": "1979",
            "imdbRating": "8.5",
            "Poster": "https://example.com/a.jpg",
        }
    }
    first_line = csv_path.read_text(encoding="utf-8").splitlines()[0]
    assert first_line == "Title,Year,imdbRating,Poster"

    store.add_movie("Aliens", "1986", 8.4, "https://example.com/b.jpg")
    movies = store.list_movies()
    assert set(movies.keys()) == {"Alien", "Aliens"}
    assert movies["Aliens"] == {
        "Year": "1986",
        "imdbRating": "8.4",
        "Poster": "https://example.com/b.jpg",
    }

    with pytest.raises(StorageError, match="already exists"):
        store.add_movie("Alien", "1979", 8.5, "https://example.com/a.jpg")
