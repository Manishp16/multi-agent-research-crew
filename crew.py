import os
import re
from datetime import datetime
from pathlib import Path
from dotenv import load_dotenv
from crewai import Agent, Task, Crew, Process, LLM
from crewai_tools import TavilySearchTool, FirecrawlScrapeWebsiteTool
from notion_sync import push_to_notion

load_dotenv()

# Use "gemini/gemini-3.5-flash-lite" (higher free RPM, great for parallel agents)
# or "gemini/gemini-3.8-flash" (deeper reasoning, lower RPM -> set max_rpm=4)
MODEL_NAME = "gemini/gemini-3.5-flash-lite"
MAX_RPM = 15

gemini_llm = LLM(
    model=MODEL_NAME,
    api_key=os.getenv("GEMINI_API_KEY"),
    temperature=0.3,
)

# Tools: Search for URLs + Scrape full article markdown
search_tool = TavilySearchTool(max_results=5, search_depth="basic")
scrape_tool = FirecrawlScrapeWebsiteTool()  # Reads FIRECRAWL_API_KEY automatically


def build_research_crew(topic: str, stream: bool = False) -> Crew:
    # --- PARALLEL RESEARCHER A: Market & Data ---
    market_researcher = Agent(
        role="Market & Data Researcher",
        goal="Find hard numbers, benchmarks, case studies, and authoritative reports",
        backstory="""You hunt for primary data, industry benchmarks, pricing, adoption stats,
        and credible reports. You use search to find top links, then scrape the 2 best
        full articles to pull exact numbers and quotes.""",
        tools=[search_tool, scrape_tool],
        llm=gemini_llm,
        max_iter=5,
        verbose=True,
    )

    # --- PARALLEL RESEARCHER B: Contrarian & Practitioners ---
    field_researcher = Agent(
        role="Practitioner & Skeptic Researcher",
        goal="Uncover real-world user complaints, failures, limitations, and edge cases",
        backstory="""You ignore marketing hype. You look for developer discussions, post-mortems,
        limitations, hidden costs, and why things fail in production. You scrape full
        discussions or deep-dive posts when snippets aren't enough.""",
        tools=[search_tool, scrape_tool],
        llm=gemini_llm,
        max_iter=5,
        verbose=True,
    )

    # --- AGENT 3: Strategic Analyst ---
    analyst = Agent(
        role="Strategic Analyst",
        goal="Synthesize market data and field realities into clear patterns and opportunities",
        backstory="""You take raw data and practitioner realities and find the true signal.
        You separate hype from reality and always ask 'so what does this mean?'""",
        llm=gemini_llm,
        verbose=True,
    )

    # --- AGENT 4: Devil's Advocate ---
    devils_advocate = Agent(
        role="Devil's Advocate",
        goal="Stress-test the analysis, expose weak assumptions, and identify counterarguments",
        backstory="""You are a ruthless critical thinker. Before any executive reads the
        final report, you challenge every conclusion, check for survivorship bias, point out
        missing evidence, and force the final recommendations to account for real risks.""",
        llm=gemini_llm,
        verbose=True,
    )

    # --- AGENT 5: Report Writer ---
    writer = Agent(
        role="Executive Report Writer",
        goal="Produce a crisp, balanced, decision-ready Markdown report",
        backstory="""You turn rigorous analysis and critical pushback into a clear report
        for busy decision-makers. No fluff. Every claim is grounded in the research.""",
        llm=gemini_llm,
        verbose=True,
    )

    # --- TASKS ---
    # Tasks 1 & 2 run in PARALLEL (async_execution=True)
    market_task = Task(
        description=f"""Research hard data, benchmarks, and leading examples for: {topic}
        1. Search for recent data, trends, and authoritative articles.
        2. Scrape up to 2 high-value articles in full to extract concrete numbers/facts.
        Include exact source URLs.""",
        expected_output="Data-backed findings with concrete stats and exact URLs.",
        agent=market_researcher,
        async_execution=True,
    )

    field_task = Task(
        description=f"""Research failures, criticisms, hidden costs, and practitioner feedback for: {topic}
        1. Search for real user experiences, limitations, and opposing views.
        2. Scrape up to 2 detailed reviews or technical critiques in full.
        Include exact source URLs.""",
        expected_output="Real-world limitations, failures, counter-perspectives, and exact URLs.",
        agent=field_researcher,
        async_execution=True,
    )

    # Task 3 waits for BOTH parallel tasks
    analysis_task = Task(
        description="""Synthesize the Market Research and Practitioner Findings. Identify:
        1. Top 3 validated patterns backed by data
        2. Where hype clashes with real-world reality
        3. The biggest underserved gap or opportunity""",
        expected_output="A structured strategic analysis citing evidence from both researchers.",
        agent=analyst,
        context=[market_task, field_task],
    )

    # Task 4: Devil's Advocate stress-test
    critique_task = Task(
        description="""Audit the Strategic Analysis brutally:
        1. Which claims lack strong evidence or rely on small samples?
        2. What major risks, regulatory/cost traps, or counterarguments were overlooked?
        3. Under what conditions would these recommendations fail?""",
        expected_output="A sharp risk audit and counter-analysis challenging the main conclusions.",
        agent=devils_advocate,
        context=[market_task, field_task, analysis_task],
    )

    # Task 5: Final Report (must remain synchronous: async_execution=False)
    report_task = Task(
        description="""Write the final Markdown report integrating the analysis AND the Devil's Advocate critique:
        1. **Executive Summary** (3 sentences max)
        2. **Key Findings** (data-backed bullet points)
        3. **Strategic Analysis & Opportunities**
        4. **Risks & Counterarguments** (from Devil's Advocate)
        5. **Actionable Recommendations**
        6. **Content Angles** (3 sharp LinkedIn/X post hooks based on this research)
        7. **Sources** (clickable markdown links)""",
        expected_output="A polished, decision-ready Markdown report with sources and content hooks.",
        agent=writer,
        context=[market_task, field_task, analysis_task, critique_task],
        output_file="report.md",
    )

    return Crew(
        agents=[market_researcher, field_researcher, analyst, devils_advocate, writer],
        tasks=[market_task, field_task, analysis_task, critique_task, report_task],
        process=Process.sequential,
        max_rpm=MAX_RPM,
        stream=stream,
        verbose=not stream,  # Keep terminal clean when streaming to UI
    )


# --- AUTOMATED PIPELINE ("q-os" / Obsidian / Content Queue) ---
def save_to_pipeline(topic: str, markdown_body: str, folder: str = "content_pipeline") -> Path:
    """Saves report with YAML frontmatter into a content-queue folder."""
    out_dir = Path(folder)
    out_dir.mkdir(parents=True, exist_ok=True)

    slug = re.sub(r"[^a-z0-9]+", "-", topic.lower()).strip("-")[:50]
    date_str = datetime.now().strftime("%Y-%m-%d")
    file_path = out_dir / f"{date_str}-{slug}.md"

    frontmatter = (
        f"---\n"
        f'title: "{topic}"\n'
        f"date: {date_str}\n"
        f"status: draft\n"
        f"source: multi-agent-research-crew\n"
        f"---\n\n"
    )
    file_path.write_text(frontmatter + markdown_body, encoding="utf-8")
    return file_path


if __name__ == "__main__":
    topic = input("What should the crew research? ")
    crew = build_research_crew(topic, stream=False)
    result = crew.kickoff()
    saved_path = save_to_pipeline(topic, result.raw)
    notion_url = push_to_notion(topic, result.raw, model_name=MODEL_NAME)
    print(f"\nLocal copy: {saved_path}")
    print(f"Notion page: {notion_url}")