#!/usr/bin/env python3
"""答岸 SEO + GEO 自动化体检脚本。

支持两种模式：
1. --local : 启动本地 FastAPI + 静态落地页镜像，离线全检全部核心页面、robots.txt、sitemap 与 llms*.txt
2. --base https://kaogong.zalize.com : 直接巡检线上生产站点

输出每页的 SEO（Title/Meta/H1/Canonical/Robots/Baidu-Adapt/ALT）与 GEO（结论前置/结构化表格/JSON-LD Schema/FAQ 一致性）得分与缺陷清单。
"""
import argparse
import html
import html.parser
import json
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path

_SCRIPT_PATH = Path(__file__).resolve()
ROOT = _SCRIPT_PATH.parents[4] if len(_SCRIPT_PATH.parents) > 4 else _SCRIPT_PATH.parent
LANDING_DIR = ROOT / "landing"
H5_DIR = ROOT / "frontend-uni" / "dist" / "build" / "h5"

TARGET_PAGES = [
    "/",
    "/tiku/",
    "/tiku/guide/",
    "/tiku/guide/compare/",
    "/tiku/guide/huasheng-method/",
    "/tiku/guide/ipad-pc-study/",
    "/tiku/guide/zhenti-plan/",
    "/tiku/guide/shenlun-ai/",
    "/tiku/papers/",
    "/tiku/daily/",
    "/tiku/ziliao/",
]


class PageInspector(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.title = ""
        self._in_title = False
        self.metas: dict[str, str] = {}
        self.og: dict[str, str] = {}
        self.canonical = ""
        self.alternates: list[str] = []
        self.h1s: list[str] = []
        self.h2s: list[str] = []
        self._cur_h: str | None = None
        self._h_buf: list[str] = []
        self.tables = 0
        self.tldr_boxes = 0
        self.imgs_missing_alt = 0
        self.jsonld_blocks: list[str] = []
        self._in_ld = False
        self._ld_buf: list[str] = []
        self.faq_pairs: list[tuple[str, str]] = []
        self._in_details = False
        self._in_summary = False
        self._in_ans_p = False
        self._sum_buf: list[str] = []
        self._ans_buf: list[str] = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = (a.get("class") or "").split()
        if tag == "title":
            self._in_title = True
        elif tag == "meta":
            name = (a.get("name") or "").lower()
            prop = (a.get("property") or "").lower()
            content = a.get("content") or ""
            if name:
                self.metas[name] = content
            if prop:
                self.og[prop] = content
        elif tag == "link":
            rel = (a.get("rel") or "").lower()
            href = a.get("href") or ""
            if rel == "canonical":
                self.canonical = href
            elif rel == "alternate":
                self.alternates.append(href)
        elif tag in ("h1", "h2"):
            self._cur_h = tag
            self._h_buf = []
        elif tag == "table":
            self.tables += 1
        elif tag in ("div", "section", "aside") and "tldr" in cls:
            self.tldr_boxes += 1
        elif tag == "img":
            if "alt" not in a:
                self.imgs_missing_alt += 1
        elif tag == "script" and (a.get("type") or "").lower() == "application/ld+json":
            self._in_ld = True
            self._ld_buf = []
        elif tag == "details":
            self._in_details = True
            self._sum_buf = []
            self._ans_buf = []
        elif tag == "summary" and self._in_details:
            self._in_summary = True
        elif tag == "p" and self._in_details and not self._in_summary and not self._ans_buf:
            self._in_ans_p = True

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        elif tag == self._cur_h:
            txt = " ".join("".join(self._h_buf).split())
            if tag == "h1":
                self.h1s.append(txt)
            elif tag == "h2":
                self.h2s.append(txt)
            self._cur_h = None
        elif tag == "script" and self._in_ld:
            self._in_ld = False
            self.jsonld_blocks.append("".join(self._ld_buf).strip())
        elif tag == "summary" and self._in_summary:
            self._in_summary = False
        elif tag == "p" and self._in_ans_p:
            self._in_ans_p = False
        elif tag == "details" and self._in_details:
            self._in_details = False
            q = " ".join("".join(self._sum_buf).split())
            a = " ".join("".join(self._ans_buf).split())
            if q and a:
                self.faq_pairs.append((q, a))

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        if self._cur_h:
            self._h_buf.append(data)
        if self._in_ld:
            self._ld_buf.append(data)
        if self._in_summary:
            self._sum_buf.append(data)
        elif self._in_ans_p:
            self._ans_buf.append(data)


DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def fetch(url: str, ua: str = DEFAULT_UA) -> tuple[int, dict, str]:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": ua,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, dict(r.headers), r.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read().decode("utf-8", errors="replace")


def extract_schema_types(blocks: list[str]) -> tuple[list[str], list[dict], list[str]]:
    types: list[str] = []
    faqs: list[dict] = []
    errs: list[str] = []

    def walk(node):
        if isinstance(node, list):
            for x in node:
                walk(x)
        elif isinstance(node, dict):
            t = node.get("@type")
            if isinstance(t, str):
                types.append(t)
            elif isinstance(t, list):
                types.extend(str(x) for x in t)
            if t == "FAQPage" and isinstance(node.get("mainEntity"), list):
                faqs.extend(node["mainEntity"])
            if "@graph" in node:
                walk(node["@graph"])
            if "mainEntity" in node and t != "FAQPage":
                walk(node["mainEntity"])

    for b in blocks:
        try:
            walk(json.loads(b))
        except Exception as exc:
            errs.append(f"invalid JSON-LD: {exc}")
    return sorted(set(types)), faqs, errs


def audit_page(base: str, path: str) -> dict:
    status, _hdrs, html_text = fetch(base + path)
    issues: list[str] = []
    if status != 200:
        return {"path": path, "status": status, "score": 0, "issues": [f"HTTP {status}"]}

    p = PageInspector()
    p.feed(html_text)
    title = " ".join(p.title.split())
    desc = p.metas.get("description", "").strip()
    robots = p.metas.get("robots", "")
    baidu = p.metas.get("applicable-device", "")
    schemas, faq_ld, ld_errs = extract_schema_types(p.jsonld_blocks)

    if not title:
        issues.append("missing <title>")
    elif len(title) < 10 or len(title) > 65:
        issues.append(f"title length={len(title)} (target 10-65)")
    if not desc:
        issues.append("missing meta description")
    elif len(desc) < 40 or len(desc) > 180:
        issues.append(f"description length={len(desc)} (target 40-180)")
    if len(p.h1s) != 1:
        issues.append(f"h1 count={len(p.h1s)} (expected 1)")
    if not p.canonical:
        issues.append("missing canonical")
    if "max-snippet:-1" not in robots:
        issues.append("robots missing max-snippet:-1")
    if baidu != "pc,mobile":
        issues.append("missing Baidu applicable-device=pc,mobile")
    if not p.og.get("og:title") or not p.og.get("og:image"):
        issues.append("incomplete OpenGraph tags")
    if p.imgs_missing_alt > 0:
        issues.append(f"{p.imgs_missing_alt} img(s) missing alt attribute")
    if not schemas:
        issues.append("missing JSON-LD structured data")
    issues.extend(ld_errs)

    # Check FAQ JSON-LD parity with visible HTML
    rendered_html = html.unescape(html_text)
    for q_obj in faq_ld:
        q_name = (q_obj.get("name") or "").strip()
        a_txt = ((q_obj.get("acceptedAnswer") or {}).get("text") or "").strip()
        if q_name and q_name not in rendered_html:
            issues.append(f"FAQ question missing from visible HTML: {q_name[:24]}")
        if a_txt and a_txt[:30] not in rendered_html:
            issues.append(f"FAQ answer missing from visible HTML: {q_name[:24]}")

    # GEO citability checks on guide & landing pages
    is_guide = path.startswith("/tiku/guide/") and path != "/tiku/guide/"
    if is_guide:
        if p.tldr_boxes < 1:
            issues.append("GEO: missing .tldr Answer-First box")
        if p.tables < 1:
            issues.append("GEO: missing structured comparison/data <table>")
        if "FAQPage" not in schemas:
            issues.append("GEO: guide missing FAQPage schema")
        if "Article" not in schemas:
            issues.append("GEO: guide missing Article schema")
    if path == "/" and p.tables < 1:
        issues.append("GEO: landing page missing structured parameter/comparison <table>")

    score = max(0, 100 - len(issues) * 10)
    return {
        "path": path,
        "status": status,
        "score": score,
        "title_len": len(title),
        "desc_len": len(desc),
        "h1": p.h1s[0][:30] if p.h1s else "",
        "h2_count": len(p.h2s),
        "tables": p.tables,
        "tldr": p.tldr_boxes,
        "schemas": schemas,
        "issues": issues,
    }


def audit_sitefiles(base: str) -> list[str]:
    issues: list[str] = []
    # 1. robots.txt
    st, _, txt = fetch(base + "/robots.txt")
    if st != 200:
        issues.append(f"robots.txt HTTP {st}")
    else:
        for bot in ("OAI-SearchBot", "PerplexityBot", "Claude-SearchBot", "Google-Extended", "Applebot-Extended"):
            if f"User-agent: {bot}" not in txt:
                issues.append(f"robots.txt missing explicit AI search rule for {bot}")
        for kb_bot in ("GPTBot", "ClaudeBot", "Bytespider"):
            if f"User-agent: {kb_bot}\nDisallow: /\nAllow: /$\nAllow: /llms.txt\nAllow: /llms-full.txt\nAllow: /tiku/guide/\nAllow: /tiku/shenlun/" not in txt:
                issues.append(f"robots.txt missing RFC9309 hub-allow for {kb_bot}")
        if "Sitemap:" not in txt:
            issues.append("robots.txt missing Sitemap directive")

    # 2. llms.txt & llms-full.txt
    for fpath in ("/llms.txt", "/llms-full.txt"):
        st, hdrs, body = fetch(base + fpath)
        ct = (hdrs.get("Content-Type") or hdrs.get("content-type") or "").lower()
        if st != 200 or "markdown" not in ct:
            issues.append(f"{fpath} bad status/ct: {st} {ct}")
        if "/tiku/guide/" not in body:
            issues.append(f"{fpath} missing /tiku/guide/ links")
    st, _, full_body = fetch(base + "/llms-full.txt")
    if st == 200 and "| 对比维度" not in full_body and "| 维度" not in full_body:
        issues.append("/llms-full.txt missing structured comparison Markdown table")

    # 3. sitemap.xml & sitemap-pages.xml
    st, _, sm = fetch(base + "/sitemap.xml")
    if st != 200:
        issues.append(f"sitemap.xml HTTP {st}")
    else:
        try:
            ET.fromstring(sm)
        except Exception as exc:
            issues.append(f"sitemap.xml XML error: {exc}")
    st, _, sp = fetch(base + "/sitemap-pages.xml")
    if st != 200:
        issues.append(f"sitemap-pages.xml HTTP {st}")
    else:
        for g in (
            "/tiku/guide/",
            "/tiku/guide/compare/",
            "/tiku/guide/huasheng-method/",
            "/tiku/guide/ipad-pc-study/",
            "/tiku/guide/zhenti-plan/",
            "/tiku/guide/shenlun-ai/",
        ):
            if g not in sp:
                issues.append(f"sitemap-pages.xml missing {g}")
    return issues


def start_local_mirror():
    api_port = 18411
    py = sys.executable
    for cand in (
        ROOT / "backend" / ".venv" / "Scripts" / "python.exe",
        ROOT / "backend" / ".venv" / "bin" / "python",
    ):
        if cand.exists():
            py = str(cand)
            break
    proc = subprocess.Popen(
        [py, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(api_port), "--log-level", "warning"],
        cwd=str(ROOT / "backend"),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    for _ in range(50):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{api_port}/api/health", timeout=1) as r:
                if r.status == 200:
                    break
        except Exception:
            time.sleep(0.25)

    class Handler(SimpleHTTPRequestHandler):
        def do_GET(self):
            raw = self.path
            path = raw.split("?", 1)[0]
            if path.startswith(("/tiku", "/api/", "/sitemap", "/robots.txt", "/llms")):
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{api_port}{raw}", timeout=10) as resp:
                        data = resp.read()
                        self.send_response(resp.status)
                        self.send_header("Content-Type", resp.headers.get("Content-Type", "text/html; charset=utf-8"))
                        self.send_header("Content-Length", str(len(data)))
                        self.end_headers()
                        self.wfile.write(data)
                except urllib.error.HTTPError as e:
                    data = e.read()
                    self.send_response(e.code)
                    self.send_header("Content-Type", e.headers.get("Content-Type", "text/html; charset=utf-8"))
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                return
            super().do_GET()

        def translate_path(self, path):
            path = path.split("?", 1)[0].split("#", 1)[0]
            if path in ("/", ""):
                return str(LANDING_DIR / "index.html")
            if path.startswith("/app/"):
                return str(H5_DIR / (path[5:] or "index.html"))
            rel = path.lstrip("/")
            p = LANDING_DIR / rel
            return str(p if p.exists() else H5_DIR / rel)

        def log_message(self, fmt, *args):
            pass

    srv = HTTPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{port}", srv, proc


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="", help="Target base URL, e.g. https://kaogong.zalize.com")
    ap.add_argument("--local", action="store_true", help="Spin up local FastAPI + landing mirror")
    args = ap.parse_args()

    srv = proc = None
    if args.local or not args.base:
        base, srv, proc = start_local_mirror()
    else:
        base = args.base.rstrip("/")

    try:
        print(f"=== SEO & GEO Audit: {base} ===")
        all_ok = True
        for path in TARGET_PAGES:
            res = audit_page(base, path)
            tag = "PASS" if not res["issues"] else "WARN"
            if res["issues"]:
                all_ok = False
            print(
                f"[{tag} {res['score']:3d}] {path:<32} "
                f"T={res.get('title_len',0):2d} D={res.get('desc_len',0):3d} "
                f"H2={res.get('h2_count',0):2d} tbl={res.get('tables',0)} tldr={res.get('tldr',0)} "
                f"schema={','.join(res.get('schemas', []))}"
            )
            for iss in res["issues"]:
                print(f"    ! {iss}")

        sf_issues = audit_sitefiles(base)
        if sf_issues:
            all_ok = False
            print("\n[WARN] Sitefiles / AI-Bot Issues:")
            for iss in sf_issues:
                print(f"    ! {iss}")
        else:
            print("\n[PASS] Sitefiles (robots.txt, llms.txt, llms-full.txt, sitemap.xml, sitemap-pages.xml) ALL CLEAN")

        return 0 if all_ok else 1
    finally:
        if srv:
            srv.shutdown()
        if proc:
            proc.terminate()


if __name__ == "__main__":
    sys.exit(main())
