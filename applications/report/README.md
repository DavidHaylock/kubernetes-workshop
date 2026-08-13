# report

Generates a timestamped PDF weather report by calling the `api` service's
`GET /locations` and `GET /weather/{location}` endpoints, then writes the PDF
to disk. Runs as a Kubernetes CronJob in `stage-2-our-first-cluster` (see that
workshop's `manifests/cronjob.yaml` and `Makefile`); this README covers the
app in isolation.

## Env vars

| Env var | Default | Meaning |
|---|---|---|
| `API_BASE_URL` | `http://localhost:8000` | Base URL of the `api` service |
| `REPORT_OUTPUT_DIR` | `/reports` | Directory the PDF is written to |
| `REQUEST_TIMEOUT_SECONDS` | `5` | Per-request timeout against `api` |
| `REPORT_TITLE` | `Andage Weather Report` | Title printed on the PDF |
| `REPORT_RETENTION_COUNT` | `10` | How many PDFs to keep in `REPORT_OUTPUT_DIR`; older ones are pruned each run |
| `APP_ENV` | `unset` | Printed on the PDF, for context |

## Failure semantics

- `GET /locations` fails → the whole run fails (exit 1). There's no meaningful
  report without a location list.
- A single `GET /weather/{location}` fails → that row renders as
  `unavailable - <reason>` and the run continues.
- Every location fails → nothing is written, exit 1.

This mirrors the "a degraded dependency should degrade the output, not
destroy it" behavior the `api` service itself demonstrates with Redis.

## Run locally

```bash
uv sync
uv run pytest

# Against a port-forwarded api (see stage-2-our-first-cluster's `make api-port-forward`):
mkdir -p /tmp/report-out
API_BASE_URL=http://localhost:8000 REPORT_OUTPUT_DIR=/tmp/report-out uv run python main.py
open /tmp/report-out/
```

Or via Docker, against the same port-forward from the host:

```bash
docker build -t report:latest .
mkdir -p /tmp/report-out
docker run --rm \
  -e API_BASE_URL=http://host.docker.internal:8000 \
  -e REPORT_OUTPUT_DIR=/reports \
  -v /tmp/report-out:/reports \
  report:latest
open /tmp/report-out/
```
