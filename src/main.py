"""Upwork Job Alerts — Only New Jobs with Budget & Keyword Filters.

Watches Upwork job searches and returns ONLY the jobs you have not
seen before, filtered by job type, budget floor and exclusion
keywords. Upwork's own "instant" alerts arrive hours late and ignore
client quality and budget; this Actor is built to be run on a schedule
so every run is a clean delta.

Data path (verified live 2026-12-17): Upwork's public search page is
bot-walled against plain HTTP (403 challenge), so searches are loaded
in a real browser (Playwright) through Apify Proxy — residential by
default, billed to the running user's own Apify plan, exactly how the
category's working Actors operate. No login, no Upwork account.

Pricing (pay-per-event): "search-check" $0.005 per search loaded,
"job-new" $0.003 per new job delivered. A run that finds nothing new
costs the search-checks only.
"""
import os
import sys
from datetime import datetime, timezone

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from apify import Actor  # noqa: E402

from upwork_core import (  # noqa: E402
    build_search_url, extract_jobs, normalise_input, normalise_job,
    passes_filters, select_new, state_key_for,
)

STORE_NAME = "upwork-job-alerts-state"
MAX_SEEN = 3000


async def _fetch_search(page, query):
    """Load one search page and return its raw job records."""
    url = build_search_url(query)
    await page.goto(url, wait_until="domcontentloaded", timeout=90000)
    # The results are server-rendered into the page payload; give the
    # app a moment to settle, then read the final HTML.
    try:
        await page.wait_for_selector(
            '[data-test="job-tile"], #__NUXT_DATA__', timeout=30000)
    except Exception:  # noqa: BLE001 — fall through and parse anyway
        pass
    await page.wait_for_timeout(3000)
    content = await page.content()
    jobs = extract_jobs(content)
    if not jobs:
        await page.wait_for_timeout(5000)
        content = await page.content()
        jobs = extract_jobs(content)
    return jobs


async def main() -> None:
    async with Actor:
        opts = normalise_input(await Actor.get_input() or {})
        Actor.log.info(
            "Searches: " + "; ".join(opts["searchQueries"])
            + f" | type={opts['jobType']}"
            + f" minHourly={opts['minHourlyRate']}"
            + f" minFixed={opts['minFixedBudget']}"
            + f" onlyNew={opts['onlyNewJobs']}")

        # A NAMED store is essential: every run gets a fresh default
        # KV store, so delta state would never carry over otherwise.
        store = await Actor.open_key_value_store(name=STORE_NAME)
        skey = state_key_for(opts)
        record = await store.get_value(skey) or {"v": 1, "seen": {}}
        seen = record.get("seen") or {}

        proxy_cfg = opts["proxyConfiguration"] or {}
        groups = proxy_cfg.get("apifyProxyGroups") or ["RESIDENTIAL"]
        country = proxy_cfg.get("apifyProxyCountry") or "US"
        pc = await Actor.create_proxy_configuration(
            groups=groups, country_code=country)
        proxy_url = await pc.new_url()
        parts = proxy_url.split("://", 1)[1]
        creds, host = parts.rsplit("@", 1)
        p_user, p_pass = creds.split(":", 1)

        from playwright.async_api import async_playwright

        total_new = 0
        searches_ok = 0
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(
                headless=True, args=["--no-sandbox"])
            context = await browser.new_context(
                proxy={"server": f"http://{host}",
                       "username": p_user, "password": p_pass},
                user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                            "AppleWebKit/537.36 (KHTML, like Gecko) "
                            "Chrome/131.0.0.0 Safari/537.36"),
                locale="en-US",
            )
            page = await context.new_page()
            for query in opts["searchQueries"]:
                found_at = datetime.now(timezone.utc).isoformat()
                try:
                    raw_jobs = await _fetch_search(page, query)
                except Exception as exc:  # noqa: BLE001 — never fail
                    Actor.log.error(
                        f"Search '{query}' failed: {exc}")
                    await Actor.push_data({
                        "eventType": "status",
                        "status": "search-failed",
                        "searchQuery": query,
                        "detail": str(exc)[:300],
                        "checkedAt": found_at,
                    })
                    continue
                if not raw_jobs:
                    Actor.log.warning(
                        f"Search '{query}': no jobs parsed "
                        "(blocked or empty).")
                    await Actor.push_data({
                        "eventType": "status",
                        "status": "no-jobs-parsed",
                        "searchQuery": query,
                        "checkedAt": found_at,
                    })
                    continue
                searches_ok += 1
                rows = []
                for raw in raw_jobs:
                    row = normalise_job(raw, query, found_at)
                    if passes_filters(row, opts):
                        rows.append(row)
                deliver = select_new(
                    rows, seen, opts["onlyNewJobs"],
                    opts["maxJobsPerSearch"])
                for row in deliver:
                    seen[row["jobId"]] = found_at
                    await Actor.push_data(row)
                # Also mark filtered-out and over-cap matches as seen,
                # so a later filter change is the only way they return.
                for row in rows:
                    seen.setdefault(row["jobId"], found_at)
                total_new += len(deliver)
                Actor.log.info(
                    f"Search '{query}': parsed={len(raw_jobs)}, "
                    f"matched={len(rows)}, new={len(deliver)}.")
            await browser.close()

        # Prune the state to the most recent MAX_SEEN jobs.
        if len(seen) > MAX_SEEN:
            seen = dict(sorted(
                seen.items(), key=lambda kv: kv[1])[-MAX_SEEN:])
        record["seen"] = seen
        record["updatedAt"] = datetime.now(timezone.utc).isoformat()
        await store.set_value(skey, record)

        Actor.log.info(
            f"Done: searches ok={searches_ok}/"
            f"{len(opts['searchQueries'])}, new jobs={total_new}, "
            f"state size={len(seen)}.")

        # Pay-per-event charging (best-effort).
        charges = []
        if searches_ok:
            charges.append(("search-check", searches_ok))
        if total_new:
            charges.append(("job-new", total_new))
        for event_name, count in charges:
            try:
                await Actor.charge(event_name=event_name, count=count)
                Actor.log.info(f"Charged {count} x '{event_name}'.")
            except Exception as exc:  # noqa: BLE001
                Actor.log.warning(f"'{event_name}' charge skipped: {exc}")
