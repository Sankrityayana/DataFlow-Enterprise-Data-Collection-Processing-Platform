import re
from pathlib import Path

from sqlalchemy import CheckConstraint

from app import models  # noqa: F401
from app.database.base import Base

DESIGN = Path(__file__).resolve().parents[2] / "docs" / "database-design.md"


def documented_tables() -> set[str]:
    text = DESIGN.read_text(encoding="utf-8")
    block = re.search(r"<!-- implemented-tables -->(.*?)<!-- /implemented-tables -->", text, re.S)
    assert block, "database-design.md is missing the implemented-tables block"
    return set(re.findall(r"^- `(\w+)`", block.group(1), re.M))


def test_documented_tables_match_the_models():
    # Documentation that drifts from the schema is worse than none.
    assert documented_tables() == set(Base.metadata.tables)


def test_users_table_restricts_role_values():
    checks = [
        constraint.sqltext.text
        for constraint in Base.metadata.tables["users"].constraints
        if isinstance(constraint, CheckConstraint)
    ]
    assert any("ADMIN" in text and "VIEWER" in text for text in checks)


def test_refresh_token_hash_is_unique_in_the_model():
    # The migration creates a unique index; the model must agree or they drift.
    assert Base.metadata.tables["refresh_tokens"].c.token_hash.unique is True


def test_every_setting_appears_in_the_example_env_file():
    # A setting nobody documents is a setting nobody sets; the example is the only place a
    # new developer learns the name.
    import re
    from pathlib import Path as PathLib

    from app.core.settings import Settings

    example = PathLib(__file__).resolve().parents[2] / ".env.example"
    documented = set(re.findall(r"^([A-Z_]+)=", example.read_text(encoding="utf-8"), re.M))
    declared = {field.upper() for field in Settings.model_fields}
    assert declared - documented == set()
