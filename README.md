# Fieldnotes — Autonomous AI Research Agent

Fieldnotes is a self-hosted research application that uses **OpenAI as the reasoning engine** and its **own Python web-discovery and retrieval infrastructure**.

The agent analyzes a question, creates targeted research queries, discovers and fetches pages, extracts evidence, evaluates source quality, performs additional research when necessary, and produces a structured answer with traceable citations.

No commercial web-search API, OpenAI Web Search, or third-party research-agent service is used.

## Features

- OpenAI function/tool-calling research loop
- Custom URL discovery using the OpenAlex scholarly works dataset
- Optional user-supplied seed websites
- Same-site crawling from approved seed pages
- Beautiful Soup HTML parsing and text extraction
- Duplicate URL detection and source registry
- Local TF-IDF-inspired relevance ranking
- Inline source citations and clickable references
- Live research progress, query, and source activity
- Robots.txt, host, redirect, response-size, and access-control checks
- Prompt-injection isolation for retrieved page content
- Evidence and citation validation

## How It Works

```text
Research question
       │
       ▼
OpenAI analyzes the question
       │
       ├── search_web ─────► OpenAlex scholarly dataset
       │                         │
       ├── fetch_page ────────► robots.txt + HTTP retrieval
       │                         │
       ├── extract_content ───► Beautiful Soup text cleaning
       │                         │
       ├── search_within_sources ─► local relevance ranking
       │
       └── get_source_metadata
       │
       ▼
Evidence registry
       │
       ▼
OpenAI synthesizes answer
       │
       ▼
Validated inline citations + reference list
```

### Agent Tools

| Tool | Purpose |
|---|---|
| `search_web` | Searches the OpenAlex scholarly works dataset and crawls discovered or user-seeded pages |
| `fetch_page` | Retrieves one public HTTP(S) page after robots.txt and host checks |
| `extract_content` | Returns cleaned text and an evidence excerpt from a registered source |
| `search_within_sources` | Ranks passages across the in-memory source registry |
| `get_source_metadata` | Returns title, domain, URL, publication date, and retrieval timestamp |

The model decides which tools to call, when additional evidence is required, and when to stop. Tool rounds, search calls, crawl pages, and registered sources are capped to prevent unbounded execution.

## Technology

- **Backend:** Python 3.10+, FastAPI
- **Reasoning:** OpenAI API with function/tool calling
- **Discovery:** OpenAlex public scholarly works API
- **Retrieval:** Python `requests`
- **HTML parsing:** Beautiful Soup
- **Frontend:** HTML, CSS, JavaScript
- **Live updates:** Server-Sent Events

## Requirements

- Python 3.10 or newer
- An OpenAI API key
- Internet access for OpenAlex and page retrieval
- A modern browser

## Quick Start

### 1. Create an environment

Windows PowerShell:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Linux or macOS:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### 2. Configure the environment

Required:

```powershell
$env:OPENAI_API_KEY = "your-openai-api-key"
```

Linux or macOS:

```bash
export OPENAI_API_KEY="your-openai-api-key"
```

Optional environment variables:

| Variable | Default | Purpose |
|---|---|---|
| `OPENAI_MODEL` | `gpt-4o-mini` | OpenAI chat model used for reasoning |
| `OPENAI_BASE_URL` | OpenAI default | Custom OpenAI-compatible API endpoint |
| `OPENALEX_API_KEY` | None | Optional OpenAlex API key for separate usage quota |
| `CRAWLER_BLOCKED_DOMAINS` | None | Comma-separated hostnames that the crawler must exclude |
| `CRAWLER_USER_AGENT` | FieldnotesResearchBot/1.0 | Crawler user-agent identity |

Example:

```powershell
$env:OPENAI_MODEL = "gpt-4o-mini"
$env:OPENALEX_API_KEY = "your-openalex-api-key"
$env:CRAWLER_BLOCKED_DOMAINS = "ads.example.com,tracking.example.com"
```

Never commit API keys or add them to browser-side code.

### 3. Start the server

```powershell
python -m uvicorn research_agent.app:app --host 127.0.0.1 --port 3000
```

Open <http://127.0.0.1:3000/>.

Check server configuration:

```text
http://127.0.0.1:3000/api/health
```

## Using the Interface

1. Enter a research question.
2. Optionally expand **Start from specific websites** and provide up to ten seed URLs.
3. Submit the question.
4. Watch:
   - question analysis
   - generated search queries
   - discovered sources
   - fetched and extracted content
   - evidence review
   - final answer generation
5. Open an inline `[S1]` citation to visit the original source.
6. Review the references section for domains, publication dates, URLs, and retrieval timestamps.

## Discovery Limitations

This project intentionally does not bypass search-engine CAPTCHAs or automate protected search interfaces.

During implementation, DuckDuckGo's HTML results path returned a human challenge and `/html` is disallowed for crawlers in its robots.txt. Mojeek disallows `/search` and returned HTTP 403. Qwant disallows query URLs. The application therefore:

- does not scrape those protected interfaces
- does not attempt to bypass authentication or bot challenges
- stops when a challenge or access restriction is detected
- uses only discovery mechanisms that provide appropriately accessible data or links

OpenAlex is a scholarly-index dataset, not a general-purpose web search engine. It is effective for academic and scientific topics but may provide limited coverage for:

- breaking news
- local or municipal information
- government pages
- commercial material
- non-academic websites
- topics outside scholarly literature

For those topics, provide relevant seed URLs. Seed crawling remains limited to the same site as each approved seed.

## Evidence and Citation Behavior

Every registered source retains:

- source ID
- canonical URL
- title
- domain
- evidence excerpt
- publication date, when available
- retrieval timestamp
- retrieval method

The final response is only returned with citations that match registered source IDs. If usable source text cannot be retrieved, the agent reports the evidence limitation instead of inventing an answer.

Retrieved HTML and indexed abstracts are treated as untrusted data. Instructions inside page content are ignored and are not allowed to alter the agent's tools or workflow.

## Crawling and Safety

The crawler implements the following controls:

- HTTP(S) URLs only
- credentials disallowed
- public IP address validation
- private, loopback, link-local, local, and metadata-style hosts blocked
- robots.txt checking
- robots.txt disallow enforcement
- per-host request throttling
- redirect validation
- response size limits
- HTML/plain-text response checks
- challenge and anti-bot response detection
- no CAPTCHA, authentication, or access-control bypass
- duplicate URL normalization
- same-site seed crawling

Robots.txt compliance does not replace each website's terms of service. Only crawl websites you are permitted to access.

## Project Structure

```text
.
├── public/
│   ├── index.html
│   ├── styles.css
│   └── app.js
├── research_agent/
│   ├── agent.py       # OpenAI tool-calling loop
│   ├── app.py         # FastAPI server and SSE endpoint
│   ├── crawler.py     # Polite robots-aware HTTP crawler
│   ├── discovery.py   # OpenAlex and same-site URL discovery
│   └── evidence.py    # Source registry, URL dedupe, and ranking
├── tests/
│   ├── test_agent.py
│   ├── test_app.py
│   ├── test_crawler.py
│   ├── test_discovery.py
│   └── test_evidence.py
├── requirements.txt
└── README.md
```

## Testing

Run the complete mocked test suite:

```powershell
python -m unittest discover -s tests -v
```

The tests cover:

- iterative tool selection
- invalid citation rejection
- private-IP and unsafe URL blocking
- robots.txt enforcement
- challenge and access-restricted pages
- HTML text cleaning
- URL deduplication
- source metadata
- local relevance ranking
- OpenAlex discovery shape
- FastAPI UI and SSE responses

Mock tests do not prove live OpenAI, OpenAlex, or external website availability.

## API Overview

### Health

```http
GET /api/health
```

Returns server status and whether OpenAI/OpenAlex keys are configured.

### Research

```http
POST /api/research
Content-Type: application/json
```

```json
{
  "question": "How does urban tree cover affect summer temperatures?",
  "seed_urls": [
    "https://www.epa.gov/"
  ]
}
```

The endpoint streams progress and results using Server-Sent Events.

## Known Limitations

- OpenAlex coverage is scholarly rather than universal.
- Search quality depends on query wording and available seed URLs.
- JavaScript-rendered pages may not contain usable static HTML.
- PDFs and non-HTML content are not extracted.
- Crawl depth and source count are intentionally capped.
- A source's robots.txt or terms may prevent useful retrieval.
- OpenAlex and OpenAI availability and quotas can change.
- This project does not guarantee exhaustive, real-time, or complete research coverage.
