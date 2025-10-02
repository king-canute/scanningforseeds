import os, argparse, time, hashlib, json, feedparser, yaml, requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from typing import Dict, Any, List
import sys, os
sys.path.append(os.path.dirname(os.path.dirname(__file__)))
from scripts.store import append_csv, upsert_sqlite
from string import Template
from urllib.parse import urlparse, urlunparse, parse_qsl, urlencode  # add these

load_dotenv()

LLM_PROVIDER = os.environ.get("LLM_PROVIDER", "").lower()
LLM_MODEL = os.environ.get("LLM_MODEL", "")
LLM_API_KEY = os.environ.get("LLM_API_KEY", "")

FILTER_TRANSFORMATION_CATALYSTS = os.environ.get("FILTER_TRANSFORMATION_CATALYSTS", "false").lower() == "true"
FILTER_NICHE = os.environ.get("FILTER_NICHE", "false").lower() == "true"

HEADERS = {"User-Agent": "Rift-Scanner/0.1 (+https://chathamhouse.org)"}

def normalize_url(u: str) -> str:
    try:
        p = urlparse(u)
        drop = {"utm_source","utm_medium","utm_campaign","utm_term","utm_content","fbclid","gclid"}
        q = [(k,v) for k,v in parse_qsl(p.query, keep_blank_values=True) if k.lower() not in drop]
        return urlunparse((p.scheme, p.netloc, p.path, "", urlencode(q, doseq=True), ""))
    except Exception:
        return u

def load_feeds(path: str) -> List[str]:
    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    feeds: List[str] = []
    for _, arr in data.items():
        for url in arr or []:
            feeds.append(url.strip())
    seen = set()
    uniq = []
    for u in feeds:
        if u and u not in seen:
            seen.add(u)
            uniq.append(u)
    return uniq

def fetch_feed(url: str) -> List[Dict[str, Any]]:
    d = feedparser.parse(url)
    items = []
    for e in d.entries:
        items.append({
            "title": e.get("title", ""),
            "summary": BeautifulSoup(e.get("summary", ""), "html.parser").get_text(" ") if e.get("summary") else "",
            "link": e.get("link", ""),
            "published": e.get("published", ""),
        })
    return items

def fetch_full_text(link: str, timeout: int = 12) -> str:
    try:
        r = requests.get(link, timeout=timeout, headers=HEADERS)
        if r.status_code != 200:
            return ""
        soup = BeautifulSoup(r.text, "html.parser")
        for tag in soup(["script", "style", "nav", "footer", "header", "noscript", "aside", "form"]):
            tag.decompose()
        text = " ".join(soup.get_text(" ").split())
        return text[:12000]
    except Exception:
        return ""

def load_prompt(path: str) -> str:
    with open(path, "r", encoding="utf-8") as f:
        return f.read()

def build_triage_prompt(item: Dict[str, str], content: str) -> str:
    tpl = Template(load_prompt("prompts/triage_prompt.txt"))
    return tpl.substitute(
        title=item.get("title", "").strip(),
        summary=item.get("summary", "").strip(),
        link=item.get("link", "").strip(),
        content=content.strip(),
        filter_tc=str(FILTER_TRANSFORMATION_CATALYSTS).lower(),
        filter_niche=str(FILTER_NICHE).lower(),
    )

def call_llm(prompt: str) -> Dict[str, Any]:
    """
    Keyword fallback (no paid API). Uses rules from keyword_rules.yaml
    to decide: is_hit, orientation, steeple, bespoke tags, headline, short_description.
    """
    import yaml, re
    # cache rules on first call
    if not hasattr(call_llm, "_rules"):
        try:
            with open("keyword_rules.yaml", "r", encoding="utf-8") as f:
                call_llm._rules = yaml.safe_load(f) or {}
        except Exception:
            call_llm._rules = {}
    R = call_llm._rules

    def norm(s: str) -> str:
        return (s or "").lower()

    s = norm(prompt)

    def any_in(terms):  # substring check
        return any(t in s for t in (terms or []))

    # 0) Universal noise filter
    if any_in(R.get("anchors_exclude", [])):
        return {"is_hit": False}

    # 1) Require at least one anchor to avoid generic items
    if not any_in(R.get("anchors_include", [])):
        return {"is_hit": False}

    # 2) Orientation scoring
    scores = {"Collapse": 0, "Renewal": 0, "Renewal/Proximity to collapse": 0}

    if any_in(R.get("collapse", {}).get("include")) and not any_in(R.get("collapse", {}).get("exclude")):
        scores["Collapse"] += 2  # collapse evidence is usually strong

    if any_in(R.get("renewal", {}).get("include")) and not any_in(R.get("renewal", {}).get("exclude")):
        scores["Renewal"] += 2

    if any_in(R.get("proximity", {}).get("include")) and not any_in(R.get("proximity", {}).get("exclude")):
        scores["Renewal/Proximity to collapse"] += 1

    # Decide orientation
    orientation = max(scores, key=scores.get)
    if scores[orientation] == 0:
        # we saw anchors but no clear orientation, treat as proximity
        orientation = "Renewal/Proximity to collapse"

    # 3) PESTLE tagging (pick up to 3)
    steeple = []
    for bucket, terms in (R.get("pestle_map") or {}).items():
        if any_in(terms):
            steeple.append(bucket)
    if not steeple:
        steeple = ["Environmental"]  # default bias for this domain
    steeple = steeple[:3]

    # 4) quick headline + description proxy from prompt (best-effort)
    # Try to pull title/summary lines; your build_triage_prompt already supplies these.
    import re
    title_match = re.search(r"- Title:\s*(.+)", prompt)
    sum_match = re.search(r"- Summary:\s*(.+)", prompt)
    link_match = re.search(r"- Link:\s*(.+)", prompt)
    headline = (title_match.group(1).strip() if title_match else "Seed candidate").strip()
    short_desc = (sum_match.group(1).strip() if sum_match else "Auto-selected via keyword rules.").strip()

    # 5) bespoke tags from strongest matched groups (top 3 tokens)
    bespoke = []
    def add_if(match, tag):
        if match and tag not in bespoke:
            bespoke.append(tag)

    add_if(any_in(R.get("renewal", {}).get("include")), "renewal_signal")
    add_if(any_in(R.get("collapse", {}).get("include")), "collapse_signal")
    add_if(any_in(R.get("proximity", {}).get("include")), "emerging_niche")

    # Final assembly
    return {
        "is_hit": True,
        "orientation": orientation,
        "steeple": steeple,
        "bespoke_tags": (bespoke[:3] or ["keyword_mode"]),
        "headline": headline[:80],
        "short_description": short_desc if short_desc else "Auto-selected via keyword rules.",
        "explanation": f"keyword_rules.yaml matched → orientation={orientation}, steeple={', '.join(steeple)}",
    }

    if LLM_PROVIDER and LLM_API_KEY and LLM_MODEL:
        try:
            import requests, json
            api_url = os.environ.get("LLM_API_BASE", "https://api.openai.com/v1/chat/completions")
            headers = {"Authorization": f"Bearer {LLM_API_KEY}", "Content-Type": "application/json"}
            data = {
                "model": LLM_MODEL,
                "messages": [
                    {"role": "system", "content": "You are a careful analyst. Always return valid JSON conforming to the schema."},
                    {"role": "user", "content": prompt},
                ],
                "temperature": 0.2,
            }
            resp = requests.post(api_url, headers=headers, data=json.dumps(data), timeout=30)
            resp.raise_for_status()
            content = resp.json()["choices"][0]["message"]["content"]
            start = content.find("{")
            end = content.rfind("}")
            if start != -1 and end != -1 and end > start:
                content = content[start:end+1]
            return json.loads(content)
        except Exception as e:
            print(f"[WARN] LLM call failed, falling back. Reason: {e}")
    s = prompt.lower()
    is_hit = any(k in s for k in ["climate", "energy", "biodiversity", "degrowth", "just transition", "renewable", "regenerative", "circular economy", "collapse", "ecosystem", "heatwave", "flood", "wildfire"])
    return {
        "is_hit": is_hit,
        "orientation": "Renewal" if any(k in s for k in ["renewable", "regenerative", "circular", "restoration", "reforestation", "heat pump"]) else ("Collapse" if "collapse" in s else "Renewal/Proximity to collapse"),
        "steeple": ["Environmental"] if ("climate" in s or "biodiversity" in s) else ["Social"],
        "bespoke_tags": ["scanner_mvp", "auto_tags", "needs_review"],
        "headline": "Seed candidate (auto)",
        "short_description": "Automatically triaged item; replace with real LLM output for production.",
        "explanation": "Heuristic fallback.",
    }

def to_seed_row(hit: Dict[str, Any], link: str) -> Dict[str, str]:
    return {
        "Headline": hit.get("headline",""),
        "Short Description": hit.get("short_description",""),
        "URL": link,
        "Mature Description": "",
        "Category/Tag?": hit.get("orientation",""),
        "Contributor": "",
        "PESTLE Category": ", ".join(hit.get("steeple", [])),
        "Bespoke Tags": "; ".join(hit.get("bespoke_tags", [])),
    }

def run_scan(feeds: List[str], limit: int = 100, fetch_text: bool = True, use_sqlite: bool = True):
    seen = set()
    processed = 0
    for f in feeds:
        try:
            items = fetch_feed(f)
        except Exception:
            continue
        for it in items:
            if processed >= limit:
                return
            link = normalize_url(it.get("link",""))
            if not link or link in seen:
                continue
            seen.add(link)
            content = fetch_full_text(link) if fetch_text else ""
            prompt = build_triage_prompt(it, content)
            triaged = call_llm(prompt)
            if not triaged or not triaged.get("is_hit"):
                continue
            seed_row = to_seed_row(triaged, link)
            append_csv(seed_row)
            if use_sqlite:
                upsert_sqlite(seed_row)
            processed += 1
            print(f"Stored seed: {seed_row['Headline']} — {link}")

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="LLM-driven scanner: RSS → triage → Seeds CSV/SQLite")
    parser.add_argument("--feeds", default="rss_sources.yaml")
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--no-fetch-text", action="store_true")
    parser.add_argument("--no-sqlite", action="store_true")
    args = parser.parse_args()

    feeds = load_feeds(args.feeds)
    run_scan(feeds, limit=args.limit, fetch_text=not args.no_fetch_text, use_sqlite=not args.no_sqlite)
