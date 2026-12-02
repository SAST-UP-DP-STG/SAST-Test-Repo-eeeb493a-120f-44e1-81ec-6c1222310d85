"""LangGraph agent that answers on-call questions over the archived threads."""

from langchain_mcp_adapters.client import MultiServerMCPClient
from langchain_openai import ChatOpenAI
from langgraph.prebuilt import create_react_agent

ONCALL_SYSTEM_PROMPT = """You are the on-call assistant for the platform team.
Answer only from the runbooks and archived threads you are given.
If you do not find an answer, say so and name the runbook you checked.
Never invent a rollback command."""

mcp_client = MultiServerMCPClient(
    {
        "argocd": {"command": "argocd-mcp", "args": ["stdio"], "transport": "stdio"},
        "splunk": {"url": "https://splunk-mcp.internal/sse", "transport": "sse"},
        "confluence": {"url": "https://mcp.atlassian.com/confluence", "transport": "sse"},
    }
)

model = ChatOpenAI(model="gpt-4.1-mini", temperature=0)

oncall_agent = create_react_agent(
    model,
    tools=mcp_client.get_tools(),
    prompt=ONCALL_SYSTEM_PROMPT,
    name="oncall_assistant",
)
