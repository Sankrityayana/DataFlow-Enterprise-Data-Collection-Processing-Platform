import pytest

from app.core.storage import LocalStorage, content_key


def test_put_then_get_round_trips(tmp_path):
    storage = LocalStorage(tmp_path)
    storage.put("a/b.csv", b"id\n1\n")
    assert storage.get("a/b.csv") == b"id\n1\n"
    assert storage.exists("a/b.csv")


def test_a_missing_key_is_not_reported_as_present(tmp_path):
    assert not LocalStorage(tmp_path).exists("nope.csv")


def test_a_traversal_key_is_refused(tmp_path):
    storage = LocalStorage(tmp_path)
    with pytest.raises(ValueError, match="escapes"):
        storage.put("../outside.csv", b"x")


def test_the_same_bytes_produce_the_same_key():
    first = content_key("datasets/1", b"id\n1\n", "upload.csv")
    second = content_key("datasets/1", b"id\n1\n", "upload.csv")
    assert first == second


def test_different_bytes_produce_different_keys():
    assert content_key("d", b"a", "f.csv") != content_key("d", b"b", "f.csv")


def test_the_filename_cannot_escape_its_prefix():
    key = content_key("datasets/1", b"x", "../../etc/passwd")
    assert ".." not in key
    assert key.startswith("datasets/1/")


def test_dot_runs_inside_a_filename_are_collapsed():
    # "report..csv" would otherwise leave ".." in the key, which reads as a parent hop.
    key = content_key("datasets/1", b"x", "report..csv")
    assert ".." not in key
    assert key.endswith("report.csv")
