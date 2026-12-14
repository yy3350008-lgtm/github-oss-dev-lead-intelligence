"""
GitHub Open-Source Repo, Tech Stack & Developer Lead Extractor (github-oss-dev-lead-intelligence)
- Zero-browser async Python Actor engineered for AI Agents, DevTools B2B GTM teams, VC open-source scouts, and recruiting workflows.
- Dual-Engine Resilience: Queries official GitHub REST API v3 (with optional Bearer token for 5,000 req/hr) and automatically
  falls back to public GitHub HTML + raw README parsing whenever shared cloud IPs hit unauthenticated API rate limits.
- Built-in Pay-Per-Event (PPE) monetization & budget-cap protection via PPEBillingManager.
"""

from __future__ import annotations

import math
import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote_plus, urlparse

import httpx
from apify import Actor
from bs4 import BeautifulSoup

from .billing import PPEBillingManager

DEFAULT_REPOS = [
    "https://github.com/modelcontextprotocol/python-sdk",
    "https://github.com/apify/apify-sdk-python",
    "https://github.com/pydantic/pydantic-ai",
]

PERMISSIVE_SPDX = {
    "MIT", "APACHE-2.0", "BSD-2-CLAUSE", "BSD-3-CLAUSE", "ISC", "UNLICENSE", "0BSD", "CC0-1.0", "ZLIB", "BSL-1.0"
}
WEAK_COPYLEFT_SPDX = {"MPL-2.0", "LGPL-2.1", "LGPL-2.1-ONLY", "LGPL-3.0", "LGPL-3.0-ONLY", "EPL-2.0", "CDDL-1.0"}
STRONG_COPYLEFT_SPDX = {"GPL-2.0", "GPL-2.0-ONLY", "GPL-3.0", "GPL-3.0-ONLY", "AGPL-3.0", "AGPL-3.0-ONLY", "SSPL-1.0"}

TECH_STACK_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("Model Context Protocol (MCP)", re.compile(r"\b(model\s*context\s*protocol|modelcontextprotocol|fastmcp|mcp[\-_ ]server)\b", re.I)),
    ("OpenAI / GPT", re.compile(r"\b(openai|gpt-4o|chatgpt|tiktoken)\b", re.I)),
    ("Anthropic / Claude", re.compile(r"\b(anthropic|claude-3|claude-sonnet|claude-code)\b", re.I)),
    ("Google Gemini", re.compile(r"\b(google-genai|gemini-2|vertexai|generativeai)\b", re.I)),
    ("LangChain / LangGraph", re.compile(r"\b(langchain|langgraph|langsmith)\b", re.I)),
    ("LlamaIndex", re.compile(r"\b(llama[-_]?index|llamahub)\b", re.I)),
    ("Pydantic / PydanticAI", re.compile(r"\b(pydantic|pydantic-ai)\b", re.I)),
    ("Apify / Crawlee", re.compile(r"\b(apify|crawlee|apify-sdk|apify-client)\b", re.I)),
    ("FastAPI", re.compile(r"\b(fastapi|starlette|uvicorn)\b", re.I)),
    ("Playwright / Puppeteer", re.compile(r"\b(playwright|puppeteer|selenium)\b", re.I)),
    ("PyTorch / HuggingFace", re.compile(r"\b(pytorch|torch|transformers|huggingface|safetensors)\b", re.I)),
    ("vLLM / Ollama", re.compile(r"\b(vllm|ollama|llama\.cpp)\b", re.I)),
    ("Vector DB (Qdrant/Pinecone/Milvus/pgvector)", re.compile(r"\b(qdrant|pinecone|milvus|weaviate|chromadb|pgvector)\b", re.I)),
    ("PostgreSQL / Supabase", re.compile(r"\b(postgresql|postgres|supabase|asyncpg|sqlalchemy)\b", re.I)),
    ("Redis / Celery", re.compile(r"\b(redis|valkey|celery|bullmq)\b", re.I)),
    ("Next.js / React", re.compile(r"\b(next\.js|nextjs|react|tailwindcss)\b", re.I)),
    ("TypeScript / Node.js", re.compile(r"\b(typescript|nodejs|node\.js|bun|deno)\b", re.I)),
    ("Rust / PyO3", re.compile(r"\b(cargo|pyo3|tokio|rust)\b", re.I)),
    ("Docker / Containers", re.compile(r"\b(dockerfile|docker-compose|ghcr\.io|container)\b", re.I)),
    ("Kubernetes / Helm", re.compile(r"\b(kubernetes|k8s|helm)\b", re.I)),
    ("Cloudflare Workers", re.compile(r"\b(cloudflare\s*workers|wrangler)\b", re.I)),
    ("AWS / Bedrock", re.compile(r"\b(boto3|aws-sdk|bedrock|lambda)\b", re.I)),
    ("GitHub Actions CI/CD", re.compile(r"\b(github\s*actions|workflows/|\.github/workflows)\b", re.I)),
    ("OpenTelemetry / Prometheus", re.compile(r"\b(opentelemetry|otel|prometheus|grafana)\b", re.I)),
]

NOREPLY_RE = re.compile(r"(noreply\.github\.com|example\.com|localhost|invalid|bot@)", re.I)


def parse_repo_slug(raw: str) -> str | None:
    s = (raw or "").strip()
    if not s:
        return None
    if s.startswith("http://") or s.startswith("https://"):
        parsed = urlparse(s)
        parts = [p for p in parsed.path.strip("/").split("/") if p]
        if len(parts) >= 2:
            repo = parts[1][:-4] if parts[1].endswith(".git") else parts[1]
            return f"{parts[0]}/{repo}"
        return None
    parts = [p for p in s.strip("/").split("/") if p]
    if len(parts) >= 2:
        repo = parts[1][:-4] if parts[1].endswith(".git") else parts[1]
        return f"{parts[0]}/{repo}"
    return None


def parse_compact_int(text: str) -> int:
    t = (text or "").strip().lower().replace(",", "")
    m = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*([km]?)", t)
    if not m:
        return 0
    val = float(m.group(1))
    suf = m.group(2)
    if suf == "k":
        val *= 1_000
    elif suf == "m":
        val *= 1_000_000
    return int(round(val))


def classify_license(spdx: str | None) -> str:
    code = (spdx or "").strip().upper()
    if not code or code in ("NOASSERTION", "NONE", "OTHER", "UNKNOWN"):
        return "UNLICENSED_OR_CUSTOM_REVIEW"
    if code in PERMISSIVE_SPDX:
        return "PERMISSIVE_COMMERCIAL_SAFE"
    if code in WEAK_COPYLEFT_SPDX:
        return "WEAK_COPYLEFT_MODULE_BOUNDARY"
    if code in STRONG_COPYLEFT_SPDX:
        return "STRONG_COPYLEFT_VIRAL_RISK"
    if "MIT" in code or "BSD" in code or "APACHE" in code:
        return "PERMISSIVE_COMMERCIAL_SAFE"
    if "AGPL" in code or "GPL" in code:
        return "STRONG_COPYLEFT_VIRAL_RISK"
    return "CUSTOM_SPDX_REVIEW"


def compute_momentum_score(stars: int, forks: int, open_issues: int, pushed_at: str | None, has_release: bool) -> float:
    star_pts = min(48.0, math.log10(max(stars, 1) + 1.0) * 11.5)
    fork_ratio = forks / max(stars, 1)
    fork_pts = min(18.0, math.log10(max(forks, 1) + 1.0) * 4.2 + min(4.0, fork_ratio * 20.0))
    fresh_pts = 14.0
    if pushed_at:
        try:
            dt = datetime.fromisoformat(pushed_at.replace("Z", "+00:00"))
            days_ago = max(0.0, (datetime.now(timezone.utc) - dt).total_seconds() / 86400.0)
            fresh_pts = max(0.0, 24.0 * math.exp(-days_ago / 45.0))
        except Exception:
            fresh_pts = 12.0
    rel_pts = 6.0 if has_release else 2.0
    issue_health = 4.0 if (stars == 0 or (open_issues / max(stars, 1)) < 0.15) else 1.5
    return round(min(100.0, star_pts + fork_pts + fresh_pts + rel_pts + issue_health), 1)


def detect_tech_stack(corpus: str, primary_lang: str | None, topics: list[str]) -> list[str]:
    found: list[str] = []
    combined = f"{corpus}\n{' '.join(topics)}\n{primary_lang or ''}"
    for label, pat in TECH_STACK_PATTERNS:
        if pat.search(combined):
            found.append(label)
    if primary_lang and all(primary_lang.lower() not in f.lower() for f in found):
        found.insert(0, primary_lang)
    return found[:16]


async def discover_repos_from_query(client: httpx.AsyncClient, query: str, limit: int, api_headers: dict[str, str]) -> list[str]:
    slugs: list[str] = []
    try:
        r = await client.get(
            "https://api.github.com/search/repositories",
            params={"q": query, "sort": "stars", "order": "desc", "per_page": min(limit, 30)},
            headers=api_headers,
        )
        if r.status_code == 200:
            for item in r.json().get("items", [])[:limit]:
                fn = item.get("full_name")
                if fn:
                    slugs.append(fn)
            return slugs
    except Exception:
        pass

    # HTML fallback discovery when REST Search API is rate-limited
    try:
        r_html = await client.get(
            f"https://github.com/search?q={quote_plus(query)}&type=repositories&s=stars&o=desc",
            headers={"User-Agent": "Mozilla/5.0 (compatible; GitHubOSSLeadExtractor/1.0)"},
        )
        if r_html.status_code == 200:
            soup = BeautifulSoup(r_html.text, "lxml")
            for a in soup.select("a[href]"):
                href = a.get("href", "")
                if re.match(r"^/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", href):
                    cand = href.strip("/")
                    owner = cand.split("/")[0].lower()
                    if owner not in {"topics", "search", "features", "pricing", "login", "signup", "orgs", "about", "settings", "marketplace"}:
                        if cand not in slugs:
                            slugs.append(cand)
                        if len(slugs) >= limit:
                            break
    except Exception:
        pass
    return slugs


async def fetch_readme_snippet(client: httpx.AsyncClient, slug: str, default_branch: str = "main") -> str:
    branches = [default_branch, "HEAD", "main", "master"]
    seen: set[str] = set()
    for br in branches:
        if not br or br in seen:
            continue
        seen.add(br)
        for fname in ("README.md", "readme.md", "README.rst"):
            url = f"https://raw.githubusercontent.com/{slug}/{br}/{fname}"
            try:
                r = await client.get(url, timeout=10.0)
                if r.status_code == 200 and r.text:
                    return r.text[:14000]
            except Exception:
                continue
    return ""


async def enrich_user_profile(
    client: httpx.AsyncClient,
    login: str,
    contributions: int,
    commit_emails: dict[str, str],
    api_headers: dict[str, str],
    allow_rest: bool,
) -> dict[str, Any]:
    lead: dict[str, Any] = {
        "login": login,
        "profileUrl": f"https://github.com/{login}",
        "name": None,
        "company": None,
        "blogOrWebsite": None,
        "twitterUsername": None,
        "location": None,
        "bio": None,
        "hireable": None,
        "publicEmail": commit_emails.get(login.lower()),
        "followers": None,
        "publicRepos": None,
        "repoContributions": contributions,
    }

    if allow_rest:
        try:
            r = await client.get(f"https://api.github.com/users/{login}", headers=api_headers, timeout=12.0)
            if r.status_code == 200:
                u = r.json()
                email_val = u.get("email") or lead["publicEmail"]
                if email_val and NOREPLY_RE.search(email_val):
                    email_val = None
                lead.update({
                    "name": u.get("name") or login,
                    "company": (u.get("company") or "").strip() or None,
                    "blogOrWebsite": (u.get("blog") or "").strip() or None,
                    "twitterUsername": u.get("twitter_username") or None,
                    "location": u.get("location") or None,
                    "bio": (u.get("bio") or "").strip() or None,
                    "hireable": u.get("hireable"),
                    "publicEmail": email_val,
                    "followers": u.get("followers"),
                    "publicRepos": u.get("public_repos"),
                })
                return lead
        except Exception:
            pass

    # Public Profile HTML Fallback (never rate-limited by REST API 60/hr quota)
    try:
        r_html = await client.get(
            f"https://github.com/{login}",
            headers={"User-Agent": "Mozilla/5.0 (compatible; GitHubOSSLeadExtractor/1.0)"},
            timeout=12.0,
        )
        if r_html.status_code == 200:
            soup = BeautifulSoup(r_html.text, "lxml")
            name_el = soup.select_one('[itemprop="name"]')
            org_el = soup.select_one('[itemprop="worksFor"]')
            loc_el = soup.select_one('[itemprop="homeLocation"]')
            url_el = soup.select_one('[itemprop="url"] a, li[itemprop="url"] a')
            email_el = soup.select_one('[itemprop="email"] a, li[itemprop="email"] a')
            bio_el = soup.select_one(".p-note.user-profile-bio")
            tw_el = soup.select_one('a[href*="twitter.com/"], a[href*="x.com/"]')

            lead["name"] = (name_el.get_text(strip=True) if name_el else None) or login
            lead["company"] = org_el.get_text(strip=True) if org_el else None
            lead["location"] = loc_el.get_text(strip=True) if loc_el else None
            lead["blogOrWebsite"] = url_el.get("href") if url_el else None
            lead["bio"] = bio_el.get_text(" ", strip=True) if bio_el else None
            if tw_el and tw_el.get("href"):
                tw_handle = tw_el["href"].rstrip("/").split("/")[-1]
                if tw_handle and tw_handle.lower() not in ("intent", "share"):
                    lead["twitterUsername"] = tw_handle
            if email_el:
                em = email_el.get_text(strip=True).replace("mailto:", "")
                if "@" in em and not NOREPLY_RE.search(em):
                    lead["publicEmail"] = em
    except Exception:
        pass

    return lead


async def extract_single_repo(
    client: httpx.AsyncClient,
    slug: str,
    api_headers: dict[str, str],
    extract_leads: bool,
    max_contributors: int,
    do_stack: bool,
    do_license: bool,
) -> dict[str, Any] | None:
    repo_url = f"https://github.com/{slug}"
    owner, repo_name = slug.split("/", 1)

    engine = "github_rest_api_v3"
    rest_ok = False
    meta: dict[str, Any] = {}

    try:
        r = await client.get(f"https://api.github.com/repos/{slug}", headers=api_headers, timeout=15.0)
        if r.status_code == 200:
            meta = r.json()
            rest_ok = True
        elif r.status_code == 404:
            Actor.log.warning(f"Repository not found (404): {slug}")
            return None
    except Exception as exc:
        Actor.log.warning(f"REST probe failed for {slug}, falling back to HTML: {exc}")

    languages: dict[str, int] = {}
    latest_release: str | None = None
    contributors_raw: list[tuple[str, int]] = []
    commit_emails: dict[str, str] = {}

    if rest_ok:
        stars = int(meta.get("stargazers_count") or 0)
        forks = int(meta.get("forks_count") or 0)
        watchers = int(meta.get("subscribers_count") or meta.get("watchers_count") or 0)
        open_issues = int(meta.get("open_issues_count") or 0)
        primary_lang = meta.get("language")
        topics = list(meta.get("topics") or [])
        description = (meta.get("description") or "").strip()
        homepage = (meta.get("homepage") or "").strip() or None
        default_branch = meta.get("default_branch") or "main"
        pushed_at = meta.get("pushed_at")
        created_at = meta.get("created_at")
        owner_type = (meta.get("owner") or {}).get("type") or "Organization"
        lic_obj = meta.get("license") or {}
        license_spdx = lic_obj.get("spdx_id") or lic_obj.get("key") or "NONE"

        # Fetch languages, latest release, contributors, and recent public commit author emails
        try:
            r_lang = await client.get(f"https://api.github.com/repos/{slug}/languages", headers=api_headers, timeout=10.0)
            if r_lang.status_code == 200 and isinstance(r_lang.json(), dict):
                languages = r_lang.json()
        except Exception:
            pass

        try:
            r_rel = await client.get(f"https://api.github.com/repos/{slug}/releases/latest", headers=api_headers, timeout=10.0)
            if r_rel.status_code == 200:
                latest_release = r_rel.json().get("tag_name")
        except Exception:
            pass

        if extract_leads and max_contributors > 0:
            try:
                r_c = await client.get(
                    f"https://api.github.com/repos/{slug}/contributors",
                    params={"per_page": min(max_contributors + 4, 20)},
                    headers=api_headers,
                    timeout=12.0,
                )
                if r_c.status_code == 200 and isinstance(r_c.json(), list):
                    for c_item in r_c.json():
                        lg = c_item.get("login")
                        if lg and not lg.endswith("[bot]") and "bot" not in lg.lower().split("-"):
                            contributors_raw.append((lg, int(c_item.get("contributions") or 1)))
                            if len(contributors_raw) >= max_contributors:
                                break
            except Exception:
                pass

            try:
                r_cm = await client.get(
                    f"https://api.github.com/repos/{slug}/commits",
                    params={"per_page": 20},
                    headers=api_headers,
                    timeout=12.0,
                )
                if r_cm.status_code == 200 and isinstance(r_cm.json(), list):
                    for cm in r_cm.json():
                        a_login = ((cm.get("author") or {}).get("login") or "").strip()
                        c_email = (((cm.get("commit") or {}).get("author") or {}).get("email") or "").strip()
                        if a_login and "@" in c_email and not NOREPLY_RE.search(c_email):
                            commit_emails.setdefault(a_login.lower(), c_email)
            except Exception:
                pass
    else:
        # Zero-Rate-Limit Public HTML Engine
        engine = "github_html_resilient_fallback"
        r_html = await client.get(
            repo_url,
            headers={"User-Agent": "Mozilla/5.0 (compatible; GitHubOSSLeadExtractor/1.0)"},
            timeout=18.0,
        )
        if r_html.status_code >= 400:
            Actor.log.warning(f"HTML fallback returned HTTP {r_html.status_code} for {slug}")
            return None
        soup = BeautifulSoup(r_html.text, "lxml")

        desc_meta = soup.select_one('meta[name="description"]')
        description = desc_meta.get("content", "").strip() if desc_meta else ""
        if f" - {slug}" in description:
            description = description.split(f" - {slug}")[0].strip()

        page_txt = soup.get_text(" ", strip=True)
        m_stars = re.search(r"\b([0-9.,]+[km]?)\s+stars\b", page_txt, re.I) or re.search(r"\bStar\s+([0-9.,]+[km]?)\b", page_txt)
        m_forks = re.search(r"\b([0-9.,]+[km]?)\s+forks\b", page_txt, re.I) or re.search(r"\bFork\s+([0-9.,]+[km]?)\b", page_txt)
        m_watch = re.search(r"\b([0-9.,]+[km]?)\s+watching\b", page_txt, re.I)
        m_issue = re.search(r"\bIssues\s+([0-9.,]+[km]?)\b", page_txt)

        star_el = soup.select_one('a[href$="/stargazers"], #repo-stars-counter-star')
        fork_el = soup.select_one('a[href$="/forks"], #repo-network-counter')
        stars = parse_compact_int(m_stars.group(1)) if m_stars else (parse_compact_int(star_el.get_text(" ", strip=True)) if star_el else 0)
        forks = parse_compact_int(m_forks.group(1)) if m_forks else (parse_compact_int(fork_el.get_text(" ", strip=True)) if fork_el else 0)
        watchers = parse_compact_int(m_watch.group(1)) if m_watch else 0
        open_issues = parse_compact_int(m_issue.group(1)) if m_issue else 0

        topics = list(dict.fromkeys([t.get_text(strip=True) for t in soup.select('a[href^="/topics/"]') if t.get_text(strip=True)]))[:12]
        lang_spans = [sp.get_text(strip=True) for sp in soup.select('a[href*="search?l="] span.color-fg-default, li.d-inline span.color-fg-default.text-bold')]
        primary_lang = lang_spans[0] if lang_spans else None
        for idx, lg_name in enumerate(lang_spans[:5]):
            languages[lg_name] = max(10, 100 - idx * 20)

        lic_el = soup.find(lambda tag: tag.name == "a" and " license" in tag.get_text(" ", strip=True).lower())
        license_spdx = lic_el.get_text(" ", strip=True).lower().replace("license", "").strip().upper() if lic_el else "UNKNOWN"
        rel_el = soup.select_one('a[href*="/releases/tag/"]')
        latest_release = rel_el.get_text(" ", strip=True).split()[0] if rel_el else None
        pushed_el = soup.select_one("relative-time[datetime]")
        pushed_at = pushed_el.get("datetime") if pushed_el else None
        created_at = None
        default_branch = "main"
        hp_el = soup.select_one('a[rel~="nofollow"][href^="http"]:not([href*="github.com"])')
        homepage = hp_el.get("href") if hp_el else None
        owner_type = "Organization"

        if extract_leads and max_contributors > 0:
            # Pull recent human commit authors from /commits HTML when REST API is rate-limited
            try:
                r_ch = await client.get(
                    f"{repo_url}/commits",
                    headers={"User-Agent": "Mozilla/5.0 (compatible; GitHubOSSLeadExtractor/1.0)"},
                    timeout=12.0,
                )
                if r_ch.status_code == 200:
                    for m_au in re.finditer(r'commits\?author=([A-Za-z0-9-]+)', r_ch.text):
                        au = m_au.group(1)
                        if au and "bot" not in au.lower() and all(x[0].lower() != au.lower() for x in contributors_raw):
                            contributors_raw.append((au, 1))
                            if len(contributors_raw) >= max_contributors:
                                break
            except Exception:
                pass
            for a_user in soup.select('a[data-hovercard-type="user"]'):
                if len(contributors_raw) >= max_contributors:
                    break
                href = (a_user.get("href") or "").strip("/")
                if href and "/" not in href and not href.endswith("[bot]") and all(x[0].lower() != href.lower() for x in contributors_raw):
                    contributors_raw.append((href, 1))
            if not contributors_raw:
                contributors_raw.append((owner, 1))

    readme_text = await fetch_readme_snippet(client, slug, default_branch=default_branch)
    tech_stack = detect_tech_stack(f"{description}\n{readme_text}", primary_lang, topics) if do_stack else []
    license_tier = classify_license(license_spdx) if do_license else "AUDIT_DISABLED"
    momentum = compute_momentum_score(stars, forks, open_issues, pushed_at, bool(latest_release))

    total_lang_bytes = sum(languages.values()) or 1
    lang_pct = {k: round(v * 100.0 / total_lang_bytes, 1) for k, v in list(languages.items())[:6]}

    dev_leads: list[dict[str, Any]] = []
    if extract_leads and max_contributors > 0:
        if not contributors_raw:
            contributors_raw = [(owner, 1)]
        for login, contribs in contributors_raw[:max_contributors]:
            prof = await enrich_user_profile(
                client=client,
                login=login,
                contributions=contribs,
                commit_emails=commit_emails,
                api_headers=api_headers,
                allow_rest=rest_ok,
            )
            dev_leads.append(prof)

    top_handles = [d["login"] for d in dev_leads]
    top_companies = [d["company"] for d in dev_leads if d.get("company")]
    top_contacts: list[str] = []
    for d in dev_leads:
        if d.get("publicEmail"):
            top_contacts.append(f"{d['login']}:{d['publicEmail']}")
        elif d.get("blogOrWebsite"):
            top_contacts.append(f"{d['login']}:{d['blogOrWebsite']}")
        elif d.get("twitterUsername"):
            top_contacts.append(f"{d['login']}:@{d['twitterUsername']}")

    clean_summary_md = (
        f"### {slug} ({stars:,} stars | Momentum {momentum}/100)\n"
        f"- **Description**: {description or 'N/A'}\n"
        f"- **Primary Language & Stack**: {primary_lang or 'Polyglot'} | {', '.join(tech_stack[:8]) or 'Standard OSS'}\n"
        f"- **License & Risk Tier**: `{license_spdx}` -> `{license_tier}`\n"
        f"- **Latest Release**: `{latest_release or 'HEAD'}` | **Forks**: {forks:,} | **Open Issues**: {open_issues:,}\n"
    )

    return {
        "repoFullName": slug,
        "repoUrl": repo_url,
        "owner": owner,
        "ownerType": owner_type,
        "description": description,
        "homepageUrl": homepage,
        "stars": stars,
        "forks": forks,
        "watchers": watchers,
        "openIssues": open_issues,
        "momentumScore": momentum,
        "primaryLanguage": primary_lang,
        "languageBreakdownPct": lang_pct,
        "topics": topics,
        "licenseSpdx": license_spdx,
        "commercialLicenseTier": license_tier,
        "techStackSignals": tech_stack,
        "latestRelease": latest_release,
        "lastPushedAt": pushed_at,
        "createdAt": created_at,
        "leadsEnrichedCount": len(dev_leads),
        "topLeadHandles": top_handles,
        "topLeadCompanies": top_companies,
        "topLeadPublicContacts": top_contacts,
        "developerLeads": dev_leads,
        "llmDigestMarkdown": clean_summary_md,
        "extractionEngine": engine,
        "extractedAtUtc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


async def main() -> None:
    async with Actor:
        inp = await Actor.get_input() or {}
        raw_repos: list[str] = inp.get("repositories") or []
        search_queries: list[str] = inp.get("searchQueries") or []
        max_per_query = int(inp.get("maxReposPerQuery", 5))
        extract_leads = bool(inp.get("extractDeveloperLeads", True))
        max_contribs = int(inp.get("maxContributorsPerRepo", 3))
        do_stack = bool(inp.get("detectTechStack", True))
        do_license = bool(inp.get("auditCommercialLicense", True))
        gh_token = (inp.get("githubToken") or "").strip()

        if not raw_repos and not search_queries:
            raw_repos = list(DEFAULT_REPOS)

        api_headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "apify-github-oss-dev-lead-intelligence/1.0",
        }
        if gh_token:
            api_headers["Authorization"] = f"Bearer {gh_token}"

        billing = PPEBillingManager("github-oss-dev-lead-intelligence")

        slugs: list[str] = []
        for r_in in raw_repos:
            sl = parse_repo_slug(r_in)
            if sl and sl not in slugs:
                slugs.append(sl)

        async with httpx.AsyncClient(follow_redirects=True, timeout=20.0) as client:
            for q in search_queries:
                if q and q.strip():
                    discovered = await discover_repos_from_query(client, q.strip(), max_per_query, api_headers)
                    for d_slug in discovered:
                        if d_slug not in slugs:
                            slugs.append(d_slug)

            Actor.log.info(f"Analyzing {len(slugs)} GitHub repositories (PPE mode: {billing.billing_mode})...")

            all_items: list[dict[str, Any]] = []
            all_leads_flat: list[dict[str, Any]] = []

            for slug in slugs:
                if billing.budget_limit_reached:
                    Actor.log.warning("Run stopped gracefully due to user PPE maxTotalChargeUsd budget cap.")
                    break

                item = await extract_single_repo(
                    client=client,
                    slug=slug,
                    api_headers=api_headers,
                    extract_leads=extract_leads,
                    max_contributors=max_contribs,
                    do_stack=do_stack,
                    do_license=do_license,
                )
                if not item:
                    continue

                ok_repo = await billing.charge_event(
                    "repo-intelligence-extracted",
                    count=1,
                    idempotency_key=f"repo:{slug}",
                )

                kept_leads: list[dict[str, Any]] = []
                for lead in item.get("developerLeads", []):
                    has_b2b_signal = any([
                        lead.get("company"),
                        lead.get("blogOrWebsite"),
                        lead.get("twitterUsername"),
                        lead.get("publicEmail"),
                        lead.get("location"),
                    ])
                    if has_b2b_signal and not billing.budget_limit_reached:
                        await billing.charge_event(
                            "developer-lead-enriched",
                            count=1,
                            idempotency_key=f"lead:{slug}:{lead['login']}",
                        )
                    kept_leads.append(lead)
                    all_leads_flat.append({"repository": slug, **lead})

                item["developerLeads"] = kept_leads
                item["leadsEnrichedCount"] = len(kept_leads)
                await Actor.push_data(item)
                all_items.append(item)

                if not ok_repo:
                    break

        billing_summary = await billing.flush_telemetry("BILLING_TELEMETRY.json")

        md_lines = [
            "# GitHub Open-Source Intelligence & B2B Developer Lead Report",
            "",
            f"- **Generated At (UTC)**: `{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%SZ')}`",
            f"- **Repositories Analyzed**: **{len(all_items)}**",
            f"- **Developer Lead Profiles Enriched**: **{len(all_leads_flat)}**",
            f"- **Billing Mode**: `{billing_summary['billingMode']}` (Estimated Gross: `${billing_summary['estimatedGrossUsd']:.4f}`)",
            "",
            "## Repository Executive Matrix",
            "",
        ]
        for it in all_items:
            md_lines.append(it["llmDigestMarkdown"])
            if it["developerLeads"]:
                md_lines.append("  - **Top Maintainer Leads**:")
                for ld in it["developerLeads"]:
                    contact_bits = [
                        b for b in [
                            ld.get("company"),
                            ld.get("location"),
                            ld.get("publicEmail"),
                            ld.get("blogOrWebsite"),
                            f"@{ld['twitterUsername']}" if ld.get("twitterUsername") else None,
                        ] if b
                    ]
                    md_lines.append(
                        f"    - [`@{ld['login']}`]({ld['profileUrl']}) ({ld.get('name') or ld['login']}, "
                        f"{ld.get('repoContributions', 1)} commits) — {' | '.join(contact_bits) or 'Public OSS Contributor'}"
                    )
            md_lines.append("")

        await Actor.set_value("OSS_INTELLIGENCE_REPORT.md", "\n".join(md_lines), content_type="text/markdown; charset=utf-8")

        lead_summary = {
            "generatedAtUtc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "repositoriesAnalyzed": len(all_items),
            "totalDeveloperLeadsEnriched": len(all_leads_flat),
            "commercialLicenseBreakdown": {
                tier: sum(1 for x in all_items if x["commercialLicenseTier"] == tier)
                for tier in sorted({x["commercialLicenseTier"] for x in all_items})
            },
            "topTechStackSignals": sorted(
                {sig for x in all_items for sig in x.get("techStackSignals", [])}
            ),
            "developerLeads": all_leads_flat,
            "billing": billing_summary,
        }
        await Actor.set_value("LEAD_SUMMARY.json", lead_summary)
        Actor.log.info(
            f"Completed OSS Intelligence extraction: {len(all_items)} repos, {len(all_leads_flat)} B2B developer leads."
        )
