"""Core logic for the Upwork Job Alerts Monitor.

Pure functions (no Apify / browser imports) so they can be unit-tested
against a saved search page:

- extract_jobs(html)  — pull the structured job records out of the
  server-rendered Upwork search page (the __NUXT_DATA__ payload).
- normalise_input()   — validate/default the Actor input.
- apply_filters()     — budget / type / keyword filters.
- state helpers       — the only-new delta bookkeeping.
"""
import hashlib
import html as html_lib
import json
import re

SEARCH_URL = "https://www.upwork.com/nx/search/jobs/"
JOB_URL = "https://www.upwork.com/jobs/{ciphertext}"

_NUXT_RE = re.compile(
    r'id="__NUXT_DATA__"[^>]*>(.*?)</script>', re.S)
_TAG_RE = re.compile(r"<[^>]+>")

_WRAPPERS = {
    "ShallowReactive", "Reactive", "ShallowRef", "Ref",
    "EmptyShallowRef", "EmptyRef",
}


def _clean_text(text):
    if not text:
        return ""
    return html_lib.unescape(_TAG_RE.sub("", str(text))).strip()


def _resolve_factory(flat):
    """Resolve Nuxt's flat devalue-style payload.

    The payload is a JSON array; object/array values inside it are
    integer references into the same array, scalars live as entries.
    """
    def resolve(idx, depth=0):
        if depth > 60 or not isinstance(idx, int) or idx < 0 \
                or idx >= len(flat):
            return None
        value = flat[idx]
        if isinstance(value, list) and value \
                and isinstance(value[0], str) and value[0] in _WRAPPERS:
            if len(value) < 2:
                return None
            return resolve(value[1], depth + 1)
        if isinstance(value, dict):
            return {k: (resolve(v, depth + 1) if isinstance(v, int) else v)
                    for k, v in value.items()}
        if isinstance(value, list):
            return [resolve(v, depth + 1) if isinstance(v, int) else v
                    for v in value]
        return value
    return resolve


def extract_jobs(page_html):
    """Return the raw job dicts embedded in a search-results page."""
    match = _NUXT_RE.search(page_html or "")
    if not match:
        return []
    try:
        flat = json.loads(match.group(1))
    except (ValueError, TypeError):
        return []
    if not isinstance(flat, list):
        return []
    resolve = _resolve_factory(flat)
    jobs = []
    seen_idx = set()
    for i, entry in enumerate(flat):
        if isinstance(entry, dict) and entry.get("ciphertext") \
                and "publishedOn" in entry:
            if i in seen_idx:
                continue
            seen_idx.add(i)
            job = resolve(i)
            if isinstance(job, dict) and job.get("uid"):
                jobs.append(job)
    return jobs


def _tier_label(tier_text):
    if not tier_text:
        return None
    parts = str(tier_text).split("_")
    for part in parts:
        if part.lower() in ("entry", "intermediate", "expert"):
            return part.capitalize()
    return None


def normalise_job(job, search_query, found_at):
    """Map a raw Upwork job record to the Actor's output row."""
    client = job.get("client") or {}
    location = client.get("location") or {}
    amount = job.get("amount") or {}
    hourly = job.get("hourlyBudget") or {}
    job_type_raw = job.get("type")
    job_type = {1: "fixed-price", 2: "hourly"}.get(job_type_raw, "unknown")
    skills = []
    for attr in job.get("attrs") or []:
        if isinstance(attr, dict) and attr.get("prefLabel"):
            skills.append(attr["prefLabel"])
    ciphertext = job.get("ciphertext") or ""
    return {
        "eventType": "job-new",
        "jobId": str(job.get("uid") or ""),
        "url": JOB_URL.format(ciphertext=ciphertext) if ciphertext else None,
        "title": _clean_text(job.get("title")),
        "description": _clean_text(job.get("description"))[:5000],
        "jobType": job_type,
        "hourlyMin": hourly.get("min"),
        "hourlyMax": hourly.get("max"),
        "fixedBudget": amount.get("amount") if job_type == "fixed-price"
                       else None,
        "durationLabel": job.get("durationLabel"),
        "experienceLevel": _tier_label(job.get("tierText")),
        "skills": skills,
        "publishedOn": job.get("publishedOn"),
        "createdOn": job.get("createdOn"),
        "proposalsTier": job.get("proposalsTier"),
        "clientPaymentVerified": client.get("isPaymentVerified"),
        "clientTotalSpent": client.get("totalSpent"),
        "clientTotalReviews": client.get("totalReviews"),
        "clientCountry": location.get("country"),
        "searchQuery": search_query,
        "foundAt": found_at,
    }


def normalise_input(raw):
    raw = raw or {}
    queries = raw.get("searchQueries") or ["python"]
    if isinstance(queries, str):
        queries = [queries]
    queries = [str(q).strip() for q in queries if str(q).strip()]
    if not queries:
        queries = ["python"]
    excludes = raw.get("excludeKeywords") or []
    if isinstance(excludes, str):
        excludes = [excludes]
    excludes = [str(k).strip().lower() for k in excludes if str(k).strip()]
    job_type = str(raw.get("jobType") or "any").lower()
    if job_type not in ("any", "hourly", "fixed-price"):
        job_type = "any"
    return {
        "searchQueries": queries[:10],
        "jobType": job_type,
        "minHourlyRate": float(raw.get("minHourlyRate") or 0),
        "minFixedBudget": float(raw.get("minFixedBudget") or 0),
        "excludeKeywords": excludes,
        "paymentVerifiedOnly": bool(raw.get("paymentVerifiedOnly")),
        "maxJobsPerSearch": max(1, min(200, int(
            raw.get("maxJobsPerSearch") or 50))),
        "onlyNewJobs": bool(raw.get("onlyNewJobs", True)),
        "proxyConfiguration": raw.get("proxyConfiguration") or None,
    }


def build_search_url(query, page=1):
    from urllib.parse import quote_plus
    return (f"{SEARCH_URL}?q={quote_plus(query)}"
            f"&sort=recency&page={page}")


def passes_filters(row, opts):
    if opts["jobType"] != "any" and row["jobType"] != opts["jobType"]:
        return False
    if opts["minHourlyRate"] and row["jobType"] == "hourly":
        if (row.get("hourlyMax") or 0) < opts["minHourlyRate"]:
            return False
    if opts["minFixedBudget"] and row["jobType"] == "fixed-price":
        if (row.get("fixedBudget") or 0) < opts["minFixedBudget"]:
            return False
    if opts["paymentVerifiedOnly"] \
            and row.get("clientPaymentVerified") is not True:
        return False
    if opts["excludeKeywords"]:
        haystack = (row["title"] + "\n" + row["description"]).lower()
        if any(k in haystack for k in opts["excludeKeywords"]):
            return False
    return True


def state_key_for(opts):
    """One delta record per distinct search+filter configuration."""
    material = json.dumps({
        "q": opts["searchQueries"],
        "t": opts["jobType"],
        "h": opts["minHourlyRate"],
        "f": opts["minFixedBudget"],
        "x": opts["excludeKeywords"],
        "p": opts["paymentVerifiedOnly"],
    }, sort_keys=True)
    digest = hashlib.sha256(material.encode()).hexdigest()[:24]
    # Hyphens only: Apify KV record keys reject colons.
    return f"upwork-state-{digest}"


def select_new(rows, seen, only_new, limit):
    """Split matched rows into (to_deliver, updated_seen_uids)."""
    deliver = []
    for row in rows:
        uid = row["jobId"]
        if not uid:
            continue
        if only_new and uid in seen:
            continue
        deliver.append(row)
        if len(deliver) >= limit:
            break
    return deliver
