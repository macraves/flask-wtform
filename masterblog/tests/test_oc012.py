"""Regression tests for case OC012 (masterblog leftovers)."""

from concurrent.futures import ThreadPoolExecutor
import json
import re
import threading

import pytest

import app as app_module
import json_post_management
from conftest import SEED, get_token


def load(path):
    """Read the JSON data file."""
    return json.loads(path.read_text(encoding="utf-8"))


# --- 1.2.1 Robustness ---


@pytest.mark.parametrize(
    "payload",
    [
        "[{}]",
        "[1]",
        '[{"id": "x"}]',
        '[{"id": null}]',
        '[{"id": true}]',
        '[{"id": -1}]',
    ],
)
def test_malformed_list_items_do_not_500_or_overwrite(client, data_file, payload):
    """Malformed items inside a valid JSON list must mark the file corrupt, not 500."""
    data_file.write_text(payload, encoding="utf-8")
    token = get_token(client)

    assert client.get("/blogs").status_code == 200
    assert client.get("/blogs/1").status_code == 404
    resp = client.post(
        "/blog_add",
        data={"csrf_token": token, "author": "a", "title": "t", "content": "c"},
    )
    assert resp.status_code == 503
    assert data_file.read_text(encoding="utf-8") == payload


def test_concurrent_adds_produce_unique_ids_without_lost_writes(data_file):
    """Concurrent POST /blog_add calls must assign unique IDs and lose no writes."""
    app_module.app.config.update(TESTING=True, PROPAGATE_EXCEPTIONS=False)
    workers = 12
    barrier = threading.Barrier(workers)

    def worker(i):
        c = app_module.app.test_client()
        token = get_token(c)
        barrier.wait()
        return c.post(
            "/blog_add",
            data={
                "csrf_token": token,
                "author": f"Author {i}",
                "title": f"Title {i}",
                "content": f"Body {i}",
            },
        ).status_code

    with ThreadPoolExecutor(max_workers=workers) as pool:
        statuses = list(pool.map(worker, range(workers)))

    assert statuses == [302] * workers
    posts = load(data_file)
    ids = [p["id"] for p in posts]
    assert len(posts) == len(SEED) + workers
    assert len(set(ids)) == len(posts)
    counter = int((data_file.parent / "blogs.json.next_id").read_text(encoding="utf-8").strip())
    assert counter == max(ids) + 1


def test_save_is_atomic_on_write_failure(data_file, monkeypatch):
    """A failure during JSON serialization must leave the existing data file intact."""
    original = data_file.read_text(encoding="utf-8")
    store = json_post_management.JsonBlog(file_path=str(data_file))

    def broken_dump(obj, handle, **kwargs):
        handle.write('[{"id": ')
        handle.flush()
        raise OSError("simulated write failure")

    monkeypatch.setattr(json_post_management.json, "dump", broken_dump)

    with pytest.raises(OSError, match="simulated write failure"):
        store.append_to_blogs({"author": "Ann", "title": "Fail", "content": "body"})

    assert data_file.read_text(encoding="utf-8") == original
    leftover_tmps = [p for p in data_file.parent.iterdir() if p.name.startswith(".tmp_")]
    assert leftover_tmps == []


def test_blog_add_saves_once(client, data_file, monkeypatch):
    """POST /blog_add must write storage once, not twice."""
    real_save = json_post_management.JsonBlog.save_the_blog
    calls = 0

    def counting_save(self):
        nonlocal calls
        calls += 1
        return real_save(self)

    monkeypatch.setattr(json_post_management.JsonBlog, "save_the_blog", counting_save)
    token = get_token(client)
    resp = client.post(
        "/blog_add",
        data={"csrf_token": token, "author": "Ada", "title": "Once", "content": "body"},
    )
    assert resp.status_code == 302
    assert calls == 1
    assert len(load(data_file)) == len(SEED) + 1


# --- 1.2.2 Deploy safety ---


def test_oversized_request_rejected_with_413(client, data_file):
    """Requests exceeding MAX_CONTENT_LENGTH must fail with 413 and not modify data."""
    token = get_token(client)
    resp = client.post(
        "/blog_add",
        data={
            "csrf_token": token,
            "author": "Ada",
            "title": "Huge",
            "content": "x" * 100_000,
        },
    )
    assert resp.status_code == 413
    assert load(data_file) == SEED


@pytest.mark.parametrize(
    ("field", "limit"),
    [("author", 100), ("title", 200), ("content", 10_000)],
)
def test_blog_add_rejects_overlong_fields(client, data_file, field, limit):
    """Field lengths above form limits must be rejected without modifying data."""
    token = get_token(client)
    payload = {
        "csrf_token": token,
        "author": "Ada",
        "title": "Valid",
        "content": "Valid body",
    }
    payload[field] = "a" * (limit + 1)
    resp = client.post("/blog_add", data=payload)
    assert resp.status_code == 200
    assert load(data_file) == SEED


def test_blog_update_rejects_overlong_fields(client, data_file):
    """Update form must also enforce field length limits."""
    token = get_token(client, "/blogs/update/1")
    resp = client.post(
        "/blogs/update/1",
        data={
            "csrf_token": token,
            "author": "Ada",
            "title": "t" * 201,
            "content": "Valid body",
        },
    )
    assert resp.status_code == 200
    assert load(data_file) == SEED


# --- 1.2.3 Behaviour ---


def test_blog_update_preserves_content_case(client, data_file):
    """Updating a blog must not title-case or mangle content."""
    token = get_token(client, "/blogs/update/1")
    raw_content = "<b>World</b> and keep camelCase intact"
    resp = client.post(
        "/blogs/update/1",
        data={
            "csrf_token": token,
            "author": "New",
            "title": "Hello",
            "content": raw_content,
        },
    )
    assert resp.status_code == 302
    assert load(data_file)[0]["content"] == raw_content


def test_blog_like_redirects_to_blog_page(client, data_file):
    """POST /blogs/like/<id> must redirect (PRG) rather than render directly."""
    token = get_token(client)
    resp = client.post("/blogs/like/1", data={"csrf_token": token})
    assert resp.status_code == 302
    assert resp.headers["Location"].endswith("/blogs/1")
    assert load(data_file)[0]["like"] == 1


def test_blog_page_delete_form_has_confirmation(client):
    """The delete form on the blog detail page must ask for confirmation."""
    html = client.get("/blogs/1").get_data(as_text=True)
    delete_form = re.search(
        r'<form[^>]*action="[^"]*/blogs/delete/1"[^>]*>',
        html,
        re.IGNORECASE | re.DOTALL,
    )
    assert delete_form is not None
    assert "confirm(" in delete_form.group(0)
