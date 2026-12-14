import os
from datetime import datetime
from dotenv import load_dotenv
from notion_client import Client

load_dotenv()

NOTION_API_VERSION = "2026-12-01"


def get_notion_client() -> Client:
    token = os.getenv("NOTION_API_KEY")
    if not token:
        raise ValueError("Missing NOTION_API_KEY in .env")
    return Client(auth=token, notion_version=NOTION_API_VERSION)


def get_data_source_info(notion: Client, database_id: str) -> tuple[str, dict]:
    """Resolves the database's primary data_source_id and its property schema."""
    db = notion.databases.retrieve(database_id=database_id)
    data_sources = db.get("data_sources", [])
    if not data_sources:
        raise RuntimeError(
            "No data sources found. Make sure you connected your integration via ••• -> Connections."
        )
    data_source_id = data_sources[0]["id"]
    ds = notion.data_sources.retrieve(data_source_id=data_source_id)
    return data_source_id, ds.get("properties", {})


def push_to_notion(topic: str, markdown_body: str, model_name: str = "Gemini") -> str:
    """Creates a new Notion page inside your Research Database using native Markdown."""
    database_id = os.getenv("NOTION_DATABASE_ID")
    if not database_id:
        raise ValueError("Missing NOTION_DATABASE_ID in .env")

    notion = get_notion_client()
    data_source_id, schema = get_data_source_info(notion, database_id)

    # Dynamically find the Title column (usually "Name")
    title_col = next(
        (name for name, meta in schema.items() if meta.get("type") == "title"),
        "Name",
    )

    properties = {
        title_col: {"title": [{"type": "text", "text": {"content": topic[:200]}}]},
    }

    # Populate optional columns only if they exist in your database
    if "Date" in schema and schema["Date"].get("type") == "date":
        properties["Date"] = {"date": {"start": datetime.now().strftime("%Y-%m-%d")}}

    if "Status" in schema:
        status_type = schema["Status"].get("type")
        if status_type == "select":
            properties["Status"] = {"select": {"name": "Draft"}}
        elif status_type == "status":
            properties["Status"] = {"status": {"name": "Draft"}}

    if "Model" in schema and schema["Model"].get("type") == "rich_text":
        properties["Model"] = {
            "rich_text": [{"type": "text", "text": {"content": model_name}}]
        }

    # Create the page with Notion-flavored Markdown (v2)
    page = notion.pages.create(
        parent={"type": "data_source_id", "data_source_id": data_source_id},
        icon={"type": "emoji", "emoji": "🔬"},
        properties=properties,
        markdown=markdown_body,
        markdown_version="v2",
    )

    return page["url"]


if __name__ == "__main__":
    # Quick standalone test (costs 0 AI credits!)
    test_md = (
        "## Executive Summary\n"
        "Test connection from VS Code to Notion Education Plus!\n\n"
        "### Key Findings\n"
        "- Native Markdown works.\n"
        "- **Zero** manual block conversion needed.\n"
    )
    url = push_to_notion("Test Research Entry", test_md, model_name="Test")
    print(f"✅ Success! View your test page in Notion:\n{url}")