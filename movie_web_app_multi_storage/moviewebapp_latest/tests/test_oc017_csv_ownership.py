"""OC017 regression tests: CSV storage must enforce movie ownership on update and delete."""
from types import SimpleNamespace

import pytest

from datamanagement.csv_data_manager import CsvStorage, CsvStorageErrors
from tests.conftest import add_movie, csrf_from, signup_and_signin


def test_csv_storage_update_rejects_other_users_movie(client):
    """CsvStorage.update_movie_in_user_list rejects updating another user's movie."""
    signup_and_signin(client, "csv", username="alice")
    add_movie(client)

    other_client = client.application.test_client()
    signup_and_signin(other_client, "csv", username="mallory")

    storage = CsvStorage("movies")
    form = SimpleNamespace(
        title=SimpleNamespace(data="Hijacked Title"),
        year=SimpleNamespace(data="1999"),
        rate=SimpleNamespace(data=1.0),
    )

    with pytest.raises(CsvStorageErrors):
        storage.update_movie_in_user_list(2, 1, form)

    alice_movie = storage.get_target_movie(1, 1)
    assert alice_movie is not None
    assert alice_movie["Title"] == "Fake Movie"
    assert alice_movie["Year"] == "2000"


@pytest.mark.parametrize("mallory_has_movie", [False, True])
def test_csv_storage_delete_rejects_other_users_movie(client, mallory_has_movie):
    """CsvStorage.delete_movie_from_user_list rejects deleting another user's movie."""
    signup_and_signin(client, "csv", username="alice")
    add_movie(client)

    other_client = client.application.test_client()
    signup_and_signin(other_client, "csv", username="mallory")
    if mallory_has_movie:
        add_movie(other_client)

    storage = CsvStorage("movies")
    with pytest.raises(CsvStorageErrors):
        storage.delete_movie_from_user_list(2, 1)

    assert storage.get_target_movie(1, 1) is not None
    alice_movies_col = storage._read_user_file()["users"]["1"]["movies"]
    assert "1" in alice_movies_col.split(",")
    if mallory_has_movie:
        assert storage.get_target_movie(2, 2) is not None


def test_csv_route_cannot_update_other_users_movie(client):
    """A CSV user cannot update another user's movie via /users/<id>/update_movie/<movie_id>."""
    signup_and_signin(client, "csv", username="alice")
    add_movie(client)

    other_client = client.application.test_client()
    signup_and_signin(other_client, "csv", username="mallory")
    token = csrf_from(other_client, "/movies/add")

    resp = other_client.post(
        "/users/2/update_movie/1",
        data={
            "title": "Hijacked Title",
            "year": "1999",
            "rate": "1.0",
            "csrf_token": token,
        },
    )

    assert "WARNING!" in resp.get_data(as_text=True)
    alice_movie = CsvStorage("movies").get_target_movie(1, 1)
    assert alice_movie is not None
    assert alice_movie["Title"] == "Fake Movie"


def test_csv_route_cannot_delete_other_users_movie(client):
    """A CSV user cannot delete another user's movie via /users/<id>/delete_movie/<movie_id>."""
    signup_and_signin(client, "csv", username="alice")
    add_movie(client)

    other_client = client.application.test_client()
    signup_and_signin(other_client, "csv", username="mallory")
    add_movie(other_client)
    token = csrf_from(other_client, "/movies/add")

    resp = other_client.post("/users/2/delete_movie/1", data={"csrf_token": token})

    assert "WARNING!" in resp.get_data(as_text=True)
    storage = CsvStorage("movies")
    assert storage.get_target_movie(1, 1) is not None
    assert storage.get_target_movie(2, 2) is not None


def test_csv_route_owner_can_update_and_delete_own_movie(client):
    """A CSV user can update and delete their own movie without affecting other users."""
    signup_and_signin(client, "csv", username="alice")
    add_movie(client)

    other_client = client.application.test_client()
    signup_and_signin(other_client, "csv", username="mallory")
    add_movie(other_client)

    update_token = csrf_from(client, "/users/1/update_movie/1")
    update_resp = client.post(
        "/users/1/update_movie/1",
        data={
            "title": "Updated Title",
            "year": "2024",
            "rate": "8.5",
            "csrf_token": update_token,
        },
    )
    assert update_resp.status_code == 302

    storage = CsvStorage("movies")
    alice_movie = storage.get_target_movie(1, 1)
    assert alice_movie is not None
    assert alice_movie["Title"] == "Updated Title"
    assert alice_movie["Year"] == "2024"
    assert str(alice_movie["imdbRating"]) == "8.5"
    assert storage.get_target_movie(2, 2)["Title"] == "Fake Movie"

    delete_token = csrf_from(client, "/movies")
    delete_resp = client.post("/users/1/delete_movie/1", data={"csrf_token": delete_token})
    assert delete_resp.status_code == 302

    assert storage.get_target_movie(1, 1) is None
    assert storage.get_target_movie(2, 2) is not None
