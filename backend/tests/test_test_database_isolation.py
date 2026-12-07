from pathlib import Path

from minilog.database import engine


def test_pytest_engine_uses_process_owned_file_database() -> None:
    database_path = Path(engine.url.database or "")

    assert database_path.name.startswith("minilog-pytest-")
    assert database_path.suffix == ".sqlite3"
    assert database_path.is_file()
