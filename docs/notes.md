# Project notes

Running log: what I tried, what failed, and why I changed things. Newest entry at the bottom.

---

## 2026-11-11 - Step 1: project setup

**Done**
- Created the folder structure: `src/`, `data/raw/`, `data/results/`, `screenshots/`, `docs/`.
  Empty folders contain a `.gitkeep` file only so that Git keeps them.
- Python virtual environment in `.venv/` (not committed). Python 3.14.6.
- Installed Playwright 1.65.0 and its Chromium build (Chrome for Testing 158.0.8127.18).
- Installed axe-core 4.14.0 through npm, pinned to an exact version in `package.json`.
  Python injects `node_modules/axe-core/axe.min.js` into each page.
- Wrote `src/check_setup.py`: runs axe-core on a small in-memory test page that has one
  planted error (image without alt text). Result: axe-core found `image-alt`, test PASSED.
  No real website was visited.

**Decisions**
- axe-core comes from npm instead of a Python wrapper package, because then we control
  the exact axe-core version and can report it in the paper.
- Versions are pinned in `requirements.txt` and `package.json` so scans can be repeated.

**Problems**
- The GitHub CLI (`gh`) was installed but not on the PATH of the open terminal.
  Ran it by its full path (`C:\Program Files\GitHub CLI\gh.exe`). Restarting VS Code should fix the PATH.

**Next**: Step 2, feasibility test on the Air India, IndiGo, ANA and Lufthansa homepages.

---

## 2026-11-11 - Step 2: feasibility test on 6 airline homepages

Changed from 4 to 6 airlines: added JAL and Emirates.

**Done**
- Wrote `src/feasibility_scan.py`. For each homepage, one at a time with 10 s between sites:
  load the page (headless Chromium, 1366x768, default Playwright user agent, which says
  "HeadlessChrome"), save metadata + full-page screenshot, check for block pages, and if not
  blocked run axe-core with tags wcag2a, wcag2aa, wcag21a, wcag21aa. No clicks, no cookie
  banner handling, no logins, nothing beyond the homepage.
- Run `20261111T115319Z` (UTC). Raw JSON in `data/raw/step2_feasibility/20261111T115319Z/`,
  summary in `data/results/step2_feasibility_20261111T115319Z.csv`.

**Result: only 1 of 6 homepages could be scanned.**

| Airline   | Result  | Evidence |
|-----------|---------|----------|
| Air India | error   | `net::ERR_HTTP2_PROTOCOL_ERROR`, page never loaded. Possibly bot protection cutting the connection, but not confirmed. |
| IndiGo    | blocked? | HTTP 200 but page only says "Something went wrong. Please contact our customer support team." Could be a block or a failed app load; **unconfirmed**. |
| ANA       | ok      | Real homepage loaded (checked screenshot). 7 rules failed, 29 elements: 19 critical, 10 serious. |
| JAL       | blocked | HTTP 403 "Access Denied" (Akamai error page). |
| Lufthansa | blocked | HTTP 403 "Security check ... unusual behaviour from your browser, which resembles that of a bot". |
| Emirates  | blocked | HTTP 403, redirected to `/error/accessrestricted.html`. |

ANA violations (all in the main page, none inside iframes): aria-required-parent (10),
aria-allowed-attr (7), list (4), color-contrast (3), aria-required-children (2),
aria-toggle-field-name (2), link-name (1). axe also listed color-contrast as "incomplete"
(needs human check) for some elements.

**Problems found and fixed**
- axe-core by default skips iframes from a different domain. Tested on local pages:
  same-origin iframe scanned, cross-origin iframe skipped. Fixed with
  `axe.configure({allowedOrigins: ['<unsafe_all_origins>']})` in every frame.
  (ANA had no iframes, so this did not affect this run.)
- PRIVACY: Lufthansa's block page shows the visitor's public IP address, so it ended up in
  `lufthansa.json` and `lufthansa.png`. The repo is public, so these two files are listed
  in `.gitignore` and stay on my computer only (not edited, rule 6). The script was then
  changed for future runs: IP addresses are removed from saved text, and block-page
  screenshots are saved as `*_blocked.png`, which git ignores. This change does not affect
  how pages are scanned.

**What this means for the project**
Headless automated scanning is blocked by most big airline sites (4-5 of 6 here).
Per rule 3 we do not try to get around this: no fake user agent, no "stealth" plugins,
no captcha solving. Running a visible (headed) browser *in order to* get past the block
would also count as bypassing. A decision is needed before Step 3 on how to get pages.
Options that stay within the rules:
1. Manual capture: I open each page myself in my normal browser and save it
   (e.g. "Save page as" / SingleFile), then the pipeline scans the saved copy locally.
   Fits Objective 2 well, which works on saved copies anyway. Downside: manual work,
   and saved copies can lose some dynamic behaviour.
2. Run axe in my own browser by hand (axe DevTools extension) and export the JSON.
3. Ask airlines for permission / allow-listing for research scanning (slow, uncertain).
4. Only include airlines that allow automated access. Simple, but this is selection bias
   and must be reported in the paper.
5. Scan archived copies (Internet Archive) - quality varies, and not the live site.

**Next**: decide on the page-collection method, then Step 3 (final airline list).

---

## 2026-11-11 - Step 3 (part 1): capture method for all airlines

**Decision**: option 1 from Step 2 for ALL airlines. Every page is saved by hand with the
SingleFile extension and scanned offline, so every airline is measured the same way.
Live scans are kept only for airlines that allowed automated access (only ANA so far),
to check how much a saved copy differs from the live page.

(An earlier plan for this step, crawling each homepage with Playwright to find the check-in and
assistance links, was dropped: it would hit the same bot blocks.)

**Done**
- `data/airlines.csv`: the 30 airlines with a fixed `airline_id` used in all file names.
  URL columns are filled in by hand during capture (or `MISSING`).
- `docs/capture_guide.md`: how to save pages with SingleFile (separate Chrome profile, no
  extensions that change pages, default SingleFile settings, don't touch cookie banners,
  don't log in or type), file naming `airline_pagetype_YYYYMMDD.html`, and `data/captures/log.csv`.
- `src/axe_runner.py`: shared code so live and saved-copy scans use the same axe-core
  version, WCAG tags and iframe setting.
- `src/scan_captures.py`: scans saved copies fully offline.
- `src/scan_live.py`: replaces the Step 2 script for live scans. Reads the page list from
  airlines.csv + automated_access.csv. Now runs axe BEFORE the full-page screenshot, so the
  screenshot's viewport resize cannot change what axe sees (Step 2 did it the other way round).
- `src/compare_live_vs_capture.py`: pairs each saved-copy scan with the live scan of the same
  page closest in time; reports failed rules on both / only live / only copy, element
  counts, rule overlap (Jaccard), and warns if the two are more than 24 h apart.
- `src/record_access.py` -> `data/results/automated_access.csv`: Step 2 access result per
  airline (allowed 1, blocked 3, blocked_unconfirmed 1, error 1, not_tested 24).

**Problems and how they were solved**
- First idea for scanning saved copies offline: switch JavaScript off completely in Playwright.
  Result: axe-core hung (no result after more than 60 s), presumably because switching off
  JavaScript also stops the timers axe needs. Solution: serve the saved file
  from disk under a fake local address (`http://saved-copy.localhost/`) with the header
  `Content-Security-Policy: script-src 'none'`. The page's own scripts are blocked, but axe-core
  still runs because Playwright injects it through the browser's debugging channel.
  All other network requests are blocked, so scanning a copy never contacts the airline.
- Tested on local test pages (no real sites): the page script did not run, the internet
  image was blocked, axe found errors inside a srcdoc iframe, the SingleFile header
  (URL + save date) was read, and 10:15 +05:30 was converted to 04:45 UTC. A planted
  difference between a "live" and a "saved" test page was reported correctly
  (link-name only live, button-name only in copy, image-alt in both, Jaccard 0.333).

**Limitations to mention in the paper**
- A saved copy is a snapshot: interactive behaviour (menus, focus handling, things that
  appear after clicks) is not in it. Keyboard testing in Objective 3 must keep this in mind.
- SingleFile may change the page slightly while saving (for example, removing hidden
  elements, depending on its settings). The live-vs-copy comparison measures this, but only for
  airlines that allow automated access (currently only ANA: one airline is a small sample).
- Saved `.html` captures are not on GitHub (copyright + they can contain personal
  details). They must be backed up separately.

**Next**: capture the pages for all 30 airlines; for ANA, run `scan_live.py ana` in the same
hour; then `scan_captures.py` and `compare_live_vs_capture.py`.

---

## 2026-11-11 - Step 3 (part 2): URL suggestions for all 30 airlines

**Done**
- `data/airlines.csv` rewritten with columns: airline_id, airline, region, homepage,
  checkin_url, assistance_url, url_verified. Requested columns plus `airline_id`, which
  is kept because capture file names and all scanners depend on it.
- URLs were suggested by **web search** (search engine results only; no airline page was opened
  by Playwright or any script). About 70 searches: one for check-in and one for special assistance per
  airline, restricted to the airline's own domain, plus follow-up searches for gaps.
  All rows have `url_verified = no`.
- Result: 84 of 90 pages have a suggestion, **6 MISSING**: Akasa Air assistance (only a
  section in its Conditions of Carriage), Air India Express assistance, Peach check-in
  (check-in is app-only), Cathay Pacific check-in (only FAQ pages found), United assistance
  (only on a preview server, gtmpreview.united.com, which was not used), Air Canada assistance
  (only the formal Accessibility Plan found).
- `data/url_search_notes.csv`: one note per suggestion that needs attention (38 notes).
  Main issues: many URLs are another country's version of the site (e.g. Lufthansa /ge/en/,
  United /en/NG/), some are help/FAQ pages rather than the check-in form, and some are on
  separate sites (help.ryanair.com, support.southwest.com, mobilecheckin.jetblue.com,
  ANA's booking engine aswbe-i.ana.co.jp).
- Homepages are mostly the bare domain (e.g. https://www.klm.com); those sites redirect by
  location, so the English / home-country version must be chosen while capturing.
- `src/make_capture_checklist.py` -> `docs/capture_checklist.md`: 90 checkboxes grouped by region,
  with URL and notes. The script refuses to overwrite an existing checklist (so ticks are
  not lost) unless run with `--force`.
- `src/scan_live.py` now only scans airlines with `url_verified = yes`, so unchecked
  suggestions are never visited by the live scanner. (ANA is currently skipped for this reason.)

**Why web search instead of Playwright**: the Step 2 result showed most airline sites block
the headless browser, so crawling homepages for links would mostly fail; search results also
do not touch the airline sites at all.

**Limitation**: search-engine results can be outdated or point to old page versions (several
results were marked as years old). That is why every URL must be checked by hand before use.

**Next**: check URLs and capture pages, airline by airline, using the checklist.

---

## 2026-11-11 - Step 4 (part 1): automated-access test of the remaining 24 airlines

**Done**
- `src/access_test.py`: ONE headless visit to the homepage of each airline still `not_tested`
  (24 airlines), one at a time, 10 s apart, default "HeadlessChrome" user agent, no retries,
  no clicks, nothing to avoid detection. No axe-core scan (access only).
  IP addresses removed from saved text; block-page screenshots are git-ignored.
- Run `20261111T121946Z`. Raw JSON in `data/raw/access_test/20261111T121946Z/`,
  summary in `data/results/access_test_20261111T121946Z.csv`.
- `src/record_access.py` now merges Step 2 and Step 4 runs into `automated_access.csv`
  (latest run wins per airline; new column `tested_in`).

**Result for all 30 airlines** (Step 2 + Step 4 part 1):

| Result | n | Airlines |
|---|---|---|
| allowed | 11 | SpiceJet, Akasa Air, Air India Express, ANA, Ryanair, Finnair, TAP Air Portugal, Southwest, JetBlue, Air Canada, Qantas |
| blocked | 9 | JAL, Lufthansa, Emirates (Step 2); easyJet, Iberia, SAS, American, Qatar Airways (HTTP 403), Delta (HTTP 444 + "Access Denied") |
| blocked_unconfirmed | 3 | IndiGo (Step 2); Singapore Airlines (HTTP 404 error page), Alaska (HTTP 406 error page) |
| error | 7 | Air India (Step 2); Peach, Cathay Pacific, Air France, KLM, Turkish Airlines, United - all `net::ERR_HTTP2_PROTOCOL_ERROR` (connection cut before any page loaded) |

So 19 of 30 (63%) did not give our headless browser the real homepage.

**Problem found and fixed**
- The script first marked Singapore Airlines (HTTP 404, title "SIA-Maintenance Page") and
  Alaska (HTTP 406, title "Looks like we hit some turbulence") as `ok`, because
  `detect_block()` only treated 401/403/405/429/503 as refusals and these error pages had enough
  text. Checked the screenshots: both are error pages, not homepages (Alaska's page suggests
  pausing VPNs / privacy extensions; Singapore's shows an Akamai-style reference code like
  Delta's block page). Fixes:
  - `record_access.py`: a page with HTTP status >= 400 is never counted as "allowed";
    these two are `blocked_unconfirmed`, with the status and title in the evidence column.
    (Raw files not edited, rule 6.)
  - `axe_runner.detect_block()`: any HTTP status >= 400 is now flagged, for future runs.
- Small change to the categories: a clear block phrase (e.g. "access denied") now counts as
  `blocked` even without a 4xx status. Checked: this does not change any Step 2 result.

**How to read the categories (for the paper)**
- `error` with ERR_HTTP2_PROTOCOL_ERROR: the server closed the connection. This pattern is
  often bot protection, but we cannot prove it, so it is not counted as "blocked".
- All results are from ONE visit from ONE location (India) on ONE day. Sites can behave
  differently from other countries or at other times.
- Some allowed sites redirected by location: Air Canada and Qantas to their India versions
  (/in/en, en-in), Ryanair to Ireland (/ie/en), and TAP opened in Portuguese (pt-pt). This only
  affects the access test, not the captures.

**Next**: Step 4 part 2. With 11 "allowed" airlines, the live-vs-copy comparison can now be
done on more than one airline.

---

## 2026-11-11 - First captures (ANA) and first live scan

**Captures (by hand, SingleFile)**: ANA home, check-in and assistance, saved 2026-11-11
21:37-21:38 local time, which is 12:37-12:38 UTC.
- The SingleFile header says GMT+0900 (Japan Standard Time): this computer's clock is set to
  Japan time, while websites see the connection as coming from India. The log uses the
  offset written in the file (+09:00), so the UTC time is correct.
- Homepage: typed https://www.ana.co.jp/en/jp/ but ANA redirected by location to /en/in/
  (India version). So the "home" capture is the India/English homepage, not Japan/English.
- Check-in: the web-search suggestion redirected to
  https://aswbe.ana.co.jp/webapps/checkin/checkin-search?LANG=en&CONNECTION_KIND=CHE
- `data/airlines.csv`: ANA now has these final URLs and `url_verified = yes`.
- Chrome and SingleFile versions were not filled in by hand, so they were read from the installed
  files at 12:40 UTC: Chrome 157.0.8103.40 and SingleFile 1.37.0 (only installed in Chrome
  "Profile 4"). Recorded as such in the log notes.

**New script**: `src/register_captures.py` reads the SingleFile header (URL + save date),
matches the URL to `data/airlines.csv`, renames the file to `airline_pagetype_YYYYMMDD.html`
and appends the log row. Files whose URL is not in airlines.csv are left untouched.
First run crashed (harmlessly, before renaming) because the Windows console could not print the
"｜" character in SingleFile names; fixed by printing UTF-8.

**Live scan of ANA** (`scan_live.py ana`, run 20261111T124041Z, started 12:40 UTC, about 3 min
after the captures):

| Page | Result |
|---|---|
| home (/en/in/) | ok: 10 rules failed, 38 elements |
| checkin (aswbe.ana.co.jp) | **error**: `net::ERR_HTTP2_PROTOCOL_ERROR`, the same pattern as the 7 "error" airlines. Not retried (rule 3). |
| assistance | ok: 3 rules failed, 6 elements (aria-hidden-focus, listitem, nested-interactive) |

So ANA allows automated access to www.ana.co.jp but its check-in site (aswbe.ana.co.jp) cut
the connection. For the paper: access can differ between parts of one airline's site, so the
homepage access test does not guarantee access to the booking pages. Only 2 of ANA's 3 pages can
be compared live vs saved copy.

Note: the ANA homepage now fails 10 rules (38 elements), compared with 7 rules (29 elements)
on /en/jp/ in Step 2. These are different page versions on different days, so the numbers
are not directly comparable.

**Next**: scan the 3 ANA captures (`scan_captures.py`) and run `compare_live_vs_capture.py`.

---

## 2026-11-11 - Helper to open one region's pages for capturing

- `src/open_batch.py <region>` opens all pages of one region from `data/airlines.csv` as tabs in
  my normal Chrome, in the "a11y-capture" profile. It finds the profile folder by reading
  Chrome's "Local State" file (currently "Profile 4"). If the profile is not found it stops instead of
  using another profile, because my other profiles are signed in to personal accounts.
- Skips MISSING URLs and airlines with `url_verified = yes`. It opens one tab every 10 s
  (minimum), so the same airline's site never gets several page loads at once (rule 1).
- It only opens tabs: a person still checks, saves and registers each page. This is normal
  browsing, not automation, and the browser is not disguised.
- Tested with `--dry-run` only: India 13 tabs, Japan/Asia 10, Europe 30, North America 19,
  Middle East/Oceania 9. That is 81 tabs = 90 pages - 3 ANA (verified) - 6 MISSING.

---

## 2026-11-11 - India batch registered (11 pages)

Opened with `open_batch.py India` (13 tabs) and saved with SingleFile; 12 files arrived, all saved
within 8 s (21:50:40-21:50:48 local = 12:50 UTC). Registered 11 with `register_captures.py`
(same Chrome/SingleFile versions as ANA).

| Airline | Pages captured | URL changes | url_verified |
|---|---|---|---|
| Air India | home, checkin, assistance | none (bare domain stayed on airindia.com/) | yes |
| IndiGo | checkin, assistance | - | **no**: homepage not in the batch |
| SpiceJet | home, checkin | checkin `/checkin` -> `/#checkin` (homepage with check-in form tab); assistance -> MISSING | yes |
| Akasa Air | home, checkin | none; assistance stays MISSING | yes |
| Air India Express | home, checkin | home `/` -> `/home` (path redirect, not location); assistance stays MISSING | yes |

No redirects by location in this batch (unlike ANA's /en/jp/ -> /en/in/).

**SpiceJet assistance**: 3 SpiceJet tabs were opened, and 3 SpiceJet files were saved: one `/#checkin`
and two `https://www.spicejet.com/` with the same visible text, neither of them a special-assistance
page. So the old URL https://spicejet.com/SpecialAssistance.aspx most likely redirects to the
homepage. Marked MISSING in airlines.csv. This is an inference from the files and still needs a
quick manual check. The second homepage file was left in data/captures/ untouched and unregistered
(git-ignored).

**SpiceJet check-in** is the homepage with the check-in tab open, so its scan results will
overlap heavily with spicejet_home. Keep this in mind when counting violations per page type.

**Script fix**: `register_captures.py` now also catches two NEW files that would get the same name
in one run (the dry run had shown both SpiceJet homepage files mapping to spicejet_home).
Previously only an existing file on disk was checked.

`docs/capture_checklist.md`: ticked the 14 captured pages (ANA 3 + India 11).

(Live scans for the "allowed" airlines of this batch: see next entry.)

---

## 2026-11-11 - Live scans: SpiceJet, Akasa Air, Air India Express

`scan_live.py spicejet akasa_air air_india_express`, run 20261111T130057Z, started 13:00:57 UTC,
about 10 min after the India captures (12:50 UTC). Only home + checkin for each, because their
assistance pages are MISSING. One page at a time, 10 s apart.

| Page | HTTP | Rules failed | Elements | Rules |
|---|---|---|---|---|
| spicejet home | 200 | 4 | 14 | aria-allowed-attr, color-contrast (11), html-has-lang, meta-viewport |
| spicejet checkin (/#checkin) | 200 | 4 | 9 | same 4 rules (color-contrast 6) |
| akasa_air home | 200 | 1 | 21 | color-contrast (21) |
| akasa_air checkin | 200 | 2 | 7 | color-contrast (6), label-content-name-mismatch |
| air_india_express home (/home) | 200 | 7 | 53 | aria-required-parent (27), nested-interactive (14), image-alt (5), color-contrast (3), aria-required-children (2), frame-title, label-content-name-mismatch |
| air_india_express checkin | 200 | 3 | 20 | color-contrast (13), aria-required-parent (6), aria-required-children |

Checked: all HTTP 200, expected titles, final URLs equal the captured URLs, every iframe got axe
(0 not injected). No IP-like strings in the committed files.

Observations:
- SpiceJet home and check-in fail the same 4 rules, as expected (check-in is the homepage
  with the check-in tab open).
- The SpiceJet check-in screenshot (taken right after axe) still shows a grey loading overlay with
  a spinner over the top of the page, so axe probably ran while the page was still loading.
  The saved copy shows the page at the moment of saving, so live and copy may differ partly
  because of this.
- Both Air India Express pages never reached "network idle" within 15 s; scanned anyway (noted in
  the raw JSON).

Live scans now exist for 4 of the 11 "allowed" airlines (ANA, SpiceJet, Akasa Air, Air India Express).
**Next**: scan the saved copies (`scan_captures.py`) and run `compare_live_vs_capture.py`.

---

## 2026-11-11 - India batch finished

- **IndiGo homepage** captured separately (21:57:40 local = 12:57 UTC; https://www.goindigo.in/,
  no location redirect) and registered as `indigo_home_20261111.html`. IndiGo `url_verified = yes`.
  All 5 India airlines are now verified; `open_batch.py India` has nothing left to open.
- **SpiceJet check-in**: the captured `#checkin` page is just the homepage with the check-in
  tab open. `checkin_url` is now `SAME_AS_HOME` in airlines.csv, a new marker next to `MISSING`.
  It means "this page is the homepage; do not capture or scan it separately".
  Supported in all scripts: `axe_runner.is_real_url()` (used by scan_live and register_captures),
  open_batch (own copy of the rule, so it runs without Playwright), make_capture_checklist, and an
  explicit skip in scan_captures.
- `spicejet_checkin_20261111.html` and the leftover second SpiceJet homepage file were **moved
  unchanged** (same byte size checked) to `data/captures/_duplicates/`. Nothing was deleted. Notes
  added to log.csv. scan_captures only scans files directly in data/captures/, so they are not scanned.
- **Privacy fix**: `.gitignore` had only `data/captures/*.html`, which does NOT cover subfolders,
  so the moved files would have been committed to the public repo. Added
  `data/captures/**/*.html` before moving them, and checked with `git check-ignore`.
- The earlier live scan of SpiceJet's `#checkin` page (run 20261111T130057Z) stays in data/raw (rule 6),
  but it is the homepage again: **exclude `spicejet/checkin` when analysing live scans**.
  Future live scans skip it automatically.

Page totals: 90 slots = 82 to capture + 7 MISSING + 1 SAME_AS_HOME. Captured so far: 14 (ANA 3 + India 11).

---

## 2026-11-11 - Japan/Asia batch registered (10 pages)

Opened with `open_batch.py Japan/Asia` (10 tabs; ANA was already done) and saved with SingleFile;
all 10 files arrived, saved within 4 s (22:10:59-22:11:03 local = 13:11 UTC). Registered with
`register_captures.py` (Chrome/SingleFile versions re-checked: unchanged).

| Airline | Pages captured | URL changes | url_verified |
|---|---|---|---|
| JAL | home, checkin, assistance | home `/jp/en/` -> `/en-jp/` (still Japan/English: URL change within the site) | yes |
| Peach | home, assistance | none; check-in stays MISSING (app-only) | yes |
| Singapore Airlines | home, checkin, assistance | **home redirected by location to the India version** `/en_UK/in/home/` | yes |
| Cathay Pacific | home, assistance | **home redirected by location to the India version** `/cx/en_IN.html`; check-in stays MISSING | yes |

- No page went to the homepage: every file's title matches its page type. The Singapore Airlines
  assistance page has little visible text (about 1,600 characters), but its title is "Special Assistance".
- Location redirects so far: ANA, Singapore Airlines and Cathay Pacific homepages were captured
  as their **India** versions (I am in India), not their home-country versions. For the paper:
  the homepage captures reflect what a visitor from India sees.
- **No live scans**: no airline in this batch is "allowed" in automated_access.csv
  (JAL blocked, Singapore blocked_unconfirmed, Peach and Cathay error).
- Checklist: 10 more boxes ticked.

Progress: 10 of 30 airlines verified (India + Japan/Asia complete); 24 of 82 pages captured.

---

## 2026-11-11 - Europe batch registered (28 pages) + live scans of Ryanair, Finnair, TAP

Opened with `open_batch.py Europe` (30 tabs). 33 files arrived: main save 22:23:11-22:23:32
local (13:23 UTC), TAP re-saved 22:29, Air France pages 22:27 and 22:30.

**Live scans first** (time-critical): Ryanair, Finnair and TAP are "allowed", so their URLs were
fixed first and `scan_live.py ryanair finnair tap_air_portugal` started at 13:38 UTC
(run 20261111T133826Z), about 15 min after the captures. Then the remaining files were handled.

**Moved unchanged to `data/captures/_duplicates/` (5 files)**, chosen by the URL in the SingleFile header:
- Air France country-selection splash page (`/splash`), as instructed.
- TAP homepage in Portuguese (`/pt-pt`), as instructed.
- TAP check-in and assistance in **en-us** (22:23). Instructions said to use the "English (en-us)"
  homepage, but the English homepage I saved is **en-pt** (22:29), and check-in and assistance were also
  re-saved in en-pt at 22:29. To keep all 3 TAP pages in the same locale and session (and Portugal =
  TAP's home country), the en-pt pages were used and the en-us ones moved. Easy to swap back.
- Turkish homepage `/en-int/` that the check-in URL redirected to. No separate check-in page was
  saved, so Turkish `checkin_url = SAME_AS_HOME`.

**Registered 28 pages**. Redirects:
- **By location to the India version**: KLM home + assistance (klm.com -> klm.co.in, with
  `?showredirectnotice=1`), Lufthansa home (`/in/en/homepage`), Turkish home (`/en-in/`).
- Language/path only (not location): easyJet `/en/`, SAS `/en`, Ryanair `/ie/en` (Ireland =
  Ryanair's home country).
- Lufthansa assistance: the suggested `/hk/en/travellers-with-special-needs.html` was "page not
  found"; used `/de/en/passengers-using-wheelchairs` (a wheelchair sub-page, not an overview).
- Air France check-in: used `wwws.airfrance.fr/en/check-in` (France/English) instead of the
  suggested `.co.uk` version. **No Air France homepage captured** (only the splash page), so Air France
  stays `url_verified = no`.
- **Finnair "home" is the country/language selection page** (about 850 characters of text), not a real
  homepage; registered as captured (live scan visited the same URL) but flagged.
- No page went to the homepage except Turkish check-in (handled above).

**Live scan results** (run 20261111T133826Z):

| Page | Result | Rules / elements |
|---|---|---|
| ryanair home (/ie/en) | ok | 4 / 9 |
| ryanair checkin ("Lost Booking" page) | ok | 2 / 3 |
| ryanair assistance (help.ryanair.com) | **blocked**: HTTP 403, "Just a moment..." bot check; not retried | - |
| finnair home (country selector) | ok | 2 / 2 |
| finnair checkin | ok | **0 / 0** |
| finnair assistance | ok | **0 / 0** |
| tap home (en-pt) | ok | 2 / 3 |
| tap checkin (en-pt) | ok | 1 / 2 |
| tap assistance (en-pt) | ok | 1 / 2 |

- **Finnair 0 violations checked**: the check-in screenshot shows the fully loaded page (form,
  content, cookie dialog), and axe passed 30 rules (similar to pages with violations), so the page
  was really scanned. Both Finnair pages never reached "network idle" within 15 s.
- **Ryanair**: www.ryanair.com allows automated access but its help centre (help.ryanair.com,
  behind a "Just a moment..." bot check) does not, the same pattern as ANA's check-in site. So the
  homepage access test does not cover separate sub-sites. automated_access.csv (homepage level)
  is unchanged; this is recorded here instead.

Progress: 19 of 30 airlines verified; 52 of 81 pages captured; live scans for 7 of 11 "allowed"
airlines (still to do: Southwest, JetBlue, Air Canada, Qantas - all in the remaining regions).

---

## 2026-11-11 - Replacement homepages: Air France and Finnair

- **Air France**: homepage captured separately as https://wwws.airfrance.fr/en (22:56:01 local =
  13:56 UTC), France/English. Registered as `air_france_home_20261111.html`. Air France now
  `url_verified = yes`, so Europe is complete.
- **Finnair**: homepage re-captured as https://www.finnair.com/fi-en (22:58:48 local = 13:58 UTC).
  The old capture (country/language selection page) was moved, content unchanged, to
  `data/captures/_duplicates/finnair_home_20261111_country-selector.html`. It was renamed so the
  new capture can use the normal name, and its log.csv row now points there with a note.
  airlines.csv Finnair homepage = /fi-en.
- For consistency, the log row of the moved SpiceJet check-in file now also points to `_duplicates/`.
- **Comparison safeguard**: the Finnair live scan from run 20261111T133826Z visited the
  country-selection page, so it must NOT be compared with the new fi-en capture.
  `compare_live_vs_capture.py` now pairs a capture only with live scans whose final URL equals the
  captured URL (normalised as in register_captures.py) and prints a note for skipped ones.
  Tested against the log: 15 capture/live pairs still match, and Finnair home is correctly not paired.
- A Finnair fi-en live scan has not been run (not requested). Without it, Finnair home has no live
  comparison.

Progress: 20 of 30 airlines verified; 53 of 81 pages captured; remaining regions: North America,
Middle East/Oceania.

---

## 2026-11-11 - North America batch registered (16 pages) + live scans of Southwest, JetBlue, Air Canada

Opened with `open_batch.py "North America"` (19 tabs); 16 files saved at 23:07:06-23:07:13 local
(14:07 UTC). Alaska's 3 pages are missing on purpose (see below).

**Live scans first** (time-critical): Southwest, JetBlue and Air Canada are "allowed". Their URLs
were updated first and `scan_live.py southwest jetblue air_canada` started at 14:08:59 UTC
(run 20261111T140859Z), about 2 min after the captures.

| Page | Rules / elements | Main rule |
|---|---|---|
| southwest home | 1 / 1 | color-contrast |
| southwest checkin | 1 / 5 | label-content-name-mismatch |
| southwest assistance (support.southwest.com) | 1 / 4 | link-in-text-block |
| jetblue home / checkin / assistance | 1 / 1 each | color-contrast |
| air_canada home (/in/en) / checkin (/ca/en) | 2 / 3 each | aria-prohibited-attr, label-content-name-mismatch |

All 8: HTTP 200, expected titles, final URL = captured URL, every iframe injected, 28-35 rules
passed (fully loaded pages). Most never reached "network idle" within 15 s; scanned anyway.

**Registered 16 pages**:
- **Location redirects**: Delta home -> `/apac/en` (Asia-Pacific), American home ->
  `americanairlines.in/intl/in/index.jsp` (India site, other domain), Air Canada home -> `/home/in/en/`.
- **Delta check-in**: the suggested `PCCOciWeb/findBy.action` gave a 502 error. Opened from Delta's own
  menu, it led to `.../check-in-security/check-in-time-requirements/international-check-in`, which is an
  **information page about check-in times, not the check-in form**. Recorded with this note.
- Southwest assistance: the help-centre URL with an ID redirected to the shorter
  `support.southwest.com/helpcenter/pathway/disability-related-accommodations`.
- JetBlue check-in -> `mobilecheckin.jetblue.com/checkin/`. The capture has only about 250 characters of
  text; checked: it is complete, a short form (last name + confirmation code, Continue button).
- United home -> `/en/us` (not location). United check-in is still the Nigeria version
  (`/en/NG/checkin`), and United assistance stays MISSING.
- No page went to the homepage.

**Alaska excluded**: none of the 3 pages loaded for me in a normal browser (blocked or error).
New column `excluded_reason` in airlines.csv (Alaska = `blocked_for_human_visitor`, empty for all
others). Alaska stays `url_verified = no` (nothing could be confirmed) and has no captures.
- `record_access.py` copies the column into automated_access.csv, so Alaska stays in the results,
  marked as excluded. Checked: no other value in that table changed.
- `open_batch.py` and `scan_live.py` skip excluded airlines.
- Checklist: Alaska marked EXCLUDED, boxes left unticked.
- For the paper: Alaska also failed the automated test (HTTP 406 error page), so it is
  inaccessible to both a headless browser and a normal human visitor from India on this day.

Progress: 26 of 30 airlines verified + 1 excluded; 69 of 78 pages captured; live scans for
10 of 11 "allowed" airlines (Qantas left, in the last region).

---

## 2026-11-11 - Middle East/Oceania batch (9 pages) + Qantas live scan; capturing finished

Opened with `open_batch.py "Middle East/Oceania"` (9 tabs); all 9 saved at 23:15:53-23:15:57 local
(14:15 UTC).

**Qantas live scan first** (last "allowed" airline): `scan_live.py qantas`, run 20261111T141945Z,
started 14:19:45 UTC (~4 min after capture). All 3 pages ok (HTTP 200, final URL = captured URL,
29-34 rules passed): home 1 rule / 2 elements, check-in 1 / 1, assistance 1 / 1, all
`label-content-name-mismatch`.

**Registered 9 pages**:
- Emirates home: **location redirect** to the India version `/in/english/`. Emirates assistance: same
  page as suggested, but the URL gained `?section=mobility+assistance` (a section of the hub page).
  Check-in as suggested (UAE/English).
- Qatar Airways: all 3 as suggested (home is Qatar/English `/en-qa/homepage.html`).
- Qantas: bare domain -> `/en-us` (US version). The headless access test from India on the same
  day was sent to `/en-in`, so the human browser and the headless browser landed on different
  versions. Check-in and assistance are the US-market (en-us) versions as suggested.
- No page went to the homepage.

**Capturing is finished.** Completeness check over all 90 page slots (airlines.csv vs
data/captures vs log.csv): 78 captured (exactly 78 files, each with a log row whose URL equals
the airlines.csv URL) + 7 MISSING + 2 SAME_AS_HOME + 3 excluded (Alaska) = 90; all 29 non-excluded
airlines `url_verified = yes`; no problems found. Checklist: the 10 unticked boxes are exactly the
7 MISSING pages and Alaska's 3 pages.

**Live scans done for all 11 "allowed" airlines** (5 runs, each within ~15 min of the captures).
Pages without a usable live scan: ANA check-in (connection cut), Ryanair assistance (403),
Finnair home (live scan saw the country-selection page). spicejet/checkin is SAME_AS_HOME.

**Homepages captured as their India version** (location redirects): ANA, Singapore Airlines,
Cathay Pacific, KLM (+ assistance), Lufthansa, Turkish, American (americanairlines.in), Air Canada,
Emirates. Delta went to Asia-Pacific (`/apac/en`). This must be stated in the method section:
the homepages reflect what a visitor from India sees.

**Next (Step 4)**: scan the 78 saved copies offline with `scan_captures.py`, then
`compare_live_vs_capture.py` for the 11 allowed airlines.

---

## 2026-11-11 - Step 4: scan all saved copies, live vs copy, analysis

**1. Offline scan of the saved copies**: `scan_captures.py`, run 20261111T142233Z (14:22 UTC),
78 files (only files directly in data/captures/; `_duplicates/` and SAME_AS_HOME pages skipped).
All 78 ok, every iframe injected, every capture has its UTC time from log.csv.
- One warning checked: `american_checkin` was flagged "almost no visible text", but the screenshot shows
  the full page and axe passed 28 rules. The text check (Playwright `inner_text`) misses
  content inside web components (shadow DOM), which axe-core does scan. It is a false alarm in the
  warning only; results are not affected.
- 11 pages have 0 violations; the pages with the fewest *passed* rules still passed 15-22, so none
  is empty.

**2. Live vs saved copy** (`compare_live_vs_capture.py`): 25 page pairs from the 11 allowed airlines
(no pair for ANA check-in, Ryanair assistance - no usable live scan - and Finnair home - live URL
differs, skipped by the new URL check). Live and copy were 2-17 min apart.
- 16 of 25 pages (64%) failed exactly the same rules; mean rule overlap (Jaccard) 0.77, median 1.0.
- Total failing elements: 201 live vs 197 in the copies, so the totals are very close.
- Main differences: **color-contrast failed only live on all 3 JetBlue pages**. Contrast depends on
  rendering (fonts, background images), which a static copy can change. SpiceJet home: the copy had
  3 extra rules and 33 vs 14 elements; the live scan ran while a loading overlay still covered the
  page (seen in Step 3). Qantas check-in: 3 extra rules in the copy. Air India Express home:
  same 7 rules, but 53 live vs 27 elements in the copy.
- Conclusion for the paper: saved copies reproduce the live rule set exactly for about two-thirds
  of pages and the element totals closely; differences are page-specific (rendering-dependent
  contrast, loading state at scan time), not a systematic bias in one direction.

**3. `src/analyze.py`** (pandas 3.1.1, matplotlib 3.11.2, pinned in requirements.txt):
- `violations_all.csv` (768 rows, one per failing element: rule, impact, WCAG level and criterion,
  selector, in_iframe, HTML snippet + length; for Objectives 2-3), `pages_summary.csv`,
  `summary_per_airline.csv` (all 30 airlines; Alaska marked excluded).
  Checked: totals agree per element / page / airline / impact (768 each).
- 6 charts in `data/results/charts/`, each with a CSV of exactly the numbers shown (the "table view"):
  top-10 rules (by number of pages, not elements, so a few pages with hundreds of contrast failures
  do not dominate), elements per page by airline / region / page type (averages, because airlines
  have 1-3 scanned pages; medians also given), elements by impact, and the automated-access share.
- Charts follow the project's chart guidance: one color for single-series bars, a palette checked with
  the palette validator for the 4-part access bar (passes; low-contrast aqua/yellow are covered by
  labels inside the blocks + the CSV), solid hairline grid, values at bar ends. I looked at every
  PNG; fixed the access bar's legend order (it did not follow the block order) and bar height.
- Checked that the top rule `label-content-name-mismatch` is a normal WCAG 2.1 A rule (SC 2.5.3) in
  axe-core 4.14, not an experimental one. No experimental or best-practice rules appear in the results.

**Key results** (details in `data/results/summary.md`): 67 of 78 pages (86%) fail at least one rule;
768 failing elements, mean 9.8 / median 4 per page; 27 different rules. Top rules by pages:
label-content-name-mismatch 46, color-contrast 22, link-name 15, image-alt 13, nested-interactive 12.
Impact: 19% critical, 80% serious. Most elements per page: Peach 43.5, Cathay 41, SpiceJet 33; fewest:
JetBlue 0, Finnair 0.3, JAL 1.3. By region: India 20.9, Japan/Asia 19.4, Europe 6.6,
Middle East/Oceania 6, North America 2.6 (small groups, not statistically tested).

**Size note**: the 78 capture-scan screenshots are 98 MB in total (largest 6.6 MB), committed like
the earlier screenshots.

**Still open for Objective 1**: the second checker (Pa11y or IBM Equal Access).

**SingleFile adds attributes**: saved copies contain `data-sf-nesting-track-id="1.3.1.5.1"`-style
attributes that SingleFile adds while saving (they are not on the live sites). They do not affect
axe-core rules, but 9 of the 768 HTML snippets in violations_all.csv include them. Strip `data-sf-*`
attributes before giving snippets to an LLM in Objective 2, and before computing snippet-length
features. (These attributes also looked like IP addresses to the privacy check; a stricter check
found no real IP addresses, and the Step 2 IP is not in any committed file.)

---

## 2026-11-11 - Objective 1 finished: experimental-rule check + second checker (Pa11y)

**1. Experimental rules**: asked the installed axe-core itself (`axe.getRules()`): axe-core 4.14.0 has
105 rules, 6 tagged experimental (css-orientation-lock, focus-order-semantics, hidden-content,
p-as-heading, table-fake-caption, td-has-header). **None appears in our results** (axe leaves
experimental rules out unless asked for). `label-content-name-mismatch` is a normal WCAG 2.1 A
rule (SC 2.5.3). So, as instructed, no `is_experimental` column was added. `analyze.py` now checks the
tags on every run: if an experimental rule ever appears it adds the column and reports the numbers
with and without; otherwise summary.md says none were found.

**2. Pa11y** (`src/scan_pa11y.js`, Node): Pa11y 10.0.0 with the HTML_CodeSniffer 2.6.0 runner, standard
WCAG2AA, errors only (warnings/notices = "check by hand"). Same 78 files (taken from the axe
capture-scan run 20261111T142233Z), same offline setup (file served from disk under the fake address,
all other requests blocked, page scripts off via CSP), same viewport. Puppeteer was installed WITHOUT its
own Chrome download and uses **Playwright's Chromium 158.0.8127.18**, the same browser as axe-core.
- Checked first: Pa11y injects HTML_CodeSniffer with `page.evaluate` (not blocked by our CSP), only
  intercepts requests itself if given headers/method/postData (we give none), and does not close a page
  it was given.
- Offline test on a hand-made page: page script blocked (CSP message in the console), internet
  image blocked, both planted errors found (H37 missing alt = 1.1.1, H91 empty link = 4.1.2).
- The very first test hung once ("Navigation timeout", 120 s); a debug run and a rerun of the identical
  test worked in 3 s. Cause not proven (probably the first start of this browser with Puppeteer). The
  scanner now retries a page once after a timeout (local files only, so harmless); in the real run
  no retry was needed.
- Run 20261111T144723Z: 78 of 78 ok, 1,576 errors, every one with a WCAG criterion in its code.

**3. Comparison** (`src/compare_checkers.py`): by WCAG success criterion per page (the tools use different
rule names and selector styles, so element-by-element matching is not reliable).
- Pages with at least one failure: axe-core 67, Pa11y 78.
- Of 370 (page, criterion) failures: **78 (21%) found by both**, 89 only axe-core, 203 only Pa11y.
  Per-page Jaccard mean 0.18; no page with identical sets.
- On the 5 criteria BOTH tools reported at least once (4.1.2, 1.3.1, 1.1.1, 1.4.3, 3.1.1): 44% found by both.
- Why they differ (checked):
  - same problem, different criterion: missing iframe title = 2.4.1 in Pa11y (H64.1, 161 errors on 58
    pages) but 4.1.2 in axe (frame-title); axe link-name counts for 2.4.4 AND 4.1.2;
  - criteria only one tool tests: 4.1.1 duplicate ids (Pa11y F77, 198 errors; axe-core 4.14 has its
    duplicate-id rules disabled by default and 4.1.1 was removed in WCAG 2.2); 3.2.2 form without submit
    button (Pa11y H32.2); obsolete `<font>` (Pa11y H49.Font, 1.3.1); 2.5.3, 1.4.4, 1.4.1 only axe-core;
  - hidden elements: Pa11y H37 (missing alt) 171 vs axe image-alt 41. Checked on the 6 pages with the
    biggest gap: **67 of 72** Pa11y-flagged images are hidden or zero-size (e.g. tracking pixels), which
    axe-core skips on purpose. On JAL's 3 pages all 48 are hidden.
- Chart `charts/checker_agreement_by_criterion.png` (stacked bar per criterion, 3 validated palette
  slots, legend + CSV). Looked at it: the first version's legend collided with the subtitle, so it was moved below.

**For the paper**: the low overlap is mostly due to different test design, not tool errors. Report both
tools, the criterion mapping, and the hidden-element difference. Using two checkers widens coverage.

---

## 2026-11-11/12 - Step 5 pilot prepared (LLM not run yet)

**Order**: Objective 1 (Pa11y) was still running when the Step 5 request came, and its output feeds
Step 5, so it was finished and committed first.

**`src/repair.py`** (commands `select`, `run`, `report`):
- `select`: top 10 rules by pages (same ranking as the analysis), 4 elements each, greedy choice that
  prefers airlines used least so far -> **40 elements, 22 airlines** (max 4 from one airline; IndiGo).
  21 home, 16 assistance, only 3 check-in pages (check-in pages have fewer failures of these rules).
  16 critical, 24 serious. Skipped: elements in iframes/shadow DOM and elements whose HTML as sent is
  over 3,000 characters. Exact selectors from the raw capture-scan JSON. No experimental rules (none exist
  in the results).
- `run` per element: open the saved copy offline, find the element, run axe ("before"); send the prompt;
  replace the element in a COPY and save it to `data/repaired/` (git-ignored, like captures); re-scan the
  saved copy ("after"). Verdicts: fixed / fixed_but_new_issue / not_fixed / invalid_output / llm_error.
  The repaired element is marked `data-repair-id` so its violations can be found again even if its selector
  changes (data attributes do not affect axe rules). Results saved after every element.
- Saved per element (rule 5): exact prompt, system prompt + template, model name + digest/version,
  temperature 0 (+ seed 42 for Ollama), raw LLM output, cleaned output, before/after results.
- `report`: simple before/after HTML table.

**Prompt hygiene**:
- SingleFile's `data-sf-*` attributes are removed from the HTML that is sent.
- SingleFile embeds images as long base64 `data:` URIs (one test image was several thousand
  characters). They are replaced by placeholders (`data:removed-1`) before sending and restored before
  the fix is applied, so the LLM never has to copy them (that test image went from thousands of
  characters to 41). Round trip tested.

**Tested without any LLM**:
- provider `echo` (returns the HTML unchanged): every element "not_fixed", as expected;
- hand-written answers on one image-alt element: correct alt -> "fixed"; two elements ->
  "invalid_output"; wrapping the image in a link -> "fixed_but_new_issue" (the re-scan caught a
  new `nested-interactive` on the page, because the image sits inside a button).
- Test copies were deleted from data/repaired/ afterwards; the report was rendered and checked.

**LLM choice (recommended, waiting for confirmation)**: local **Ollama** with **qwen2.5-coder:7b**: free, no
account or rate limits, nothing leaves the computer, exact model digest can be recorded. Hardware:
16 GB RAM, Ryzen 7 6800H, AMD RX 6650M; if Ollama cannot use the AMD GPU it runs on the CPU (slower,
fine for 40 short snippets). Option B: any free API with an OpenAI-compatible endpoint via `.env`.
`.env.example` documents both; `.env` stays git-ignored.

---

## 2026-11-11/12 - Step 5 pilot run: 40 LLM repairs with qwen2.5-coder:7b (Ollama)

**Setup** (confirmed by me): Ollama 0.40.16, model `qwen2.5-coder:7b` (7.6B parameters, Q4_K_M,
digest dae161e27b0e...), local; temperature 0, seed 42. `.env` is git-ignored.

**5-element trial** (R01, R05, R09, R13, R17: one per rule; `repairs_pilot_trial.json`, kept unchanged):
3 fixed, 1 not fixed, 1 fixed-but-new-issue. 2.8-8.9 s per answer. Reading the outputs showed:
- **R17 was a pipeline artifact, not an LLM result**: the model returned the HTML unchanged, yet the
  result changed. The element is a web component (`<adc-content-switch>`) with a shadow DOM, which is
  lost when the element is re-created from its HTML text. Fixes:
  (1) `select` now skips elements that are or contain shadow-DOM hosts (selection redone: 40 elements,
  21 airlines; 30 of the old 40 unchanged, R17 replaced);
  (2) every repair now starts with a **CONTROL**: put the unchanged HTML back, save, re-scan. If the
  result changes, the verdict is `pipeline_artifact` and the LLM is not asked. Tested: R17 -> artifact,
  R01 -> control ok.
- R13 got `alt=""` (passes by hiding the image) -> new "hides content" flag.

**Full run** (`repairs_pilot.json`, 16:44 UTC, ~13 min; LLM time 3.2-40.1 s, median 8.8 s, total 7 min):
- Before-check: the rule really failed on the element in 40 of 40. Controls: 0 artifacts.
- **24 fixed, 16 not fixed**, 0 invalid output, 0 new violations, 0 code fences to clean.
- By rule: color-contrast 4/4, link-name 4/4, image-alt 4/4, button-name 4/4, aria-prohibited-attr 3/4,
  aria-allowed-attr 3/4, list 2/4, label-content-name-mismatch 0/4, nested-interactive 0/4,
  aria-required-children 0/4. The 0/4 rules need restructuring, not one attribute.
- 6 times the model returned the HTML unchanged (R01, R02, R20, R27, R28, R40).

**"Fixed" by axe-core is not the same as a correct fix.** I read all 24 diffs, then wrote automatic review
flags (`quality_flags` in repair.py) that reproduce that reading exactly:
- placeholder text: R13, R14 got `alt="Image description"` (meaningless to a screen-reader user);
- hides content: R15, R16 got `alt=""` (right only if the image is decorative; unknown);
- removes ARIA: R21 (role="group" removed), R37-R39 (aria-expanded / aria-selected deleted; R38 may
  really need role="tab" instead);
- changes role: R34-R36 added role="button" (keyboard behaviour not checked by axe).
- => **11 of 24 "fixed" need a human check, 13 look plausible** (contrast colors, link/button names
  such as "Cathay Pacific Axisbank Offer", "Close", "Swap", list restructuring with text unchanged).
  Even the plausible ones use wording the model guessed (it never sees the page or images).

**Reproducibility**: R01, R05, R09, R13 were in both the trial and the full run with the identical prompt.
R01, R05, R09: identical outputs. **R13 differed** (trial `alt=""`, full run `alt="Image description"`),
so temperature 0 + seed does not make Ollama fully deterministic. All raw outputs are saved; for
Objective 3, consider repeating each prompt and recording the variation.

**Files**: `repairs_pilot.json` (everything: prompts, model digest, raw/cleaned output, before/control/after
scans), `repairs_pilot_summary.csv` (one row per repair: verdict + review flags; start of Objective 3
labels), `repairs_pilot_report.html` (before/after table, flags shown), trial JSON + report.
Repaired and control copies are in `data/repaired/` (80 files, git-ignored).

## 2026-11-11/12 - Step 5 full run: 587 elements x 3 local LLMs (Objective 2 finished)

**Selection** (`src/repair_full.py select`): from the 768 failing elements, 601 kept (F0001-F0601,
28 airlines, 62 pages). Left out (`repairs_full_exclusions.csv`): 14 inside an iframe or shadow DOM,
144 duplicates (same airline, rule and identical HTML; the copies are listed so results can be
counted per page later), 3 that contain a shadow-DOM host, 5 too large for the model's context,
1 document element (`<html>`). **Controls** (`prepare`): 587 ok; F0380-F0393 (all IndiGo home) changed
when the unchanged HTML was put back -> excluded, as in the pilot. So each model got 587 elements.

**Settings**: same system prompt and prompt template as the pilot, temperature 0, seed 42, plus
`num_ctx` 8192 (pilot used Ollama's default 4096; tested: 10 of 10 answers identical with both).
Models (Ollama 0.40.16, all local): qwen2.5-coder:7b (dae161e27b0e), llama3.1:8b (46e0c10c039e,
8.0B Q4_K_M), gemma2:9b (ff02c3702f32, 9.2B Q4_0; partly on the CPU, so slowest: median 10.1 s per
answer vs 5.0 s qwen, 6.7 s llama).

**What went wrong on the way (and what I changed)**:
- The timing test stopped at gemma 7/10 when the session ended; I skipped the rest.
- My laptop shut down (probably overheating) at qwen 481/587. The log was intact (498 complete
  lines). I added `run-all`: models one after the other, a **5 s cool-down pause** between elements,
  an automatic **commit + push every 100 elements** and when a model finishes, every log line forced
  to disk (fsync), and a half-written last line (sudden power loss) is moved to
  `repairs_full_log_broken.txt` and that element redone. Resumed 2026-11-12 06:23 UTC; finished
  14:43 UTC with no further problems (14 progress/final commits, all pushed).
- Rounding bug found when checking the chart: qwen 361/587 = 61.499% was shown as 62% (label made from
  the already-rounded 0.615). The label now uses the exact counts -> 61%, same as summary.md.

**Checks on the raw log**: 1,761 records, 587 per model, no duplicates, no llm_error, every answer
ended normally (`done_reason = stop`, nothing cut off). The 20 invalid outputs are real model mistakes:
the model returned 2 or 3 elements instead of one (e.g. it added a new `<label>` next to the input),
which the pipeline correctly refuses to apply.

**Results** (fixed = rule no longer fails on the element and no new violation, per axe-core):

| model | fixed | not fixed | fixed + new issue | invalid | unchanged answer | fixed needing human check |
|---|---|---|---|---|---|---|
| qwen2.5-coder:7b | 361 (61%) | 212 | 13 | 1 | 67 | 55 (15%) |
| llama3.1:8b | 350 (60%) | 213 | 20 | 4 | 20 | 45 (13%) |
| gemma2:9b | 310 (53%) | 252 | 10 | 15 | 113 | 43 (14%) |

- Per element: 223 fixed by all 3 models, 132 by 2, 88 by 1, **144 by none** (443 of 587 = 75% fixed
  by at least one model).
- By rule: link-name and image-alt 100% for all 3; color-contrast 68-79%; very hard:
  nested-interactive (0-10%), aria-required-parent (0-32%), aria-required-children (7-21%) - these need
  the structure changed, not one attribute. Large model differences: label-content-name-mismatch
  (qwen 29%, llama 55%, gemma 3%), listitem (qwen 96%, others 46%).
- gemma most often returned the HTML unchanged (113 times) - a big part of its lower fix rate.
- New issues introduced by the 43 "fixed but new issue" repairs (each rule counted once per repair):
  aria-required-children 21, link-in-text-block 10, aria-allowed-attr 8, color-contrast 3,
  aria-valid-attr-value 3. (A first quick count said 21 / 6 for link-in-text-block / color-contrast:
  it counted a rule twice when it was new both on the element and on the page. Corrected.)

**Honest caveats**: "fixed" only means axe-core no longer reports it. The review flags show 13-15% of
the fixed ones need a person to judge them, and even "plausible" ones use guessed wording. Temperature 0
+ seed is not fully deterministic in Ollama (pilot R13). These 1,761 attempts are the input for
Objective 3 (works/fails labels and the failure predictor); 500+ was the goal.

## 2026-11-12 - Objective 2 finished: 3-model comparison in summary.md

Re-ran `src/repair_full.py report` (final `repairs_full.json`, `repairs_full_summary.csv`, 3 charts) and
`src/analyze.py`. The LLM section of `data/results/summary.md` now compares the 3 models side by side:
an overall table (fixed, not fixed, fixed + new issue, invalid, unchanged answer, human check), how many
elements 3/2/1/0 models fixed, a per-rule table (13 rules with at least 10 attempts per model), which
new issues each model introduced, why its invalid outputs were refused, and which review flags fired.
Notable differences: llama is best on label-content-name-mismatch (55% vs 29% qwen, 3% gemma); qwen is
best on listitem (96% vs 46%) and aria-required-parent (32% vs 0%); gemma is best on color-contrast
(79%) but returns the HTML unchanged most often (113 times). Only qwen used placeholder text (10
times); llama most often hid content (25). Objective 2 is done; next is Step 6 (works/fails labels).

## 2026-11-13 - Presentation demo (`src/demo.py`, `docs/demo_steps.md`) + a capture artifact found

**Demo**: `src/demo.py <saved page> [--rule R]` scans one saved page offline with axe-core, lists
the problems by type in plain words, picks one element (an easy-to-explain rule, shortest HTML,
same exclusions as the full run, with the same CONTROL check), asks qwen2.5-coder:7b with the exact
prompt and settings of the full run (temp 0, seed 42, num_ctx 8192), applies the fix to a copy,
re-scans and prints ACCEPTED / NOT FIXED / FIXED BUT NEW PROBLEM / INVALID plus the review flags.
A record of each run (prompt, model digest, answer, result) goes to `data/repaired/demo/`
(git-ignored). Tested: Qatar Airways assistance (image-alt -> `alt="Open icon"`, accepted, no flags,
8.5 s), Air India home link-name (accepted) and label-content-name-mismatch (model only changed
whitespace -> not fixed; same answer in two runs). `docs/demo_steps.md` = steps + what to say.

**Finding while testing (data quality, NOT yet corrected in the results)**: the first demo element
on Air India home was a 16 px link with `z-index:2147483647; position:absolute; margin:8px 0 0 8px`
pointing straight at a video file, with a 16 px icon image inside. The same code sits next to every
video on **7 saved pages of 4 airlines** (Air India home/checkin/assistance, IndiGo home/checkin,
Ryanair home, Turkish assistance). Evidence that it was **inserted while saving** (by SingleFile or
another browser extension), not by the airlines: identical code on 4 unrelated websites; the
**Ryanair live scan has no image-alt failure**, the Ryanair capture does (only this icon).
Impact (checked by opening the 7 pages and testing every failing element):
- audit: **14 of 768 failing elements** (1.8%): 7 image-alt + 7 link-name. Every affected page
  also has other failures, so "67 of 78 pages fail" should not change.
- full repair run: **9 of 587 elements** (F0049, F0051, F0056, F0376, F0379, F0482, F0490, F0577,
  F0585) = 27 of 1,761 attempts, all "fixed" by all 3 models. Without them: qwen 352/578 (61%),
  llama 341/578 (59%), gemma 301/578 (52%).
- Pa11y: 7 issues whose HTML contains `2147483647` (rough count: other elements can use that
  z-index too, e.g. a chat widget; to be checked element by element like the axe count).
The demo labels them ("added while saving the page, not the airline's") and never repairs them.
`data/raw/` stays untouched (rule 6); correcting `analyze.py`, `compare_checkers.py` and
`repair_full.py report` (mark these elements as `capture_artifact` and leave them out of the
counts) is the next decision.

## 2026-11-13 - Capture artifact corrected in all results

**Shared rule** (`src/capture_artifacts.py`): an element is a `capture_artifact` if it or an ancestor
has an inline style with `z-index:2147483647` AND `position:absolute` AND `margin:8px 0px 0px <N>px`
(spacing / `!important` ignored). I first used `margin:8px 0px 0px 8px` exactly, as asked, but IndiGo's
homepage has a SECOND inserted link (next to its second video) with `margin:8px 0px 0px -70px` and
otherwise identical code, so only the left margin may vary. `build` opens the 46 saved pages that
mention 2147483647 at all (offline, read only) and checks every axe finding by its target and every
Pa11y error by its selector -> `data/results/capture_artifacts.csv` (also lists what was NOT marked).
Pa11y selectors that are not valid CSS (22 duplicate-id findings like `#Rectangle 29`) fall back to
the same test on Pa11y's HTML snippet; none matched.

**Marked**: axe 16 (image-alt 8, link-name 8) and Pa11y 8, on 7 pages of 4 airlines. My first count
(notes above) was 14 / about 7; the second IndiGo link adds 2 axe elements and 1 Pa11y error.
**Not marked (correct)**: Akasa Air's own orange sidebar button (z-index 2147483647 but `margin:0px`,
no `position:absolute`; 4 axe findings) and a duplicate-id finding on an IndiGo video container that
only contains the inserted link (1 Pa11y).

**Used in** analyze.py, compare_checkers.py, repair_full.py report (and demo.py). The rows stay in
`violations_all.csv`, `repairs_full_summary.csv`, `repairs_full.json` with `capture_artifact=True`;
`pages_summary.csv` has `capture_artifacts_removed`, `checker_comparison_pages.csv` has
`axe_capture_artifacts` / `pa11y_capture_artifacts`. Every count, percentage and chart leaves them out.
`data/raw/` and `data/captures/` untouched. Live-vs-copy comparison deliberately NOT changed: it
measures how much the copy as saved differs from the live page, and this artifact is such a difference.

**Old -> new**: failing elements 768 -> 752; pages failing 67 -> 67 (86%; every affected page has
other failures); link-name 15 pages / 45 elements -> 12 / 37; image-alt 13 / 41 -> 9 / 33 (drops out of
the top 5, `list` 11 / 27 comes in); Pa11y errors 1,576 -> 1,568; (page, criterion) pairs found by both
tools 78 of 370 (21%) -> 71 of 367 (19%), on the 5 common criteria 44% -> 40% (both tools had flagged
the inserted icon under 1.1.1). Repairs: 587 -> 578 elements per model; qwen 361 (61.5%) -> 352 (60.9%),
llama 350 (59.6%) -> 341 (59.0%), gemma 310 (52.8%) -> 301 (52.1%); all 27 removed attempts had been
"fixed". IndiGo home's 2 extra axe elements were never in the repair run (IndiGo home controls failed).

## 2026-12-17 - Step 6: do the accepted fixes really work? (`src/label_repairs.py`)

**Why**: axe-core "fixed" only means its rule no longer fails; `alt="Image description"` passes. Objective 3 needs a
works/fails label for every fix. **What**: every attempt with verdict `fixed` or `fixed_but_new_issue` (1,037; capture
artifacts left out) is checked again by comparing the CONTROL copy (unchanged element, Step 5) with the REPAIRED copy,
offline as always (page scripts off, network blocked, same `open_offline`). Four independent checks:
1. Chromium's accessibility tree (CDP `Accessibility.getPartialAXTree` / `queryAXTree`): name, role, hidden, named content inside;
2. keyboard: focusable elements in the element (tabIndex >= 0, visible); new interactive role on something not focusable;
3. HTML_CodeSniffer 2.6.0 (Pa11y's engine, `node_modules/@pa11y/html_codesniffer`), WCAG2AA errors, run on the element;
4. screenshot of the element before/after (JPEG crops in `data/labels/shots/`, git-ignored): share of changed pixels, size change.
Any problem = **fails** (reasons saved). Thresholds and exceptions are in the script header (e.g. contrast fixes may change
colour; aria-hidden-focus / nested-interactive may remove a keyboard stop; hiding an image <= 48x48 px is treated as decorative).
Tested on 14 attempts first (sensible: `alt="Image description"` -> meaningless name, list fix that deleted links -> control
removed, video replaced by text -> visible text changed). Full run on the PC: 1,037 attempts in about 50 min, 0 errors.

**Result**: 788 works, **249 fails (24%)**. Per model (works / rule fixed per axe-core): qwen 283/365 (78%), llama 269/361 (75%),
gemma 236/311 (76%); of ALL 578 attempts per model only 49% / 47% / 41% give a fix that really works. Reasons: looks different 97,
visible text changed 89, new axe issue 43, control removed 27, content hidden 26, role not keyboard-reachable 12, element
disappeared 12, meaningless name 12, second checker same criterion 11 / new error 6, keyboard access lost 6. Big gaps per rule:
link-name 48% works (axe-core: 100%), image-alt 58%, button-name 45%, listitem 4% (wrapping each <li> in its own <ul> adds
bullets/indents), aria-required-parent 25% (the role is removed instead of adding the parent); color-contrast 95%.
Outputs: `labels_log.jsonl` (raw, resumable), `labels_auto.csv`, `labels_summary.md`, `charts/labels_works_per_model.png`.
These are AUTOMATIC labels: a human check of 150 (`sample` -> `data/labels/human_check.html`, `agreement`) measures how good they are.

## 2026-12-17 - Step 7: failure predictor (`src/predict_failures.py`) and dashboard (`dashboard/`)

**Target**: all 1,734 attempts; works = rule fixed per axe-core AND passed every Step 6 check; else fails (55%).
**Features**: A = before asking the LLM (rule, impact, page type, region, LLM, WCAG principle, root tag, HTML length, nesting
depth, attributes, ARIA, role, tabindex, interactive tags, text length, images, SVG, data URIs, copies, prompt tokens);
B = A + the answer (answer tokens, length ratio, unchanged, attributes added/removed, Step 5 review flags).
**Evaluation**: 5-fold GroupKFold by airline (28 airlines; no airline in train and test), metrics for class "fails".
**Result**: set A best XGBoost ROC-AUC 0.76 (baseline "fail rate of the rule" 0.71); set B XGBoost ROC-AUC 0.83, F1 0.79;
set C = only the 1,037 fixes axe-core accepted: XGBoost ROC-AUC 0.87 for the 24% hidden failures. Ordering accepted fixes by risk,
a reviewer finds 50% of the hidden failures after 14% of the fixes and 80% after 33%. Caveat (honest): sets B/C contain the
Step 5 flags, which overlap with some Step 6 checks; without them set B still reaches 0.80. Top SHAP features: attributes_added
(small, additive fixes are safer), answer_length_ratio, flag_text_changed, answer_tokens, answer_unchanged.
Outputs: `predictor_metrics.csv`, `predictor_summary.md`, `predictor_predictions.csv` (out-of-fold risk), `predictor_model.json`
+ `predictor_features.json` (XGBoost, set B, all data), 3 charts. Packages pinned in `requirements.txt`.
**Dashboard**: FastAPI (`dashboard/app.py`, read-only over `data/results/`) + React 18 page without a build step
(`dashboard/static/`, React/htm vendored so it works offline). Tabs: Overview, Airlines, AI fixes (filter, sort by risk,
before/after detail with screenshots), Predictor (metrics, charts, "try it" form scoring a new fix with the saved model).
Run: `python -m uvicorn dashboard.app:app --port 8000`, open http://127.0.0.1:8000.
