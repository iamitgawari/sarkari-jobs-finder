# Sarkari jobs finder

Open government jobs across India in Hindi or English: central, state, district, city and gram panchayat posts. Each listing shows who can apply, the age limit, the fee and the last date, and links to its official notice.

- Filter by level (central, state, district, city, gram panchayat), state or union territory, type of job and your education, or search by post, department, district or city.
- Closed jobs hide on their own after the last date (India time).
- Each job can be shared on WhatsApp.
- Works on any phone, and offline after the first visit. Can be added to the home screen like an app.

This is an independent helper, not a government website. Always read the official notice before applying.

## How listings stay current

Listings live in `jobs.json`. Every morning a GitHub Action (`.github/workflows/daily-check.yml`) runs `scripts/check_sources.py`, which:

1. Reads each official recruitment page in `scripts/sources.json` (85 pages to start: central commissions, defence and police forces, railways, banks, PSUs, every state's public service commission and staff selection boards, some district sites and municipal corporations).
2. Lists notice links that are new since the last run in one GitHub issue labelled `listings-review`.
3. Lists pages it couldn't read. Some government sites block automated visits or visits from outside India, and a few addresses may need fixing after the first run.
4. Removes listings whose last date passed more than a week ago, and flags open listings whose notice link no longer opens.

It never adds a job by itself, because a wrong last date would mislead applicants. Someone reads each new notice and adds it.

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

Add `{"id", "level", "state", "name", "url"}` to `scripts/sources.json`. Most district websites run on the government's S3WaaS platform and list recruitment at `https://<district site>/notice_category/recruitment/`; zilla parishad, gram panchayat and anganwadi posts usually appear there.
