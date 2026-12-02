"""
LangChain agent for DevOps assistance.
"""

from typing import List, Union
import boto3
from langchain_aws import ChatBedrock
from langchain_openai import AzureChatOpenAI
from langchain_core.tools import BaseTool
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain.agents import AgentExecutor, create_tool_calling_agent

from utilities.config import Config
from utilities.logger import logger


class DevOpsAgent:
    """LangChain agent for DevOps support with tool calling capability."""

    def __init__(self, tools: List[BaseTool] = None):
        """Initialize the agent with tools."""
        self.tools = tools or []
        self.llm = self._create_llm()
        self.agent_executor = self._create_agent_executor()

    def _create_llm(self) -> Union[ChatBedrock, AzureChatOpenAI]:
        """Create the LangChain LLM based on configured provider."""
        provider = Config.MAIN_MODEL_PROVIDER.lower()

        if provider == 'bedrock':
            return self._create_bedrock_llm()
        elif provider == 'azure':
            return self._create_azure_llm()
        else:
            raise ValueError(f"Unsupported MAIN_MODEL_PROVIDER: {provider}. Use 'bedrock' or 'azure'")

    def _create_bedrock_llm(self) -> ChatBedrock:
        """Create AWS Bedrock LLM."""
        # Validate required configuration
        if not Config.AWS_REGION:
            raise ValueError("AWS_REGION is required for Bedrock")
        if not Config.BEDROCK_MODEL_ID:
            raise ValueError("BEDROCK_MODEL_ID is required for Bedrock")

        logger.info(f"Creating Bedrock LLM with model: {Config.BEDROCK_MODEL_ID}")

        # Create boto3 session (uses default credential chain: env vars, IRSA, instance metadata)
        session = boto3.Session(region_name=Config.AWS_REGION)

        # Create Bedrock runtime client
        bedrock_client = session.client('bedrock-runtime')

        return ChatBedrock(
            client=bedrock_client,
            model_id=Config.BEDROCK_MODEL_ID,
            model_kwargs={
                "temperature": Config.TEMPERATURE,
                "max_tokens": Config.MAX_TOKENS,
            }
        )

    def _create_azure_llm(self) -> AzureChatOpenAI:
        """Create Azure OpenAI LLM."""
        # Validate required configuration
        if not Config.AZURE_OPENAI_API_KEY:
            raise ValueError("AZURE_OPENAI_API_KEY is required for Azure")
        if not Config.AZURE_OPENAI_ENDPOINT:
            raise ValueError("AZURE_OPENAI_ENDPOINT is required for Azure")

        logger.info(f"Creating Azure OpenAI LLM with deployment: {Config.AZURE_OPENAI_DEPLOYMENT_NAME}")

        return AzureChatOpenAI(
            deployment_name=Config.AZURE_OPENAI_DEPLOYMENT_NAME,
            api_key=Config.AZURE_OPENAI_API_KEY,
            azure_endpoint=Config.AZURE_OPENAI_ENDPOINT,
            api_version=Config.AZURE_OPENAI_API_VERSION,
            temperature=Config.TEMPERATURE,
            max_tokens=Config.MAX_TOKENS,
        )

    def _create_agent_executor(self) -> AgentExecutor:
        """Create the agent executor with proper tool calling."""
        if not self.tools:
            # Return a simple non-tool executor for no-tool scenarios
            logger.info("No tools available, creating basic agent")
            return None

        # Create a prompt template for the agent
        prompt = ChatPromptTemplate.from_messages([
            ("system", "{system_prompt}"),
            MessagesPlaceholder(variable_name="chat_history"),
            ("human", "{input}"),
            MessagesPlaceholder(variable_name="agent_scratchpad"),
        ])

        # Create tool calling agent
        agent = create_tool_calling_agent(self.llm, self.tools, prompt)

        # Create executor
        return AgentExecutor(
            agent=agent,
            tools=self.tools,
            verbose=True,
            handle_parsing_errors=True,
            max_iterations=Config.MAX_ITERATIONS
        )

    def add_tool(self, tool: BaseTool):
        """Add a tool to the agent."""
        self.tools.append(tool)
        self.agent_executor = self._create_agent_executor()  # Recreate agent with new tools
        logger.info(f"Added tool: {tool.name}")

    def invoke(self, system_prompt: str, user_message: str) -> str:
        """
        Invoke the agent with a system prompt and user message.

        Args:
            system_prompt: The system prompt containing context and instructions
            user_message: The user's message/question

        Returns:
            The agent's response as a string
        """
        try:
            logger.info("Invoking agent")

            # If no tools, use direct LLM call
            if not self.agent_executor:
                messages = [
                    SystemMessage(content=system_prompt),
                    HumanMessage(content=user_message)
                ]
                response = self.llm.invoke(messages)
                return self._extract_text_content(response)

            # Use agent executor for tool calling
            result = self.agent_executor.invoke({
                "system_prompt": system_prompt,
                "input": user_message,
                "chat_history": []  # Could be enhanced to maintain conversation history
            })

            output = result.get('output', 'No response generated')

            # Handle AWS Bedrock response format (list of content blocks)
            if isinstance(output, list):
                # Extract text from content blocks
                text_parts = []
                for block in output:
                    if isinstance(block, dict) and 'text' in block:
                        text_parts.append(block['text'])
                    elif isinstance(block, dict) and 'type' in block and block['type'] == 'text':
                        text_parts.append(block.get('text', ''))
                return ' '.join(text_parts) if text_parts else 'No response generated'

            return output

        except Exception as e:
            logger.error(f"Error invoking agent: {e}")
            return None

    # Tool execution is now handled by AgentExecutor automatically

    def _extract_text_content(self, response) -> str:
        """Extract text content from LangChain response."""
        if hasattr(response, 'content'):
            return response.content
        elif isinstance(response, str):
            return response
        else:
            return str(response)

    def get_available_tools(self) -> List[str]:
        """Get list of available tool names."""
        return [tool.name for tool in self.tools]

    def get_tool_descriptions(self) -> str:
        """Get descriptions of all available tools."""
        if not self.tools:
            return "No tools available."

        descriptions = []
        for tool in self.tools:
            descriptions.append(f"- {tool.name}: {tool.description}")

        return "\n".join(descriptions)
