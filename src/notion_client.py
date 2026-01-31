"""Notion API client for fetching company policy documents."""
import structlog
from notion_client import Client
from typing import Any

logger = structlog.get_logger()


class NotionDocumentFetcher:
    """Fetch and parse documents from Notion."""

    def __init__(self, api_key: str):
        """Initialize Notion client."""
        self.client = Client(auth=api_key)
        self.logger = logger.bind(component="notion_fetcher")

    def fetch_page_content(self, page_id: str) -> dict[str, Any]:
        """Fetch a single page and its content."""
        try:
            # Get page metadata
            page = self.client.pages.retrieve(page_id=page_id)
            title = self._extract_title(page)

            # Get page content (blocks)
            blocks = self._fetch_all_blocks(page_id)
            content = self._blocks_to_text(blocks)

            return {
                "id": page_id,
                "title": title,
                "content": content,
                "url": page.get("url", ""),
                "last_edited": page.get("last_edited_time", ""),
                "source": "notion_page"
            }
        except Exception as e:
            self.logger.error("Failed to fetch page", page_id=page_id, error=str(e))
            return {}

    def fetch_database_pages(self, database_id: str) -> list[dict[str, Any]]:
        """Fetch all pages from a Notion database."""
        documents = []
        try:
            # Query database
            has_more = True
            start_cursor = None

            while has_more:
                response = self.client.databases.query(
                    database_id=database_id,
                    start_cursor=start_cursor
                )

                for page in response.get("results", []):
                    page_id = page["id"]
                    doc = self.fetch_page_content(page_id)
                    if doc:
                        doc["source"] = "notion_database"
                        doc["database_id"] = database_id
                        documents.append(doc)

                has_more = response.get("has_more", False)
                start_cursor = response.get("next_cursor")

            self.logger.info(
                "Fetched database pages",
                database_id=database_id,
                count=len(documents)
            )
        except Exception as e:
            self.logger.error(
                "Failed to fetch database",
                database_id=database_id,
                error=str(e)
            )

        return documents

    def _fetch_all_blocks(self, block_id: str) -> list[dict]:
        """Recursively fetch all blocks from a page."""
        blocks = []
        has_more = True
        start_cursor = None

        while has_more:
            response = self.client.blocks.children.list(
                block_id=block_id,
                start_cursor=start_cursor
            )

            for block in response.get("results", []):
                blocks.append(block)

                # Recursively fetch children if block has children
                if block.get("has_children", False):
                    child_blocks = self._fetch_all_blocks(block["id"])
                    blocks.extend(child_blocks)

            has_more = response.get("has_more", False)
            start_cursor = response.get("next_cursor")

        return blocks

    def _extract_title(self, page: dict) -> str:
        """Extract title from page properties."""
        properties = page.get("properties", {})

        # Try common title property names
        for prop_name in ["title", "Title", "Name", "name", "이름", "제목"]:
            if prop_name in properties:
                prop = properties[prop_name]
                if prop.get("type") == "title":
                    title_content = prop.get("title", [])
                    if title_content:
                        return "".join(
                            t.get("plain_text", "") for t in title_content
                        )

        return "Untitled"

    def _blocks_to_text(self, blocks: list[dict]) -> str:
        """Convert Notion blocks to plain text."""
        text_parts = []

        for block in blocks:
            block_type = block.get("type", "")
            block_content = block.get(block_type, {})

            # Extract text from rich_text blocks
            if "rich_text" in block_content:
                text = self._rich_text_to_string(block_content["rich_text"])
                if text:
                    # Add formatting based on block type
                    if block_type.startswith("heading"):
                        text = f"\n## {text}\n"
                    elif block_type == "bulleted_list_item":
                        text = f"• {text}"
                    elif block_type == "numbered_list_item":
                        text = f"- {text}"
                    elif block_type == "to_do":
                        checked = "✓" if block_content.get("checked") else "○"
                        text = f"{checked} {text}"
                    elif block_type == "toggle":
                        text = f"▸ {text}"
                    elif block_type == "quote":
                        text = f"> {text}"
                    elif block_type == "callout":
                        emoji = block_content.get("icon", {}).get("emoji", "💡")
                        text = f"{emoji} {text}"

                    text_parts.append(text)

            # Handle special block types
            elif block_type == "divider":
                text_parts.append("\n---\n")
            elif block_type == "table_row":
                cells = block_content.get("cells", [])
                row_text = " | ".join(
                    self._rich_text_to_string(cell) for cell in cells
                )
                text_parts.append(f"| {row_text} |")

        return "\n".join(text_parts)

    def _rich_text_to_string(self, rich_text: list) -> str:
        """Convert Notion rich text to plain string."""
        return "".join(
            item.get("plain_text", "") for item in rich_text
        )

    def fetch_all_documents(
        self,
        page_ids: list[str],
        database_ids: list[str]
    ) -> list[dict[str, Any]]:
        """Fetch all documents from configured pages and databases."""
        documents = []

        # Fetch individual pages
        for page_id in page_ids:
            doc = self.fetch_page_content(page_id)
            if doc:
                documents.append(doc)

        # Fetch database pages
        for database_id in database_ids:
            db_docs = self.fetch_database_pages(database_id)
            documents.extend(db_docs)

        self.logger.info("Fetched all documents", total_count=len(documents))
        return documents
