"""OC014 leftovers: legacy plaintext, load_user guard, and small bugs."""
import csv
import json
import os
import re

from werkzeug.security import generate_password_hash

from datamanagement.csv_data_manager import CsvStorage
from datamanagement.json_data_manager import HASH_PREFIXES, JsonStorage
from user.user_instance import User
from tests.conftest import add_movie, csrf_from, signup_and_signin


def _write_csv_legacy_user(password="legacypw", movies=""):
    """Create a CSV users.csv with a single plaintext-password user."""
    storage = CsvStorage("movies")
    with open(storage._user_file, "w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["id", "name", "username", "email", "password", "movies"],
        )
        writer.writeheader()
        writer.writerow(
            {
                "id": "1",
                "name": "Old Csv",
                "username": "oldcsv",
                "email": "oldcsv@example.com",
                "password": password,
                "movies": movies,
            }
        )
    return storage


def _read_csv_users():
    """Return list of user rows from users.csv."""
    path = CsvStorage("movies")._user_file
    with open(path, encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _write_json_user(password, hashed=False):
    """Create a JSON user with either plaintext or hashed password."""
    storage = JsonStorage("movies")
    stored_pw = generate_password_hash(password) if hashed else password
    with open(storage._filename, "w", encoding="utf-8") as handle:
        json.dump(
            {
                "version": 1.0,
                "users": {
                    "1": {
                        "id": 1,
                        "name": "Old Json",
                        "username": "oldjson",
                        "email": "oldjson@example.com",
                        "password": stored_pw,
                        "movies": [],
                    }
                },
            },
            handle,
        )
    return storage


def _write_registry_entry(username="oldjson", password="legacypw", user_id=1):
    """Write a registry.json file with a plaintext password entry."""
    os.makedirs(User.registry_dir, exist_ok=True)
    with open(User.registry_file, "w", encoding="utf-8") as handle:
        json.dump(
            {
                username: {
                    "name": "Old Json",
                    "password": password,
                    "id": user_id,
                }
            },
            handle,
        )


def _signin(client, username, password, storage):
    """Submit the frontend sign-in form."""
    token = csrf_from(client, "/signin")
    return client.post(
        "/signin",
        data={
            "username": username,
            "password": password,
            "storage": storage,
            "csrf_token": token,
        },
    )


# --- 1.1.2a: CSV legacy plaintext ---


def test_csv_legacy_plaintext_user_can_sign_in_and_is_rehashed(client):
    """Legacy plaintext CSV entry: sign-in works once, then row is hashed."""
    _write_csv_legacy_user("legacypw")
    resp = _signin(client, "oldcsv", "legacypw", "csv")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/movies")
    rows = _read_csv_users()
    assert len(rows) == 1
    assert rows[0]["password"] != "legacypw"
    assert rows[0]["password"].startswith(HASH_PREFIXES)
    # Second sign-in verifies against the new hash
    client.post("/signout", data={"csrf_token": csrf_from(client, "/dashboard")})
    assert _signin(client, "oldcsv", "legacypw", "csv").status_code == 302


def test_csv_legacy_plaintext_wrong_password_rejected_and_not_rehashed(client):
    """Wrong password against a legacy CSV entry fails and leaves row untouched."""
    _write_csv_legacy_user("legacypw")
    resp = _signin(client, "oldcsv", "wrongpw", "csv")
    assert resp.status_code == 200
    rows = _read_csv_users()
    assert rows[0]["password"] == "legacypw"


def test_csv_check_password_handles_plaintext_without_exception():
    """CsvStorage.check_password returns a bool for legacy data instead of raising."""
    storage = _write_csv_legacy_user("legacypw")
    assert storage.check_password(1, "wrongpw") is False
    assert storage.check_password(1, "legacypw") is True


# --- 1.1.2b: registry.json scrub ---


def test_registry_scrubbed_on_legacy_json_signin(client):
    """Legacy JSON user with plaintext registry.json gets scrubbed on sign-in."""
    _write_json_user("legacypw", hashed=False)
    _write_registry_entry("oldjson", "legacypw", user_id=1)
    resp = _signin(client, "oldjson", "legacypw", "json")
    assert resp.status_code == 302
    with open(User.registry_file, encoding="utf-8") as handle:
        reg = json.load(handle)
    stored = reg["oldjson"]["password"]
    assert stored != "legacypw"
    assert stored.startswith(HASH_PREFIXES)


def test_registry_scrubbed_on_hashed_json_signin(client):
    """Hashed JSON user with plaintext registry.json gets scrubbed on sign-in."""
    _write_json_user("legacypw", hashed=True)
    _write_registry_entry("oldjson", "legacypw", user_id=1)
    resp = _signin(client, "oldjson", "legacypw", "json")
    assert resp.status_code == 302
    with open(User.registry_file, encoding="utf-8") as handle:
        reg = json.load(handle)
    stored = reg["oldjson"]["password"]
    assert stored != "legacypw"
    assert stored.startswith(HASH_PREFIXES)


def test_json_signin_works_without_registry_file(client):
    """Sign-in succeeds even when registry.json does not exist."""
    _write_json_user("legacypw", hashed=True)
    if os.path.exists(User.registry_file):
        os.remove(User.registry_file)
    resp = _signin(client, "oldjson", "legacypw", "json")
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/movies")


def test_json_signin_succeeds_when_registry_unreadable_or_unwritable(client, monkeypatch):
    """Unreadable or unwritable registry.json never blocks a verified JSON sign-in."""
    import builtins

    _write_json_user("legacypw", hashed=True)
    _write_registry_entry("oldjson", "legacypw", user_id=1)

    real_open = builtins.open

    def fail_on_registry_read(file, mode="r", *args, **kwargs):
        if os.path.abspath(str(file)) == os.path.abspath(User.registry_file) and "r" in mode:
            raise PermissionError("unreadable")
        return real_open(file, mode, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", fail_on_registry_read)
    resp = _signin(client, "oldjson", "legacypw", "json")
    assert resp.status_code == 302

    client.post("/signout", data={"csrf_token": csrf_from(client, "/dashboard")})

    def fail_on_registry_write(file, mode="r", *args, **kwargs):
        if os.path.abspath(str(file)) == os.path.abspath(User.registry_file) and "w" in mode:
            raise PermissionError("unwritable")
        return real_open(file, mode, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", fail_on_registry_write)
    resp = _signin(client, "oldjson", "legacypw", "json")
    assert resp.status_code == 302


# --- 1.1.2c: load_user KeyError ---


def test_frontend_load_user_without_session_user_redirects_not_500(client):
    """Stale _user_id cookie without session['user'] redirects to signin."""
    with client.session_transaction() as sess:
        sess["_user_id"] = "1"
        sess["_fresh"] = True
        sess.pop("user", None)
    resp = client.get("/movies")
    assert resp.status_code == 302
    assert "/signin" in resp.headers["Location"]


def test_api_load_user_without_session_user_unauthorized_not_500(api_client):
    """API stale _user_id cookie without session['user'] does not 500."""
    with api_client.session_transaction() as sess:
        sess["_user_id"] = "1"
        sess["_fresh"] = True
        sess.pop("user", None)
    resp = api_client.get("/api/users")
    assert resp.status_code in (302, 401)


# --- 1.1.4a: CSV delete_movie_from_user_list returns None ---


def test_csv_delete_movie_from_user_list_returns_message(client):
    """CsvStorage.delete_movie_from_user_list returns '<Title> deleted.'."""
    signup_and_signin(client, "csv")
    add_movie(client)
    msg = CsvStorage("movies").delete_movie_from_user_list(1, 1)
    assert msg == "Fake Movie deleted."


# --- 1.1.4b: user_movies.html stray query string ---


def test_user_movies_add_review_link_has_no_user_id_query(client):
    """Add Review link on user_movies.html has no stray ?user_id= query."""
    signup_and_signin(client, "sqlite")
    add_movie(client)
    resp = client.get("/users/1/movies")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert 'href="/add_review/movie/1"' in html
    assert not re.search(r"/add_review/movie/1\?user_id=", html)


# --- 1.1.4d: API AttributeError for JSON/CSV ---


def test_api_users_and_movies_for_json_storage(client, api_client):
    """GET /api/users and /api/users/<id>/movies work for JSON storage without password."""
    signup_and_signin(client, "json", username="jsonuser", password="pw123")
    add_movie(client)
    with api_client.session_transaction() as sess:
        sess["_user_id"] = "1"
        sess["_fresh"] = True
        sess["user"] = {"username": "jsonuser", "storage": "json"}

    users_resp = api_client.get("/api/users")
    assert users_resp.status_code == 200
    users_data = users_resp.get_json()
    assert len(users_data) == 1
    assert "password" not in users_data[0]
    assert "movies" not in users_data[0]
    assert users_data[0]["username"] == "jsonuser"

    uid = users_data[0]["id"]
    movies_resp = api_client.get(f"/api/users/{uid}/movies")
    assert movies_resp.status_code == 200
    movies_data = movies_resp.get_json()
    assert len(movies_data) == 1
    assert movies_data[0]["Title"] == "Fake Movie"


def test_api_users_and_movies_for_csv_storage(client, api_client):
    """GET /api/users and /api/users/<id>/movies work for CSV storage without password."""
    signup_and_signin(client, "csv", username="csvuser", password="pw123")
    add_movie(client)
    with api_client.session_transaction() as sess:
        sess["_user_id"] = "1"
        sess["_fresh"] = True
        sess["user"] = {"username": "csvuser", "storage": "csv"}

    users_resp = api_client.get("/api/users")
    assert users_resp.status_code == 200
    users_data = users_resp.get_json()
    assert len(users_data) == 1
    assert "password" not in users_data[0]
    assert "movies" not in users_data[0]
    assert users_data[0]["username"] == "csvuser"

    uid = users_data[0]["id"]
    movies_resp = api_client.get(f"/api/users/{uid}/movies")
    assert movies_resp.status_code == 200
    movies_data = movies_resp.get_json()
    assert len(movies_data) == 1
    assert movies_data[0]["Title"] == "Fake Movie"
