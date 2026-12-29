"""Read the Clerk's published JSON feed. No requests to attachments or agenda pages."""
from __future__ import annotations

import datetime as dt
import html
import json
import re

from demolition_watch import tracking

FEED = "https://secure.toronto.ca/nm/notices.json"
INDIVIDUAL = "https://secure.toronto.ca/nm/api/individual/notice/"
DATE = r"([A-Za-z]+ \d{1,2}, \d{4})"
TIME = r"(\d{1,2}:\d{2}\s*[ap]\.?m\.?)"


def timestamp(date: str, time: str) -> str:
    value = time.replace(" ", "").replace(".", "")
    return dt.datetime.strptime(date + " " + value, "%B %d, %Y %I:%M%p").isoformat(timespec="minutes")


def extract(row: dict) -> dict | None:
    title = " ".join(row["title"].split())
    if not re.search(r"rental housing demolition", title, re.I):
        return None
    body = " ".join(html.unescape(re.sub(r"<[^>]*>", " ", row["noticeDescription"] or "")).split())
    files = [n.strip() for n in row.get("planningApplicationNumbers") or []
             if re.fullmatch(r"\s*\d{2}\s*\d{6}\s*[A-Z]{3}\s*\d{2}\s*RH\s*", n, re.I)]
    item = dict(url=INDIVIDUAL + str(int(row["noticeId"])) + ".do", title=title, files=files,
                published=dt.datetime.fromtimestamp(row["noticeDate"] / 1000, tracking.TORONTO).date().isoformat(),
                addresses=sorted({item["streetAddress"] for item in row.get("addressList") or []
                                  if item.get("streetAddress")}),
                cancelled=bool(re.search(r"cancel|postpon", title, re.I)),
                date=None, time=None, deadline=None, amendment=bool(re.search(
                    r"amend (?:the )?approval conditions|amended rental housing demolition", body, re.I)))
    # Both the event list and the HTML can be incomplete. Never use publication
    # time as meeting time or apply the speaker cutoff to written comments.
    matches = re.findall(r"\bDate:\s*" + DATE + r"\s+Time:\s*" + TIME, body, re.I)
    deadlines = re.findall(r"register by .{0,180}?no later than\s+" + TIME + r"\s+on\s+" + DATE,
                           body, re.I)
    if len(matches) == 1 and not re.search(r"\b(cancelled|canceled|cancellation|postponed|rescheduled)\b", title+" "+body, re.I):
        try:
            start = timestamp(*matches[0])
            item["date"], item["time"] = start.split("T")
            if len(deadlines) == 1:
                cutoff = timestamp(*reversed(deadlines[0]))
                if item["published"] <= cutoff < start:
                    item["deadline"] = cutoff
        except ValueError:
            pass
    return item


def extract_feed(content: bytes) -> dict:
    result = json.loads(content)
    rows = result["Records"]
    if not rows or result["Result"] != "OK" or len(rows) != int(result["TotalRecordCount"]):
        raise ValueError("Incomplete City notice feed")
    data = {str(r["noticeId"]): item for r in rows if (item := extract(r))}
    if not data:
        raise ValueError("No rental demolition notices found. Check the feed schema.")
    print("Clerk notices", len(rows), "rental demolition titles", len(data))
    return data
