# 91.3 Ayclt FM Tunarr Live Schedule

A separate integration project for connecting 91.3 Ayclt FM's AzuraCast DJ schedules with the configured HLS streams and a Tunarr-compatible TV workflow.

## Stations and streams

The complete seven-stream mapping is in [config/streams.json](config/streams.json). It includes Main, HD2, HD3, HD4, Gaming Central Radio, Live Studio Cam, and Mobile Studio Cam. The five radio stations are mapped to their AzuraCast station slugs; the two studio cameras are stream-only entries.

## Automatic schedule synchronization

`sync_schedule.py` fetches the AzuraCast schedules for all five radio stations, normalizes timestamps to America/Chicago, and writes `live_schedule.json` for a rolling seven-day window. It removes duplicate and overlapping entries, fills unscheduled gaps with hourly station fallback blocks, and validates each timeline before publishing. Each radio station entry includes its HLS URL, current programme, and complete schedule. Both studio camera entries mirror the Main station's current programme and seven-day schedule while retaining their own HLS URLs.

GitHub Actions runs the synchronizer every five minutes and can also be started manually from the Actions tab. Updated schedule data is committed to `main` only when the generated content changes.

The schedule API pattern is:

```
https://radio.913aycltfm.com/api/station/{station_slug}/schedule
```

## Run locally

Requires Python 3.10 or newer:

```bash
python sync_schedule.py
```

Optional environment variables:

- `AZURACAST_BASE_URL`: defaults to `https://radio.913aycltfm.com`.
- `AZURACAST_API_KEY`: optional AzuraCast API key. If needed in GitHub Actions, add it as a repository secret named `AZURACAST_API_KEY`.

## Security and boundaries

- Never commit passwords, API keys, access tokens, or other secrets.
- The HLS URLs in `config/streams.json` are the operator-provided stream mappings.
- The existing [91.3 Ayclt FM TV](https://github.com/913AycltFM/91.3-Ayclt-FM-TV) repository remains separate and is not modified by this project.
- This project currently generates schedule and stream mapping data. It does not yet write channels or schedules into Tunarr; that requires confirming the supported Tunarr API/import workflow and the installed Tunarr version.
