"""Local tests for upwork_core against a real captured search page.

Fixture: tests/fixtures/search_python.html — the __NUXT_DATA__ payload
of a live Upwork search page (query "python", captured 2026-12-17 via
the Actor's own browser route). Run: python test_local.py
"""
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, "src"))

from upwork_core import (  # noqa: E402
    build_search_url, extract_jobs, normalise_input, normalise_job,
    passes_filters, select_new, state_key_for,
)

FIXTURE = os.path.join(_HERE, "tests", "fixtures", "search_python.html")


def main():
    html = open(FIXTURE, encoding="utf-8").read()
    jobs = extract_jobs(html)
    assert len(jobs) == 10, f"expected 10 jobs, got {len(jobs)}"
    print(f"PASS extract: {len(jobs)} jobs")

    rows = [normalise_job(j, "python", "2026-12-17T00:00:00+00:00")
            for j in jobs]
    for r in rows:
        assert r["jobId"] and r["title"] and r["url"].startswith(
            "https://www.upwork.com/jobs/~"), r
        assert "<span" not in r["title"], r["title"]
        assert r["jobType"] in ("hourly", "fixed-price"), r["jobType"]
    hourly = [r for r in rows if r["jobType"] == "hourly"]
    fixed = [r for r in rows if r["jobType"] == "fixed-price"]
    print(f"PASS normalise: {len(hourly)} hourly, {len(fixed)} fixed")
    assert hourly and fixed

    # Filters
    opts = normalise_input({})
    assert opts["searchQueries"] == ["python"]
    assert all(passes_filters(r, opts) for r in rows)
    opts_h = normalise_input({"jobType": "hourly", "minHourlyRate": 100})
    kept = [r for r in rows if passes_filters(r, opts_h)]
    assert kept and all(
        r["jobType"] == "hourly" and (r["hourlyMax"] or 0) >= 100
        for r in kept), kept
    print(f"PASS filter hourly>=100: {len(kept)} kept")
    opts_x = normalise_input({"excludeKeywords": ["python"]})
    kept_x = [r for r in rows if passes_filters(r, opts_x)]
    assert len(kept_x) < len(rows)
    print(f"PASS filter exclude 'python': {len(kept_x)}/{len(rows)} kept")

    # Delta: everything new on first pass, nothing on the second.
    seen = {}
    first = select_new(rows, seen, True, 50)
    assert len(first) == len(rows)
    for r in first:
        seen[r["jobId"]] = "t"
    second = select_new(rows, seen, True, 50)
    assert second == [], second
    allrows = select_new(rows, seen, False, 50)
    assert len(allrows) == len(rows)
    print("PASS delta: first run all, second run 0, non-delta all")

    # State key: stable, hyphenated, colon-free.
    k1 = state_key_for(opts)
    k2 = state_key_for(normalise_input({}))
    assert k1 == k2 and ":" not in k1 and k1.startswith("upwork-state-")
    print(f"PASS state key: {k1}")

    assert build_search_url("logo design").startswith(
        "https://www.upwork.com/nx/search/jobs/?q=logo+design")
    print("PASS search URL")
    print("ALL TESTS PASSED")


if __name__ == "__main__":
    main()
