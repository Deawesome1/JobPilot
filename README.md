# JobPilot 0.1

A local, open-source-ready personal job-search and application workspace. No cloud LLM, account credentials, or subscription is required for the basic features. Python 3.11+; intended for Arch Linux but portable. No applications are submitted by installation or discovery.

## Quick start

```bash
cd jobpilot
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m playwright install chromium
python app.py
```

Open http://127.0.0.1:8765 if the browser does not open. Playwright may need OS libraries; consult its installation documentation if Chromium cannot launch. The dashboard itself works without Playwright. Use `JOBPILOT_PORT` to change ports. Keep the server bound to loopback; it is not intended for LAN or internet exposure.

1. Import a text-based PDF, DOCX, TXT or Markdown résumé in Résumé & profile. Enter contact details and verify extracted skills and titles. A scanned PDF needs OCR elsewhere.
2. In Discovery sources, refresh the example employer boards. These are seed identifiers, not a verified current list; individual failures are displayed. Add more employer slugs as you discover them. Greenhouse, Lever and Ashby public posting endpoints are supported. You can also import a CSV from a source you have permission to use.
3. Filter the pipeline by location and score; inspect descriptions and missing-skill mentions. Select up to 50 visible results per page and queue them. The default minimum score is 48, adjustable. Scores are heuristics, not probabilities or eligibility guarantees. Location and relocation language are heuristic; remote roles may exclude Indiana and relocation support may be conditional. Verify before accepting or spending money. Out-of-state roles are not excluded automatically.
4. Open the dashboard terminal separately, activate the same venv and run `python apply.py --limit 20`. It opens queued postings one at a time. The browser only fills exact recognized labels and uploads the résumé when the destination origin is explicitly approved in the profile and the site permits automation. It leaves application questions, authorizations, voluntary disclosures, login, CAPTCHA, and submission to you. Enter `s` only after you actually submitted and received confirmation. For a Greenhouse listing that does not expose an application form directly, navigate manually to the form. Browser sessions are temporary.
5. Track status and export the pipeline as CSV. SQLite deduplicates normalized listing URLs, not every possible cross-board duplicate. No listing is assumed still open solely because it is in the database. Refreshes do not remove stale records; verify posting availability at the employer.

## Optional automatic submission (advanced, permission required)

There is no universal candidate-side submit API. The default mode is assisted, not unattended. An optional batch runner implements actual submission for authorized, verified, single-step forms using explicit recipes. **No real employer recipes are shipped or tested.** The example is fictional and disabled. Do not enable recipes where the platform prohibits automation. Indeed and LinkedIn are excluded from browser autofill/auto-submit in this version. Never bypass CAPTCHA, access controls, or rate limits. Do not send fabricated credentials or answers.

Copy `recipes.example.json` to `recipes.json`, verify the employer permits automation, and define exact origin, application path prefix, form selector, field mapping, submit selector and a unique success selector. Set `authorized` to true only after verification and add the exact HTTPS origin in the profile. Test in a permitted sandbox first. Each form's mapped fields must correspond to actual verified profile facts. The runner stops on unknown visible fields, login, CAPTCHA indicators, invalid fields or ambiguous selectors; it cannot recognize every anti-bot challenge or custom widget. It requires explicit batch approval and never automatically retries an ambiguous submission. A success selector must correspond to genuine confirmation; this is the recipe author's responsibility. Keep batches small.

```bash
python apply.py --auto --limit 10 --recipes recipes.json
```

Without valid authorized recipes, no automated submissions occur. An ambiguous result remains `needs_review`; check the employer before requeuing. Never use `submitted` to mean merely opened.

## Wider discovery

Optional federal search: get a key at https://developer.usajobs.gov/apirequest/index, then before starting `app.py` set `USAJOBS_API_KEY` and `USAJOBS_EMAIL` in your shell environment. Enable the checkbox. The integration retrieves up to three pages per search phrase; it doesn't submit federal applications. For local employers whose career systems are not supported, use authorized CSV exports or direct career-site links. CSV header: `company,title,location,description,url,apply_url,remote`. The built-in board list is tech-heavy; add Indiana hospitals, universities, insurers, government, manufacturing and local employers through supported boards or imports. No full Indeed/LinkedIn crawling, Workday account automation, or guaranteed nationwide coverage.

## Privacy and maintenance

The local `data/` folder holds the original résumé, extracted text, profile and SQLite database. Keep it private, out of Git and backups you do not trust. The application does not send résumé data during discovery; approved browser actions send it to employers. Delete `data/` to reset (irreversible). The dashboard uses localhost, a per-process request token and same-origin POST checks. It is not a hardened multi-user server. Job descriptions are rendered as text. No passwords are collected. Set `JOBPILOT_DATA` for a separate data directory. The application does not generate embellished résumés or answer screening questions automatically.

## Development

`python -m unittest -v` runs local tests. Live employer APIs and real application forms must be verified on your own machine. No real submission was attempted in development. Useful references:
- Greenhouse job board API: https://developers.greenhouse.io/job-board.html
- Lever postings: https://github.com/lever/postings-api
- Ashby public postings: https://developers.ashbyhq.com/docs/public-job-posting-api
- USAJOBS: https://developer.usajobs.gov/api-reference/get-api-search
- Playwright: https://playwright.dev/python/docs/input
- Indeed terms: https://www.indeed.com/legal

Future work: broader authorized listing feeds, stale job reconciliation, cross-source deduplication, confirmed screening-answer vault, per-ATS permitted form adapters, résumé variants, optional local Ollama semantic ranking, and confirmation-email reconciliation.

## v0.3 — résumé intake and application questions

Upload a PDF, DOCX or text résumé under Résumé & profile. The local parser fills contact fields, and preserves existing values when another résumé conflicts. Review the proposed fields, edit as necessary and save before unattended submission. New profiles have no hard-coded home location. Set your US state explicitly; non-US search is not supported.

Optional local model: `JOBPILOT_OLLAMA_MODEL=qwen3:8b python app.py`. Install/pull a local model in Ollama first. The optional model is contacted at 127.0.0.1:11434; only literal résumé-backed suggestions are accepted. Model failure falls back to the basic parser. Education extraction is best-effort with Ollama; manual editing is always available. No new dependency or cloud API key is needed.

Needs your input lists supported unanswered required text/select and native radio groups. Choose an answer, optionally reuse it in your profile, and start another approved batch after saving. Job-specific answers are local to the listing. Pending jobs are excluded until answered. Only freshly rediscovered eligible listings are retried. Sensitive attestations, unlabeled radio groups, checkbox/custom controls, CAPTCHAs and uncertain submissions require manual review. Do not reuse employer-specific responses for unrelated applications. No applicant data should be committed; keep data/ and custom JOBPILOT_DATA outside Git.

Tests: `python -m unittest -v test_core test_autopilot test_profile_intake`. Browser tests require system Chromium.

### Discovery reliability update

Oversized Greenhouse responses now fall back to the lightweight board list and per-job descriptions for matching titles. Oversized JSON is reported explicitly instead of parsed as truncated data. DoorDash USA uses the `doordashusa` board; Tenon, Remodel Health and OnBoard are additional Indiana-area starter sources (identifiers sourced from published career listings; live API checks still required). A 404/410 means the source could not be fetched, not that the employer has no openings. Other starter identifiers remain editable and may need updates. Run logs distinguish eligible jobs with missing authorized adapters from supported jobs and confirmed applications. No origin is auto-authorized by discovery; the employer or platform must permit automated submissions and the adapter must be validated before enabling it.

## v0.4 — Search and retain links

Use **Find jobs → Search & save jobs**. No résumé is required for discovery; set a home state and import résumés for better recommendations. All title matches are retained in SQLite (`data/jobs.sqlite3` unless JOBPILOT_DATA is set), including jobs that fail score/location filters. Latest search and Recommended views describe the most recent completed or stopped search, not guaranteed active vacancies. Bookmark independently of application status, remove bookmarks without deleting links, and export all or bookmarked links to CSV. Old databases migrate in place; prior seen timestamps are used as approximate first-seen timestamps. Search mode never launches a browser or changes application status. Automatic application UI is deferred; existing backend and CLI remain for later development.

New no-key sources: SmartRecruiters public company Posting API (https://developers.smartrecruiters.com/docs/endpoints), with Resultant, BCforward and Mindlance identifiers from public career listings; and Jobicy public US remote feed (https://jobicy.com/jobs-rss-feed), attributed with its original source URL, at most five pages per hourly refresh. Public Jobicy links are source listings rather than direct employer form links. Live source validation is still required. Coverage is bounded, not a full internet search; optional Brave and USAJOBS credentials extend discovery. No automatic deletion of older links or inference that missing results are closed.

Recommended from latest search excludes exact saved listings already submitted, skipped, interviewing, rejected or offered. Bookmarks are independent of these statuses. Different posting URLs are retained even when their titles and employers match.

## v0.5 — browser extension and AI-assisted discovery

See [extension/README.md](extension/README.md) for Firefox/Zen and Chromium developer installation. Import reviewed profile from the localhost dashboard, scan the actual application page, preview fields, remember missing answers explicitly and fill selected fields without submitting. No always-on access. Global answers may be synced back explicitly; site-scoped answers stay local. Browser store signing and universal form support are not implemented.

Search mode optionally uses local Ollama (`JOBPILOT_OLLAMA_MODEL`) to propose related job titles and review up to 30 heuristic recommendations. AI scores are advisory and only reference retrieved IDs; missing model falls back. Public Himalayas keyword search runs before employer boards for remote US roles (up to 6 queries without key, 20 with optional HIMALAYAS_API_KEY; cached per query for one hour). Original Himalayas URLs and attribution are retained. Expired unbookmarked new listings are hidden; bookmarked or tracked links remain as history, not active vacancies. Use source URLs, do not redistribute source records to third parties. General web search still requires optional Brave credentials. Existing sources and bookmarks remain intact. If no recommendations appear, switch the Job library to Latest search to inspect all title matches; recommendations use stricter filters. Set the applicant's home state and check source errors. Run `env -u JOBPILOT_OLLAMA_MODEL python -m unittest discover -v` for mocked regressions; live feeds/browser behavior must be validated separately.

## v0.6 — shared applicant knowledge and résumé selection

The résumé library supports multi-file upload, editable display names and preferred role tags, automatically computed job-family and per-title evidence scores, and job-specific comparison. Ask Ollama to compare actual résumé excerpts with a listing; it must return an existing résumé ID and verbatim evidence, otherwise the heuristic ranking remains. Scores are relevance estimates, not proof of qualifications. Removing a résumé from selection preserves its local file. The question bank contains common and advanced questions, search, categories, editable answers/wording/aliases, overview pins, deletion and pending observations. Exact canonical labels and approved aliases are reused. New questions are staged with lexical candidates; optional Ollama analysis compares labels only and proposes candidates. The user decides merge, new or ignore; conflicts are not silently overwritten. Salary bounds/periods and visa sponsorship timing are separate unless explicitly reconciled. Sensitive or employer-specific questions are not learned. Existing legacy answers are migrated once (unknown ones pending); contact fields remain in the verified profile. Deleted entries are retained as suppression markers, not reused. Browser extension requests only active-tab access and localhost access; keep dashboard open to sync labels and approved answers immediately. No auto-submit or file attachment. This release needs local regression and live browser validation.

Question detection compares against all canonical labels and aliases. The extension offers optional automatic Ollama review of up to 20 new observations after scan; if the model is absent or fails, lexical candidates and the manual review queue remain. No model decision is authoritative. Explicitly adding/removing equivalent wording is supported. Dashboard bank edits are saved individually; save changes before filtering or refreshing.
