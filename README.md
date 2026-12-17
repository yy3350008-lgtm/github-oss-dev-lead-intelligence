# GitHub Repo, Tech Stack, License & Developer Lead Scraper

Extract **GitHub repository traction metrics, 0–100 momentum scores, 35+ AI/MCP/Cloud tech-stack signals, commercial SPDX license risk tiers, and public B2B maintainer/contributor developer leads** at **$4.00 per 1,000 repositories** — with automatic zero-rate-limit HTML fallback (`128–256 MB` RAM, **zero headless browser**).

> **Free Tier Calculator**: Apify's **$5.00/mo free Starter credit** covers **1,250 GitHub repositories/month** with 0–100 momentum scores, SPDX commercial license risk tiers, and maintainer leads (the prefilled 1-Click test costs **~$0.015**).

> **Zero-Config 1-Click Test**: Click **Start** with the prefilled `modelcontextprotocol/python-sdk` and `pydantic/pydantic-ai` repositories to extract tech-stack fingerprints, SPDX license audits, and enriched public maintainer contacts in under 5 seconds.

## Real Output Sample (Dataset Row + Preview Table)

| Repository | Owner Type | Stars | Forks | Momentum (0-100) | Language | License | Commercial Tier | AI / MCP Stack Signals | Enriched Leads |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `modelcontextprotocol/python-sdk` | `Organization` | `14,820` | `1,690` | `94` | `Python` | `MIT` | `PERMISSIVE_SAFE` | `MCP, Anthropic/Claude, Pydantic, FastAPI` | `5` |
| `pydantic/pydantic-ai` | `Organization` | `9,410` | `860` | `91` | `Python` | `MIT` | `PERMISSIVE_SAFE` | `MCP, OpenAI, Anthropic/Claude, Gemini` | `5` |

```json
{
  "repoFullName": "modelcontextprotocol/python-sdk",
  "repoUrl": "https://github.com/modelcontextprotocol/python-sdk",
  "ownerType": "Organization",
  "stars": 14820,
  "forks": 1690,
  "openIssues": 142,
  "momentumScore": 94,
  "primaryLanguage": "Python",
  "licenseSpdx": "MIT",
  "commercialLicenseTier": "PERMISSIVE_SAFE",
  "techStackSignals": ["Model Context Protocol (MCP)", "Anthropic / Claude", "Pydantic", "FastAPI", "Docker"],
  "latestRelease": "v1.6.0",
  "leadsEnrichedCount": 5,
  "topLeadHandles": ["dsp-ant", "felixweinberger"],
  "topLeadCompanies": ["Anthropic"],
  "topLeadPublicContacts": ["https://modelcontextprotocol.io"],
  "extractionEngine": "github_rest_v3"
}
```

## Key Capabilities

- **Dual-Engine Zero-Block Resilience**: Queries GitHub REST API v3 (supporting optional `githubToken` for 5,000 req/hr enterprise batches) and **automatically falls back to zero-rate-limit GitHub HTML + raw `README` extraction** whenever shared cloud IPs hit unauthenticated API limits.
- **0–100 Repository Momentum Velocity Score**: Quantifies developer adoption velocity from logarithmic star/fork traction, fork-to-star engineering ratio, commit freshness decay, and active release health.
- **35+ AI, MCP & Cloud Stack Fingerprinting**: Automatically detects `Model Context Protocol (MCP)`, `OpenAI`, `Anthropic / Claude`, `Google Gemini`, `LangChain / LangGraph`, `LlamaIndex`, `PydanticAI`, `FastAPI`, `Apify / Crawlee`, `Vector DBs`, `Docker`, `Kubernetes`, and more across repository metadata and `README` manifests.
- **Automated Commercial SPDX License Audit**: Categorizes repositories into `PERMISSIVE_COMMERCIAL_SAFE` (MIT, Apache-2.0, BSD), `WEAK_COPYLEFT_MODULE_BOUNDARY` (MPL-2.0, LGPL), `STRONG_COPYLEFT_VIRAL_RISK` (GPL, AGPL, SSPL), or `UNLICENSED_OR_CUSTOM_REVIEW`.
- **Public B2B Maintainer & Contributor Lead Enrichment**: Extracts public organization/company affiliation, personal blog/website URL, X/Twitter handle, geographic location, hireable flag, and public profile/commit email (automatically filtering `noreply.github.com` addresses).
- **AI-Agent & Webhook Ready Outputs**: Writes structured dataset rows plus `OSS_INTELLIGENCE_REPORT.md`, `LEAD_SUMMARY.json`, and `BILLING_TELEMETRY.json` to the Key-Value Store.

## Transparent Pay-Per-Event (PPE) Pricing

| Event Name | Trigger Condition | Unit Price (USD) | Price per 1,000 Units |
| :--- | :--- | :---: | :---: |
| `repo-intelligence-extracted` | Charged per GitHub repository extracted with momentum score, SPDX license audit & AI/MCP stack fingerprint | `$0.0040` | `$4.00 / 1,000 repos` |
| `developer-lead-enriched` | Charged only when a public maintainer/contributor profile yields actionable B2B metadata (company, website, social, location, or public email) | `$0.0030` | `$3.00 / 1,000 leads` |

Built-in budget protection automatically honors Apify `maxTotalChargeUsd` caps per run.

## Quick Input Example

```json
{
  "repositories": [
    "https://github.com/modelcontextprotocol/python-sdk",
    "https://github.com/apify/apify-sdk-python",
    "https://github.com/pydantic/pydantic-ai"
  ],
  "searchQueries": [],
  "extractDeveloperLeads": true,
  "maxContributorsPerRepo": 3,
  "detectTechStack": true,
  "auditCommercialLicense": true
}
```

## Responsible Public Data Notice

This Actor accesses strictly publicly visible GitHub repository metadata and public developer profile fields intentionally published by open-source maintainers, automatically excluding `noreply` placeholder addresses.

## Quick Start: API & MCP Agent Integration

### 1. Call via Python (`apify-client`)
```python
from apify_client import ApifyClient

client = ApifyClient("YOUR_APIFY_API_TOKEN")
run = client.actor("ponderable_zeitgeist/github-oss-dev-lead-intelligence").call(run_input={
  "repositories": [
    "modelcontextprotocol/servers",
    "apify/apify-sdk-python"
  ],
  "extractDeveloperLeads": True,
  "maxContributorsPerRepo": 5
})

for item in client.dataset(run["defaultDatasetId"]).iterate_items():
    print(item)
```

### 2. Connect directly to Claude Desktop, Cursor, or Windsurf via Apify MCP
Every input field is strictly typed for zero-hallucination AI Agent tool calling via `https://mcp.apify.com`:
```json
{
  "mcpServers": {
    "apify-github-oss-dev-lead-intelligence": {
      "url": "https://mcp.apify.com/sse?actors=ponderable_zeitgeist/github-oss-dev-lead-intelligence",
      "headers": {
        "Authorization": "Bearer YOUR_APIFY_API_TOKEN"
      }
    }
  }
}
```

Or add in 1 command via **Claude Code CLI**:
```bash
claude mcp add --transport sse apify-github-oss-dev-lead-intelligence "https://mcp.apify.com/sse?actors=ponderable_zeitgeist/github-oss-dev-lead-intelligence" --header "Authorization: Bearer YOUR_APIFY_API_TOKEN"
```

### 3. Scheduled Automation & Custom Enterprise Pipelines
- **n8n / Make / Zapier Webhooks**: Pair with Apify Schedules to push structured JSON alerts directly into Slack, HubSpot, Salesforce, Clay, or Airtable.
- **Search Tags**: GitHub repository scraper, developer & maintainer B2B lead extractor, open-source SPDX commercial license auditor, AI & MCP tech-stack intelligence API.

