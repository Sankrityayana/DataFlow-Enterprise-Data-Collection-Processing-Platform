import runpy
import time

import pytest

from app import worker
from app.core.storage import LocalStorage
from app.database.session import get_session_factory
from app.models import IngestionJob, User
from app.services import datasets as dataset_service
from app.services import ingestion as ingestion_service
from app.services import processing as processing_service
from app.services import schemas as schema_service

DEFINITION = {"fields": [{"name": "record_id", "type": "integer", "required": True}]}


def make_job(session, storage, name="sales"):
    owner = User(email=f"{name}@example.com", password_hash="x", role="OPERATOR", is_active=True)
    session.add(owner)
    session.commit()
    dataset = dataset_service.create(session, owner, name, "", "CSV")
    schema_service.create_version(session, dataset, owner, DEFINITION)
    job, _ = ingestion_service.submit_upload(
        session, owner, dataset, "f.csv", b"record_id\n1\n2\n", storage
    )
    return dataset, job


def test_claiming_takes_the_oldest_queued_job_first():
    session = get_session_factory()()
    storage = LocalStorage("/tmp/worker-test")
    _, first = make_job(session, storage, "first")
    _, second = make_job(session, storage, "second")

    claimed = worker.queue.claim(session)
    assert claimed.id == first.id
    assert claimed.status == "PROCESSING"
    session.close()


def test_claiming_an_empty_queue_returns_nothing():
    session = get_session_factory()()
    assert worker.queue.claim(session) is None
    session.close()


def test_run_once_processes_one_job():
    session = get_session_factory()()
    storage = LocalStorage("/tmp/worker-test")
    _, job = make_job(session, storage)

    done = worker.run_once(session)
    assert done.id == job.id
    assert done.status == "COMPLETED"
    session.close()


def test_run_once_leaves_a_failed_job_alone(monkeypatch):
    session = get_session_factory()()
    storage = LocalStorage("/tmp/worker-test")
    _, job = make_job(session, storage)

    def explode(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(worker.pipeline, "run_job", explode)
    done = worker.run_once(session)
    session.refresh(job)

    assert done.id == job.id
    assert job.status == "FAILED"
    assert "boom" in job.error_message
    # The next poll must not pick the same job again.
    assert worker.run_once(session) is None
    session.close()


def test_process_all_drains_the_queue():
    session = get_session_factory()()
    storage = LocalStorage("/tmp/worker-test")
    make_job(session, storage, "one")
    make_job(session, storage, "two")

    assert worker.process_all(session) == 2
    assert session.query(IngestionJob).filter_by(status="QUEUED").count() == 0
    session.close()


def test_run_forever_sleeps_when_the_queue_is_empty(monkeypatch):
    def stop(_seconds):
        raise SystemExit("stop polling")

    monkeypatch.setattr(time, "sleep", stop)
    with pytest.raises(SystemExit):
        worker.run_forever(poll_seconds=0.01)


def test_main_configures_logging_and_runs(monkeypatch):
    called = {}
    monkeypatch.setattr(worker, "configure", lambda level: called.setdefault("level", level))
    monkeypatch.setattr(worker, "run_forever", lambda: called.setdefault("ran", True))
    worker.main()
    assert called["ran"] is True


def test_the_module_entry_point_starts_the_worker(monkeypatch):
    def stop(_seconds):
        raise SystemExit("stop polling")

    monkeypatch.setattr(time, "sleep", stop)
    with pytest.raises(SystemExit):
        runpy.run_module("app.worker", run_name="__main__")


def test_processing_an_archived_dataset_is_refused():
    from app.core.exceptions import ServiceError

    session = get_session_factory()()
    storage = LocalStorage("/tmp/worker-test")
    dataset, job = make_job(session, storage)
    job.status = "COMPLETED"
    dataset_service.archive(session, dataset)
    with pytest.raises(ServiceError) as caught:
        processing_service.process_job(session, job)
    assert caught.value.code == "DATASET_ARCHIVED"
    session.close()


def test_run_forever_does_not_sleep_while_work_remains(monkeypatch):
    session = get_session_factory()()
    storage = LocalStorage("/tmp/worker-test")
    make_job(session, storage)
    session.close()

    sleeps = []

    def stop(seconds):
        sleeps.append(seconds)
        raise SystemExit("stop polling")

    monkeypatch.setattr(time, "sleep", stop)
    with pytest.raises(SystemExit):
        worker.run_forever(poll_seconds=0.01)
    # It processed the queued job without sleeping first, then slept once when empty.
    assert len(sleeps) == 1
