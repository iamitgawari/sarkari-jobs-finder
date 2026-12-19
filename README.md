# Sarkari jobs finder

Open government jobs across India in Hindi or English: central, state, district, city and gram panchayat posts. Each listing shows who can apply, the age limit, the fee and the last date, and links to its official notice.

- Filter by level (central, state, district, city, gram panchayat), state or union territory, type of job and your education, or search by post, department, district or city.
- Closed jobs hide on their own after the last date (India time).
- Each job can be shared on WhatsApp.
- Works on any phone, and offline after the first visit. Can be added to the home screen like an app.

This is an independent helper, not a government website. Always read the official notice before applying.

## How listings stay current

The site shows two lists:

- **Checked jobs** (`jobs.json`): open vacancies with who can apply, age, fee and last date, each linked to its official notice. A person adds these after reading the notice.
- **Latest official notices** (`notices.json`): every new recruitment notice found on an official page in the last 45 days, added automatically each day with its title, link, source and the date it was first seen. Results, admit cards, answer keys and tenders are left out.

A GitHub Action (`.github/workflows/daily-check.yml`) runs every morning at 06:00 India time:

1. `scripts/check_sources.py` reads every page in `scripts/sources.json` (195 official pages across all 36 states and union territories: central commissions, defence and paramilitary forces, railways, banks, PSUs, every state's public service commission and staff selection board, police recruitment boards, health missions, high courts, panchayat raj departments, union territory administrations and big city corporations) plus every district and district court site found by the weekly search.
2. New recruitment notices go onto the notices list. The full report is saved as `state/last_report.md`, and a shortened copy is posted to one GitHub issue labelled `listings-review`, with pages that couldn't be read. Some government sites block automated visits or visits from outside India, and some addresses may need fixing after the first run.
3. Listings whose last date passed more than a week ago are removed from `jobs.json`, and open listings whose notice link no longer opens are flagged.
4. `coverage.json` records how many pages were watched and how many opened, which the site shows in its footer.

On Sundays, on a manual run and on the very first run, `scripts/find_district_sites.py` also searches for the official website of each of the 727 districts in `scripts/districts.json` (and each district court's site), trying the usual government address patterns. Most district sites list recruitment at `/notice_category/recruitment/`, and zilla parishad, gram panchayat and anganwadi posts usually appear there. Each run spends up to 45 minutes and the next one carries on.

### Adding a job

Add an entry to `jobs` in `jobs.json`:

| Field | Meaning |
|---|---|
| `id` | Short unique name |
| `level` | `central`, `state`, `district`, `city` or `panchayat` |
| `state` | State or union territory name as written in the site's list, or `All India` |
| `type` | `exam`, `police`, `defence`, `railway`, `bank`, `psu`, `education`, `health`, `court`, `local`, `revenue`, `anganwadi`, `apprentice` or `other` |
| `places` | District or city names, for search |
| `edu` | Lowest education asked: 0 below 10th, 1 10th, 2 12th, 3 ITI or diploma, 4 graduate, 5 postgraduate or professional |
| `posts` | Number of vacancies |
| `opens`, `last` | Dates as `2027-01-10` or `2027-01-10T18:00+05:30` |
| `en`, `hi` | `org`, `title`, `edu`, `age`, `fee` text in English and Hindi |
| `notice`, `apply` | Official https links only |
| `checked`, `src` | Date checked, and `official` if read in the notice itself, else `secondary` |

### Adding a page to watch

Add `{"id", "level", "state", "name", "url"}` to `scripts/sources.json`. For a district the weekly search missed, add its name to `scripts/districts.json` or add its recruitment page to `sources.json` directly.
