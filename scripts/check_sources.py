#!/usr/bin/env python3
"""Daily check for the Sarkari jobs finder.

1. Reads each official page in scripts/sources.json and lists notice links
   that were not there on the last run (state/seen.json keeps what was seen).
2. Looks at jobs.json: which listings close soon, which have closed, and
   whether each open listing's notice link still opens.
3. Removes listings whose last date passed more than PRUNE_DAYS ago.
4. Writes notices.json: every new recruitment notice link found on an official
   page in the last NOTICE_DAYS days, which the site shows as a separate list
   of official notices (title, link, source, date first seen). Details such as
   the last date are not guessed; people open the notice to read them.
5. Writes coverage.json (how many pages were read) and report.md, and prints
   "changes=yes" to $GITHUB_OUTPUT when the report has something to review.

Checked listings with summaries live in jobs.json and are added by a person,
because a wrong last date would mislead applicants.
Uses only the Python standard library.
"""
import argparse, concurrent.futures as cf, datetime as dt, hashlib, html.parser, json, os, re, sys, urllib.error, urllib.parse, urllib.request

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
UA = "Mozilla/5.0 (compatible; sarkari-jobs-finder-check/1.0)"
PRUNE_DAYS = 7
NOTICE_DAYS = 45
NOTICE_MAX = 6000
SOON_DAYS = 3
WORDS = re.compile(
    r"recruit|advert|advt|vacanc|notification|notice|walk.?in|apprentice|post|bharti|"
    r"exam|engagement|contract|deputation|भरती|भर्ती|जाहिरात|रिक्त|पद|अधिसूचना|विज्ञापन",
    re.I)
SKIP = re.compile(r"^(javascript:|mailto:|tel:|#)", re.I)
# Stricter test for the public list of notices: recruitment words only, and no results or admit cards.
HIRE = re.compile(r"recruit|advertis|advt|vacanc|walk.?in|apprentic|engagement|contractual|on contract|deputation|"
                  r"bharti|bharati|भरती|भर्ती|जाहिरात|रिक्त|नियुक्ति|विज्ञापन|appointment of|posts? of|filling up", re.I)
NOT_HIRE = re.compile(r"result|answer.?key|admit.?card|call.?letter|syllabus|merit.?list|marks|selected|selection.?list|"
                      r"tender|auction|quotation|cancel|response.?sheet|exam.?(date|city|centre|center|schedule)|district.?slip|"
                      r"physical.?(efficiency|standard|test)|\bPET\b|\bPST\b|counsel+ing|document.?verification|"
                      r"documents? to be submitted|fake news|interview schedule|revised (date|schedule)|postpone|rules,? 20|"
                      r"allotment|allocation|seniority|transfer|promotion|retire|pension|"
                      r"list of|eligible|rejected|candidates for|amendment|\bact\b|press release regarding (result|exam)|efficiency test|\bDET\b|\bCBT\b|skill test|typing test|written exam|schedule|correction|corrigendum to (result|list)|"
                      r"hall.?ticket|recommend|recommad|shortlist|absentee|reschedul|rebuttal|posting of|wait.?list|"
                      r"परिणाम|निकाल|प्रवेश पत्र|चयन सूची|गुणवत्ता|आवंटन|स्थानांतरण|पदोन्नति|शारीरिक|टंकण|पात्र|सूची|समुपदेशन|संस्तुति|अपात्र|प्रात्र|निवड यादी|वरीयता|निरस्त|रद्द|नियुक्ति आदेश", re.I)


class Links(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self._href, self._text = [], None, []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._href = dict(attrs).get("href")
            self._text = []

    def handle_data(self, data):
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._href is not None:
            self.out.append((self._href.strip(), " ".join("".join(self._text).split())))
            self._href = None


def fetch(url, timeout=40):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-IN,en;q=0.8,hi;q=0.6"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read(4_000_000)
        charset = r.headers.get_content_charset() or "utf-8"
        return r.status, raw.decode(charset, "replace")


def notice_links(base, page):
    p = Links()
    p.feed(page)
    seen, out = set(), []
    for href, text in p.out:
        if not href or SKIP.match(href):
            continue
        url = urllib.parse.urljoin(base, href)
        if not url.startswith(("http://", "https://")):
            continue
        is_doc = re.search(r"\.(pdf|docx?)(\?|$)", url, re.I)
        if not (is_doc or WORDS.search(text) or WORDS.search(urllib.parse.unquote(url))):
            continue
        key = hashlib.sha1(url.encode()).hexdigest()[:16]
        if key in seen:
            continue
        seen.add(key)
        out.append({"key": key, "url": url, "text": text[:160] or "(no link text)"})
    return out


def opens(url):
    """False only when the server says the notice is gone (404 or 410). Timeouts and refusals,
    common when Indian government sites are read from abroad, are not counted as broken."""
    try:
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status < 400
    except urllib.error.HTTPError as e:
        if e.code in (404, 410):
            try:  # some servers answer HEAD wrongly; confirm with a small GET
                req = urllib.request.Request(url, headers={"User-Agent": UA, "Range": "bytes=0-2047"})
                with urllib.request.urlopen(req, timeout=30) as r:
                    return r.status < 400
            except urllib.error.HTTPError as e2:
                return e2.code not in (404, 410)
            except Exception:
                return True
        return True
    except Exception:
        return True


def parse_when(s):
    if not s:
        return None
    if len(s) == 10:
        s += "T00:00+05:30"
    return dt.datetime.fromisoformat(s)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    ap.add_argument("--no-links", action="store_true", help="skip checking notice links in jobs.json")
    a = ap.parse_args()
    root = a.root
    now = dt.datetime.now(IST)
    sources = json.load(open(os.path.join(root, "scripts", "sources.json"), encoding="utf-8"))["sources"]
    ds_path = os.path.join(root, "state", "district_sites.json")
    if os.path.exists(ds_path):
        # Written weekly by find_district_sites.py: "notice" is the district's recruitment page, "court" the district court's.
        for key, d in json.load(open(ds_path, encoding="utf-8")).get("sites", {}).items():
            slug = re.sub(r"[^a-z0-9]+", "-", key.lower()).strip("-")
            for kind, label in (("notice", "district"), ("court", "district court")):
                if d.get(kind):
                    sources.append({"id": f"{kind}-{slug}", "level": "district", "state": d["state"],
                                    "name": f"{d['district']} {label}", "url": d[kind]})
    state_path = os.path.join(root, "state", "seen.json")
    state = json.load(open(state_path, encoding="utf-8")) if os.path.exists(state_path) else {}
    jobs_path = os.path.join(root, "jobs.json")
    data = json.load(open(jobs_path, encoding="utf-8"))

    new_by_source, failed, empty, first_seen = {}, [], [], []

    def read(s):
        try:
            return s, fetch(s["url"])[1], None
        except Exception as e:
            return s, None, type(e).__name__ + ": " + str(e)[:120]

    with cf.ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(read, sources))
    notices_path = os.path.join(root, "notices.json")
    feed = json.load(open(notices_path, encoding="utf-8")).get("notices", []) if os.path.exists(notices_path) else []
    in_feed = {n["k"] for n in feed}
    today = now.date().isoformat()
    years = (str(now.year), str(now.year + 1))
    opened = 0

    def hiring(l):
        words = l["text"] + " " + urllib.parse.unquote(l["url"])
        return len(l["text"]) >= 12 and bool(HIRE.search(words)) and not NOT_HIRE.search(words)

    # Re-apply the current filter to notices already on the list, so a tighter filter also cleans old entries.
    feed = [n for n in feed if hiring({"text": n["t"], "url": n["u"]})]
    in_feed = {n["k"] for n in feed}

    for s, page, err in results:
        if err:
            failed.append((s, err))
            continue
        opened += 1
        links = notice_links(s["url"], page)
        if not links:
            empty.append(s)
        old = set(state.get(s["id"], []))
        if s["id"] not in state:
            first_seen.append((s, len(links)))  # first time: remember, don't flood the report
            # On a page's first read, only notices that name this year or next go on the public list.
            to_feed = [l for l in links if any(y in l["text"] + l["url"] for y in years)]
        else:
            fresh = [l for l in links if l["key"] not in old]
            if fresh:
                new_by_source[s["id"]] = (s, fresh)
            to_feed = fresh
        for l in to_feed:
            if hiring(l) and l["key"] not in in_feed and l["url"].startswith("https://"):
                in_feed.add(l["key"])
                feed.append({"k": l["key"], "t": l["text"], "u": l["url"], "src": s["name"], "st": s.get("state", ""),
                             "lv": s["level"], "seen": today})
        # Keep the old keys too, so a notice that drops off the page and comes back isn't "new".
        state[s["id"]] = sorted(old | {l["key"] for l in links})[-3000:]

    # Listings: closing soon, closed, prune, broken links
    soon, closed, pruned, broken = [], [], [], []
    keep = []
    for j in data["jobs"]:
        last = parse_when(j["last"])
        if last < now - dt.timedelta(days=PRUNE_DAYS):
            pruned.append(j)
            continue
        keep.append(j)
        if last < now:
            closed.append(j)
        elif (last - now).days < SOON_DAYS:
            soon.append(j)
        elif not a.no_links and j.get("notice") and not opens(j["notice"]):
            broken.append(j)
    if pruned:
        data["jobs"] = keep
        with open(jobs_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")

    cutoff = (now - dt.timedelta(days=NOTICE_DAYS)).date().isoformat()
    # The NOT_HIRE test is applied again here, so notices kept from earlier runs follow the current rules.
    feed = sorted((n for n in feed if n["seen"] >= cutoff and not NOT_HIRE.search(n["t"] + " " + urllib.parse.unquote(n["u"]))),
                  key=lambda n: n["seen"], reverse=True)[:NOTICE_MAX]
    with open(notices_path, "w", encoding="utf-8") as f:
        json.dump({"updated": today, "notices": feed}, f, ensure_ascii=False, indent=0)
        f.write("\n")
    by_level = {}
    for s in sources:
        by_level[s["level"]] = by_level.get(s["level"], 0) + 1
    states_watched = sorted({s.get("state") for s in sources if s.get("state") and s.get("state") != "All India"})
    with open(os.path.join(root, "coverage.json"), "w", encoding="utf-8") as f:
        json.dump({"checked": today, "pages": len(sources), "opened": opened, "by_level": by_level,
                   "states": len(states_watched), "notices": len(feed)}, f, indent=1)
        f.write("\n")
    os.makedirs(os.path.dirname(state_path), exist_ok=True)
    with open(state_path, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=0, sort_keys=True)
        f.write("\n")

    L = [f"# Daily listings check, {now:%d %b %Y}", ""]
    n_new = sum(len(v[1]) for v in new_by_source.values())
    L.append(f"- New notice links to review: **{n_new}**")
    L.append(f"- Pages that couldn't be read: **{len(failed)}** of {len(sources)}")
    L.append(f"- Official notices now on the site's notice list: {len(feed)}")
    L.append(f"- Listings closing within {SOON_DAYS} days: {len(soon)}; closed (hidden on the site): {len(closed)}; removed from jobs.json: {len(pruned)}")
    L.append("")
    if new_by_source:
        L.append("## New notices since the last check")
        L.append("Open each one. If it is a real, open vacancy, add it to `jobs.json` with its official notice link and last date.")
        for sid, (s, fresh) in new_by_source.items():
            L.append(f"\n### {s['name']} ({s.get('state', '')}, {s['level']})")
            for l in fresh[:40]:
                L.append(f"- [{l['text']}]({l['url']})")
            if len(fresh) > 40:
                L.append(f"- …and {len(fresh) - 40} more on {s['url']}")
        L.append("")
    if broken:
        L.append("## Open listings whose notice link didn't open")
        L += [f"- {j['en']['title']} ({j['en']['org']}): {j['notice']}" for j in broken]
        L.append("")
    if failed:
        L.append("## Pages the check couldn't read")
        L.append("Some government sites block automated visits or visits from outside India. These need a look by hand.")
        L += [f"- {s['name']}: {s['url']} ({why})" for s, why in failed]
        L.append("")
    if empty:
        L.append("## Pages that opened but showed no notice links")
        L.append("These pages may build their content with JavaScript, so this check can't see their notices.")
        L += [f"- {s['name']}: {s['url']}" for s in empty]
        L.append("")
    if first_seen:
        L.append("## Pages read for the first time")
        L += [f"- {s['name']}: {n} notice links remembered; new ones will show from the next run" for s, n in first_seen]
        L.append("")
    if pruned:
        L.append("## Removed from jobs.json (closed more than a week ago)")
        L += [f"- {j['en']['title']} ({j['en']['org']})" for j in pruned]
        L.append("")
    report = "\n".join(L) + "\n"
    with open(os.path.join(root, "state", "last_report.md"), "w", encoding="utf-8") as f:
        f.write(report)
    # GitHub issues take at most 65,536 characters, so the issue gets a shortened copy.
    short, size = [], 0
    for line in L:
        if size + len(line) > 55000:
            short.append("\n…the rest is in `state/last_report.md` in the repository.")
            break
        short.append(line)
        size += len(line) + 1
    with open(os.path.join(root, "report.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(short) + "\n")
    print(report)
    changes = bool(new_by_source or broken or soon or first_seen)
    out = os.environ.get("GITHUB_OUTPUT")
    if out:
        with open(out, "a") as f:
            f.write(f"changes={'yes' if changes else 'no'}\n")
            f.write(f"new={n_new}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
