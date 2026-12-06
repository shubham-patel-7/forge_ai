import asyncio
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import pytest

from app.deps import get_owned_or_404
from app.errors import ApiError


@dataclass
class Row:
    id: uuid.UUID
    user_id: uuid.UUID
    deleted_at: datetime | None = None


class FakeSession:
    def __init__(self, *rows: Row) -> None:
        self._rows = {r.id: r for r in rows}

    async def get(self, entity: type[Any], ident: uuid.UUID) -> Any | None:
        return self._rows.get(ident)


def _run(session: FakeSession, rid: uuid.UUID, uid: uuid.UUID) -> Row:
    return asyncio.run(get_owned_or_404(session, Row, rid, uid))


def test_owner_gets_the_row() -> None:
    owner = uuid.uuid4()
    row = Row(uuid.uuid4(), owner)
    assert _run(FakeSession(row), row.id, owner) is row


def test_other_user_gets_404_not_403() -> None:
    row = Row(uuid.uuid4(), uuid.uuid4())
    with pytest.raises(ApiError) as exc:
        _run(FakeSession(row), row.id, uuid.uuid4())
    assert exc.value.status_code == 404


def test_missing_and_foreign_rows_are_indistinguishable() -> None:
    row = Row(uuid.uuid4(), uuid.uuid4())
    me = uuid.uuid4()
    with pytest.raises(ApiError) as foreign:
        _run(FakeSession(row), row.id, me)
    with pytest.raises(ApiError) as missing:
        _run(FakeSession(), uuid.uuid4(), me)
    assert (foreign.value.status_code, foreign.value.code, foreign.value.message) == (
        missing.value.status_code,
        missing.value.code,
        missing.value.message,
    )


def test_soft_deleted_row_is_404() -> None:
    owner = uuid.uuid4()
    row = Row(uuid.uuid4(), owner, deleted_at=datetime.now(UTC))
    with pytest.raises(ApiError):
        _run(FakeSession(row), row.id, owner)
