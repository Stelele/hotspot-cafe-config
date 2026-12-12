#!/usr/bin/env python3
"""Connection funnel: how far each device gets, per day.

Steps, each counted as unique devices (MAC addresses) per day:

  joined  got an address from the router's DHCP (any device on the WiFi,
          even if no captive page ever opens) - /var/log/njeremoto-router.log,
          see mikrotik/07-join-logging.rsc
  opened  was sent the login page           - index.html?...&mac= (nginx log;
          counted from the request, so it holds even when the phone's
          sign-in window closes before the page's scripts run)
  buy     tapped the Buy button             - tracker e=buy   (nginx log)
  paid    came back from checkout with a voucher - tracker e=paid
  online  started a RADIUS session          - radacct + radacct_history

Run on the droplet (it needs the logs and local MySQL socket auth), from a
laptop:

    ssh -i ~/.ssh/<droplet-key> root@165.232.33.196 'python3 - --days 14' < droplet/funnel-report.py

Logs and MySQL are UTC on the droplet; days are reported in cafe time.
With --html PATH it writes the owner's web page instead (cron, every 15 min:
droplet/funnel/njeremoto-funnel.cron).
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import glob
import gzip
import os
import re
import subprocess
import urllib.parse
from zoneinfo import ZoneInfo

CAFE_TZ = ZoneInfo("Africa/Harare")
JOIN_LOGS = "/var/log/njeremoto-router.log*"
NGINX_LOGS = "/var/log/nginx/access.log*"
# Cafe equipment, not customers: the customer AP and the hotspot bypass list
# (router /ip hotspot ip-binding). Keep in step with the router.
NOT_CUSTOMERS = {
    "D40DAB062830",  # AP3000-Outdoor (customer access point on ether2)
    "B07B25659851",  # mgmt laptop ngift-pc
    "960C13F03556",  # osmond-work
    "ACD1B8DB1FDF",  # mugweni-inspiron3542 work laptop
}
STEPS = ("joined", "opened", "buy", "paid", "online")
TRACKER_STEPS = {"buy": "buy", "paid": "paid"}

# "<RFC 3339 receive time> <raw syslog> ... assigned 192.168.88.37 for B0:E4:5C:27:EF:F2 Samsung"
# \b keeps "deassigned" (lease released) out.
JOIN_RE = re.compile(r"^(?P<time>\S+) .*\bassigned \S+ for (?P<mac>[0-9A-Fa-f:]{17})(?: (?P<name>\S+))?")
TRACKER_RE = re.compile(r'\[(?P<time>[^\]]+)\] "GET [^"]*?/rd-wb\.gif\?(?P<query>[^" ]*) HTTP')
PAGE_RE = re.compile(r'\[(?P<time>[^\]]+)\] "GET /login/njeremoto/index\.html\?(?P<query>[^" ]*) HTTP')


def mac_key(mac: str) -> str:
    """12 uppercase hex digits, or "" when it is not a MAC."""
    digits = re.sub(r"[^0-9A-Fa-f]", "", mac or "").upper()
    return digits if len(digits) == 12 else ""


def cafe_day(utc: dt.datetime) -> dt.date:
    return utc.replace(tzinfo=dt.timezone.utc).astimezone(CAFE_TZ).date()


def log_lines(pattern: str):
    for path in sorted(glob.glob(pattern)):
        opener = gzip.open if path.endswith(".gz") else open
        with opener(path, "rt", errors="replace") as fh:
            yield from fh


def read_joins(seen, since: dt.datetime) -> dict[str, str]:
    """Record joins; return each MAC's phone name (DHCP hostname) where sent."""
    names: dict[str, str] = {}
    for line in log_lines(JOIN_LOGS):
        m = JOIN_RE.search(line)
        if not m:
            continue
        when = dt.datetime.fromisoformat(m["time"]).astimezone(dt.timezone.utc).replace(tzinfo=None)
        if when >= since:
            mac = mac_key(m["mac"])
            seen["joined"][cafe_day(when)].add(mac)
            if m["name"]:
                names[mac] = m["name"]
    return names


def read_portal(seen, since: dt.datetime) -> None:
    """Login page requests (opened) and tracker events (buy, paid)."""
    for line in log_lines(NGINX_LOGS):
        if "rd-wb.gif" in line:
            m = TRACKER_RE.search(line)
            step = m and TRACKER_STEPS.get((urllib.parse.parse_qs(m["query"]).get("e") or [""])[0])
        elif "/login/njeremoto/index.html?" in line:
            m = PAGE_RE.search(line)
            step = "opened"
        else:
            continue
        if not m or not step:
            continue
        # The router's $(mac-esc) is encoded twice on the way to the page.
        mac = urllib.parse.unquote((urllib.parse.parse_qs(m["query"]).get("mac") or [""])[0])
        mac = mac_key(mac)
        if not mac:
            continue
        when = dt.datetime.strptime(m["time"], "%d/%b/%Y:%H:%M:%S %z").astimezone(dt.timezone.utc).replace(tzinfo=None)
        if when >= since:
            seen[step][cafe_day(when)].add(mac)


def read_online(seen, since: dt.datetime) -> None:
    start = since.strftime("%Y-%m-%d %H:%M:%S")
    sql = (
        f"SELECT callingstationid, acctstarttime FROM radacct WHERE acctstarttime >= '{start}'"
        f" UNION ALL SELECT callingstationid, acctstarttime FROM radacct_history WHERE acctstarttime >= '{start}'"
    )
    out = subprocess.run(["mysql", "-N", "-B", "rd", "-e", sql], capture_output=True, text=True, check=True).stdout
    for row in out.splitlines():
        mac, _, started = row.partition("\t")
        mac = mac_key(mac)
        if mac and started and started != "NULL":
            seen["online"][cafe_day(dt.datetime.strptime(started, "%Y-%m-%d %H:%M:%S"))].add(mac)


Sets = dict[str, set[str]]


def collect(days: int) -> tuple[dt.date, dt.date, list[tuple[dt.date, Sets]]]:
    """First day, today, and each cafe day's devices per step (oldest first)."""
    today = dt.datetime.now(CAFE_TZ).date()
    first = today - dt.timedelta(days=days - 1)
    since = dt.datetime.combine(first, dt.time(), CAFE_TZ).astimezone(dt.timezone.utc).replace(tzinfo=None)

    seen: dict[str, dict[dt.date, set[str]]] = {s: collections.defaultdict(set) for s in STEPS}
    names = read_joins(seen, since)
    read_portal(seen, since)
    read_online(seen, since)

    # Many phones pick a new random MAC each time they reconnect, so one phone
    # shows up as several MACs. Count MACs that sent the same phone name as one
    # phone. Exact for names with a per-device suffix (android-70851600ba81e872,
    # HUAWEI_P40_lite-ee284b65f); two people with a bare model name
    # (ZTE-Blade-A36) count as one.
    def phone(mac: str) -> str:
        return "name:" + names[mac] if mac in names else mac

    rows = []
    for i in range(days):
        day = first + dt.timedelta(days=i)
        rows.append((day, {s: {phone(m) for m in seen[s].get(day, set()) - NOT_CUSTOMERS} for s in STEPS}))
    return first, today, rows


def union(rows: list[tuple[dt.date, Sets]]) -> Sets:
    """Unique devices per step across several days."""
    return {s: set().union(*(sets[s] for _, sets in rows)) for s in STEPS}


def gaps(sets: Sets) -> tuple[int, int]:
    """Joined but never opened the page, joined but never online."""
    return len(sets["joined"] - sets["opened"]), len(sets["joined"] - sets["online"])


def print_text(first: dt.date, today: dt.date, rows: list[tuple[dt.date, Sets]]) -> None:
    def row(label: str, sets: Sets) -> None:
        counts = [len(sets[s]) for s in STEPS]
        print(f"{label:<12}" + "".join(f"{n:>8}" for n in counts) + "".join(f"{n:>12}" for n in gaps(sets)))

    print(f"Connection funnel {first} .. {today} (cafe time), unique devices\n")
    print(f"{'day':<12}" + "".join(f"{s:>8}" for s in STEPS) + f"{'not opened':>12}{'not online':>12}")
    for day, sets in rows:
        row(str(day), sets)
    total = union(rows)
    row("all days", total)
    print(
        "\nnot opened = joined but the login page never loaded that day."
        "\nnot online = joined but no RADIUS session started that day."
        "\nonline can exceed paid: counter vouchers, welcome back and permanent users skip checkout."
    )
    if not total["joined"]:
        print("\nNo join lines found: is mikrotik/07-join-logging.rsc deployed?")


STEP_LABELS = {
    "joined": "Joined the WiFi",
    "opened": "Saw the login page",
    "buy": "Tapped Buy",
    "paid": "Paid online",
    "online": "Got online",
}

PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="900">
<title>Njeremoto WiFi funnel</title>
<style>
.viz-root {{
  color-scheme: light;
  --surface-1: #ffffff; --surface-2: #f5f5f5; --rule: #e2e2e2;
  --text-primary: #191919; --text-secondary: #666666;
  --series-1: #257de0;
}}
@media (prefers-color-scheme: dark) {{
  .viz-root {{
    color-scheme: dark;
    --surface-1: #191919; --surface-2: #242424; --rule: #383838;
    --text-primary: #efefef; --text-secondary: #9c9c9c;
    --series-1: #338ced;
  }}
}}
body {{ margin: 0; }}
.viz-root {{ background: var(--surface-1); color: var(--text-primary); min-height: 100vh;
  font: 15px/1.45 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }}
main {{ max-width: 720px; margin: 0 auto; padding: 20px 16px 40px; }}
h1 {{ font-size: 20px; margin: 0 0 2px; }}
h2 {{ font-size: 16px; margin: 28px 0 10px; }}
.muted {{ color: var(--text-secondary); font-size: 13px; }}
.tiles {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin-top: 16px; }}
.tile {{ background: var(--surface-2); border-radius: 8px; padding: 10px 12px; }}
.tile b {{ display: block; font-size: 26px; font-variant-numeric: tabular-nums; }}
.tile span {{ color: var(--text-secondary); font-size: 13px; }}
.funnel {{ display: grid; grid-template-columns: 9.5em 1fr; gap: 2px 10px; align-items: center; }}
.funnel dt {{ font-size: 14px; }}
.funnel dd {{ margin: 0; display: flex; align-items: center; gap: 8px; min-height: 26px; }}
.bar {{ height: 20px; background: var(--series-1); border-radius: 0 4px 4px 0; min-width: 0; }}
.val {{ font-size: 13px; font-variant-numeric: tabular-nums; white-space: nowrap; }}
.val small {{ color: var(--text-secondary); }}
table {{ width: 100%; border-collapse: collapse; font-size: 13px; font-variant-numeric: tabular-nums; }}
th, td {{ padding: 6px 4px; text-align: right; border-bottom: 1px solid var(--rule); }}
th {{ color: var(--text-secondary); font-weight: 500; vertical-align: bottom; }}
th:first-child, td:first-child {{ text-align: left; white-space: nowrap; }}
.scroll {{ overflow-x: auto; }}
ul.muted {{ padding-left: 18px; }}
</style>
</head>
<body class="viz-root">
<main>
<h1>Njeremoto WiFi funnel</h1>
<div class="muted">Updated {updated} (cafe time). Counts are phones (unique devices). Refreshes every 15 minutes.</div>
{tiles}
<h2>Today</h2>
{today_funnel}
<h2>Last 7 days</h2>
{week_funnel}
<h2>Each day</h2>
<div class="scroll"><table>
<thead><tr><th>Day</th>{head}<th>Never saw page</th><th>Never online</th></tr></thead>
<tbody>
{body}
</tbody></table></div>
<ul class="muted">
<li><b>Never saw page</b>: joined the WiFi but the login page never loaded (the phone's sign-in window did not open, or they ignored it).</li>
<li><b>Never online</b>: joined the WiFi but did not log in that day.</li>
<li><b>Got online</b> can be higher than <b>Paid online</b>: vouchers sold at the counter, welcome-back and staff logins skip online payment.</li>
<li>Experiment: the Buy button reads "Buy Voucher with EcoCash" since Fri Dec 11, 19:04 (was "Buy a WiFi Voucher"). Compare Tapped Buy against Saw the login page.</li>
<li>Several MACs that sent the same phone name count as one phone (many phones change MAC each time they reconnect). Two people with the same bare model name, like ZTE-Blade-A36, count as one.</li>
<li>Joins are counted from Fri Dec 11, 18:10. The cafe's own access point and staff laptops are left out.</li>
</ul>
</main>
</body>
</html>
"""


def funnel_html(sets: Sets) -> str:
    counts = {s: len(sets[s]) for s in STEPS}
    top = max(counts.values()) or 1
    joined = counts["joined"]
    rows = []
    for s in STEPS:
        n = counts[s]
        pct = f" <small>{round(100 * n / joined)}% of joined</small>" if joined and s != "joined" else ""
        rows.append(
            f'<dt>{STEP_LABELS[s]}</dt><dd><div class="bar" style="width:{100 * n / top:.1f}%"></div>'
            f'<span class="val">{n}{pct}</span></dd>'
        )
    return '<dl class="funnel">' + "".join(rows) + "</dl>"


def write_html(path: str, rows: list[tuple[dt.date, Sets]]) -> None:
    today_sets = rows[-1][1]
    week = union(rows[-7:])
    not_opened, not_online = gaps(today_sets)
    tiles = (
        '<div class="tiles">'
        f'<div class="tile"><b>{len(today_sets["joined"])}</b><span>joined the WiFi today</span></div>'
        f'<div class="tile"><b>{not_opened}</b><span>never saw the login page</span></div>'
        f'<div class="tile"><b>{not_online}</b><span>joined but never got online</span></div>'
        "</div>"
    )
    body = "\n".join(
        f"<tr><td>{day:%a %b} {day.day}</td>" + "".join(f"<td>{len(sets[s])}</td>" for s in STEPS)
        + "".join(f"<td>{n}</td>" for n in gaps(sets)) + "</tr>"
        for day, sets in reversed(rows)
    )
    now = dt.datetime.now(CAFE_TZ)
    page = PAGE.format(
        updated=f"{now:%a %b} {now.day}, {now:%H:%M}",
        tiles=tiles,
        today_funnel=funnel_html(today_sets),
        week_funnel=funnel_html(week),
        head="".join(f"<th>{STEP_LABELS[s]}</th>" for s in STEPS),
        body=body,
    )
    tmp = f"{path}.tmp"
    with open(tmp, "w") as fh:
        fh.write(page)
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)  # atomic: readers never see half a page


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--days", type=int, default=14, help="cafe days to report, today included (default 14)")
    parser.add_argument("--html", metavar="PATH", help="write the web page to PATH instead of printing a table")
    args = parser.parse_args()

    first, today, rows = collect(args.days)
    if args.html:
        write_html(args.html, rows)
    else:
        print_text(first, today, rows)


if __name__ == "__main__":
    main()
