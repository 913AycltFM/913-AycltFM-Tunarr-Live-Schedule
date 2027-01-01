#!/usr/bin/env python3
"""Fetch AzuraCast schedules and publish a Tunarr live-stream schedule manifest."""
from __future__ import annotations

import json
import os
import sys
import time
from datetime import date, datetime, time as dt_time, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
CONFIG_PATH = ROOT / "config" / "streams.json"
OUTPUT_PATH = ROOT / "live_schedule.json"
BASE_URL = os.getenv("AZURACAST_BASE_URL", "https://radio.913aycltfm.com").rstrip("/")
TZ = ZoneInfo("America/Chicago")
START_FIELDS = ("start", "start_time", "start_datetime", "startDateTime", "starts_at", "start_at")
END_FIELDS = ("end", "end_time", "end_datetime", "endDateTime", "ends_at", "end_at")
TITLE_FIELDS = ("name", "title", "program_name", "show_name", "playlist_name", "streamer_name", "dj_name")


def first(item, fields):
    if not isinstance(item, dict):
        return None
    for field in fields:
        value = item.get(field)
        if value is not None and value != "":
            return value
    return None


def parse_datetime(value):
    if value is None:
        return None
    if isinstance(value, (int, float)) or str(value).strip().isdigit():
        try:
            stamp = float(value)
            if stamp > 100_000_000_000:
                stamp /= 1000
            return datetime.fromtimestamp(stamp, timezone.utc).astimezone(TZ)
        except (ValueError, OverflowError, OSError):
            return None
    raw = str(value).strip()
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return (parsed.replace(tzinfo=TZ) if parsed.tzinfo is None else parsed).astimezone(TZ)
    except ValueError:
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y/%m/%d %H:%M:%S"):
            try:
                return datetime.strptime(raw, fmt).replace(tzinfo=TZ)
            except ValueError:
                pass
    return None


def unwrap_schedule(payload):
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("schedule", "schedules", "data", "items", "results"):
            nested = payload.get(key)
            if isinstance(nested, list):
                return nested
            if isinstance(nested, dict):
                found = unwrap_schedule(nested)
                if found:
                    return found
    return []


def fetch_json(url, api_key=""):
    headers = {
        "Accept": "application/json",
        "User-Agent": "91.3-Ayclt-FM-Tunarr-Live-Schedule/1.0",
        "Cache-Control": "no-cache",
    }
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
        headers["X-API-Key"] = api_key
    last_error = None
    for attempt in range(3):
        try:
            request = Request(url, headers=headers)
            with urlopen(request, timeout=45) as response:
                return json.loads(response.read().decode("utf-8-sig"))
        except (HTTPError, URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            last_error = exc
            if attempt < 2:
                time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"Unable to fetch {url}: {last_error}")


def get_title(item, station_name):
    value = first(item, TITLE_FIELDS)
    if isinstance(value, dict):
        value = first(value, ("name", "title"))
    return str(value).strip() if value else station_name


def get_dj(item):
    value = first(item, (
        "streamer_name", "streamerName", "dj_name", "djName",
        "presenter_name", "presenterName", "streamer", "dj", "presenter"
    ))
    if isinstance(value, dict):
        value = first(value, ("name", "display_name", "displayName", "username", "title"))
    if value:
        return str(value).strip()
    description = first(item, ("description", "desc"))
    if description:
        raw = str(description).strip()
        for prefix in ("Live DJ:", "Streamer:"):
            if raw.lower().startswith(prefix.lower()):
                return raw[len(prefix):].strip()
    return ""


def is_live(item, dj_name):
    for field in ("is_live", "live", "is_live_dj", "live_dj"):
        value = item.get(field) if isinstance(item, dict) else None
        if isinstance(value, bool):
            return value
        if isinstance(value, str) and value.strip().lower() in ("true", "yes", "1"):
            return True
        if isinstance(value, str) and value.strip().lower() in ("false", "no", "0"):
            return False
    return bool(dj_name)


def fetch_station(station, start_day, end_day, api_key):
    slug = station.get("azuracast_station_slug")
    if not slug:
        return []
    collected = []
    day = start_day
    while day <= end_day:
        chunk_end = min(day + timedelta(days=6), end_day)
        query = urlencode({"start": day.isoformat(), "end": chunk_end.isoformat(), "rows": 1000})
        url = f"{BASE_URL}/api/station/{slug}/schedule?{query}"
        payload = fetch_json(url, api_key)
        collected.extend(unwrap_schedule(payload))
        day = chunk_end + timedelta(days=1)

    events, seen = [], set()
    for item in collected:
        if not isinstance(item, dict):
            continue
        start = parse_datetime(first(item, START_FIELDS))
        end = parse_datetime(first(item, END_FIELDS))
        if not start or not end or end <= start:
            continue
        dj = get_dj(item)
        title = get_title(item, station.get("name", slug))
        key = (start.isoformat(), end.isoformat(), title, dj)
        if key in seen:
            continue
        seen.add(key)
        events.append({
            "start": start.isoformat(),
            "end": end.isoformat(),
            "title": title,
            "dj": dj or None,
            "live_dj": is_live(item, dj),
            "description": str(first(item, ("description", "desc")) or "").strip() or None,
        })
    return sorted(events, key=lambda event: event["start"])



def floor_to_five_minutes(value):
    return value.replace(minute=(value.minute // 5) * 5, second=0, microsecond=0)


def fill_schedule_gaps(events, start_time, end_time, station_name):
    """Return a complete, non-overlapping timeline with hourly fallback blocks."""
    ordered = sorted(events, key=lambda event: (event["start"], -(parse_datetime(event["end"]) - parse_datetime(event["start"])).total_seconds()))
    clean = []
    for original in ordered:
        event = dict(original)
        event_start = parse_datetime(event["start"])
        event_end = parse_datetime(event["end"])
        if not event_start or not event_end or event_end <= start_time or event_start >= end_time:
            continue
        event["start"] = max(event_start, start_time).isoformat()
        event["end"] = min(event_end, end_time).isoformat()
        if clean:
            previous_end = parse_datetime(clean[-1]["end"])
            current_start = parse_datetime(event["start"])
            if current_start < previous_end:
                if current_start == parse_datetime(clean[-1]["start"]):
                    if parse_datetime(event["end"]) <= previous_end:
                        continue
                    clean[-1] = event
                    continue
                event["start"] = previous_end.isoformat()
                if parse_datetime(event["end"]) <= previous_end:
                    continue
        clean.append(event)

    result = []
    cursor = start_time
    for event in clean:
        event_start = parse_datetime(event["start"])
        if event_start > cursor:
            gap_cursor = cursor
            while gap_cursor < event_start:
                next_hour = gap_cursor.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
                block_end = min(next_hour, event_start)
                result.append({
                    "start": gap_cursor.isoformat(),
                    "end": block_end.isoformat(),
                    "title": station_name,
                    "dj": None,
                    "live_dj": False,
                    "description": "No scheduled programme.",
                    "fallback": True,
                })
                gap_cursor = block_end
        if parse_datetime(event["end"]) > cursor:
            result.append(event)
            cursor = parse_datetime(event["end"])
    while cursor < end_time:
        next_hour = cursor.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        block_end = min(next_hour, end_time)
        result.append({
            "start": cursor.isoformat(),
            "end": block_end.isoformat(),
            "title": station_name,
            "dj": None,
            "live_dj": False,
            "description": "No scheduled programme.",
            "fallback": True,
        })
        cursor = block_end

    previous_end = None
    for event in result:
        event_start = parse_datetime(event["start"])
        event_end = parse_datetime(event["end"])
        if not event_start or not event_end or event_end <= event_start:
            raise RuntimeError(f"Invalid schedule entry for {station_name}: {event}")
        if previous_end and event_start < previous_end:
            raise RuntimeError(f"Overlapping schedule entries for {station_name}: {event}")
        previous_end = event_end
    return result


def main():
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    now = datetime.now(TZ)
    window_start = floor_to_five_minutes(now)
    window_end = window_start + timedelta(days=7)
    start_day = window_start.date() - timedelta(days=1)
    end_day = window_end.date()
    api_key = os.getenv("AZURACAST_API_KEY", "").strip()
    output = {
        "timezone": config.get("timezone", "America/Chicago"),
        "source": "AzuraCast",
        "generated_at": now.isoformat(),
        "window_start": window_start.isoformat(),
        "window_end": window_end.isoformat(),
        "stations": [],
        "cameras": [],
    }
    errors = []
    main_schedule = None

    for stream in config.get("streams", []):
        if stream.get("type") == "camera":
            continue
        station_name = stream.get("name", stream.get("id", "Radio station"))
        try:
            fetched = fetch_station(stream, start_day, end_day, api_key)
            schedule = fill_schedule_gaps(fetched, window_start, window_end, station_name)
            active = next(
                (event for event in schedule
                 if parse_datetime(event["start"]) <= now < parse_datetime(event["end"])),
                None,
            )
            station_output = {
                "id": stream["id"],
                "name": station_name,
                "azuracast_station_slug": stream["azuracast_station_slug"],
                "hls_url": stream["hls_url"],
                "current": active,
                "schedule": schedule,
            }
            output["stations"].append(station_output)
            if stream.get("id") == "main":
                main_schedule = schedule
            print(f"{station_name}: {len(fetched)} fetched entries; {len(schedule)} timeline entries; current: {active['title'] if active else 'none'}")
        except Exception as exc:
            errors.append(f"{station_name}: {exc}")
            print(errors[-1], file=sys.stderr)
            output["stations"].append({
                "id": stream["id"],
                "name": station_name,
                "azuracast_station_slug": stream.get("azuracast_station_slug"),
                "hls_url": stream["hls_url"],
                "current": None,
                "schedule": [],
                "error": str(exc),
            })

    # Both studio camera channels follow the Main station's programme guide.
    for camera in (item for item in config.get("streams", []) if item.get("type") == "camera"):
        schedule = [dict(event) for event in main_schedule] if main_schedule is not None else []
        active = next(
            (event for event in schedule
             if parse_datetime(event["start"]) <= now < parse_datetime(event["end"])),
            None,
        )
        output["cameras"].append({
            "id": camera["id"],
            "name": camera["name"],
            "hls_url": camera["hls_url"],
            "current": active,
            "schedule": schedule,
            **({"error": "Main station schedule unavailable; camera schedule was not mirrored."} if main_schedule is None else {}),
        })
        print(f"{camera['name']}: mirrored {len(schedule)} Main schedule entries")

    OUTPUT_PATH.write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {OUTPUT_PATH}")
    radio_count = len([s for s in config.get("streams", []) if s.get("type") != "camera"])
    if errors and len(errors) == radio_count:
        raise SystemExit("All station schedule requests failed; generated output is marked with errors.")


if __name__ == "__main__":
    main()
