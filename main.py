#!/usr/bin/env python3
import sys
import time
import re
from urllib import request, parse

# Hardcoded thresholds: list of (seconds, priority)
# Separate sets for 'starts in' and 'ends in'
THRESHOLDS_START: list[tuple[int, int]] = [
    (15, 0),
]

THRESHOLDS_END: list[tuple[int, int]] = [
    (60, 1),
]

DEFAULT_PRIORITY_START = 1
DEFAULT_PRIORITY_END = 2
DEFAULT_PRIORITY_CHANGE = 2
USER_NAME = "live-studio"
POLL_SECONDS = 0.5


def send_message(base_host: str, text: str, priority: int) -> None:
    print(text)
    now = time.localtime()
    datestr = time.strftime("%a %b %d %Y %H:%M:%S GMT%z (%Z)", now)
    params = {
        "date": datestr,
        "user": USER_NAME,
        "priority": str(priority),
        "text": text,
    }
    qs = parse.urlencode(params)
    url = base_host.rstrip("/") + "/insert_entry.php"
    sep = "&" if ("?" in url) else "?"
    full_url = f"{url}{sep}{qs}"

    with request.urlopen(full_url, timeout=5) as _:
        pass  # fire-and-forget


def fetch_html(url: str) -> str | None:
    try:
        with request.urlopen(url, timeout=10) as resp:
            return resp.read().decode("utf-8", errors="ignore")
    except Exception:
        return None


def parse_seconds(text: str) -> int | None:
    if not text:
        return None
    t = text.lower()
    minutes = 0
    seconds = 0

    m = re.search(r"(\d+)\s*minute", t)
    if m:
        minutes = int(m.group(1))

    s = re.search(r"(\d+)\s*second", t)
    if s:
        seconds = int(s.group(1))

    if minutes == 0 and seconds == 0:
        # As a fallback, if there's a single number, assume seconds
        anynum = re.search(r"(\d+)", t)
        if anynum:
            seconds = int(anynum.group(1))
        else:
            return None

    return minutes * 60 + seconds


def clean_text(s: str) -> str:
    # Remove simple <br> tags and trim whitespace
    s = re.sub(r"<br\s*/?>", " ", s, flags=re.I)
    return re.sub(r"\s+", " ", s).strip()


def parse_page(html: str) -> dict:
    parts = re.findall(r"<h1[^>]*>(.*?)</h1>", html, flags=re.I | re.S)
    parts = [clean_text(p) for p in parts]

    status_text = parts[0].lower() if len(parts) > 0 else ""
    title = parts[1] if len(parts) > 1 else ""
    time_text = parts[2] if len(parts) > 2 else ""

    status = "unknown"
    starts_in = None
    ends_in = None

    if "now playing" in status_text:
        status = "now"
        ends_in = parse_seconds(time_text)
    elif "playing soon" in status_text:
        status = "soon"
        starts_in = parse_seconds(time_text)

    return {
        "status": status,
        "title": title,
        "starts_in": starts_in,
        "ends_in": ends_in,
    }


def process_thresholds(
    kind: str,
    prev_value: int | None,
    current_value: int | None,
    title: str,
    triggered: set[int],
    destination: str,
    thresholds: list[tuple[int, int]],
) -> int | None:
    if current_value is None:
        return current_value

    for sec, pri in thresholds:
        if sec in triggered:
            continue
        crossed = (prev_value is None or prev_value > sec) and current_value <= sec
        if crossed:
            msg = f"'{title}' {kind} in {sec} seconds"
            send_message(destination, msg, priority=pri)
            triggered.add(sec)

    return current_value


# (No CLI thresholds; hardcoded above)


def main() -> int:
    if len(sys.argv) < 3:
        print("Usage: python3 main.py <scheduler_host> <icat_host>")
        print(
            "Example: python3 main.py http://live-2.icpc.live:8081 http://172.24.0.253:8080"
        )
        return 2

    endpoint = sys.argv[1]
    base_host = sys.argv[2]

    last_status = None
    last_title = None
    prev_starts_in = None
    prev_ends_in = None
    triggered_start: set[int] = set()
    triggered_end: set[int] = set()

    print(
        f"Polling {endpoint} every {POLL_SECONDS:.0f}s; "
        f"start={[s for s,_ in THRESHOLDS_START]}; end={[s for s,_ in THRESHOLDS_END]}"
    )

    try:
        while True:
            html = fetch_html(endpoint + "/Commentator")
            if html is None:
                time.sleep(POLL_SECONDS)
                continue

            info = parse_page(html)
            status = info["status"]
            title = info["title"]
            starts_in = info["starts_in"]
            ends_in = info["ends_in"]

            # Status/title change event (first change only)
            if status != last_status or title != last_title:
                triggered_start.clear()
                triggered_end.clear()
                prev_starts_in = None
                prev_ends_in = None

                last_status = status
                last_title = title

                if status == "soon" and starts_in is not None:
                    msg = f"Playing Soon — '{title}' starts in {starts_in} seconds"
                    send_message(base_host, msg, priority=DEFAULT_PRIORITY_START)
                elif status == "now" and ends_in is not None:
                    msg = f"Now Playing — '{title}' ends in {ends_in} seconds"
                    send_message(base_host, msg, priority=DEFAULT_PRIORITY_END)
                elif status != "unknown":
                    msg = f"Status changed — '{title}' ({status})"
                    send_message(base_host, msg, priority=DEFAULT_PRIORITY_CHANGE)

                # Reset threshold tracking on change

            # Threshold crossings (shared logic)
            if status == "soon":
                prev_starts_in = process_thresholds(
                    "starts",
                    prev_starts_in,
                    starts_in,
                    title,
                    triggered_start,
                    base_host,
                    THRESHOLDS_START,
                )

            if status == "now":
                prev_ends_in = process_thresholds(
                    "ends",
                    prev_ends_in,
                    ends_in,
                    title,
                    triggered_end,
                    base_host,
                    THRESHOLDS_END,
                )

            time.sleep(POLL_SECONDS)

    except KeyboardInterrupt:
        print("Stopped.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
