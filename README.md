# Upwork Job Alerts — Only New Jobs, Budget & Keyword Filters (No Login)

**Stop re-reading the same job feed.** This Actor watches your Upwork job searches and returns **only the jobs you have not seen before** — filtered by job type, budget floor and exclusion keywords. Schedule it every 15–60 minutes and every run is a clean delta of genuinely new, matching jobs.

## Why not Upwork's own alerts?

Upwork's "instant" job alerts are neither instant nor selective:

- They arrive **hours late** — by email queue, in batches. On competitive jobs, the first proposals land within minutes.
- They are **keyword-only**: no budget floor, no job-type filter, no exclusion keywords — so scams and $50 logo jobs arrive on equal footing with real work.
- The RSS feeds freelancers used to build their own filters were **shut down for good in August 2024**.

This Actor is the replacement: your searches, your filters, and a delta that never shows you the same job twice.

## What you get

One row per **new** job:

| Field | Meaning |
|---|---|
| `title`, `description`, `url` | The posting (title cleaned of highlight markup) |
| `jobType` | `hourly` or `fixed-price` |
| `hourlyMin` / `hourlyMax`, `fixedBudget` | The client's stated budget |
| `experienceLevel`, `durationLabel`, `skills` | Level, length and skill tags |
| `publishedOn` | When the job was posted |
| `clientPaymentVerified`, `clientTotalSpent`, `clientCountry` | Client fields **as Upwork's logged-out view reports them** (see honesty note below) |
| `searchQuery` | Which of your searches found it |

## Filters that cut the noise

- **Job type** — hourly, fixed-price, or both
- **Minimum hourly rate / minimum fixed budget** — skip the lowball posts before they cost you a Connect
- **Exclude keywords** — cut recurring spam patterns (`telegram`, `whatsapp`, …) from titles and descriptions
- **Only-new delta** — state is kept per search+filter combination in a named store, so repeat runs return nothing you've already seen

## Pricing — pay only for what's new

Pay-per-event, no subscription:

- **$0.003 per new job delivered**
- **$0.005 per search check** (one search loaded and diffed)

A scheduled run that finds nothing new costs the search checks only (1 search = $0.005). Raw scrapers charge you for the full result list on every run; here you never pay twice for the same job.

*Worked example:* 2 searches checked every 30 minutes ≈ 96 checks/day ≈ $0.48/day in search checks, plus $0.003 for each genuinely new matching job.

## Honest notes (read before running)

- **A residential proxy is required.** Upwork blocks plain datacenter traffic with a challenge page, so searches load in a real browser through Apify Proxy's RESIDENTIAL group by default. Proxy traffic is billed to **your own Apify plan**, as with every working Upwork Actor — a search page is a few hundred KB. You can override the proxy in the input.
- **Client spend data is masked when logged out.** Upwork's public (logged-out) search view withholds clients' total spend and review counts, and its payment-verification flag is often reported as unverified there. This Actor passes those fields through exactly as reported, but the built-in filters deliberately rely on the fields that are reliable in this view: budget, type, keywords, skills and freshness. The `paymentVerifiedOnly` switch exists for completeness and can return very few jobs — leave it off by default.
- **First run** returns the current first page of matches (up to your cap) and sets the baseline; later runs return only new postings.
- Results come from the first search-results page per search, newest first — where new postings actually appear.

## Input

| Field | Default | Notes |
|---|---|---|
| `searchQueries` | `["python"]` | Up to 10 searches |
| `jobType` | `any` | `hourly` or `fixed-price` |
| `minHourlyRate` | `0` | Hourly jobs below this top rate are skipped |
| `minFixedBudget` | `0` | Fixed-price jobs below this budget are skipped |
| `excludeKeywords` | `[]` | Case-insensitive, matched on title + description |
| `maxJobsPerSearch` | `50` | Cap on new jobs per search per run |
| `onlyNewJobs` | `true` | Turn off to get the full first page every run |
| `proxyConfiguration` | Apify Proxy RESIDENTIAL (US) | Override if you run your own proxy setup |

## Zero-config

Run it with the empty input: it watches the search **"python"**, newest first, and returns the current matches. Change the query, add filters, put it on a schedule — done.

## Not affiliated

This is an independent tool. It is not affiliated with or endorsed by Upwork. It reads only publicly available job postings; no login is used or required.
