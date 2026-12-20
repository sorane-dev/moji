#!/usr/bin/env python3
"""Compare the running search Worker with the source SQLite database."""

import argparse
import json
from pathlib import Path
import sqlite3
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen
from xml.etree import ElementTree


QUERIES = Path(__file__).resolve().parents[1] / "db/queries"
HEADERS = {"User-Agent": "moji-release-verifier/1.0"}
CASES = [
    ("壹", "unicode", "U+58F9"),
    ("壱", "unicode", "U+58F1"),
    ("㚢", "unicode", "U+36A2"),
    ("㚢\U000E0100", "unicode", "U+36A2 U+E0100"),
    ("U+36a2 U+e0101", "unicode", "U+36A2 U+E0101"),
    ("MJ000583", "mj", "MJ000583"),
    ("gj000001", "gj", "GJ000001"),
    ("GJ009420", "gj", "GJ009420"),
    ("U+100000", "gj-pua-20260818", "U+100000"),
]

OPTIONAL_CASES = [
    ("U+1B017 U+3099", "unicode", "U+1B017 U+3099"),
    ("\U0001B017\u3099", "unicode", "U+1B017 U+3099"),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("--url", default="http://127.0.0.1:8874")
    parser.add_argument("--sitemap", action="store_true", help="also compare the current release's detail URLs")
    args = parser.parse_args()
    relations = (QUERIES / "preview_relations.sql").read_text()
    cluster = (QUERIES / "preview_cluster.sql").read_text()
    base = args.url.rstrip("/")
    checked = 0
    with sqlite3.connect(args.database.resolve().as_uri() + "?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        has_shrinkmaps = (
            db.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'search_shrinkmaps'"
            ).fetchone()
            is not None
        )
        versions = [row[0] for row in db.execute("SELECT publication_key FROM search_versions ORDER BY publication_key")]
        active = db.execute("SELECT publication_key FROM search_active_version WHERE slot = 1").fetchone()[0]
        for requested in [*versions, None]:
            version = requested or active
            for text, namespace, value in [*CASES, *OPTIONAL_CASES]:
                is_optional = (text, namespace, value) in OPTIONAL_CASES
                params = (version, namespace, value)
                expected = {
                    "identifier": {"namespace": namespace, "value": value},
                    "version": version,
                    "relations": [dict(row) for row in db.execute(relations, params)],
                    "cluster": [row[0] for row in db.execute(cluster, params)],
                }
                if not (expected["relations"] or expected["cluster"]):
                    if is_optional:
                        continue
                    if namespace == "mj" and has_shrinkmaps:
                        expected_shrinkmaps = db.execute(
                            "SELECT COUNT(*) FROM search_shrinkmaps WHERE publication_key = ? AND figure_code = ?",
                            (version, value),
                        ).fetchone()[0]
                        if expected_shrinkmaps > 0:
                            url = base + "/api/v1/characters/" + quote(value, safe="")
                            if requested:
                                url += "?" + urlencode({"version": requested})
                            request = Request(url, headers=HEADERS)
                            with urlopen(request, timeout=10) as response:
                                actual = json.load(response)
                            assert len(actual["shrinkmaps"]) == expected_shrinkmaps, (
                                version,
                                text,
                                len(actual["shrinkmaps"]),
                                expected_shrinkmaps,
                            )
                            checked += 1
                            continue
                    raise AssertionError((version, text))
                query = {"q": text}
                if requested:
                    query["version"] = requested
                request = Request(base + "/api/v1/search?" + urlencode(query), headers=HEADERS)
                with urlopen(request, timeout=10) as response:
                    actual = json.load(response)
                assert actual == expected, (version, text, actual, expected)
                checked += 1
        if args.sitemap:
            sitemap_sql = (QUERIES / "search_sitemap.sql").read_text()
            expected = {
                "https://moji.sorane.dev/char/" + quote(value, safe="")
                for _, value in db.execute(sitemap_sql, (active,))
            }
            request = Request(base + "/sitemap.xml", headers=HEADERS)
            with urlopen(request, timeout=10) as response:
                assert response.headers.get_content_type() == "application/xml"
                sitemap = ElementTree.parse(response)
            if sitemap.getroot().tag.endswith("sitemapindex"):
                child_urls = [link.text for link in sitemap.findall("{*}sitemap/{*}loc")]
                assert child_urls, "sitemapindex must reference at least one sub-sitemap"
                locations = []
                for child_url in child_urls:
                    assert child_url and child_url.startswith("https://moji.sorane.dev/sitemap/"), child_url
                    local_url = base + child_url.removeprefix("https://moji.sorane.dev")
                    child_req = Request(local_url, headers=HEADERS)
                    with urlopen(child_req, timeout=10) as child_res:
                        assert child_res.headers.get_content_type() == "application/xml"
                        child_xml = ElementTree.parse(child_res)
                    page_locs = [link.text for link in child_xml.findall("{*}url/{*}loc")]
                    assert 0 < len(page_locs) <= 50000, (child_url, len(page_locs))
                    locations.extend(page_locs)
            else:
                locations = [link.text for link in sitemap.findall("{*}url/{*}loc")]
            assert len(locations) == len(expected) and set(locations) == expected
            print(f"Sitemap matches all {len(locations)} detail URLs for {active}.")
    print(f"SQLite and Worker/D1 match for {checked} searches; active version is {active}.")


if __name__ == "__main__":
    main()
