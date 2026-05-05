"""
MCP Server for Job Agent
------------------------
This is the brain. It exposes tools that Claude can call
to search jobs, tailor resumes, apply, and track everything.

How it works:
  Claude Desktop <-> MCP Protocol <-> This server <-> Job platforms
"""

import asyncio
import json
from pathlib import Path
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp import types

from tools.search_jobs import search_jobs
from tools.tailor_resume import tailor_resume
from tools.apply_job import apply_to_job
from tools.track_jobs import (
    log_application,
    get_applications,
    get_stats,
    update_application_status,
)

BASE_DIR = Path(__file__).parent.parent

app = Server("job-agent")


# ─────────────────────────────────────────
# TOOL DEFINITIONS (what Claude can see)
# ─────────────────────────────────────────

@app.list_tools()
async def list_tools() -> list[types.Tool]:
    return [
        types.Tool(
            name="search_jobs",
            description="Search for jobs across Indeed, Adzuna, RemoteOK, LinkedIn, Naukri",
            inputSchema={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Job title or keywords"},
                    "location": {"type": "string", "description": "City or 'Remote'"},
                    "platforms": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Platforms to search: indeed, adzuna, remoteok, linkedin, naukri"
                    },
                    "max_results": {"type": "integer", "default": 20}
                },
                "required": ["query"]
            }
        ),
        types.Tool(
            name="tailor_resume",
            description="Use AI to tailor master resume for a specific job description",
            inputSchema={
                "type": "object",
                "properties": {
                    "job_title": {"type": "string"},
                    "company": {"type": "string"},
                    "job_description": {"type": "string"},
                    "generate_cover_letter": {"type": "boolean", "default": True}
                },
                "required": ["job_title", "company", "job_description"]
            }
        ),
        types.Tool(
            name="apply_to_job",
            description="Apply to a job using browser automation",
            inputSchema={
                "type": "object",
                "properties": {
                    "job_id": {"type": "string"},
                    "platform": {"type": "string", "description": "indeed | linkedin | generic"},
                    "job_url": {"type": "string"},
                    "tailored_resume_path": {"type": "string"}
                },
                "required": ["platform", "job_url"]
            }
        ),
        types.Tool(
            name="log_application",
            description="Save a job application to the database",
            inputSchema={
                "type": "object",
                "properties": {
                    "company": {"type": "string"},
                    "job_title": {"type": "string"},
                    "platform": {"type": "string"},
                    "job_url": {"type": "string"},
                    "status": {"type": "string", "default": "applied"},
                    "notes": {"type": "string"}
                },
                "required": ["company", "job_title", "platform", "job_url"]
            }
        ),
        types.Tool(
            name="get_applications",
            description="Get all logged job applications with filters",
            inputSchema={
                "type": "object",
                "properties": {
                    "status": {"type": "string", "description": "Filter by: applied, viewed, interview, rejected, offer"},
                    "limit": {"type": "integer", "default": 50}
                }
            }
        ),
        types.Tool(
            name="get_stats",
            description="Get summary stats: total applied, interviews, by platform, etc.",
            inputSchema={"type": "object", "properties": {}}
        ),
        types.Tool(
            name="update_status",
            description="Update status of an application (e.g. got interview)",
            inputSchema={
                "type": "object",
                "properties": {
                    "job_id": {"type": "integer"},
                    "status": {"type": "string"},
                    "notes": {"type": "string"}
                },
                "required": ["job_id", "status"]
            }
        ),
    ]


# ─────────────────────────────────────────
# TOOL HANDLERS (what actually runs)
# ─────────────────────────────────────────

@app.call_tool()
async def call_tool(name: str, arguments: dict) -> list[types.TextContent]:
    try:
        if name == "search_jobs":
            result = await search_jobs(**arguments)

        elif name == "tailor_resume":
            result = await tailor_resume(**arguments)

        elif name == "apply_to_job":
            result = await apply_to_job(**arguments)

        elif name == "log_application":
            result = await log_application(**arguments)

        elif name == "get_applications":
            result = await get_applications(**arguments)

        elif name == "get_stats":
            result = await get_stats()

        elif name == "update_status":
            result = await update_application_status(**arguments)

        else:
            result = {"error": f"Unknown tool: {name}"}

        return [types.TextContent(type="text", text=json.dumps(result, indent=2))]

    except Exception as e:
        return [types.TextContent(type="text", text=json.dumps({"error": str(e)}))]


# ─────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────

async def main():
    async with stdio_server() as (read_stream, write_stream):
        await app.run(read_stream, write_stream, app.create_initialization_options())

if __name__ == "__main__":
    asyncio.run(main())