
import asyncio
from collections.abc import Awaitable, Callable

import httpx2 as httpx
from sqlalchemy import select

from minilog.database import SessionLocal
from minilog.main import app
from minilog.models import ImportedDailyNote


def test_reimport_preserves_distinct_notes_and_original_provenance() -> None:
    async def scenario(client: httpx.AsyncClient) -> None:
        setup = await client.post(
            "/api/v1/setup",
            json={
                "setup_token": "test-setup-token-that-is-long-enough",
                "household_name": "Home",
                "time_zone": "Europe/Amsterdam",
                "username": "owner",
                "display_name": "Owner",
                "password": "a long test passphrase",
            },
        )
        csrf = setup.json()["csrf_token"]
        headers = {"X-CSRF-Token": csrf}
        baby = await client.post(
            "/api/v1/babies",
            headers=headers,
            json={"display_name": "Mila", "birth_date": "2026-01-01"},
        )
        baby_id = baby.json()["id"]
        other_baby = await client.post(
            "/api/v1/babies",
            headers=headers,
            json={"display_name": "Noah", "birth_date": "2026-02-01"},
        )
        other_baby_id = other_baby.json()["id"]
        form = {"source_time_zone": "Europe/Amsterdam"}

        original = b"""PiyoLog text export
September 8, 2026
Diary: Original note
Diary: Another note same day
September 9, 2026
Diary: Intervening date note
September 10, 2026
Diary: Omitted date note
"""
        original_import = await client.post(
            "/api/v1/imports/piyolog/confirm",
            headers=headers,
            data={**form, "baby_id": baby_id},
            files={"file": ("original.txt", original, "text/plain")},
        )
        assert original_import.status_code == 201, original_import.text
        original_batch_id = original_import.json()["id"]
        with SessionLocal() as db:
            original_note = db.scalar(
                select(ImportedDailyNote).where(
                    ImportedDailyNote.baby_id == baby_id,
                    ImportedDailyNote.body == "Original note",
                )
            )
            assert original_note is not None
            original_note_provenance = (
                original_note.id,
                original_note.import_batch_id,
                original_note.source_line,
            )

        other_source = b"PiyoLog text export\nSeptember 9, 2026\nDiary: Other baby note\n"
        other_import = await client.post(
            "/api/v1/imports/piyolog/confirm",
            headers=headers,
            data={**form, "baby_id": other_baby_id},
            files={"file": ("other.txt", other_source, "text/plain")},
        )
        assert other_import.status_code == 201, other_import.text

        revised = b"""PiyoLog text export
September 8, 2026
Diary: Original note
Diary: New distinct note
September 10, 2026
Diary: Revised date note
"""
        revised_import = await client.post(
            "/api/v1/imports/piyolog/confirm",
            headers=headers,
            data={**form, "baby_id": baby_id},
            files={"file": ("revised.txt", revised, "text/plain")},
        )
        assert revised_import.status_code == 201, revised_import.text

        with SessionLocal() as db:
            notes = db.scalars(
                select(ImportedDailyNote)
                .where(ImportedDailyNote.baby_id == baby_id)
                .order_by(ImportedDailyNote.local_date, ImportedDailyNote.source_line)
            ).all()
            actual = [(note.local_date, note.body, note.import_batch_id) for note in notes]
            retained_note = next(note for note in notes if note.body == "Original note")
            retained_provenance = (
                retained_note.id,
                retained_note.import_batch_id,
                retained_note.source_line,
            )
        assert retained_provenance == original_note_provenance
        assert len(actual) == 6
        assert set(actual) == {
            ("2026-09-08", "Original note", original_batch_id),
            ("2026-09-08", "Another note same day", original_batch_id),
            ("2026-09-08", "New distinct note", revised_import.json()["id"]),
            ("2026-09-09", "Intervening date note", original_batch_id),
            ("2026-09-10", "Omitted date note", original_batch_id),
            ("2026-09-10", "Revised date note", revised_import.json()["id"]),
        }
        other_notes = (
            await client.get(f"/api/v1/imports/piyolog/daily-notes?baby_id={other_baby_id}")
        ).json()
        assert [(item["local_date"], item["body"]) for item in other_notes] == [
            ("2026-09-09", "Other baby note")
        ]
        batches = (await client.get("/api/v1/imports/piyolog")).json()
        original_batch = next(item for item in batches if item["id"] == original_batch_id)
        assert original_batch["status"] == "confirmed"

    async def with_client(scenario: Callable[[httpx.AsyncClient], Awaitable[None]]) -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            await scenario(client)

    asyncio.run(with_client(scenario))


def test_batch_status_uses_each_batch_retained_records_and_notes() -> None:
    async def scenario(client: httpx.AsyncClient) -> None:
        setup = await client.post(
            "/api/v1/setup",
            json={
                "setup_token": "test-setup-token-that-is-long-enough",
                "household_name": "Home",
                "time_zone": "Europe/Amsterdam",
                "username": "owner",
                "display_name": "Owner",
                "password": "a long test passphrase",
            },
        )
        csrf = setup.json()["csrf_token"]
        headers = {"X-CSRF-Token": csrf}
        baby = await client.post(
            "/api/v1/babies",
            headers=headers,
            json={"display_name": "Mila", "birth_date": "2026-01-01"},
        )
        form = {"baby_id": baby.json()["id"], "source_time_zone": "Europe/Amsterdam"}

        retained_source = (
            b"""PiyoLog text export
September 8, 2026
07:00 Sleep
Diary: Kept note
"""
        )
        retained_batch = await client.post(
            "/api/v1/imports/piyolog/confirm",
            headers=headers,
            data=form,
            files={"file": ("retained.txt", retained_source, "text/plain")},
        )
        assert retained_batch.status_code == 201, retained_batch.text
        replaced_source = b"""PiyoLog text export
September 9, 2026
07:00 Sleep
"""
        replaced_batch = await client.post(
            "/api/v1/imports/piyolog/confirm",
            headers=headers,
            data=form,
            files={"file": ("replaced.txt", replaced_source, "text/plain")},
        )
        assert replaced_batch.status_code == 201, replaced_batch.text

        revised_source = b"""PiyoLog text export
September 8, 2026
07:00 Sleep
September 9, 2026
07:00 Sleep
"""
        revised = await client.post(
            "/api/v1/imports/piyolog/confirm",
            headers=headers,
            data=form,
            files={"file": ("revision.txt", revised_source, "text/plain")},
        )
        assert revised.status_code == 201, revised.text
        batches = (await client.get("/api/v1/imports/piyolog")).json()
        statuses = {item["id"]: item["status"] for item in batches}
        assert statuses[retained_batch.json()["id"]] == "partially_superseded"
        assert statuses[replaced_batch.json()["id"]] == "superseded"

    async def with_client(scenario: Callable[[httpx.AsyncClient], Awaitable[None]]) -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            await scenario(client)

    asyncio.run(with_client(scenario))
