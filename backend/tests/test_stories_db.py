"""The stories table (migration 0012), its repository and the pgvector type registration."""

from collections.abc import Iterator

import pytest
from pgvector import Vector
from psycopg.pq import TransactionStatus
from sqlalchemy import Engine, create_engine, select, text
from sqlalchemy.orm import Session

from app.core.config import EMBEDDING_DIMENSIONS, get_settings
from app.core.db import register_vector_type
from app.models import Story
from app.repositories.maintenance import MaintenanceRepository
from app.repositories.stories import StoryRepository


def vector(*leading: float) -> list[float]:
    """A full-size embedding that starts with `leading` and is zero elsewhere."""
    return [*leading, *[0.0] * (EMBEDDING_DIMENSIONS - len(leading))]


def make_story(title: str = "Cut build times", **fields) -> Story:
    return Story(title=title, text="We cached the builds.", content_hash=title, **fields)


def test_a_story_is_stored_without_an_employer_or_embedding(db_session: Session) -> None:
    repository = StoryRepository(db_session)
    story_id = repository.add(make_story()).id
    repository.commit()
    db_session.expunge_all()

    [stored] = repository.list_all()

    assert stored.id == story_id
    assert stored.title == "Cut build times"
    assert stored.text == "We cached the builds."
    assert stored.content_hash == "Cut build times"
    assert stored.employer is None
    assert stored.embedding is None
    assert stored.embedding_model is None
    assert stored.created_at is not None


def test_set_embedding_stores_the_vector_and_its_model(db_session: Session) -> None:
    repository = StoryRepository(db_session)
    story = repository.add(make_story(employer="Acme"))

    repository.set_embedding(story, vector(0.5, -1.0), "test-model")
    repository.commit()
    db_session.expunge_all()

    [stored] = repository.list_all()
    assert stored.employer == "Acme"
    assert stored.embedding == vector(0.5, -1.0)
    assert stored.embedding_model == "test-model"


def test_get_many_returns_only_the_requested_stories_by_id(db_session: Session) -> None:
    repository = StoryRepository(db_session)
    first, _, third = [repository.add(make_story(title)) for title in ("a", "b", "c")]

    assert repository.get_many([third.id, first.id, 999]) == {first.id: first, third.id: third}
    assert repository.get_many([]) == {}


def test_cosine_search_returns_the_closest_story(db_session: Session) -> None:
    # The three distance measures disagree here, so using the wrong one fails the test:
    # cosine picks "same direction", straight-line distance "nearby point" and inner product
    # "long vector".
    repository = StoryRepository(db_session)
    for title, embedding in (
        ("nearby point", vector(1.0, 0.8)),
        ("same direction", vector(10.0, 1.0)),
        ("long vector", vector(20.0, 20.0)),
    ):
        repository.add(make_story(title, embedding=embedding))

    closest = db_session.scalar(
        select(Story).order_by(Story.embedding.cosine_distance(vector(1.0))).limit(1)
    )

    assert closest.title == "same direction"


def test_truncate_all_empties_the_stories_table(db_session: Session) -> None:
    repository = StoryRepository(db_session)
    repository.add(make_story(embedding=vector(1.0)))
    maintenance = MaintenanceRepository(db_session)
    assert maintenance.is_empty() is False

    maintenance.truncate_all()

    assert repository.list_all() == []


def test_a_connection_returns_vector_values_once_registered(test_engine: Engine) -> None:
    # SQLAlchemy's VECTOR column works without the registration, so ask psycopg directly.
    connection = test_engine.raw_connection()
    try:
        value = connection.cursor().execute("SELECT '[1,2,3]'::vector").fetchone()[0]
    finally:
        connection.close()

    assert value == Vector([1, 2, 3])


@pytest.fixture
def engine_without_vector() -> Iterator[Engine]:
    """An engine whose connections cannot see the `vector` type, like a database that has not
    been migrated yet."""
    engine = create_engine(
        get_settings().test_database_url, connect_args={"options": "-c search_path=pg_catalog"}
    )
    register_vector_type(engine)
    yield engine
    engine.dispose()


def test_registration_tolerates_a_database_without_the_vector_type(
    engine_without_vector: Engine,
) -> None:
    connection = engine_without_vector.raw_connection()
    try:
        status = connection.driver_connection.info.transaction_status
    finally:
        connection.close()

    assert status == TransactionStatus.IDLE
    with engine_without_vector.connect() as conn:
        assert conn.scalar(text("SELECT to_regtype('vector')")) is None
        assert conn.scalar(text("SELECT 1")) == 1
