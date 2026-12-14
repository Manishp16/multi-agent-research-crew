import streamlit as st

st.set_page_config(page_title="Multi-Agent Research Crew", page_icon="🤖", layout="wide")
st.title("Multi-Agent Research Crew")
st.caption("Parallel Gemini Agents • Tavily Search • Firecrawl Full-Page Scraper • Devil's Advocate")

topic = st.text_input(
    "Research Topic",
    placeholder="e.g., How are startups using agentic workflows to replace traditional SaaS tools?",
)

if st.button("Launch Research Crew", type="primary", disabled=not topic.strip()):
    with st.status("Research flow is running...", expanded=True) as status:
        from flow import SelfHealingResearchFlow

        flow = SelfHealingResearchFlow()
        final_state = flow.kickoff(inputs={"topic": topic})

        if final_state.status == "approved":
            status.update(
                label=f"Approved — quality score {final_state.score}/10",
                state="complete",
                expanded=False,
            )
        else:
            status.update(
                label=f"Research stopped: {final_state.status}",
                state="error",
                expanded=True,
            )

    if final_state.status == "approved":
        st.subheader("Final report")
        st.markdown(final_state.final_report)
        st.caption(f"Saved to: {final_state.pipeline_path}")

        st.download_button(
            label="Download report.md",
            data=final_state.final_report,
            file_name="report.md",
            mime="text/markdown",
        )

        if final_state.notion_url:
            st.link_button("Open report in Notion", final_state.notion_url)
    else:
        st.error(final_state.rejection_reason)