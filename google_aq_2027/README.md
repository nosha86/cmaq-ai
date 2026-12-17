# Google Air Quality 2027: UK monitoring sites

This standalone research workflow archives hourly historical Google Air Quality
API estimates at existing monitoring locations for comparison with CMAQ-Urban
and ratified observations. Google estimates are modelled data, not independent
observations. Google may ingest some of the same monitors used for evaluation.

The code uses Python 3.9+ and its standard library, Bash and Linux flock.
No R, external Python packages, MPI, GPUs or reserved compute nodes are needed.
Use an approved persistent Linux host with HTTPS access to airquality.googleapis.com
and a scheduler that continues to run over holidays. On an HPC system, confirm
that unattended cron jobs, network access and the collection workload are allowed.
Do not submit a year-long compute job.

## 1. Budget and schedule

As checked in December 2026, Google documents 10,000 free monthly Air Quality
Usage SKU events, $5 per 1,000 additional events in the first paid tier, and
one historical response page per quota unit. A page holds up to 168 hours.
A billing account is required even for free usage. Verify the price in your own
billing account before enabling collection, and recheck if terms change.

With 598 stations: 53 calendar blocks (52 seven-day blocks and one one-day
block), 31,694 nominal requests for a single pass, 63,388 for two passes
(about 5,282/month averaged over 12 months; actual schedule spans January
2027 to January 2028). 5,238,480 expected site-hours; 31,430,880 potential
concentrations across six pollutants.

The first pass is scheduled 1–7 days after the end of each block, staggered
deterministically by sorted station index. The revision pass is scheduled
14–20 days after the block ends. A seven-day block's oldest hour will
therefore be 21–27 days old at the nominal second pass. The collector refuses
to start a block at age 29 days or older, keeping a one-day safety margin
against Google's 30-day history limit. Incomplete requests are retried on
subsequent days up to three completed attempts per phase. HTTP 400/401/403/429
stops the whole run for review. A later successful revision can recover an
incomplete first pass; missing pollutants are reported rather than retried
indefinitely. All successful pages are archived, even if a later page fails.

The application reserves a request in a persistent SQLite ledger **before**
sending it, counting every attempted call, including pilot calls, pagination
and failures. Hard-coded ceilings are 280 attempts per Pacific calendar day
and 8,500 attempts per Pacific calendar month. The ledger must never be
deleted or reset mid-project. Normal load is about 170–172 calls per day
after ramp-up, leaving capacity for retries. This is not an account-wide
billing guarantee.

## 2. Google Cloud setup (before any live test)

- Create a dedicated project and enable Air Quality API. Verify billing account
  pricing, existing Air Quality Usage SKU use across all linked projects, and
  whether any custom agreement applies. Do not share this project/key with
  other applications. A separate project alone does not isolate the free
  allowance across projects on the same billing account.
- Replace any key that has been shared or exposed. Restrict the replacement
  to Air Quality API and, if practical, the approved host's fixed external IP.
- In Google Maps Platform > Quotas, set the Air Quality API daily quota to
  280 pages/requests (or lower), if available. Confirm the quota's unit and
  scope in your console. At 280/day even a 31-day month is 8,680 calls.
  If the console does not expose a daily limit, use the local cap and
  dedicated project, but understand that it cannot stop other clients.
- Set billing alerts and check actual SKU usage after the pilot. Budget
  alerts do NOT stop charges. If the free cap changes, stop the collector
  until the local and cloud quotas are reviewed.
- Obtain written research, retention and publication clearance from Google
  and your institution, including any Defra reporting or sharing. Keep the
  archive private. Do not put Google data or credentials on GitHub.

Official references:
- https://developers.google.com/maps/documentation/air-quality/history
- https://developers.google.com/maps/documentation/air-quality/reference/rest/v1/history/lookup
- https://developers.google.com/maps/billing-and-pricing/pricing
- https://developers.google.com/maps/billing-and-pricing/manage-costs
- https://developers.google.com/maps/reporting-and-monitoring/reporting
- https://developers.google.com/maps/documentation/air-quality/policies
- https://cloud.google.com/maps-platform/terms/maps-service-terms

## 3. Installation on Linux / HX1

This directory can be copied from the GitHub branch into a private working
directory. Only source files should be committed to GitHub. The repository
branch is a staging location; the parent CMAQ repository's main branch is
unchanged.

    cd /path/to/private/google_aq_api
    python3 --version
    python3 collect.py selftest

Supply the existing station CSV by its absolute path (no conversion needed):

    python3 collect.py init --stations /absolute/path/to/task2_aq_sites_wgs84_withRegion_uk_new_all.csv

Required columns: Station, Station_Name, Station_Type_Network,
Station_Type_Analysis, Network, Lat, Long, Region. Additional columns such as
OSGB_X and OSGB_Y are preserved in the frozen CSV. Site identity is Network +
Station, not Station alone. Duplicate identities and invalid coordinates
cause initialization to fail rather than silently dropping rows.
The input is copied to state/sites.csv; do not edit this frozen list during
the study. Check that initialization reports 598 stations.

Store your replacement key in a file outside the repository:

    umask 077
    mkdir -p ~/.config/google-aq
    chmod 700 ~/.config/google-aq
    read -rsp "New Google API key: " AQ_KEY; echo
    printf '%s\n' "$AQ_KEY" > ~/.config/google-aq/api.key
    unset AQ_KEY
    chmod 600 ~/.config/google-aq/api.key

The shell wrapper reads this file and supplies the key through the process
environment. It never prints the key. A custom key file can be selected with
GOOGLE_AQ_KEY_FILE and a Python executable with GOOGLE_AQ_PYTHON.
Protect the private working directory, key, logs and data with permissions;
do not run shell tracing or place the key on a command line.

## 4. Offline checks and pilot

    python3 collect.py selftest
    python3 collect.py plan
    python3 collect.py status

The self-test exercises the 2027 calendar partition, zero concentration
handling, and request limits at Pacific day/month rollover. No Google calls
are made. A plan before January 2027 should show no production tasks.

After confirming pricing and permissions, run a two-station 24-hour pilot
using history from two to three days ago:

    bash run_daily.sh pilot
    tail -n 30 logs/collect.log
    python3 collect.py status

Inspect one private pilot response locally (do not share it):

    find pilot -name '*.json.gz' | head
    gzip -dc path/to/pilot_response.json.gz | python3 -m json.tool

Expect 24 timestamps per location if coverage is complete. Confirm
no2, o3, pm25, pm10, so2 and co concentrations where provided, UTC timestamps
and native unit labels. Verify actual cloud billing and request count.
The pilot is isolated from the 2027 annual export but uses the same quota ledger.
Run it only after replacing the key and setting quota controls.

## 5. Daily automation

Schedule the lightweight checker every day at 06:30 UTC (not a weekly cron,
because the stations are staggered and failures need daily recovery).
Use an always-running host authorized by your institution. The cron
timezone must be UTC or an appropriate equivalent; a one-hour seasonal shift
is harmless. Obtain the real executable paths with command -v python3 and
command -v bash. Ensure the cron environment sees Python 3.9+ and zoneinfo
data, and adjust the absolute paths accordingly.

    crontab -e

Example entry:

    30 6 * * * GOOGLE_AQ_PYTHON=/usr/bin/python3 /bin/bash /absolute/path/to/google_aq_api/run_daily.sh

Check crontab -l and confirm a successful log entry after the first scheduled
run. If cron is unavailable, ask HPC support for an approved persistent
scheduler or use another trusted Linux server with private shared storage.
Do not rely on an interactive login session surviving for a year.
Do not run concurrent collectors or independent copies of this workflow
using the same billing account. The wrapper uses flock to avoid overlapping
scheduled runs.

The first full block is 1–7 January 2027 inclusive, with first requests
starting 9 January and staggered over the following days. The last block is
31 December 2027. Its revision requests are due 15–21 January 2028.
Keep automation running through 29 January 2028 to allow late retries.
After checking coverage, remove the cron entry. Collection automatically
excludes timestamps outside 2027. No API calls are made by run when there
are no eligible tasks.

## 6. Monitoring and recovery

    python3 collect.py status
    tail -n 50 logs/collect.log
    du -sh archive state output 2>/dev/null

Review logs and Google Cloud SKU usage at least weekly. Set up independent
failure alerts if available. The status command shows attempts today/month,
completed/incomplete task counts, and currently eligible tasks. A quota
stop exits nonzero. Requests are never automatically made above local limits.
An interrupted run can be restarted on the next day; the ledger is retained
and successful pages remain available. If the station file is changed or
removed, restore the frozen copy from a private backup. Back up state and
archive together; never restore an older ledger while the billing month
is active without reconciling all subsequent attempts. If data are more
than 30 days old they cannot be recovered through this endpoint.

## 7. Output and scientific QC

    python3 collect.py export

This command works offline, including during the year, and may take some
time for millions of records. It streams by site rather than loading the
whole UK dataset into memory.

    state/sites.csv                 frozen source metadata
    state/ledger.sqlite             per-attempt cost ledger and task status
    archive/<site hash>/<YYYYMMDD>/  gzip JSON per API response page
    pilot/<site hash>/<YYYYMMDD>/    pilot only
    logs/collect.log                daily logs
    output/hourly_2027.csv.gz       wide table, one row per site/hour
    output/coverage_2027.csv        site/pollutant QC and revision checks

The output has exactly 8760 UTC rows for every frozen site, with original
monitor identifiers, site type, region and lat/lon. Missing values are empty,
not zero. Each pollutant has its original concentration, native unit,
retrieval UTC and pass label. Latest valid value per pollutant/hour wins;
an earlier valid value is retained if a later download is missing that
pollutant. This choice maximizes usable coverage while preserving provenance.
Original API pages are retained privately so that other selection policies
can be applied. No unit conversions or statutory metrics are performed
by the collector. Check observed units and apply agreed Defra conversion
conditions before calculating hourly, annual, MDA8, AOT40 or exceedance
statistics. Verify Google timestamp averaging conventions before joining
CMAQ and monitoring data. Join by network + station + UTC timestamp.

QC includes expected and valid hours, percent coverage, observed units,
number of hours with changed values across versions (including unit changes)
and number with valid data in both initial and revision passes. Inspect
mixed units and incomplete coverage before publication. The 28-day weekly
re-download approach is deliberately replaced by two passes to leave a
substantial cost margin. Changes after the second pass are not captured;
Google does not promise a final revision date. Google data may be dependent
on AURN input and should not be presented as independent observations.

## 8. Privacy and limitations

Only source code and generic instructions belong in Git. Never upload the
key, station CSV, data archive, logs, ledger or outputs. Do not use git add .
on the live data directory. Google attribution and contract conditions apply;
check research/publication permission and raw-data redistribution restrictions.
This project does not include an institutional agreement or a live billing
guarantee. No live API call is necessary for installation or offline self-test.
