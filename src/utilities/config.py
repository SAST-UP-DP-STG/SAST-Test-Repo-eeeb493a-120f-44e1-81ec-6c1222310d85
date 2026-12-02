import os
from typing import TypeVar
from dotenv import load_dotenv

T = TypeVar('T')


class Config:
    @classmethod
    def _convert_type(cls, value: str, default_value: T) -> T:
        target_type = type(default_value)
        if target_type == bool:
            return value.lower() in ('true', '1', 'yes')
        return target_type(value)

    @classmethod
    def load_environment_variables(cls) -> None:
        load_dotenv()
        for key, default_value in cls.__dict__.items():
            if not callable(default_value) and not key.startswith('__'):
                env_value = os.getenv(key)
                if env_value is not None:
                    try:
                        converted_value = cls._convert_type(
                            env_value, default_value)
                        setattr(cls, key, converted_value)
                    except ValueError:
                        setattr(cls, key, default_value)
                else:
                    setattr(cls, key, default_value)

    LOG_LEVEL = 'INFO'

    # Provider Selection (options: 'azure' or 'bedrock')
    MAIN_MODEL_PROVIDER = 'bedrock'
    SUMMARY_MODEL_PROVIDER = 'azure'
    EMBEDDINGS_MODEL_PROVIDER = 'azure'

    # AWS Bedrock Configuration
    AWS_REGION = 'us-east-1'

    # AWS Bedrock Model Configuration (using inference profiles)
    BEDROCK_MODEL_ID = 'us.anthropic.claude-sonnet-4-5-20250929-v1:0'
    BEDROCK_SUMMARY_MODEL_ID = 'us.anthropic.claude-haiku-4-5-20251001-v1:0'
    BEDROCK_EMBEDDINGS_MODEL_ID = 'amazon.titan-embed-text-v2:0'

    # Azure OpenAI Configuration
    AZURE_OPENAI_ENDPOINT = ''
    AZURE_OPENAI_API_KEY = ''
    AZURE_OPENAI_API_VERSION = '2024-12-01-preview'
    AZURE_OPENAI_DEPLOYMENT_NAME = 'gpt-4o'

    # Azure OpenAI Summarization Configuration
    SUMMARY_AZURE_OPENAI_API_VERSION = '2024-12-01-preview'
    SUMMARY_AZURE_OPENAI_DEPLOYMENT_NAME = 'gpt-4.1-mini'

    # Azure OpenAI Embeddings Configuration
    EMBEDDING_AZURE_OPENAI_API_VERSION = '2024-12-01-preview'
    EMBEDDING_AZURE_OPENAI_DEPLOYMENT_NAME = 'text-embedding-3-small'

    # Local Vector Database Configuration
    VECTOR_STORE_DB_PATH = '/app/chroma_db'

    # Model Invocation Parameters
    MAX_TOKENS = 4000
    TEMPERATURE = 0.1

    # Thread Summary Parameters
    SUMMARY_MAX_TOKENS = 1000
    SUMMARY_TEMPERATURE = 0.0

    # Search Configuration
    # SCORE_THRESHOLD applies to normalized semantic similarity score (0.0..1.0)
    SCORE_THRESHOLD = 0.5
    MAX_NUM_OF_SIMILAR_THREADS = 3

    SLACK_CLIENT_TOKEN = ''
    SLACK_SOCKET_TOKEN = ''
    ONCALL_GROUP_ID = 'S0694E6NQTY'
    ONCALL_TAG = None
    ASKDEVOPS_BOT_ID = 'U07EXANFS1J'
    MESSAGE_AGE_LIMIT_SECS = 600  # 10 minutes
    THREAD_AGE_LIMIT_SECS = 24 * 60 * 60  # 24 hours
    MAX_USER_MESSAGE_LENGTH = 4000
    ALLOWED_CHANNELS = ['C0136F52R1B', 'C07EV2GEFGA', 'G012MS0MMDW', 'C07JE5P9AFL']  # askdevops, test-askdevops, devops, devops-alerts - keep the PROD channel in position 0!
    MAX_NUM_OF_MESSAGES_IN_CONTEXT = 40
    MAX_ITERATIONS = 10

    SLACK_BOT_MEMBER_ID = 'U0864Q2FFNF'
    DEVOPS_TEAM_MEMBERS_IDS = ['U05PZD49ZFG', 'U078KTCB29E', 'U02GD4X32HK', 'U07EJ1SUF3N', 'U07CT187GNS', 'U07K8JSL2EP', 'U09CCL98YHK', 'U0A5WKD2ACB']
    # DEVOPS_TEAM_MEMBERS_IDS = ['U05PZD49ZFG', 'U078KTCB29E', 'U02GD4X32HK', 'U07EJ1SUF3N', 'U07CT187GNS', 'U07K8JSL2EP', 'U06FVC04DUM', 'U06256P4M2R', 'U04GZ1WN8F3', 'UKMGJKYBA', 'U02LC9A5XEH']

    # JIRA Configuration
    JIRA_CREATE_TICKET_URL = 'https://mend-io.atlassian.net/secure/CreateIssue.jspa?issuetype=10269&pid=10202'

    # Thread Saving Configuration
    STARTUP_RECOVERY_HOURS = 12  # Look back X hours on startup for unsaved threads

    # ArgoCD Configuration
    PRD_ARGOCD_BASE_URL = 'https://argocd-prd.mend.io'
    PRD_ARGOCD_API_TOKEN = ''
    DEV_ARGOCD_BASE_URL = 'https://argocd-dev.mend.io'
    DEV_ARGOCD_API_TOKEN = ''

    # GitHub Configuration
    GITHUB_APP_ID = '1765584'
    GITHUB_APP_PRIVATE_KEY = ''
    GITHUB_REPOSITORY = 'mend/infra'
    GITHUB_BASE_BRANCH = 'main'


Config.load_environment_variables()
Config.ONCALL_TAG = f'<!subteam^{Config.ONCALL_GROUP_ID}>'
