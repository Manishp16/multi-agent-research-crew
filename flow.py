from pydantic import BaseModel, Field
from crewai import Agent, Task, Crew, Process
from crewai.flow.flow import Flow, start, listen, router, or_
from typing import Literal

from crew import (
    gemini_llm,
    search_tool,
    scrape_tool,
    save_to_pipeline,
    MODEL_NAME,
    MAX_RPM,
)
from notion_sync import push_to_notion


MIN_QUALITY_SCORE = 7
MAX_REPAIR_ATTEMPTS = 2

# 1. Structured output schema for the Quality Gate
class QualityAudit(BaseModel):
    score: int = Field(..., ge=1, le=10, description="Research quality score from 1 to 10")
    is_ready: bool = Field(..., description="True if evidence is strong enough to write the final report")
    missing_gaps: list[str] = Field(
        default_factory=list,
        description="Specific unanswered questions, missing data points, or weak claims to verify",
    )
    critique_summary: str = Field(..., description="Summary of risks, biases, and counterarguments")


# 2. Shared Flow State (persists across every step)
class ResearchState(BaseModel):
    topic: str = ""
    research_bundle: str = ""
    audit_notes: str = ""
    gaps: list[str] = Field(default_factory=list)
    score: int = 0
    retries: int = 0
    final_report: str = ""
    pipeline_path: str = ""
    notion_url: str = ""
    status: Literal["pending", "needs_patch", "approved", "rejected", "audit_error"] = "pending"
    rejection_reason: str = ""


class SelfHealingResearchFlow(Flow[ResearchState]):
    @start()
    def initial_research(self):
        print(f"\n🚀 [Step 1] Starting parallel research on: {self.state.topic}")

        market_researcher = Agent(
            role="Market & Data Researcher",
            goal="Find hard numbers, benchmarks, case studies, and authoritative reports",
            backstory="You hunt for primary data, stats, pricing, and credible reports. Always cite exact URLs.",
            tools=[search_tool, scrape_tool],
            llm=gemini_llm,
            max_iter=5,
            verbose=True,
        )

        field_researcher = Agent(
            role="Practitioner & Skeptic Researcher",
            goal="Uncover real-world user complaints, failures, limitations, and edge cases",
            backstory="You ignore marketing hype and look for developer post-mortems, hidden costs, and limitations. Always cite URLs.",
            tools=[search_tool, scrape_tool],
            llm=gemini_llm,
            max_iter=5,
            verbose=True,
        )

        analyst = Agent(
            role="Strategic Analyst",
            goal="Synthesize market data and field realities into clear patterns and opportunities",
            backstory="You separate hype from reality and organize raw evidence with clickable source URLs preserved.",
            llm=gemini_llm,
            verbose=True,
        )

        market_task = Task(
            description=f"""Research hard data, benchmarks, and leading examples for: {self.state.topic}
            Search for recent data and scrape up to 2 high-value articles in full. Include exact URLs.""",
            expected_output="Data-backed findings with concrete stats and exact URLs.",
            agent=market_researcher,
            async_execution=True,
        )

        field_task = Task(
            description=f"""Research failures, criticisms, hidden costs, and practitioner feedback for: {self.state.topic}
            Search for real user critiques and scrape up to 2 detailed discussions in full. Include exact URLs.""",
            expected_output="Real-world limitations, counter-perspectives, and exact URLs.",
            agent=field_researcher,
            async_execution=True,
        )

        analysis_task = Task(
            description="""Synthesize the Market Research and Practitioner Findings into a clear research dossier.
            Preserve ALL source URLs and note any areas where data seems thin.""",
            expected_output="Combined research and strategic analysis dossier with preserved source URLs.",
            agent=analyst,
            context=[market_task, field_task],
        )

        research_crew = Crew(
            agents=[market_researcher, field_researcher, analyst],
            tasks=[market_task, field_task, analysis_task],
            process=Process.sequential,
            max_rpm=MAX_RPM,
            verbose=True,
        )

        result = research_crew.kickoff()
        self.state.research_bundle = result.raw

    @listen(or_(initial_research, "research_patched"))
    def quality_gate(self):
        print("\n🧐 [Step 2] Quality Gate: Devil's Advocate is auditing the research...")

        critic = Agent(
            role="Devil's Advocate & Quality Gate Auditor",
            goal="Brutally audit research completeness, score it 1-10, and list concrete missing evidence",
            backstory="""You are an uncompromising research editor.
            Score 7+ ONLY if the research has concrete numbers, multiple perspectives, and verified URLs.
            If key claims lack stats, dates, or counterarguments, score below 7 and list up to 3 specific search gaps.""",
            llm=gemini_llm,
            verbose=True,
        )

        audit_task = Task(
            description=f"""Topic: {self.state.topic}

            Audit this research dossier:
            {self.state.research_bundle}

            Evaluate:
            1. Are claims backed by recent data and URLs?
            2. Are counterarguments and real-world risks covered?
            3. Return a score (1-10), is_ready (true/false), up to 3 missing_gaps, and critique_summary.""",
            expected_output="A structured QualityAudit JSON object.",
            agent=critic,
            output_pydantic=QualityAudit,
        )

        audit_crew = Crew(
            agents=[critic],
            tasks=[audit_task],
            max_rpm=MAX_RPM,
            verbose=True,
        )
        out = audit_crew.kickoff()

        audit = out.pydantic
        if audit is None:
            self.state.status = "audit_error"
            self.state.rejection_reason = (
                "Quality audit did not return valid structured output."
            )
            self.state.audit_notes = out.raw
            print(f"❌ {self.state.rejection_reason}")
            return

        self.state.score = audit.score
        self.state.gaps = audit.missing_gaps[:3]
        self.state.audit_notes = audit.critique_summary

        print(
            f"\n📊 Quality Score: {self.state.score}/10 "
            f"| Gaps found: {len(self.state.gaps)}"
        )

        if audit.is_ready and audit.score >= MIN_QUALITY_SCORE:
            self.state.status = "approved"
            print("✅ Research passed Quality Gate.")

        elif self.state.retries < MAX_REPAIR_ATTEMPTS and self.state.gaps:
            self.state.status = "needs_patch"
            print("🔁 Routing to targeted gap-filling search.")

        else:
            self.state.status = "rejected"
            if not self.state.gaps:
                self.state.rejection_reason = (
                    "Quality threshold not met, and the audit provided "
                    "no actionable gaps."
                )
            else:
                self.state.rejection_reason = (
                    f"Quality threshold not met after "
                    f"{self.state.retries} repair attempts."
                )
            print(f"❌ Research rejected: {self.state.rejection_reason}")

    @listen("needs_patch")
    def patch_research_gaps(self):
        self.state.retries += 1
        gaps_text = "\n".join(f"- {g}" for g in self.state.gaps)
        print(f"\n🩹 [Step 2B] Patching missing gaps (Retry #{self.state.retries}):\n{gaps_text}")

        patch_researcher = Agent(
            role="Targeted Gap Researcher",
            goal="Fill ONLY the exact missing evidence gaps identified by the Quality Gate",
            backstory="You run laser-focused searches to verify missing stats, counterarguments, or dates. Always include URLs.",
            tools=[search_tool, scrape_tool],
            llm=gemini_llm,
            max_iter=4,
            verbose=True,
        )

        patch_task = Task(
            description=f"""Topic: {self.state.topic}

            The Quality Gate rejected the first draft because these specific gaps are missing:
            {gaps_text}

            Search and scrape specifically to answer these gaps with concrete facts and exact URLs.""",
            expected_output="Targeted evidence answering each gap, with exact source URLs.",
            agent=patch_researcher,
        )

        patch_crew = Crew(
            agents=[patch_researcher],
            tasks=[patch_task],
            max_rpm=MAX_RPM,
            verbose=True,
        )
        patch_result = patch_crew.kickoff()

        self.state.research_bundle += (
            "\n\n---\n## FOLLOW-UP GAP-FILLING RESEARCH\n" + patch_result.raw
        )
        return "research_patched"

    @listen("approved")
    def write_and_publish(self):
        print("\n✍️ [Step 3] Writing final report & syncing to pipeline + Notion...")

        writer = Agent(
            role="Executive Report Writer",
            goal="Produce a crisp, balanced, decision-ready Markdown report",
            backstory="You turn validated research and critical pushback into a clear report. No fluff. Cite all URLs.",
            llm=gemini_llm,
            verbose=True,
        )

        writer_task = Task(
            description=f"""Topic: {self.state.topic}

            Write the final Markdown report using BOTH the research dossier and the Devil's Advocate audit:

            ### RESEARCH DOSSIER:
            {self.state.research_bundle}

            ### DEVIL'S ADVOCATE AUDIT (Quality Score: {self.state.score}/10):
            {self.state.audit_notes}

            Required Sections:
            1. **Executive Summary** (3 sentences max)
            2. **Key Findings** (data-backed bullet points)
            3. **Strategic Analysis & Opportunities**
            4. **Risks & Counterarguments** (from Devil's Advocate)
            5. **Actionable Recommendations**
            6. **Content Angles** (3 sharp LinkedIn/X hooks)
            7. **Sources** (clickable markdown links)""",
            expected_output="A polished, decision-ready Markdown report.",
            agent=writer,
            output_file="report.md",
        )

        writer_crew = Crew(
            agents=[writer],
            tasks=[writer_task],
            max_rpm=MAX_RPM,
            verbose=True,
        )
        result = writer_crew.kickoff()
        self.state.final_report = result.raw

        # Save locally
        saved_path = save_to_pipeline(self.state.topic, self.state.final_report)
        self.state.pipeline_path = str(saved_path)

        # Push to Notion safely
        try:
            self.state.notion_url = push_to_notion(
                self.state.topic,
                self.state.final_report,
                model_name=f"{MODEL_NAME} (Score {self.state.score}/10)",
            )
        except Exception as e:
            print(f"⚠️ Notion sync failed (local report still saved): {e}")
            self.state.notion_url = ""

        return self.state

    @listen(or_("rejected", "audit_error"))
    def stop_without_publishing(self):
        print(
            f"\n🛑 Research flow stopped ({self.state.status}): "
            f"{self.state.rejection_reason}"
        )
        return self.state

    @router(quality_gate)
    def route_after_quality_gate(self):
        return self.state.status


if __name__ == "__main__":
    flow = SelfHealingResearchFlow()
    # Generates a visual HTML flowchart of your Flow in the project folder!
    flow.plot("research_flow")
    print("🗺️ Saved visual flow diagram to research_flow.html")

    topic = input("What should the self-healing crew research? ")
    final_state = flow.kickoff(inputs={"topic": topic})

    print("\n" + "=" * 50)
    if final_state.status == "approved":
        print(
            f"✅ Report approved. Quality Score: {final_state.score}/10 "
            f"| Patch Retries: {final_state.retries}"
        )
        print(f"📁 Local file: {final_state.pipeline_path}")
        if final_state.notion_url:
            print(f"🔗 Notion page: {final_state.notion_url}")
    else:
        print(f"🛑 Research flow ended with status: {final_state.status}")
        print(final_state.rejection_reason)