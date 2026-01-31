#!/usr/bin/env python3
"""Script to manually sync documents from Notion and Slack."""
import sys
import os

# Add parent directory to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv
import structlog

# Configure logging
structlog.configure(
    processors=[
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.dev.ConsoleRenderer()
    ],
)

logger = structlog.get_logger()


def main():
    """Sync documents from all sources."""
    load_dotenv()

    from src.config import get_settings
    from src.document_store import DocumentStore, chunk_document
    from src.notion_client import NotionDocumentFetcher
    from src.slack_fetcher import SlackAnnouncementFetcher

    settings = get_settings()

    # Initialize document store
    doc_store = DocumentStore(
        persist_directory=settings.chroma_persist_directory,
        embedding_model=settings.embedding_model
    )

    total_docs = 0

    # Sync Notion documents
    if settings.notion_api_key and (settings.notion_page_ids or settings.notion_database_ids):
        logger.info("Syncing Notion documents...")

        notion_fetcher = NotionDocumentFetcher(api_key=settings.notion_api_key)
        notion_docs = notion_fetcher.fetch_all_documents(
            page_ids=settings.notion_page_ids,
            database_ids=settings.notion_database_ids
        )

        # Chunk large documents
        chunked_docs = []
        for doc in notion_docs:
            chunks = chunk_document(doc, chunk_size=1000, overlap=200)
            chunked_docs.extend(chunks)

        if chunked_docs:
            count = doc_store.add_documents(chunked_docs)
            total_docs += count
            logger.info(f"Added {count} Notion document chunks")
    else:
        logger.info("Skipping Notion sync (no API key or IDs configured)")

    # Sync Slack documents
    if settings.slack_bot_token:
        logger.info("Syncing Slack documents...")

        slack_fetcher = SlackAnnouncementFetcher(bot_token=settings.slack_bot_token)
        slack_docs = slack_fetcher.fetch_all_from_channels(
            channel_names=[settings.response_channel],
            include_pinned=True,
            include_announcements=True,
            announcement_days=90
        )

        if slack_docs:
            count = doc_store.add_documents(slack_docs)
            total_docs += count
            logger.info(f"Added {count} Slack documents")
    else:
        logger.info("Skipping Slack sync (no bot token configured)")

    # Print stats
    stats = doc_store.get_stats()
    logger.info(
        "Sync complete",
        total_added=total_docs,
        total_in_store=stats.get("total_documents", 0)
    )


if __name__ == "__main__":
    main()
