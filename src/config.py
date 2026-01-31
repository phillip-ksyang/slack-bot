"""Configuration settings for the Slack Policy Agent."""
from pydantic_settings import BaseSettings
from pydantic import Field


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    # Slack credentials
    slack_bot_token: str = Field(..., description="Slack Bot User OAuth Token (xoxb-...)")
    slack_app_token: str = Field(..., description="Slack App-Level Token (xapp-...)")
    slack_signing_secret: str = Field(..., description="Slack Signing Secret")

    # Notion credentials
    notion_api_key: str = Field(..., description="Notion Integration Token")
    notion_database_ids: list[str] = Field(
        default_factory=list,
        description="List of Notion database IDs to index"
    )
    notion_page_ids: list[str] = Field(
        default_factory=list,
        description="List of Notion page IDs to index"
    )

    # Claude API
    anthropic_api_key: str = Field(..., description="Anthropic API Key")
    claude_model: str = Field(
        default="claude-sonnet-4-20250514",
        description="Claude model to use"
    )

    # Bot configuration
    bot_name: str = Field(default="피플이", description="Bot display name")
    response_channel: str = Field(
        default="ask-peoplegroup",
        description="Primary channel to monitor"
    )

    # Vector DB settings
    chroma_persist_directory: str = Field(
        default="./data/chroma",
        description="Directory to persist ChromaDB"
    )
    embedding_model: str = Field(
        default="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        description="Embedding model for Korean text"
    )

    # Search settings
    top_k_results: int = Field(default=5, description="Number of documents to retrieve")
    similarity_threshold: float = Field(
        default=0.5,
        description="Minimum similarity score for results"
    )

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


def get_settings() -> Settings:
    """Get application settings."""
    return Settings()
