# Multi-Agent Research Crew

Research topics with a Streamlit interface and a CrewAI flow that gathers evidence, challenges its findings, retries specific gaps, and writes a report after the quality gate approves it.

![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![Streamlit 1.68.0](https://img.shields.io/badge/Streamlit-1.68.0-FF4B4B?logo=streamlit&logoColor=white)
![CrewAI 1.15.52](https://img.shields.io/badge/CrewAI-1.15.52-222222)

**Live demo:** Not deployed yet. Add the public Streamlit Community Cloud URL here after deployment.  
**CI and test badges:** Not shown; this repository currently has no CI workflow or automated test suite.

## What it does

- Runs market/data and practitioner/critic research tasks in parallel.
- Uses Tavily for web search and Firecrawl to scrape selected pages.
- Synthesizes the research, then runs a Devil's Advocate quality audit.
- Routes identified evidence gaps to targeted research, with a maximum of two repair attempts.
- Writes a Markdown report only after the quality gate approves the research.
- Saves approved reports to a local Markdown content queue and attempts an optional Notion sync.

## Architecture

```mermaid
flowchart LR
    User --> UI["Streamlit app (app.py)"]
    UI --> Flow["CrewAI SelfHealingResearchFlow"]

    Flow --> Market["Market & data researcher"]
    Flow --> Field["Practitioner & skeptic researcher"]
    Market --> Analyst["Strategic analyst"]
    Field --> Analyst

    Market --> Tavily["Tavily search"]
    Field --> Tavily
    Market --> Firecrawl["Firecrawl page scraper"]
    Field --> Firecrawl

    Analyst --> Gate["Devil's Advocate quality gate"]
    Gate -->|Gaps found; retries remain| Patch["Targeted gap researcher"]
    Patch --> Gate
    Gate -->|Approved| Writer["Executive report writer"]

    Writer --> Local["Local Markdown report and content_pipeline/"]
    Writer --> Notion["Notion API (optional)"]

    Gemini["Gemini LLM"] -. "agent inference" .-> Market
    Gemini -.-> Field
    Gemini -.-> Analyst
    Gemini -.-> Gate
    Gemini -.-> Patch
    Gemini -.-> Writer
```

The project does not use a database. The local Markdown output is not persistent storage when hosted on an ephemeral app filesystem.

## Engineering trade-offs

These are architectural trade-offs visible in the code, not claims of formal experiments comparing alternatives.

1. **Bounded self-repair:** The flow allows up to two targeted repair attempts to limit runaway retries and API use. An unbounded loop could keep trying to improve weak research, but risks uncontrolled calls; the fixed cap can reject a difficult topic.
2. **Parallel collection, ordered synthesis:** The market and practitioner tasks are marked asynchronous, while analysis, auditing, and report writing depend on earlier results. Running every task sequentially would simplify orchestration but delay collection; running synthesis before both findings are ready would lose context.
3. **Markdown queue plus optional Notion:** Markdown files are portable and easy to review without a database. A database or durable object store would persist hosted output better, but is not implemented; local files may disappear when the hosted container restarts.
4. **Hosted model and research tools:** Gemini, Tavily, and Firecrawl avoid operating local models and crawlers. Self-hosting those capabilities could reduce external service dependence, but is not implemented and would add operational requirements; the current choice requires credentials, network access, and provider quota or billing controls.

## Evaluation scorecard

| Measure | Result | How to reproduce or measure |
|---|---|---|
| Python syntax validation | Passed on 2026-12-14 with Python 3.12.16 | `.\.venv\Scripts\python.exe -m py_compile .\app.py .\crew.py .\flow.py .\notion_sync.py` |
| Unit/integration test pass rate | Not measured; no automated test suite is present | Add tests for approval, repair/re-audit, retry exhaustion, and audit parse failure. |
| Research evaluation accuracy | Not measured | Evaluate against a labeled set of research questions and expected source-backed findings. |
| End-to-end latency / p95 | Not measured | Time representative topics across repeated runs and report the workload and date. |
| Cost per 1,000 runs | Not measured | Measure provider usage for a defined topic workload; do not extrapolate without recording model and tool usage. |

No CI workflow is configured. The syntax check above is not a substitute for behavioral tests or a live run.

## Local setup

### Prerequisites

- Python 3.12
- API credentials for Gemini, Tavily, and Firecrawl
- Optional Notion integration credentials if you want Notion publishing

### Install and run

From the project root, create a virtual environment and install the pinned dependencies:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

The dependency manifest includes CrewAI's `google-genai` extra, required for its native Gemini provider.

Set the values in `.env`, then start the app:

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

On macOS/Linux, use `python3 -m venv .venv`, `.venv/bin/python -m pip install -r requirements.txt`, `cp .env.example .env`, and `.venv/bin/python -m streamlit run app.py`.

### Environment variables

| Variable | Required | Purpose |
|---|---|---|
| `GEMINI_API_KEY` | Yes | Gemini model access |
| `TAVILY_API_KEY` | Yes | Web search |
| `FIRECRAWL_API_KEY` | Yes | Full-page scraping |
| `NOTION_API_KEY` | No | Optional Notion publishing |
| `NOTION_DATABASE_ID` | No | Destination database for Notion publishing |

Never commit `.env` or Streamlit secrets. For Community Cloud, add secret values in the app's settings rather than the repository.

### Check command

There is no test suite yet. The available syntax check is:

```powershell
.\.venv\Scripts\python.exe -m py_compile .\app.py .\crew.py .\flow.py .\notion_sync.py
```

## Deployment

Deployment is pending. The intended host is [Streamlit Community Cloud](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy), using `app.py` as the entry point and Python 3.12. Configure the required API keys in the host's secrets settings before launching.

The app currently has no user authentication or per-user request limits. Anyone able to use a public deployment may trigger research runs against the configured API accounts. Set provider usage limits before sharing a public URL.

## Limitations

- No automated tests, CI workflow, or measured runtime/cost evaluation.
- The app makes external LLM, search, scraping, and optional Notion API calls.
- The local `content_pipeline/` directory and generated `report.md` are excluded from Git and are not durable hosted storage.
- The Streamlit UI displays run status and the final result; it does not display live per-agent events from the self-healing flow.
- No PostgreSQL or other database integration is implemented.

## Project structure

```text
.
├── app.py              # Streamlit UI
├── crew.py             # Agents, tools, CrewAI crew, local Markdown writer
├── flow.py             # Self-healing research flow and quality gate
├── notion_sync.py      # Optional Notion publishing
├── requirements.txt    # Pinned runtime dependencies
├── .env.example        # Secret-free local environment template
└── content_pipeline/   # Generated locally; ignored by Git
```

## License

No `LICENSE` file is currently included; reuse terms are not specified.
