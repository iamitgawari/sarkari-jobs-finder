#!/usr/bin/env python3
"""Weekly search for every district's official website and district court site.

Most district websites run on the government's S3WaaS platform and list
recruitment notices at /notice_category/recruitment/. For each district name in
scripts/districts.json this tries the usual address patterns (name.nic.in,
name.gov.in, name.<state code>.gov.in, name.<state>.gov.in, and name.dcourts.gov.in
for district courts) and keeps the ones that open as a government site.
Found addresses go to state/district_sites.json, which the daily check reads.
Districts already found are not searched again. Uses only the standard library.
"""
import concurrent.futures as cf, datetime as dt, json, os, re, sys, time, urllib.parse, urllib.request

BUDGET_SECONDS = 45 * 60  # stop after this; the next run carries on where this one stopped

UA = "Mozilla/5.0 (compatible; sarkari-jobs-finder-check/1.0)"
CODES = {"Andhra Pradesh": ["ap"], "Arunachal Pradesh": ["arn", "ar"], "Assam": ["as"], "Bihar": ["bih", "br"],
         "Chhattisgarh": ["cg"], "Goa": ["goa"], "Gujarat": ["gujarat", "gj"], "Haryana": ["haryana", "hr"],
         "Himachal Pradesh": ["hp"], "Jammu and Kashmir": ["jk"], "Jharkhand": ["jharkhand", "jh"],
         "Karnataka": ["karnataka", "kar"], "Kerala": ["kerala"], "Madhya Pradesh": ["mp"], "Maharashtra": ["mh"],
         "Manipur": ["mn"], "Meghalaya": ["meghalaya", "ml"], "Mizoram": ["mizoram", "mz"], "Nagaland": ["nagaland", "nl"],
         "Odisha": ["odisha", "od"], "Punjab": ["punjab", "pb"], "Rajasthan": ["rajasthan", "rj"], "Sikkim": ["sikkim", "sk"],
         "Tamil Nadu": ["tn"], "Telangana": ["telangana", "ts"], "Tripura": ["tripura", "tr"], "Uttar Pradesh": ["up"],
         "Uttarakhand": ["uk"], "West Bengal": ["wb"], "Delhi": ["delhi"], "Puducherry": ["py"], "Ladakh": ["ladakh"]}
GOVT = re.compile(r"s3waas|national informatics centre|nic\.in|district administration|government of|official website|"
                  r"district court|ecourts|जिला|ज़िला|जिल्हा", re.I)


def slugs(name):
    base = re.sub(r"\(.*?\)", "", name).lower().replace("&", "and")
    words = re.findall(r"[a-z]+", base)
    out = ["".join(words), "-".join(words)]
    return [s for i, s in enumerate(out) if s and s not in out[:i]]


def candidates(state, name):
    for s in slugs(name):
        yield "notice", f"https://{s}.nic.in/notice_category/recruitment/"
        yield "notice", f"https://{s}.gov.in/notice_category/recruitment/"
        for c in CODES.get(state, []):
            yield "notice", f"https://{s}.{c}.gov.in/notice_category/recruitment/"
    for s in slugs(name)[:1]:
        yield "court", f"https://{s}.dcourts.gov.in/notice-category/recruitments/"
        yield "court", f"https://{s}.dcourts.gov.in/online-recruitment/"


def opens_as_govt(url):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=15) as r:
            final = urllib.parse.urlparse(r.geturl()).hostname or ""
            if r.status != 200 or not (final.endswith(".gov.in") or final.endswith(".nic.in")):
                return False
            return bool(GOVT.search(r.read(300_000).decode("utf-8", "replace")))
    except Exception:
        return False


def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    names = json.load(open(os.path.join(root, "scripts", "districts.json"), encoding="utf-8"))["districts"]
    path = os.path.join(root, "state", "district_sites.json")
    found = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {"sites": {}}
    sites = found["sites"]
    todo = [(st, n) for st, ns in names.items() for n in ns if f"{st}|{n}" not in sites]

    def probe(item):
        st, n = item
        got = {}
        for kind, url in candidates(st, n):
            if kind in got:
                continue
            if opens_as_govt(url):
                got[kind] = url
        return item, got

    start = time.time()
    tried = found.setdefault("tried", {})
    # Districts not tried recently go first, so every run makes progress.
    todo.sort(key=lambda x: tried.get(f"{x[0]}|{x[1]}", ""))
    with cf.ThreadPoolExecutor(max_workers=16) as pool:
        for i in range(0, len(todo), 64):
            if time.time() - start > BUDGET_SECONDS:
                print("Time budget reached; the next run continues.")
                break
            for (st, n), got in pool.map(probe, todo[i:i + 64]):
                tried[f"{st}|{n}"] = dt.date.today().isoformat()
                if got:
                    sites[f"{st}|{n}"] = {"state": st, "district": n, **got}
    found["checked"] = dt.date.today().isoformat()
    found["districts_listed"] = sum(len(v) for v in names.values())
    found["districts_found"] = len(sites)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(found, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    print(f"District sites found: {len(sites)} of {found['districts_listed']} districts")
    missing = [f"{st}: {n}" for st, ns in names.items() for n in ns if f"{st}|{n}" not in sites]
    print("Not found yet:", len(missing))
    for m in missing[:60]:
        print(" -", m)
    return 0


if __name__ == "__main__":
    sys.exit(main())
