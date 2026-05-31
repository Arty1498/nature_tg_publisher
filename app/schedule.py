from datetime import datetime, timedelta

import pytz


def time_to_minutes(value: str) -> int:
    hour, minute = value.strip().split(":")
    return int(hour) * 60 + int(minute)


def compute_publish_date(
    run_date: str,
    slot_time: str,
    prepare_time: str,
    timezone: str,
) -> str:
    """
    If the publish slot is at or before prepare time on the clock,
    the post goes out on the next calendar day (evening prepare → morning publish).
    """
    tz = pytz.timezone(timezone)
    base = tz.localize(datetime.strptime(run_date, "%Y-%m-%d"))

    if time_to_minutes(slot_time) <= time_to_minutes(prepare_time):
        return (base + timedelta(days=1)).strftime("%Y-%m-%d")

    return run_date
