"""
Generates a timestamped PDF weather report by calling the api service's
/locations and /weather/{location} endpoints, then writes it to disk.
"""

import glob
import logging
import os
import sys
from datetime import datetime, timezone

import requests
from fpdf import FPDF

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

API_BASE_URL = os.getenv("API_BASE_URL", "http://localhost:8000")
REPORT_OUTPUT_DIR = os.getenv("REPORT_OUTPUT_DIR", "/reports")
REQUEST_TIMEOUT_SECONDS = int(os.getenv("REQUEST_TIMEOUT_SECONDS", "5"))
REPORT_TITLE = os.getenv("REPORT_TITLE", "Andage Weather Report")
REPORT_RETENTION_COUNT = int(os.getenv("REPORT_RETENTION_COUNT", "10"))
APP_ENV = os.getenv("APP_ENV", "unset")

TABLE_HEADERS = ["Location", "Temp (°C)", "Wind (km/h)", "Code", "Source"]
TABLE_COL_WIDTHS = [55, 30, 30, 20, 55]


def fetch_locations(base_url, timeout):
    """GET /locations, return the list of location slugs. Raises on failure."""
    response = requests.get(f"{base_url}/locations", timeout=timeout)
    response.raise_for_status()
    return response.json()["locations"]


def fetch_weather(base_url, location, timeout):
    """GET /weather/{location}, return the parsed JSON payload. Raises on failure."""
    response = requests.get(f"{base_url}/weather/{location}", timeout=timeout)
    response.raise_for_status()
    return response.json()


def collect_rows(base_url, locations, timeout):
    """
    Fetch weather for every location. A single failed location degrades to an
    'unavailable' row instead of aborting the whole report.
    Returns (rows, success_count).
    """
    rows = []
    success_count = 0
    for location in locations:
        try:
            data = fetch_weather(base_url, location, timeout)
            current = data.get("current_weather", {})
            rows.append(
                {
                    "location": data.get("location", location),
                    "temperature": current.get("temperature"),
                    "wind_speed": current.get("wind_speed"),
                    "weather_code": current.get("weather_code"),
                    "source": data.get("source", ""),
                    "status": "ok",
                }
            )
            success_count += 1
        except requests.exceptions.RequestException as e:
            logger.warning("Failed to fetch weather for %s: %s", location, e)
            rows.append({"location": location, "status": "unavailable", "error": str(e)})
    return rows, success_count


def report_filename(generated_at: datetime) -> str:
    """weather-report-YYYYMMDD-HHMMSS.pdf, UTC."""
    return f"weather-report-{generated_at.strftime('%Y%m%d-%H%M%S')}.pdf"


def _latin1_safe(text: str) -> str:
    """
    The core 'helvetica' font only supports latin-1. `error` strings come from
    str(RequestException) - arbitrary text we don't control - so replace
    anything outside that range rather than letting one bad character crash
    the whole report (defeats the point of per-location degradation).
    """
    return text.encode("latin-1", errors="replace").decode("latin-1")


class _ReportPDF(FPDF):
    def footer(self):
        self.set_y(-15)
        self.set_font("helvetica", "I", 8)
        self.set_text_color(128, 128, 128)
        self.cell(0, 10, f"Page {self.page_no()}", align="C")


def build_pdf(rows, generated_at, title, app_env) -> bytes:
    """Renders the report as PDF bytes. Pure function - no filesystem access."""
    success_count = sum(1 for row in rows if row["status"] == "ok")

    pdf = _ReportPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=20)
    pdf.add_page()

    pdf.set_font("helvetica", "B", 16)
    pdf.set_text_color(0, 0, 0)
    pdf.cell(0, 10, title, new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("helvetica", "", 10)
    generated_str = generated_at.strftime("%Y-%m-%dT%H:%M:%SZ")
    pdf.cell(
        0,
        8,
        f"Generated {generated_str} · environment: {app_env} · "
        f"{success_count}/{len(rows)} locations reported",
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.ln(4)

    pdf.set_font("helvetica", "B", 10)
    for header, width in zip(TABLE_HEADERS, TABLE_COL_WIDTHS):
        pdf.cell(width, 8, header, border=1)
    pdf.ln()

    pdf.set_font("helvetica", "", 10)
    for row in rows:
        if row["status"] == "ok":
            pdf.set_text_color(0, 0, 0)
            values = [
                row["location"],
                str(row["temperature"]),
                str(row["wind_speed"]),
                str(row["weather_code"]),
                row["source"],
            ]
            for value, width in zip(values, TABLE_COL_WIDTHS):
                pdf.cell(width, 8, value, border=1)
            pdf.ln()
        else:
            pdf.cell(TABLE_COL_WIDTHS[0], 8, row["location"], border=1)
            pdf.set_text_color(200, 0, 0)
            pdf.cell(
                sum(TABLE_COL_WIDTHS[1:]),
                8,
                _latin1_safe(f"unavailable - {row['error']}"),
                border=1,
            )
            pdf.set_text_color(0, 0, 0)
            pdf.ln()

    return bytes(pdf.output())


def prune_old_reports(output_dir, keep):
    """Deletes all but the newest `keep` weather-report-*.pdf files. Returns deleted names."""
    reports = sorted(glob.glob(os.path.join(output_dir, "weather-report-*.pdf")))
    to_delete = reports[:-keep] if keep > 0 else []
    deleted = []
    for path in to_delete:
        os.remove(path)
        deleted.append(os.path.basename(path))
    return deleted


def main() -> int:
    try:
        locations = fetch_locations(API_BASE_URL, REQUEST_TIMEOUT_SECONDS)
    except requests.exceptions.RequestException as e:
        logger.error("Failed to fetch locations from %s: %s", API_BASE_URL, e)
        return 1

    rows, success_count = collect_rows(API_BASE_URL, locations, REQUEST_TIMEOUT_SECONDS)
    if success_count == 0:
        logger.error("All %d locations failed - nothing to report", len(rows))
        return 1

    generated_at = datetime.now(timezone.utc)
    pdf_bytes = build_pdf(rows, generated_at, REPORT_TITLE, APP_ENV)

    os.makedirs(REPORT_OUTPUT_DIR, exist_ok=True)
    filename = report_filename(generated_at)
    output_path = os.path.join(REPORT_OUTPUT_DIR, filename)
    with open(output_path, "wb") as f:
        f.write(pdf_bytes)
    logger.info("Wrote %s (%d bytes)", output_path, len(pdf_bytes))

    deleted = prune_old_reports(REPORT_OUTPUT_DIR, REPORT_RETENTION_COUNT)
    if deleted:
        logger.info("Pruned %d old report(s): %s", len(deleted), ", ".join(deleted))

    return 0


if __name__ == "__main__":
    sys.exit(main())
