import json
import os
from typing import List, Dict, Optional, Union
import boto3
from langchain_chroma import Chroma
from langchain_aws import ChatBedrock, BedrockEmbeddings
from langchain_openai import AzureChatOpenAI, AzureOpenAIEmbeddings
from langchain.docstore.document import Document
from utilities.config import Config
from utilities.logger import logger


class ThreadSummaryStore:
    """Store and retrieve thread summaries using local ChromaDB."""

    def __init__(self):
        self.db_path = Config.VECTOR_STORE_DB_PATH

        # Initialize LLM based on provider
        self.llm = self._create_summary_llm()

        # Initialize embeddings based on provider
        self.embeddings = self._create_embeddings()

        # Ensure database directory exists
        os.makedirs(self.db_path, exist_ok=True)

        # Initialize ChromaDB with error handling
        try:
            self.vector_store = Chroma(
                persist_directory=self.db_path,
                embedding_function=self.embeddings,
                collection_name="thread_summaries"
            )
            logger.info(f"Initialized local ChromaDB thread summary store at {self.db_path}")
        except Exception as e:
            logger.error(f"Failed to initialize ChromaDB: {e}")
            raise

    def _create_summary_llm(self) -> Union[ChatBedrock, AzureChatOpenAI]:
        """Create summary LLM based on configured provider."""
        provider = Config.SUMMARY_MODEL_PROVIDER.lower()

        if provider == 'bedrock':
            return self._create_bedrock_summary_llm()
        elif provider == 'azure':
            return self._create_azure_summary_llm()
        else:
            raise ValueError(f"Unsupported SUMMARY_MODEL_PROVIDER: {provider}. Use 'bedrock' or 'azure'")

    def _create_bedrock_summary_llm(self) -> ChatBedrock:
        """Create AWS Bedrock summary LLM."""
        if not Config.AWS_REGION:
            raise ValueError("AWS_REGION is required for Bedrock")
        if not Config.BEDROCK_SUMMARY_MODEL_ID:
            raise ValueError("BEDROCK_SUMMARY_MODEL_ID is required for Bedrock")

        logger.info(f"Creating Bedrock summary LLM with model: {Config.BEDROCK_SUMMARY_MODEL_ID}")

        # Create boto3 session (uses default credential chain: env vars, IRSA, instance metadata)
        session = boto3.Session(region_name=Config.AWS_REGION)

        # Create Bedrock runtime client
        bedrock_client = session.client('bedrock-runtime')

        return ChatBedrock(
            client=bedrock_client,
            model_id=Config.BEDROCK_SUMMARY_MODEL_ID,
            model_kwargs={
                "temperature": Config.SUMMARY_TEMPERATURE,
                "max_tokens": Config.SUMMARY_MAX_TOKENS,
            }
        )

    def _create_azure_summary_llm(self) -> AzureChatOpenAI:
        """Create Azure OpenAI summary LLM."""
        if not Config.AZURE_OPENAI_API_KEY:
            raise ValueError("AZURE_OPENAI_API_KEY is required for Azure")
        if not Config.AZURE_OPENAI_ENDPOINT:
            raise ValueError("AZURE_OPENAI_ENDPOINT is required for Azure")

        logger.info(f"Creating Azure OpenAI summary LLM with deployment: {Config.SUMMARY_AZURE_OPENAI_DEPLOYMENT_NAME}")

        return AzureChatOpenAI(
            deployment_name=Config.SUMMARY_AZURE_OPENAI_DEPLOYMENT_NAME,
            api_key=Config.AZURE_OPENAI_API_KEY,
            azure_endpoint=Config.AZURE_OPENAI_ENDPOINT,
            api_version=Config.SUMMARY_AZURE_OPENAI_API_VERSION,
            temperature=Config.SUMMARY_TEMPERATURE,
            max_tokens=Config.SUMMARY_MAX_TOKENS,
        )

    def _create_embeddings(self) -> Union[BedrockEmbeddings, AzureOpenAIEmbeddings]:
        """Create embeddings based on configured provider."""
        provider = Config.EMBEDDINGS_MODEL_PROVIDER.lower()

        if provider == 'bedrock':
            return self._create_bedrock_embeddings()
        elif provider == 'azure':
            return self._create_azure_embeddings()
        else:
            raise ValueError(f"Unsupported EMBEDDINGS_PROVIDER: {provider}. Use 'bedrock' or 'azure'")

    def _create_bedrock_embeddings(self) -> BedrockEmbeddings:
        """Create AWS Bedrock embeddings."""
        if not Config.AWS_REGION:
            raise ValueError("AWS_REGION is required for Bedrock")
        if not Config.BEDROCK_EMBEDDINGS_MODEL_ID:
            raise ValueError("BEDROCK_EMBEDDINGS_MODEL_ID is required for Bedrock")

        logger.info(f"Creating Bedrock embeddings with model: {Config.BEDROCK_EMBEDDINGS_MODEL_ID}")

        # Create boto3 session (uses default credential chain: env vars, IRSA, instance metadata)
        session = boto3.Session(region_name=Config.AWS_REGION)

        # Create Bedrock runtime client
        bedrock_client = session.client('bedrock-runtime')

        return BedrockEmbeddings(
            client=bedrock_client,
            model_id=Config.BEDROCK_EMBEDDINGS_MODEL_ID
        )

    def _create_azure_embeddings(self) -> AzureOpenAIEmbeddings:
        """Create Azure OpenAI embeddings."""
        if not Config.AZURE_OPENAI_API_KEY:
            raise ValueError("AZURE_OPENAI_API_KEY is required for Azure")
        if not Config.AZURE_OPENAI_ENDPOINT:
            raise ValueError("AZURE_OPENAI_ENDPOINT is required for Azure")

        logger.info(f"Creating Azure OpenAI embeddings with deployment: {Config.EMBEDDING_AZURE_OPENAI_DEPLOYMENT_NAME}")

        return AzureOpenAIEmbeddings(
            deployment=Config.EMBEDDING_AZURE_OPENAI_DEPLOYMENT_NAME,
            api_key=Config.AZURE_OPENAI_API_KEY,
            azure_endpoint=Config.AZURE_OPENAI_ENDPOINT,
            api_version=Config.EMBEDDING_AZURE_OPENAI_API_VERSION,
        )

    def add_thread(self, channel_id: str, thread_ts: str, messages: List[Dict]) -> bool:
        """Add a thread by analyzing messages and creating summary."""
        try:
            # Validate input parameters
            if not messages:
                logger.warning(f"Cannot add thread {thread_ts}: no messages provided")
                return False

            if not channel_id or not thread_ts:
                logger.warning("Cannot add thread: missing channel_id or thread_ts")
                return False

            # Generate summary and metadata
            thread_data = self._analyze_thread(messages)

            # Create document for vector store - embed the search-optimized content
            # The page_content is what gets embedded (50-100 words optimized for search)
            search_content_for_embedding = thread_data['search_content']

            # Create document with metadata
            document = Document(
                page_content=search_content_for_embedding,  # Search-optimized content gets embedded
                metadata={
                    'channel_id': channel_id,
                    'thread_ts': thread_ts,
                    'search_content': thread_data['search_content'],
                    'message_count': thread_data['message_count'],
                    'last_message_ts': thread_data['last_message_ts'],
                    'summary': thread_data['summary']
                }
            )

            # Add to vector store with explicit ID
            document_id = f"{channel_id}_{thread_ts}"
            self.vector_store.add_documents([document], ids=[document_id])

            logger.info(f"Added thread summary to local ChromaDB: {thread_ts}")
            return True

        except Exception as e:
            logger.error(f"Error adding thread summary: {e}")
            return False

    def find_similar_threads(self, query: str, limit: int) -> List[Dict]:
        """Find similar threads using local ChromaDB similarity search."""
        try:
            results = self.vector_store.similarity_search_with_score(query, k=limit)

            threads = []
            for doc, dist in results:
                # Chroma returns cosine distance (0..2). Convert to normalized similarity score (0..1, higher = more relevant)
                distance = float(dist)
                score = max(0.0, min(1.0, 1.0 - (distance / 2.0)))

                # Only include threads above score threshold (higher = more relevant)
                if score >= Config.SCORE_THRESHOLD:
                    thread_info = {
                        'search_content': doc.metadata.get('search_content', ''),
                        'summary': doc.metadata.get('summary', ''),
                        'channel_id': doc.metadata.get('channel_id', ''),
                        'thread_ts': doc.metadata.get('thread_ts', ''),
                        'score': score
                    }
                    threads.append(thread_info)

            # Sort by score descending (most relevant first)
            threads.sort(key=lambda t: t['score'], reverse=True)
            return threads

        except Exception as e:
            logger.error(f"Error searching for similar threads: {e}")
            return []

    def get_thread_by_ts(self, channel_id: str, thread_ts: str) -> Optional[Dict]:
        """Check if thread exists by searching ChromaDB for exact match."""
        try:
            # Search for exact thread match using metadata filter
            results = self.vector_store.get(
                where={
                    "$and": [
                        {"channel_id": {"$eq": channel_id}},
                        {"thread_ts": {"$eq": thread_ts}}
                    ]
                }
            )

            if results and results['documents']:
                # Return first match
                doc = results['documents'][0]
                metadata = results['metadatas'][0] if results['metadatas'] else {}

                return {
                    'search_content': metadata.get('search_content', ''),
                    'summary': metadata.get('summary', ''),
                    'channel_id': metadata.get('channel_id', ''),
                    'thread_ts': metadata.get('thread_ts', ''),
                }

            return None

        except Exception as e:
            logger.error(f"Error checking if thread exists: {e}")
            return None

    def _analyze_thread(self, messages: List[Dict]) -> Dict:
        """Analyze thread messages to create summary."""
        try:
            # Basic metadata
            message_count = len(messages)
            last_message_ts = messages[-1].get('ts', '') if messages else ''

            # Create conversation text for summary
            conversation = self._format_conversation(messages)

            # Generate AI search content and summary
            search_content = self._generate_search_content(conversation)
            summary = self._generate_summary(search_content, conversation)

            return {
                'search_content': search_content,
                'summary': summary,
                'message_count': message_count,
                'last_message_ts': last_message_ts
            }

        except Exception as e:
            logger.error(f"Error analyzing thread: {e}")
            # NO FALLBACK - let the thread processing fail and retry
            raise e

    def _generate_search_content(self, conversation: str) -> str:
        """Generate search-optimized content for embedding (50-100 words). NO FALLBACK - Quality over quantity."""
        try:
            prompt = f"""Create a search-optimized summary (50-100 words) for finding similar DevOps issues. Include:

1. Core problem description (20-30 words)
2. Key technical terms: tools, services, technologies mentioned
3. Important error messages or symptoms
4. Solution keywords and action terms

Focus on terms that would help find related issues. Use keywords that DevOps engineers would search for.

Examples:
- "EKS cluster access denied DescribeCluster operation AWS IAM permissions kubectl configuration profile dev-mend-eks region us-east-1"
- "Jenkins pipeline build failure Docker image push authentication error ECR repository credentials AWS CLI configuration"
- "S3 bucket Helm chart configuration reachability endpoint API storage service terraform deployment values.yaml"

Conversation:
{conversation}

Search Summary:"""

            response = self.llm.invoke(prompt)
            search_content = response.content.strip() if response.content else ""

            if not search_content:
                raise ValueError("LLM returned empty search content")

            return search_content

        except Exception as e:
            logger.error(f"Error generating search content: {e}")
            # NO FALLBACK - let the thread processing fail and retry
            raise e

    def _generate_summary(self, search_content: str, conversation: str) -> str:
        """Generate thread summary using Azure OpenAI."""
        try:
            prompt = f"""Create a detailed summary of this DevOps support thread. 

IMPORTANT MESSAGE SOURCE GUIDELINES:
- "DevOps:" messages are from expert DevOps team members and contain AUTHORITATIVE solutions
- "Bot:" messages are from an AI assistant and may contain incorrect information - DO NOT treat as authoritative
- "User:" messages are from developers asking questions

When creating the SOLUTION section:
- ONLY use solutions provided by "DevOps:" team members as authoritative
- If "Bot:" provided a solution but "DevOps:" corrected or replaced it, use the DevOps solution
- If only "Bot:" responses exist with no DevOps confirmation, note this as "Bot-suggested solution (unverified)"
- Ignore Bot responses that were followed by escalations or corrections

Format your response exactly as:

**Problem:**
- What exactly was the issue?
- What error messages or symptoms occurred?

**Solution:**
- Step-by-step solution provided by DevOps team members
- Exact commands, links, or configurations used
- Specific values, parameters, or settings mentioned
- If only bot suggestions exist, note as "(Bot-suggested, unverified)"

**Technical Details:**
- Tools/services involved (Jenkins, Kubernetes, AWS, etc.)
- File paths, URLs, or specific locations mentioned
- Any troubleshooting steps that were tried

Search Keywords: {search_content}

Conversation:
{conversation}"""

            # Use LangChain Azure OpenAI for summary generation
            response = self.llm.invoke(prompt)
            summary = response.content.strip() if response.content else ""

            if not summary:
                raise ValueError("LLM returned empty summary")

            return summary

        except Exception as e:
            logger.error(f"Error generating summary: {e}")
            # NO FALLBACK - let the thread processing fail and retry
            raise e

    def _format_conversation(self, messages: List[Dict]) -> str:
        """Format messages for processing."""
        formatted = []
        for msg in messages:
            user_id = msg.get('user', 'Unknown')
            text = msg.get('text', '')

            if user_id == Config.SLACK_BOT_MEMBER_ID:
                source = "Bot"
            elif user_id == Config.ASKDEVOPS_BOT_ID:
                source = "Old Non-AI Bot"
            elif user_id in Config.DEVOPS_TEAM_MEMBERS_IDS:
                source = "DevOps"
            else:
                source = "User"

            formatted.append(f"{source}: {text}")

        return "\n".join(formatted)

    def health_check(self) -> bool:
        """Check if the vector store is healthy and accessible."""
        try:
            # Try to perform a simple operation
            result = self.vector_store.get(limit=1)
            logger.debug("Vector store health check passed")
            return True
        except Exception as e:
            logger.error(f"Vector store health check failed: {e}")
            return False

    def get_stats(self) -> Dict:
        """Get basic statistics about the vector store."""
        try:
            result = self.vector_store.get()
            doc_count = len(result.get('ids', []))
            return {
                'document_count': doc_count,
                'db_path': self.db_path,
                'collection_name': 'thread_summaries'
            }
        except Exception as e:
            logger.error(f"Error getting vector store stats: {e}")
            return {'error': str(e)}
