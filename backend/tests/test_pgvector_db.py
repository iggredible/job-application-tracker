"""The pgvector extension is enabled by migration 0011."""

from sqlalchemy import Engine, text


def test_vector_extension_exists(test_engine: Engine) -> None:
    with test_engine.connect() as conn:
        found = conn.execute(text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")).scalar()

    assert found == 1
