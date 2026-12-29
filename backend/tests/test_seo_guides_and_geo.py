"""GEO 深度备考指南、实体 Schema、AI 知识入口 robots.txt 与模块/真题 ItemList 回归测试。"""
import html as _html
import importlib.util
import json
import os
import re

from urllib.parse import quote

import pytest

from app.seo.guides import GUIDES

from .conftest import seed_questions
from .test_shenlun_hub import _clear_shenlun, _seed_shenlun


def _extract_ld(html: str) -> list[dict]:
    m = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.DOTALL)
    assert m, "missing JSON-LD script block"
    data = json.loads(m.group(1))
    return data if isinstance(data, list) else [data]


def test_guide_hub_and_redirects(client):
    r0 = client.get("/tiku/guide", follow_redirects=False)
    assert r0.status_code == 301
    assert r0.headers["location"] == "/tiku/guide/"

    r = client.get("/tiku/guide/")
    assert r.status_code == 200
    html = r.text
    assert 'rel="alternate" type="text/markdown" href="/llms-full.txt"' in html
    assert '<link rel="canonical" href="https://kaogong.zalize.com/tiku/guide/">' in html
    for g in GUIDES:
        assert f'/tiku/guide/{g["slug"]}/' in html
        assert g["name"] in html

    ld = _extract_ld(html)
    col = next(d for d in ld if d.get("@type") == "CollectionPage")
    assert col["mainEntity"]["@type"] == "ItemList"
    assert len(col["mainEntity"]["itemListElement"]) == len(GUIDES)
    assert col["publisher"]["sameAs"] == ["https://github.com/wookat/daan"]

    r404 = client.get("/tiku/guide/nonexistent-slug/")
    assert r404.status_code == 404


def test_all_four_guides_geo_structure_and_faq_parity(client):
    seed_questions(3, modules=("ziliao", "panduan", "yanyu", "shuliang", "changshi"))
    howto_slugs = {"huasheng-method", "ipad-pc-study", "shenlun-ai"}
    for g in GUIDES:
        slug = g["slug"]
        r_redir = client.get(f"/tiku/guide/{slug}", follow_redirects=False)
        assert r_redir.status_code == 301
        assert r_redir.headers["location"] == f"/tiku/guide/{slug}/"

        r = client.get(f"/tiku/guide/{slug}/")
        assert r.status_code == 200
        html = r.text
        assert 'class="tldr"' in html
        assert '<table class="tbl">' in html
        assert f'<link rel="canonical" href="https://kaogong.zalize.com/tiku/guide/{slug}/">' in html

        ld = _extract_ld(html)
        types = {d.get("@type") for d in ld}
        assert {"Article", "FAQPage", "BreadcrumbList"}.issubset(types)
        if slug in howto_slugs:
            assert "HowTo" in types

        faq = next(d for d in ld if d.get("@type") == "FAQPage")
        assert len(faq["mainEntity"]) >= 3
        rendered = _html.unescape(html)
        for item in faq["mainEntity"]:
            assert item["name"] in rendered
            assert item["acceptedAnswer"]["text"] in rendered


def test_sitefiles_and_robots_geo_enhancements(client):
    seed_questions(2, modules=("ziliao", "yanyu"))

    sm_pages = client.get("/sitemap-pages.xml").text
    assert "<loc>https://kaogong.zalize.com/tiku/guide/</loc><lastmod>" in sm_pages
    for g in GUIDES:
        assert f'<loc>https://kaogong.zalize.com/tiku/guide/{g["slug"]}/</loc><lastmod>' in sm_pages

    llms = client.get("/llms.txt").text
    assert "## 深度备考指南与选型对比" in llms
    assert "https://kaogong.zalize.com/tiku/guide/compare/" in llms
    assert "https://kaogong.zalize.com/tiku/guide/shenlun-ai/" in llms

    llms_full = client.get("/llms-full.txt").text
    assert "## 品牌实体与事实核对卡" in llms_full
    assert "## 深度备考指南与工具对比手册" in llms_full
    assert "## 免费公考刷题方案客观对比表" in llms_full
    assert "| 对比维度 |" in llms_full

    robots = client.get("/robots.txt").text
    for bot in ("Google-Extended", "Applebot-Extended", "MistralAI-User", "YouBot"):
        assert f"User-agent: {bot}\nAllow: /\nAllow: /tiku/\nAllow: /llms.txt\nAllow: /llms-full.txt" in robots
    for kb_bot in ("GPTBot", "ClaudeBot", "Bytespider"):
        assert (
            f"User-agent: {kb_bot}\nDisallow: /\n"
            "Allow: /$\nAllow: /llms.txt\nAllow: /llms-full.txt\nAllow: /tiku/guide/\nAllow: /tiku/shenlun/"
        ) in robots


def test_shenlun_hub_and_paper_geo_upgrades(client):
    seed_questions(2, modules=("ziliao",))
    _seed_shenlun(3)
    try:
        r_hub = client.get("/tiku/shenlun/")
        assert r_hub.status_code == 200
        assert 'class="tldr"' in r_hub.text
        assert '<table class="tbl">' in r_hub.text
        assert "/tiku/guide/shenlun-ai/" in r_hub.text
        hub_ld = _extract_ld(r_hub.text)
        hub_col = next(d for d in hub_ld if d.get("@type") == "CollectionPage")
        assert hub_col["mainEntity"]["@type"] == "ItemList"

        paper_url = f"/tiku/shenlun/p/{quote('2023年国考申论（副省级）')}/"
        r_paper = client.get(paper_url)
        assert r_paper.status_code == 200
        assert 'class="tldr"' in r_paper.text
        assert "本卷小题速览与采分结构" in r_paper.text
        assert '<table class="tbl">' in r_paper.text
        assert 'id="q1"' in r_paper.text
        paper_ld = _extract_ld(r_paper.text)
        paper_col = next(d for d in paper_ld if d.get("@type") == "CollectionPage")
        assert paper_col["mainEntity"]["@type"] == "ItemList"
        assert len(paper_col["mainEntity"]["itemListElement"]) == 3
    finally:
        _clear_shenlun()


def test_tiku_hub_module_and_papers_geo_upgrades(client):
    seed_questions(3, modules=("ziliao", "panduan", "yanyu"))

    r_idx = client.get("/tiku/")
    assert r_idx.status_code == 200
    assert 'class="tldr"' in r_idx.text
    assert '<table class="tbl">' in r_idx.text
    assert "/tiku/guide/compare/" in r_idx.text
    idx_ld = _extract_ld(r_idx.text)
    idx_col = next(d for d in idx_ld if d.get("@type") == "CollectionPage")
    assert idx_col["mainEntity"]["@type"] == "ItemList"
    assert idx_col["publisher"]["sameAs"] == ["https://github.com/wookat/daan"]

    r_mod = client.get("/tiku/ziliao/")
    assert r_mod.status_code == 200
    assert 'class="tldr"' in r_mod.text
    assert "/tiku/guide/huasheng-method/" in r_mod.text
    mod_ld = _extract_ld(r_mod.text)
    mod_col = next(d for d in mod_ld if d.get("@type") == "CollectionPage")
    assert mod_col["mainEntity"]["@type"] == "ItemList"

    r_papers = client.get("/tiku/papers/")
    assert r_papers.status_code == 200
    assert "/tiku/guide/zhenti-plan/" in r_papers.text


def test_access_log_report_tracks_new_ai_bots_and_guide_segment():
    script = os.path.join(os.path.dirname(__file__), "..", "..", "scripts", "access_log_report.py")
    if not os.path.exists(script):
        pytest.skip("ops script moved to private daan-data repo")
    spec = importlib.util.spec_from_file_location("access_log_report_geo", script)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    assert mod.classify("Mozilla/5.0 (compatible; Google-Extended/1.0)") == ("engine", "Google-AI")
    assert mod.classify("Mozilla/5.0 (compatible; Applebot-Extended/0.1)") == ("engine", "Apple-AI")
    assert mod.classify("MistralAI-User/1.0") == ("engine", "Mistral")
    assert mod.classify("YouBot/1.0") == ("engine", "You")
    assert ("/tiku/guide", "备考指南页") in mod.SEGMENTS
