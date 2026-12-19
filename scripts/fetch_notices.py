"""Download official notices and save their text, so listings can be checked without opening each one by hand.

Reads one URL per line from scripts/fetch_list.txt (lines starting with # are skipped). For each URL it saves
out/<n>.txt with the text of the page or PDF. Scanned PDFs are read with OCR in English and Hindi. For an HTML
page, PDFs it links to that look like an advertisement or notification are read too.

Run by .github/workflows/fetch-notices.yml, which saves the text on the notice-text branch, not on the live site.
"""
import html.parser
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"
MAX_BYTES = 25_000_000
MAX_PAGES_OCR = 6
BUDGET_SECONDS = 40 * 60  # stop in time to save what was read; the rest is read on the next run
ADVERT = re.compile(r"advert|advt|notification|notice|vacanc|recruit|vigyapti|bharti|भर्ती|विज्ञापन|जाहिरात|अधिसूचना", re.I)


class Links(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.links, self.text, self._a = [], [], None
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip += 1
        if tag == "a":
            self._a = [dict(attrs).get("href") or "", []]

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self._skip:
            self._skip -= 1
        if tag == "a" and self._a:
            self.links.append((self._a[0], " ".join("".join(self._a[1]).split())))
            self._a = None

    def handle_data(self, data):
        if self._skip:
            return
        self.text.append(data)
        if self._a:
            self._a[1].append(data)


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-IN,en;q=0.8,hi;q=0.6"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read(MAX_BYTES), (r.headers.get("Content-Type") or "").lower(), r.geturl()


def pdf_text(data):
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "a.pdf")
        with open(p, "wb") as f:
            f.write(data)
        txt = subprocess.run(["pdftotext", "-layout", p, "-"], capture_output=True, text=True, timeout=120).stdout
        # Little real text, or Hindi typed in old non-Unicode fonts: read the page images instead.
        letters = len(re.findall(r"[A-Za-z\u0900-\u097F]", txt))
        if letters < 400 or re.search(r"[\u00c0-\u00ff]{6,}", txt):
            subprocess.run(["pdftoppm", "-r", "150", "-l", str(MAX_PAGES_OCR), "-png", p, os.path.join(d, "pg")],
                           capture_output=True, timeout=600)
            pages = sorted(x for x in os.listdir(d) if x.startswith("pg"))
            ocr = []
            for pg in pages:
                ocr.append(subprocess.run(["tesseract", os.path.join(d, pg), "-", "-l", "hin+eng"],
                                          capture_output=True, text=True, timeout=90).stdout)
            txt = "[OCR]\n" + "\n\f\n".join(ocr) + "\n\n[pdftotext]\n" + txt
        return txt


def read(url, depth=0):
    data, ctype, final = get(url)
    if data[:5] == b"%PDF-" or "pdf" in ctype:
        return f"URL: {final}\n\n" + pdf_text(data)
    page = data.decode("utf-8", "replace")
    p = Links()
    p.feed(page)
    text = re.sub(r"\n\s*\n+", "\n\n", "\n".join(" ".join(t.split()) for t in p.text if t.strip()))
    out = [f"URL: {final}\n\n{text}\n\nLINKS:"]
    pdfs = []
    for href, label in p.links:
        if not href or href.startswith(("javascript:", "mailto:", "#")):
            continue
        absu = urllib.parse.urljoin(final, href)
        out.append(f"- {label} -> {absu}")
        if depth == 0 and absu.lower().split("?")[0].endswith(".pdf") and ADVERT.search(label + " " + absu):
            pdfs.append(absu)
    body = "\n".join(out)
    for u in pdfs[:4]:
        try:
            body += f"\n\n===== LINKED PDF =====\n" + read(u, depth + 1)
        except Exception as e:
            body += f"\n\n===== LINKED PDF FAILED: {u}: {e}"
    return body


def main():
    os.makedirs("out", exist_ok=True)
    urls = [l.strip() for l in open("scripts/fetch_list.txt", encoding="utf-8") if l.strip() and not l.startswith("#")]
    index, start = [], time.time()
    for n, u in enumerate(urls, 1):
        if time.time() - start > BUDGET_SECONDS:
            index.append(f"{n:03d}\tnot-read\t0\t{u}")
            continue
        try:
            t = read(u)
            status = "ok"
        except Exception as e:
            t, status = f"URL: {u}\n\nFAILED: {e}", "failed"
        with open(f"out/{n:03d}.txt", "w", encoding="utf-8") as f:
            f.write(t)
        index.append(f"{n:03d}\t{status}\t{len(t)}\t{u}")
        print(index[-1], flush=True)
    with open("out/index.tsv", "w", encoding="utf-8") as f:
        f.write("\n".join(index) + "\n")


if __name__ == "__main__":
    sys.exit(main())
