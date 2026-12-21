# Early-career collector (v3)

Checks the public job feeds of the companies in `ats_sources.csv` (Greenhouse, Lever, Ashby, Workday) **five times a day**, at about 08:00, 11:00, 14:00, 17:00 and 20:00 New York time. It reports **new, relevant, early-career US postings** as a GitHub issue, and GitHub emails it to you.

## How a posting is judged
1. **Career level** (unchanged): internships, new grad, entry-level, junior/associate, SWE I / SDE I, graduate and rotational programs, and roles requiring 0-2 years are kept. **Co-ops are always excluded**, as are senior/staff/lead/principal/manager/director roles, roles requiring 3+ years, and military transition programs (SkillBridge etc.).
2. **Relevance to your profile** (`relevance.py`), judged from the title and the **full description**:
   - **Target families:** Analytics/BI, Data Science, ML/AI/GenAI/LLM/agentic, Computer Vision, Software Engineering/SDE, Data Engineering, AI Automation, Digital Transformation, Research (BS/MS accepted), IT/Technical/Systems Analyst.
   - **Skill evidence:** Python, SQL, PyTorch, scikit-learn, OpenCV, LangChain/LangGraph, LLMs, Spark/Airflow/dbt, Tableau/Power BI, Git, Linux, Docker/Kubernetes, cloud, MLOps, statistics and more. No job has to list them all.
   - **Unrelated work is rejected:** welding, assembly, manufacturing or mechanical technicians, warehouse, drivers, sales, retail, customer service, admin, HR/recruiting, accounting, legal and clinical roles. Industry doesn't matter: a data role at a factory or hospital is kept.
   - **PhD-only roles are excluded**, unless the posting accepts a BS/MS or equivalent experience.
   - **Work authorization** (`relevance.auth_assessment`):

     | Posting says | Result |
     |---|---|
     | "Must be a U.S. citizen", "U.S. citizenship required", "U.S. citizens/nationals only" | **Excluded — Citizenship/Clearance** |
     | "Active Secret/TS/TS-SCI clearance required", "must be eligible to obtain a … clearance" (U.S. clearances require citizenship) | **Excluded — Citizenship/Clearance** |
     | "No visa sponsorship", "unable to sponsor", "sponsorship not available" | Kept: **Included — No Sponsorship** |
     | "Must be authorized to work in the U.S.", "existing U.S. work authorization" | Kept: **Included — Existing U.S. work authorization required** |
     | "U.S. person", export control, ITAR, "permanent work authorization", "security screening", "background check", "citizen **or** permanent resident", clearance only "preferred" | Kept, moved to **Needs review** |
     | Nothing stated | Kept: "Not stated (unverified)" |

     "Background check" wording alone no longer moves a role to review (`REVIEW_ON_BACKGROUND_CHECK = False` in `relevance.py`; set True to restore).
3. **Result:**
   - **Confirmed** = early-career (including roles requiring up to 2 years) and relevant.
   - **Needs review** = relevant, but the level or fit is uncertain, e.g. "2 yrs" or no level stated.
   - Everything else isn't reported. Postings with no level information and weak relevance stay in the run's unclassified CSV.

## The report (GitHub issue)
Sections, in this order:
1. Atlanta area (Atlanta, Alpharetta, Sandy Springs, Dunwoody, Roswell, Marietta, Smyrna, Kennesaw, Duluth, Norcross, Peachtree Corners, Johns Creek, Decatur …)
2. Elsewhere in Georgia
3. Elsewhere in the US
4. Needs review

Each job's own location decides its section, not the company's headquarters.

Each entry shows the title, company, location, employment type, category, career level, experience required, education, posting date, work-authorization note, why it matches, and the direct apply link. There are up to 10 roles per company per section; the rest are listed in the run's CSV.

**No issue is created when a check finds nothing new and relevant.** Failed sources, a crash, or a feed suddenly returning 0 jobs *always* create an issue. Report issues older than 7 days are closed automatically.

**History:** every posting is remembered in `state/seen_jobs.json`, shared across all five daily checks, so nothing is reported twice. A source's first check records its existing openings as a baseline (`reports/baseline-*.md`) and never reports them as new. Only postings published within the last 24 hours are reported; the window widens automatically after a missed check. History older than 120 days is pruned; such postings are far too old to pass the 24-hour rule anyway.

## Schedule and GitHub usage
- **Triggers:** cron `7 0,1,12,13,15,16,18,19,21,22 * * *`, i.e. both the winter and summer UTC conversions of each slot. `scripts/schedule_guard.py` runs each slot at most once.
- **Backup:** the second trigger of each pair acts as a backup about 1 hour (summer) or 2 hours (winter) later. GitHub can delay or drop scheduled runs, so times are approximate.
- **Estimated usage:** about 5 real checks × 4–6 min plus 5 skipped triggers × about 1 billed minute each. That's roughly **25–35 min/day, or 750–1,100 min/month**, within the 2,000 free minutes/month for private repos on GitHub Free. In a **public** repo, standard GitHub-hosted runner minutes are free, so this limit no longer applies.
- **Requests:** about 150 public API requests per check, most of them Workday pages.
- **Repo growth:** up to 5 small history commits a day.

## Files
- `ats_collector.py`: the collector (`run`, `verify`, `discover` modes)
- `ats_sources.csv`: configured feeds, with the result of the last live check
- `US_Early_Careers_300_Companies.csv` + `update_master.py`: the master database and the script that syncs it with check results
- `visualping_pilot.csv`: pages proposed for Visualping (companies with no public feed)
- `relevance.py`: the job-description relevance filter (edit its lists to tune it)
- `atlanta_candidates.csv`: Atlanta-area employers with Workday tenant guesses for the discover step
- `workday_candidates.csv`: large national employers with Workday guesses (`tenant` or exact `tenant.wdN/Site`), all unverified until discover probes them
- `scripts/schedule_guard.py`: runs each of the five daily check slots once (handles daylight saving time)
- `scripts/post_issue.py`: posts each daily report as an issue assigned to you, and closes the previous day's report issue
- `scripts/save_history.sh`: commits history and reports back to the repo, retrying if needed
- `tests/`: 26 offline tests, including real Greenhouse postings captured on 2026-11-10

## Deploy to a private GitHub repo (about 15 minutes)

1. **Create the repo.** On github.com, click **New repository**, name it e.g. `early-career-collector`, choose **Private**, and leave "Add a README" unticked. Click **Create repository**.
2. **Upload the files.** Unzip `early_career_collector_v2.zip`. On the empty repo page, click **uploading an existing file** and drag in *everything inside* the unzipped folder. That includes the hidden `.github` folder: on a Mac, press **Cmd+Shift+.** in Finder to show hidden files; on Windows, View → Show → Hidden items. Click **Commit changes**.
   Check that `.github/workflows/daily.yml` appears in the repo. If it doesn't, click **Add file → Create new file**, type `.github/workflows/daily.yml` as the name, and paste in the file's contents.
3. **Allow the workflow to save history.** Go to **Settings → Actions → General → Workflow permissions**, select **Read and write permissions**, and click **Save**.
4. **Daily report delivery (no passwords).** Each run posts the report as an issue in this repo, assigned to you. GitHub emails it to you from notifications@github.com. To make sure the emails arrive, check these settings:
   - **github.com/settings/notifications:** your **Default notification email** is an address you read. Under **Participating, @mentions and custom**, tick **Email**.
   - **This repo page → Watch:** set it to **All Activity**, or to **Custom** with **Issues** ticked.
   - To check it all works, go to Actions → Run workflow → mode **test-notification**. This posts a clearly labelled sample issue.
5. **First live verification (safe, read-only).** Go to **Actions** → **early-career-daily** → **Run workflow** → mode **verify** → **Run workflow**. This:
   - runs the unit tests,
   - calls each feed once,
   - writes `source_status.csv`, where each source is `WORKING`, `WORKING_EMPTY`, `FAILED` or `UNTESTED`,
   - updates the master CSV and commits both files.

   It sends no email and does not touch job history. Open `source_status.csv` in the repo. For any `FAILED` row, set `enabled` to `0` in `ats_sources.csv`, or fix its board name.
6. **First collection (baseline).** Run the workflow again with mode **run**. Review `reports/baseline-<date>.md`; if email is set up, it arrives with a subject starting "Baseline". Nothing in it is labelled new.
7. **Automatic daily runs.** Nothing to do. The workflow fires at 11:50, 12:50 and 13:50 UTC. The schedule guard lets only the first one that lands between 07:40 and 12:00 New York time run, so it starts at about 07:50 New York time all year. If GitHub starts a run late or drops one, the next trigger covers it.
8. **Check the first scheduled run** the next morning: go to **Actions**. A green run means it worked. The run's **Summary** page shows the report, and a new `reports/<date>.md` file appears in the repo.

GitHub pauses scheduled workflows in repos with no activity for 60 days. The daily history commit counts as activity, so this won't happen as long as runs keep succeeding.

## Job postings log with descriptions (`job_postings.csv` / `job_postings.xlsx`)
- **One row per role ever sent to you** (alert sections 1-5), in the repo's main folder, newest first. Columns: date sent, alert section, company, title, location(s), region, employment type, level, category, experience, education, work authorization, **posted date**, apply link, why it matches, review reason, **JD status**, date the JD was fetched, **full job description**.
- **From 2026-12-02 on,** each check adds the roles it sends, with the description it already read. SimplifyJobs entries have no description, so theirs is fetched from the apply link (Greenhouse, Lever, Ashby, SmartRecruiters and Workday links).
- **Earlier roles** (from 2026-11-15) were rebuilt from the alert reports. Their descriptions are fetched a batch per check (up to 150 or 6 minutes), newest first. A posting that has been taken down is marked `expired` and keeps what the alert showed. Links on sites with no public feed (iCIMS, company career pages) are marked `not available`.
- **Updates:** `job_postings.csv` is updated by every check and opens directly in Excel. `job_postings.xlsx` (filters, frozen header, clickable links) is rebuilt by the 8 PM check, so the repo doesn't grow five times a day. Run `python job_log.py xlsx` to rebuild it any time.
- **Catch-up order (fixed 2026-12-17):** links not yet tried first, non-Workday before Workday, newest first. At most 40 Workday links per check, none after Workday's first refusal. A link that fails on 3 checks is marked `not available` (column `jd_attempts`). Before this fix, the same failing Workday links were retried first on every check, so about 1,200 older roles never got a turn.
- Logging never fails a check: a problem shows up as a warning in the run log.

## Workday rate limiting (2026-12-02)
- From the evening of 2026-12-01, Workday answered **429 Too Many Requests** to every request from GitHub's runners, so about 90 Workday companies could not be checked. Because more than 25% of sources "failed", each check was marked failed: GitHub emailed "run failed" and re-ran the slot.
- Workday requests now: browser-like headers, at most `WORKDAY_CONCURRENCY` (2) at a time, at least `WORKDAY_MIN_INTERVAL` (0.5 s) apart, `Retry-After` honoured.
- A 429 that persists after retries counts as **rate-limited**, not failed. After `WORKDAY_429_BREAKER` (4) Workday companies are refused in one run, the rest are skipped for that run.
- First run with this (2026-12-02 08:49): 10 smaller Workday sites answered; the 4 largest (Truist, Genuine Parts, Home Depot, Capital One) were refused, which tripped the breaker. So now the breaker counts only refusals **in a row** (a success resets it), and sites with more than 500 openings (was 2,000) are read through their tech/data/business/early-career job families only, which needs far fewer requests.
- Rate-limited companies are listed in their own report section and tagged in the issue title. They don't count toward the failure threshold, so the run stays green and isn't repeated. Their last successful check time is kept, so when Workday answers again the window covers everything posted in between.

## Fixes after reviewing the first week of reports (2026-11-23)
- **Location:** a location part naming another country or a foreign city is never US. This fixes "Pune (Mississippi Building)" and "Vancouver, 510 W. Georgia St".
- **Seniority:** titles with *Leader*, *Advisor* or *Officer* are excluded (e.g. Citi and State Street "Officer" roles, "Chapter Leader").
- **Clearance:** titles with *TS/SCI*, *clearance*, *secret* or *polygraph* are excluded, as are cleared-only contractors (Wyetech, Red Alpha, ...). More defense names go to Needs review.
- **Fit:** fab-process, lab-science, actuarial, UX design, go-to-market and similar titles are treated as outside the profile. A title that names none of the target role families goes to Needs review instead of confirmed.
- **Same apply link (2026-12-02):** a role is also not sent again when its apply link was already sent in the last 14 days, even under a different company name or title wording (e.g. "Samsung" on the SimplifyJobs list vs "Samsung Semiconductor (US)" from the company board). This caught all 10 repeats found in the Nov 23 - Dec 2 reports.
- **Repeats:** a company re-posting the same title within 14 days is not sent again (several cities in the same check are still merged into one entry).

## Software roles: AI/ML ones up top, the rest in section 5 (2026-11-23)
- A software engineering / SDE role counts as **AI/ML** when its title names AI/ML (AI, ML, LLM, deep learning, NLP, computer vision, inference, ...) or its description lists at least 2 distinct AI/ML skills (machine learning, deep learning, PyTorch, TensorFlow, LLMs, generative or agentic AI, NLP, computer vision, MLOps, ...). SimplifyJobs entries have no description, so their title decides.
- AI/ML software roles appear in sections 1-4 like every other relevant role.
- Other early-career software roles are **not dropped**: they appear in **section 5, "Other software roles"**, one compact line each, Atlanta first. Their CSV status is `OTHER_SOFTWARE`. The issue title and email subject add "N other software".
- To treat all software roles alike again, set `SWE_REQUIRE_AI = False` in `relevance.py`.
- SMTS, SVP, AVP and EVP titles are excluded as senior.

## Community job lists (SimplifyJobs)
- Two `simplify` rows in `ats_sources.csv` read the public SimplifyJobs lists on GitHub: `New-Grad-Positions` and the current internship season (`Summer2027-Internships`). Between them they cover about 2,000 companies, including ones with no public feed (Google, Microsoft, Apple, Amazon, ...).
- Only entries posted within the report window are used. Older entries are ignored and never stored. An entry with a date but no time counts as Today or Yesterday, the same way as Workday.
- The list sets the level (New Grad or Internship). All other filters still apply: co-op, senior titles, profile relevance, PhD-only, and the list's "U.S. Citizenship is Required" flag (excluded). Entries flagged "Does Not Offer Sponsorship" are kept and labeled. List entries have no description, so work authorization is shown as "check the posting". Entries from defense, ITAR or clearance-heavy employers go to Needs review.
- **Duplicates:** a role already reported from a company's own feed in the last 14 days (same company and title) is not reported again from a list. Company feeds are read first.
- When the internship season changes (e.g. `Summer2028-Internships`), update the slug in `ats_sources.csv`. GitHub redirects the old name for a while.

## Adding companies (master list: 166 Georgia + 479 rest of US)
- `US_Early_Careers_300_Companies.csv` now has 645 companies. Each company appears once. Notes say "Region group: Georgia" or "Region group: Rest of US". Rows added on 2026-11-16 note whether the company already appears on the SimplifyJobs lists.
- **Discover:** go to Actions → Run workflow → mode **discover**. It also tries to find Workday career sites for the companies in `atlanta_candidates.csv`. Atlanta-area and other Georgia employers are probed first. Results are written as each company finishes, and a run stops starting new companies after 40 minutes (`DISCOVER_MAX_MINUTES`). Run **discover** again to continue: `state/discover_progress.json` remembers which companies are done. Board probes and Workday probes are tracked separately, so new Workday guesses get probed even for companies probed before. It tries likely board names for every company in the master CSV that isn't configured yet, and writes `discovered_sources.csv`. Only rows with `name_match = yes` are safe to add. A Greenhouse board must carry the company's own name, not just share its first word; Lever and Ashby postings must mention the company's full name. Workday rows always need a manual check. Copy them into `ats_sources.csv` with `enabled=1` and `live_status=UNTESTED`, then run **verify**.
- **Workday companies:** find the company's careers site URL in the form `https://<tenant>.wd<N>.myworkdayjobs.com/<site>`, then add a row `Company,workday,<tenant>,<tenant>.wd<N>.myworkdayjobs.com,<site>,1,UNTESTED,,,`.
- **No public feed** (e.g. Google, Amazon, JPMorgan): use Visualping. See `visualping_pilot.csv`.

## Settings (environment variables)
`MAX_AGE_HOURS` (default 24): only postings published within this many hours are emailed. If a daily run was missed, the window widens to cover the gap. Older postings detected for the first time stay in the daily CSV, marked `OLDER_THAN_WINDOW`.
`EMAIL_CAP_PER_COMPANY` (default 10): rows per company in the email; the rest are counted ("+N more … in today's CSV") and listed in the CSV.
`FETCH_WORKERS` (default 8): companies read in parallel; each site still gets one request at a time.
`WORKDAY_FOCUS_THRESHOLD` (default 2000): Workday sites with more postings are read only through their technology/data/business/early-career job-family filters, when the site has such filters. The report lists which sites were narrowed.
`WORKDAY_DETAIL_CAP` (default 150): description lookups per Workday company per run. Titles that are clearly unrelated (store, driver, warehouse …) are rejected on the title alone, with no description lookup. Postings over the cap are deferred to the next run, not dropped.
`FAIL_EXIT_RATIO` (default 0.25): share of failed sources that marks the run as failed.

## Running the tests locally
`python -m unittest discover -s tests -v` (Python 3.9+, no extra packages needed)
