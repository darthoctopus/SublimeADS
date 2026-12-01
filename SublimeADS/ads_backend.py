#!/usr/bin/env python3
"""Standalone ADS backend for the Sublime Text plugin.

Run out-of-process by the plugin (via the user's python3) so that the ``ads``
package and its API-token auth work normally. Communicates via JSON on stdout.

Usage:
    python3 ads_backend.py search "<query>"
        -> {"ok": true, "results": [ {bibcode,title,authors,abstract,year}, ... ]}

    python3 ads_backend.py export "<bibcode>" "<new_key>"
        -> {"ok": true, "bibtex": "@ARTICLE{new_key, ...}"}

On failure: {"ok": false, "error": "<message>"}
"""
import json
import re
import sys

SEARCH_FIELDS = ["bibcode", "title", "author", "abstract", "year"]
MAX_ROWS = 30

TITLE_PARTICLES = {
    "a", "an", "the", "on", "of", "in", "at", "to", "for",
    "and", "or", "is", "are", "with", "from", "by", "about",
}


def make_bibkey(authors, title, year):
    surname = "anon"
    if authors:
        surname = authors[0].split(",")[0].strip()

    first_word = "untitled"
    words = re.findall(r"[A-Za-z0-9]+", title or "")
    for w in words:
        if w.lower() not in TITLE_PARTICLES:
            first_word = w
            break
    else:
        if words:
            first_word = words[0]

    def clean(s):
        return re.sub(r"[^A-Za-z0-9]", "", s)

    return f"{clean(surname)}_{clean(first_word)}_{year or 'nd'}"


def replace_bibkey(bibtex, new_key):
    return re.sub(
        r"(@\w+\s*\{)[^,]*,",
        lambda m: f"{m.group(1)}{new_key},",
        bibtex,
        count=1,
    )


def do_search(query):
    import ads

    papers = list(
        ads.SearchQuery(q=query, fl=SEARCH_FIELDS, rows=MAX_ROWS, sort="date desc")
    )
    results = []
    for p in papers:
        results.append(
            {
                "bibcode": p.bibcode,
                "title": (p.title[0] if p.title else "Untitled"),
                "authors": list(p.author) if p.author else [],
                "abstract": p.abstract or "",
                "year": p.year or "",
            }
        )
    return {"ok": True, "results": results}


def do_export(bibcode, new_key):
    import ads

    bibtex = ads.ExportQuery(bibcodes=bibcode, format="bibtex").execute()
    if new_key:
        bibtex = replace_bibkey(bibtex, new_key)
    return {"ok": True, "bibtex": bibtex.strip()}


def main(argv):
    try:
        cmd = argv[1]
        if cmd == "search":
            out = do_search(argv[2])
        elif cmd == "export":
            new_key = argv[3] if len(argv) > 3 else None
            out = do_export(argv[2], new_key)
        else:
            out = {"ok": False, "error": f"unknown command: {cmd}"}
    except Exception as exc:  # noqa: BLE001
        out = {"ok": False, "error": str(exc)}
    sys.stdout.write(json.dumps(out))


if __name__ == "__main__":
    main(sys.argv)
