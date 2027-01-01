# 91.3 Ayclt FM Tunarr Live Schedule

A separate integration project for connecting 91.3 Ayclt FM's AzuraCast DJ schedules with live video/audio streams hosted by Datarhei Restreamer and a Tunarr-compatible TV workflow.

## Goals

- Read current and upcoming DJ schedules from the 91.3 Ayclt FM AzuraCast station schedule APIs.
- Map each station to its corresponding live Restreamer HLS stream.
- Publish machine-readable schedule and stream-mapping data for the Tunarr integration.
- Keep this integration separate from the existing [91.3 Ayclt FM TV](https://github.com/913AycltFM/91.3-Ayclt-FM-TV) project.

## Stations

| Station | AzuraCast station slug |
|---|---|
| Main | `91.3_ayclt_fm` |
| HD2 | `91.3_ayclt_fm_hd2` |
| HD3 | `91.3_ayclt_fm_hd3` |
| HD4 | `91.3_ayclt_fm_hd4` |
| Gaming Central Radio | `gaming_central_radio` |

Schedule API pattern:

```
https://radio.913aycltfm.com/api/station/{station_slug}/schedule
```

## Integration design

1. Fetch station schedules from AzuraCast.
2. Normalize schedule entries and times to the station's local timezone (America/Chicago).
3. Associate each station with its configured Restreamer HLS URL.
4. Generate schedule and stream-mapping outputs for the selected Tunarr integration method.

## Configuration

Restreamer HLS URLs and Tunarr connection details must be supplied by the operator. They are intentionally not guessed or copied from the existing TV project's Tunarr-generated `/memfs/` stream URLs.

Do not commit passwords, API keys, access tokens, or other secrets. Use GitHub Actions secrets or local environment variables for credentials.

## Important notes

- The existing TV repository remains the source of its current M3U and XMLTV outputs.
- This repository is a separate integration and must not modify the existing TV repository's files.
- Only confirmed Restreamer HLS endpoints should be used as live stream sources.
- Tunarr's supported live-input workflow and version should be verified before enabling automated publishing.

## Status

Initial project scaffold. Next implementation step: add the schedule synchronizer and the operator-provided Restreamer stream map, then validate the chosen Tunarr integration path.
