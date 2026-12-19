"""One shared list page: summary cards, filters, search, sorting, pages, details pop-up and CSV export.

Every list in the portal uses this, so all pages look and work the same way.
A row is a plain dict. `_url` opens a page, `_detail` fills the details pop-up, `_filters` adds filter-only values.
"""
import csv
from collections import Counter
from datetime import date, datetime
from urllib.parse import urlencode

from django.core.paginator import Paginator
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone

from .services import log

PER_PAGE = 25
TONES = {
    "good": {"Valid", "Fully compliant", "Live", "Done", "Low", "Normal call", "Vendor ticket found", "Answered"},
    "warn": {"Needs attention", "Needs review", "Pending", "Medium", "High", "Maybe", "Probably", "Not checked",
             "Unwanted marketing", "Follow up"},
    "bad": {"Not found", "Not compliant", "Critical", "Very High", "Critical High", "Almost certainly", "Fraud or scam",
            "Illegal robocall", "No vendor ticket"},
}
TONE_OF = {text: name for name, texts in TONES.items() for text in texts}


def tone(value):
    return TONE_OF.get(str(value), "plain")


def rating_tone(value):
    """For Low, Medium, High ratings, where High is the worst level."""
    return "bad" if value == "High" else tone(value)


def col(key, label, kind="text"):
    return {"key": key, "label": label, "kind": kind}


def card(label, value, color="plain", **params):
    """A summary card. With `params` it also works as a filter when clicked."""
    return {"label": label, "value": value, "tone": color, "params": params}


def show(value, kind="text"):
    if value is None or value == "":
        return "–"
    if isinstance(value, datetime):
        return timezone.localtime(value).strftime("%d %b %Y, %H:%M")
    if isinstance(value, date):
        return value.strftime("%d %b %Y")
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if kind == "money":
        return f"${value:,.2f}"
    if kind == "num":
        return f"{value:,}"
    return str(value)


def sort_key(value):
    if isinstance(value, datetime):
        return value.timestamp()
    if isinstance(value, date):
        return value.toordinal()
    return value.lower() if isinstance(value, str) else value


def value_of(row, key):
    return row.get("_filters", {}).get(key, row.get(key))


def as_day(value):
    return timezone.localtime(value).date() if isinstance(value, datetime) else value


def parse_day(text):
    try:
        return date.fromisoformat(text or "")
    except ValueError:
        return None


def safe_cell(text):
    """Stop a spreadsheet from running text that starts like a formula."""
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def percent(part, whole):
    return round(part * 100 / whole, 1) if whole else 0


def bars(items, limit=8, color="plain"):
    """Data for a horizontal bar chart. Use color="auto" to colour each bar by its meaning."""
    items = items.most_common(limit) if isinstance(items, Counter) else items
    top = max((v for _, v in items), default=0) or 1
    return [{"label": k, "value": v, "width": round(v * 100 / top), "tone": tone(k) if color == "auto" else color}
            for k, v in items]


def columns_chart(pairs):
    top = max((v for _, v in pairs), default=0) or 1
    return [{"day": d, "value": v, "height": max(round(v * 100 / top), 2 if v else 0)} for d, v in pairs]


def csv_response(title, columns, rows):
    name = title.lower().replace(" ", "_").replace("/", "_")
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{name}.csv"'
    response.write("\ufeff")   # lets Excel read the text correctly
    writer = csv.writer(response)
    columns = [c for c in columns if c["kind"] != "audio"]
    writer.writerow([c["label"] for c in columns])
    for row in rows:
        values = [row.get(c["key"]) for c in columns]
        writer.writerow(["" if v in (None, "") else safe_cell(show(v, c["kind"])) for v, c in zip(values, columns)])
    return response


def list_page(request, title, intro, rows, columns, cards=(), filters=(), date_key=None, sort="", tabs=(),
              template="portal/list.html", **extra):
    get = request.GET
    query = get.get("q", "").strip()
    chosen = {f["key"]: get.get(f["key"], "") for f in filters}
    for item in cards:                       # cards may filter on a value that has no drop-down
        for key in item["params"]:
            chosen.setdefault(key, get.get(key, ""))
    day_from = parse_day(get.get("from")) if date_key else None
    day_to = parse_day(get.get("to")) if date_key else None

    options = []
    for f in filters:
        values = sorted({str(value_of(r, f["key"])) for r in rows if value_of(r, f["key"]) not in (None, "")})
        options.append({**f, "values": values, "chosen": chosen[f["key"]]})

    # ---- filter and search
    shown = [r for r in rows if all(not v or str(value_of(r, k)) == v for k, v in chosen.items())]
    if query:
        words = query.lower()
        shown = [r for r in shown if any(words in show(r.get(c["key"]), c["kind"]).lower() for c in columns)]
    if day_from:
        shown = [r for r in shown if r.get(date_key) and as_day(r[date_key]) >= day_from]
    if day_to:
        shown = [r for r in shown if r.get(date_key) and as_day(r[date_key]) <= day_to]

    # ---- sort, with empty values always last
    asked = get.get("sort", "")
    order = asked if asked.lstrip("-") in {c["key"] for c in columns} else sort
    if order:
        name = order.lstrip("-")
        filled = [r for r in shown if r.get(name) not in (None, "")]
        empty = [r for r in shown if r.get(name) in (None, "")]
        shown = sorted(filled, key=lambda r: sort_key(r[name]), reverse=order.startswith("-")) + empty

    if get.get("export") == "csv":
        log(request, "Exported a list", title)
        return csv_response(title, columns, shown)

    # ---- links keep the current filters
    kept = {k: v for k, v in get.items() if k not in ("page", "export") and v}
    base = {k: v for k, v in kept.items() if k in ("tab", "year")}
    page = Paginator(shown, PER_PAGE).get_page(get.get("page"))
    table = [{
        "url": r.get("_url"), "detail": r.get("_detail"), "title": show(r.get(columns[0]["key"])),
        "cells": [{"kind": c["kind"], "label": c["label"], "raw": r.get(c["key"]), "text": show(r.get(c["key"]), c["kind"]),
                   "tone": {"badge": tone, "rating": rating_tone}.get(c["kind"], str)(r.get(c["key"]))} for c in columns],
    } for r in page]
    heads = []
    for c in columns:
        current = order.lstrip("-") == c["key"]
        next_sort = "-" + c["key"] if current and not order.startswith("-") else c["key"]
        heads.append({**c, "arrow": ("↓" if order.startswith("-") else "↑") if current else "",
                      "link": "?" + urlencode({**kept, "sort": next_sort})})
    card_list = []
    for item in cards:
        active = bool(item["params"]) and all(get.get(k) == v for k, v in item["params"].items())
        card_list.append({**item, "active": active, "text": show(item["value"], "num") if isinstance(item["value"], int) else item["value"],
                          "link": "?" + urlencode(base if active else {**base, **item["params"]})})
    extra_filters = {k: v for k, v in chosen.items() if v and k not in {f["key"] for f in filters}}
    return render(request, template, {
        "title": title, "intro": intro, "heads": heads, "table": table, "page": page, "cards": card_list,
        "filters": options, "query": query, "date_key": date_key, "tabs": tabs,
        "day_from": day_from.isoformat() if day_from else "", "day_to": day_to.isoformat() if day_to else "",
        "keep": {**base, **extra_filters, **({"sort": asked} if asked else {})},
        "filtered": bool(set(kept) - {"tab", "year", "sort"}), "clear": "?" + urlencode(base),
        "page_link": "?" + urlencode(kept) + ("&" if kept else ""),
        "export_link": "?" + urlencode({**kept, "export": "csv"}), **extra})
