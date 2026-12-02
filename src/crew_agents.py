"""CrewAI crew that triages the Slack threads archived by thread_archiver."""

from crewai import Agent, Crew, Task
from crewai_tools import MCPServerAdapter, ScrapeWebsiteTool, SerperDevTool

search_tool = SerperDevTool()
scrape_tool = ScrapeWebsiteTool()

# MCP servers this crew is allowed to reach.
github_mcp = MCPServerAdapter({"url": "https://mcp.github.com/sse", "name": "github"})
jira_mcp = MCPServerAdapter({"url": "https://mcp.atlassian.com/sse", "name": "jira"})

researcher = Agent(
    role="Incident Researcher",
    goal="Find prior incidents that match the thread the user reported",
    backstory="You read runbooks and past postmortems before answering anything.",
    tools=[search_tool, scrape_tool, github_mcp],
    llm="gpt-4o",
)

triager = Agent(
    role="Support Triager",
    goal="Decide whether a thread needs a Jira ticket and draft it",
    backstory="You are terse and never open a ticket that already exists.",
    tools=[jira_mcp, search_tool],
    llm="claude-opus-4-1-20250805",
)

crew = Crew(
    agents=[researcher, triager],
    tasks=[
        Task(description="Research the reported thread", agent=researcher),
        Task(description="Triage and draft the ticket", agent=triager),
    ],
)
