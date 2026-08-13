"""Tests for the report generator's pure functions."""

from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import requests

import main


def _fake_response(json_body, status_ok=True):
    response = MagicMock()
    if status_ok:
        response.raise_for_status.return_value = None
    else:
        response.raise_for_status.side_effect = requests.exceptions.HTTPError("boom")
    response.json.return_value = json_body
    return response


WEATHER_PAYLOAD = {
    "location": "London, UK",
    "current_weather": {"temperature": 18.5, "wind_speed": 12.3, "weather_code": 1},
    "unit": "celsius",
    "source": "Open-Meteo API",
    "cache": "miss",
}


def test_fetch_locations_raises_on_error():
    with patch("main.requests.get", return_value=_fake_response({}, status_ok=False)):
        try:
            main.fetch_locations("http://api", 5)
            assert False, "expected HTTPError"
        except requests.exceptions.HTTPError:
            pass


def test_report_filename_is_timestamped():
    generated_at = datetime(2026, 8, 13, 9, 5, 0, tzinfo=timezone.utc)
    assert main.report_filename(generated_at) == "weather-report-20260813-090500.pdf"


def test_collect_rows_all_succeed():
    with patch("main.requests.get", return_value=_fake_response(WEATHER_PAYLOAD)):
        rows, success_count = main.collect_rows(
            "http://api", ["london", "paris", "tokyo", "sydney"], 5
        )

    assert success_count == 4
    assert all(row["status"] == "ok" for row in rows)


def test_collect_rows_partial_failure():
    responses = [
        _fake_response(WEATHER_PAYLOAD),
        _fake_response(WEATHER_PAYLOAD),
        _fake_response(WEATHER_PAYLOAD),
    ]

    def side_effect(*args, **kwargs):
        if not responses:
            raise requests.exceptions.Timeout("timed out")
        return responses.pop()

    with patch("main.requests.get", side_effect=side_effect):
        rows, success_count = main.collect_rows(
            "http://api", ["london", "paris", "tokyo", "sydney"], 5
        )

    assert success_count == 3
    statuses = [row["status"] for row in rows]
    assert statuses.count("ok") == 3
    assert statuses.count("unavailable") == 1


def test_collect_rows_total_failure():
    with patch("main.requests.get", side_effect=requests.exceptions.Timeout("timed out")):
        rows, success_count = main.collect_rows("http://api", ["london", "paris"], 5)

    assert success_count == 0
    assert all(row["status"] == "unavailable" for row in rows)


def test_build_pdf_produces_a_real_pdf():
    rows = [
        {
            "location": "London, UK",
            "temperature": 18.5,
            "wind_speed": 12.3,
            "weather_code": 1,
            "source": "Open-Meteo API",
            "status": "ok",
        }
    ]
    generated_at = datetime(2026, 8, 13, 9, 5, 0, tzinfo=timezone.utc)

    pdf_bytes = main.build_pdf(rows, generated_at, "Andage Weather Report", "minikube")

    assert isinstance(pdf_bytes, bytes)
    assert pdf_bytes.startswith(b"%PDF-")
    assert len(pdf_bytes) > 500


def test_build_pdf_renders_unavailable_rows():
    rows = [
        {
            "location": "london",
            "status": "unavailable",
            "error": "HTTPError: 500 Server Error",
        },
        {
            "location": "Paris, France",
            "temperature": 20.0,
            "wind_speed": 5.0,
            "weather_code": 2,
            "source": "Open-Meteo API",
            "status": "ok",
        },
    ]
    generated_at = datetime(2026, 8, 13, 9, 5, 0, tzinfo=timezone.utc)

    pdf_bytes = main.build_pdf(rows, generated_at, "Andage Weather Report", "minikube")

    assert pdf_bytes.startswith(b"%PDF-")


def test_build_pdf_handles_non_latin1_error_text():
    rows = [
        {
            "location": "tokyo",
            "status": "unavailable",
            "error": "ConnectionError: café — 中文 unreachable",
        }
    ]
    generated_at = datetime(2026, 8, 13, 9, 5, 0, tzinfo=timezone.utc)

    pdf_bytes = main.build_pdf(rows, generated_at, "Andage Weather Report", "minikube")

    assert pdf_bytes.startswith(b"%PDF-")


def test_prune_old_reports_keeps_newest(tmp_path):
    for i in range(12):
        (tmp_path / f"weather-report-202608{i:02d}-090000.pdf").write_bytes(b"%PDF-1.4")

    deleted = main.prune_old_reports(str(tmp_path), keep=10)

    remaining = sorted(p.name for p in tmp_path.glob("weather-report-*.pdf"))
    assert len(deleted) == 2
    assert len(remaining) == 10
    assert "weather-report-20260800-090000.pdf" in deleted
    assert "weather-report-20260801-090000.pdf" in deleted
