# weather-sms-agent

Send a daily SMS with today's weather using Python, Open-Meteo, Twilio, and GitHub Actions.

## What it sends

Example:

> Good morning! High 75°F, low 55°F, rain 30%, UV 3–7 (3–7pm PST). Wear sunscreen.

Notes:
- “Today” is the current **calendar day in fixed PST (UTC-8)** (ignores daylight saving time).
- UV range is computed from **hourly UV values between 3pm and 7pm PST** (inclusive). If hourly UV isn’t available, the script falls back to daily UV if present.

## Requirements

- Python 3.11
- Open-Meteo Weather Forecast API (no API key required for this usage)
- Twilio account + a sending phone number

## Environment variables

Required:

- `TWILIO_ACCOUNT_SID`
- `TWILIO_AUTH_TOKEN`
- `TWILIO_FROM_NUMBER`
- `TO_NUMBER`
- `LAT`
- `LON`
- `UNITS` (`imperial` or `metric`)

## How to run locally

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

export TWILIO_ACCOUNT_SID="..."
export TWILIO_AUTH_TOKEN="..."
export TWILIO_FROM_NUMBER="+15551234567"
export TO_NUMBER="+15557654321"
export LAT="37.7749"
export LON="-122.4194"
export UNITS="imperial"
export DRY_RUN="true"

python3 weather_sms.py
```

When `DRY_RUN=true`, the script fetches weather and builds the SMS but does not call Twilio.

## How to verify Open-Meteo access

Open-Meteo is public for this use case and does not require a key. Test with:

```bash
curl -sS "https://api.open-meteo.com/v1/forecast?latitude=37.7749&longitude=-122.4194&timezone=Etc%2FGMT%2B8&daily=temperature_2m_max,temperature_2m_min,precipitation_probability_max,uv_index_max&hourly=uv_index&temperature_unit=fahrenheit" | head
```

Expected result: JSON with `daily.time`, `daily.temperature_2m_max`, `daily.temperature_2m_min`, `daily.precipitation_probability_max`, and `hourly.uv_index`.

## GitHub Actions (daily run)

Workflow: `.github/workflows/send_weather_sms.yml`

- Scheduled at `14:00 UTC` daily
- Also supports manual runs via **Run workflow** (`workflow_dispatch`)
- Manual runs support `dry_run=true` to test without sending SMS

If you want the job to run at **07:00 fixed PST (UTC-8) year-round**, change the cron to `0 15 * * *`.

### Add GitHub Secrets

In your GitHub repo: **Settings → Secrets and variables → Actions → New repository secret**

Add:
- `TWILIO_ACCOUNT_SID`
- `TWILIO_AUTH_TOKEN`
- `TWILIO_FROM_NUMBER`
- `TO_NUMBER`

`LAT`, `LON`, and `UNITS` can be fixed directly in the workflow `env` block if you do not need per-environment values.

## Troubleshooting

- If Open-Meteo returns an error, workflow logs include the HTTP status code and a short snippet of the response body.
- If you get “UV N/A”, check that `hourly.uv_index` or `daily.uv_index_max` appears in the API response.
- For safe testing before Twilio verification, use `DRY_RUN=true`.
