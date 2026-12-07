from datetime import UTC, datetime

import pytest
from fastapi import HTTPException
from test_piyolog_import import setup, with_client

from minilog.api.imports import preflight_source_times
from minilog.services.piyolog import localize, parse_piyolog


@pytest.mark.parametrize(
    ("wall_time", "detail"),
    [
        (datetime(2026, 10, 25, 2, 30), "ambiguous_source_time"),
        (datetime(2026, 3, 29, 2, 30), "nonexistent_source_time"),
    ],
)
def test_localize_rejects_wall_times_without_a_unique_instant(
    wall_time: datetime, detail: str
) -> None:
    with pytest.raises(HTTPException) as error:
        localize(wall_time, "Europe/Amsterdam")

    assert error.value.status_code == 422
    assert error.value.detail == detail


def test_localize_preserves_unique_instant_and_offset() -> None:
    localized = localize(datetime(2026, 1, 4, 12, 15), "Europe/Amsterdam")

    assert localized.isoformat() == "2026-01-04T12:15:00+01:00"
    assert localized.timestamp() == datetime(2026, 1, 4, 11, 15, tzinfo=UTC).timestamp()


def test_localize_keeps_invalid_zone_error_distinct() -> None:
    with pytest.raises(HTTPException) as error:
        localize(datetime(2026, 1, 4, 12), "Not/AZone")

    assert error.value.status_code == 422
    assert error.value.detail == "unknown_time_zone"


def test_preflight_checks_unknown_timed_entries() -> None:
    parsed = parse_piyolog(b"October 25, 2026\n02:30 Custom: kept\n")

    assert parsed.entries[0].kind == "imported_care_record"
    with pytest.raises(HTTPException) as error:
        preflight_source_times(parsed, "Europe/Amsterdam")
    assert error.value.detail == "ambiguous_source_time"


@pytest.mark.parametrize(
    ("source_date", "end_time", "detail"),
    [
        ("October 25, 2026", "02:30", "ambiguous_source_time"),
        ("March 29, 2026", "02:30", "nonexistent_source_time"),
    ],
)
def test_preflight_checks_explicit_end_times(
    source_date: str, end_time: str, detail: str
) -> None:
    parsed = parse_piyolog(f"{source_date}\n01:00 Sleep\n{end_time} Wake up\n".encode())

    with pytest.raises(HTTPException) as error:
        preflight_source_times(parsed, "Europe/Amsterdam")
    assert error.value.detail == detail


def test_preview_and_confirm_reject_fold_times_without_writes() -> None:
    async def scenario(client) -> None:
        csrf, baby_id = await setup(client)
        data = {"baby_id": baby_id, "source_time_zone": "Europe/Amsterdam"}
        files = {"file": ("fold.txt", b"October 25, 2026\n02:30 Custom event\n", "text/plain")}

        before_records = await client.get(f"/api/v1/care-records?baby_id={baby_id}&limit=20")
        before_batches = await client.get("/api/v1/imports/piyolog")
        headers = {"X-CSRF-Token": csrf}
        preview = await client.post(
            "/api/v1/imports/piyolog/preview", headers=headers, data=data, files=files
        )
        confirm = await client.post(
            "/api/v1/imports/piyolog/confirm", headers=headers, data=data, files=files
        )

        assert preview.status_code == confirm.status_code == 422
        assert preview.json() == confirm.json() == {"detail": "ambiguous_source_time"}
        after_records = await client.get(f"/api/v1/care-records?baby_id={baby_id}&limit=20")
        after_batches = await client.get("/api/v1/imports/piyolog")
        assert after_records.json() == before_records.json()
        assert after_batches.json() == before_batches.json()

    import asyncio

    asyncio.run(with_client(scenario))


def test_preflight_keeps_date_only_notes_out_of_time_localization() -> None:
    parsed = parse_piyolog(b"March 29, 2026\nDiary: note\n")

    preflight_source_times(parsed, "Europe/Amsterdam")
    assert parsed.daily_notes[0].local_date.isoformat() == "2026-03-29"


def test_preview_and_confirm_share_gap_and_invalid_zone_errors() -> None:
    async def scenario(client) -> None:
        csrf, baby_id = await setup(client)
        cases = (
            ("Europe/Amsterdam", b"March 29, 2026\n02:30 Pee\n", "nonexistent_source_time"),
            ("Not/AZone", b"January 4, 2026\n12:00 Pee\n", "unknown_time_zone"),
        )
        for zone, source, detail in cases:
            for endpoint in ("preview", "confirm"):
                response = await client.post(
                    f"/api/v1/imports/piyolog/{endpoint}",
                    headers={"X-CSRF-Token": csrf},
                    data={"baby_id": baby_id, "source_time_zone": zone},
                    files={"file": ("invalid-time.txt", source, "text/plain")},
                )
                assert response.status_code == 422
                assert response.json() == {"detail": detail}

    import asyncio

    asyncio.run(with_client(scenario))


def test_preview_rejects_a_nonexistent_reconciliation_midnight() -> None:
    async def scenario(client) -> None:
        csrf, baby_id = await setup(client)
        response = await client.post(
            "/api/v1/imports/piyolog/preview",
            headers={"X-CSRF-Token": csrf},
            data={"baby_id": baby_id, "source_time_zone": "America/Sao_Paulo"},
            files={"file": ("midnight.txt", b"November 4, 2018\n01:00 Pee\n", "text/plain")},
        )

        assert response.status_code == 422
        assert response.json() == {"detail": "nonexistent_source_time"}

    import asyncio

    asyncio.run(with_client(scenario))


def test_ambiguous_confirmation_does_not_replace_overlapping_import_state() -> None:
    async def scenario(client) -> None:
        csrf, baby_id = await setup(client)
        headers = {"X-CSRF-Token": csrf}
        data = {"baby_id": baby_id, "source_time_zone": "Europe/Amsterdam"}
        initial = await client.post(
            "/api/v1/imports/piyolog/confirm",
            headers=headers,
            data=data,
            files={
                "file": (
                    "initial.txt",
                    b"October 25, 2026\n01:00 Pee\nDiary: keep this note\n",
                    "text/plain",
                )
            },
        )
        assert initial.status_code == 201, initial.text

        before_records = await client.get(f"/api/v1/care-records?baby_id={baby_id}&limit=20")
        before_notes = await client.get(
            f"/api/v1/imports/piyolog/daily-notes?baby_id={baby_id}"
        )
        before_batches = await client.get("/api/v1/imports/piyolog")
        before_sync = await client.get("/api/v1/sync?after=0")
        invalid = await client.post(
            "/api/v1/imports/piyolog/confirm",
            headers=headers,
            data=data,
            files={
                "file": (
                    "ambiguous.txt",
                    b"October 25, 2026\n02:30 Pee\nDiary: must not replace\n",
                    "text/plain",
                )
            },
        )

        assert invalid.status_code == 422
        assert invalid.json() == {"detail": "ambiguous_source_time"}
        after_records = await client.get(
            f"/api/v1/care-records?baby_id={baby_id}&limit=20"
        )
        assert after_records.json() == before_records.json()
        assert (
            await client.get(f"/api/v1/imports/piyolog/daily-notes?baby_id={baby_id}")
        ).json() == before_notes.json()
        assert (await client.get("/api/v1/imports/piyolog")).json() == before_batches.json()
        assert (await client.get("/api/v1/sync?after=0")).json() == before_sync.json()

    import asyncio

    asyncio.run(with_client(scenario))
