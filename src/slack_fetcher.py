"""Slack message fetcher for indexing announcements and pinned messages."""
import structlog
from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError
from typing import Any
from datetime import datetime, timedelta

logger = structlog.get_logger()


class SlackAnnouncementFetcher:
    """Fetch announcements and pinned messages from Slack channels."""

    def __init__(self, bot_token: str):
        """Initialize Slack client."""
        self.client = WebClient(token=bot_token)
        self.logger = logger.bind(component="slack_fetcher")

    def fetch_pinned_messages(self, channel_id: str) -> list[dict[str, Any]]:
        """Fetch pinned messages from a channel."""
        documents = []
        try:
            response = self.client.pins_list(channel=channel_id)
            items = response.get("items", [])

            for item in items:
                if item.get("type") == "message":
                    message = item.get("message", {})
                    doc = self._message_to_document(message, channel_id, "pinned")
                    if doc:
                        documents.append(doc)

            self.logger.info(
                "Fetched pinned messages",
                channel_id=channel_id,
                count=len(documents)
            )
        except SlackApiError as e:
            self.logger.error(
                "Failed to fetch pinned messages",
                channel_id=channel_id,
                error=str(e)
            )

        return documents

    def fetch_recent_announcements(
        self,
        channel_id: str,
        days: int = 90,
        keywords: list[str] | None = None
    ) -> list[dict[str, Any]]:
        """Fetch recent messages that look like announcements."""
        if keywords is None:
            keywords = [
                "공지", "안내", "변경", "시행", "필독",
                "알림", "정책", "규정", "제도", "신청"
            ]

        documents = []
        oldest = (datetime.now() - timedelta(days=days)).timestamp()

        try:
            cursor = None
            while True:
                response = self.client.conversations_history(
                    channel=channel_id,
                    oldest=str(oldest),
                    limit=100,
                    cursor=cursor
                )

                for message in response.get("messages", []):
                    text = message.get("text", "")

                    # Check if message contains announcement keywords
                    is_announcement = any(kw in text for kw in keywords)

                    # Also include messages with attachments (often formatted announcements)
                    has_attachments = bool(message.get("attachments"))

                    # Include messages with blocks (rich formatting)
                    has_blocks = bool(message.get("blocks"))

                    if is_announcement or has_attachments or has_blocks:
                        doc = self._message_to_document(
                            message, channel_id, "announcement"
                        )
                        if doc and len(doc.get("content", "")) > 50:
                            documents.append(doc)

                # Check for pagination
                cursor = response.get("response_metadata", {}).get("next_cursor")
                if not cursor:
                    break

            self.logger.info(
                "Fetched announcements",
                channel_id=channel_id,
                count=len(documents)
            )
        except SlackApiError as e:
            self.logger.error(
                "Failed to fetch announcements",
                channel_id=channel_id,
                error=str(e)
            )

        return documents

    def fetch_bookmarked_messages(self, channel_id: str) -> list[dict[str, Any]]:
        """Fetch bookmarked items from a channel (canvas/bookmarks)."""
        documents = []
        try:
            response = self.client.bookmarks_list(channel_id=channel_id)
            bookmarks = response.get("bookmarks", [])

            for bookmark in bookmarks:
                if bookmark.get("type") == "link":
                    # External links
                    doc = {
                        "id": bookmark.get("id"),
                        "title": bookmark.get("title", "Bookmark"),
                        "content": f"링크: {bookmark.get('link', '')}",
                        "url": bookmark.get("link", ""),
                        "source": "slack_bookmark",
                        "channel_id": channel_id
                    }
                    documents.append(doc)

            self.logger.info(
                "Fetched bookmarks",
                channel_id=channel_id,
                count=len(documents)
            )
        except SlackApiError as e:
            # Bookmarks API might not be available
            self.logger.warning(
                "Could not fetch bookmarks",
                channel_id=channel_id,
                error=str(e)
            )

        return documents

    def _message_to_document(
        self,
        message: dict,
        channel_id: str,
        source_type: str
    ) -> dict[str, Any] | None:
        """Convert a Slack message to a document format."""
        text = message.get("text", "")

        # Also extract text from blocks
        blocks = message.get("blocks", [])
        block_text = self._extract_text_from_blocks(blocks)
        if block_text:
            text = f"{text}\n{block_text}"

        # Extract text from attachments
        attachments = message.get("attachments", [])
        for attachment in attachments:
            if "text" in attachment:
                text += f"\n{attachment['text']}"
            if "pretext" in attachment:
                text = f"{attachment['pretext']}\n{text}"

        if not text.strip():
            return None

        # Get timestamp
        ts = message.get("ts", "")
        timestamp = ""
        if ts:
            try:
                timestamp = datetime.fromtimestamp(float(ts)).isoformat()
            except (ValueError, TypeError):
                pass

        # Build permalink
        permalink = message.get("permalink", "")

        return {
            "id": f"slack_{channel_id}_{ts}",
            "title": text[:100] + "..." if len(text) > 100 else text,
            "content": text,
            "url": permalink,
            "timestamp": timestamp,
            "source": f"slack_{source_type}",
            "channel_id": channel_id,
            "user": message.get("user", ""),
            "thread_ts": message.get("thread_ts")
        }

    def _extract_text_from_blocks(self, blocks: list) -> str:
        """Extract plain text from Slack blocks."""
        text_parts = []

        for block in blocks:
            block_type = block.get("type", "")

            if block_type == "section":
                if "text" in block:
                    text_parts.append(block["text"].get("text", ""))
                if "fields" in block:
                    for field in block["fields"]:
                        text_parts.append(field.get("text", ""))

            elif block_type == "header":
                if "text" in block:
                    text_parts.append(f"## {block['text'].get('text', '')}")

            elif block_type == "context":
                for element in block.get("elements", []):
                    if element.get("type") in ("plain_text", "mrkdwn"):
                        text_parts.append(element.get("text", ""))

            elif block_type == "rich_text":
                for element in block.get("elements", []):
                    text_parts.append(self._extract_rich_text(element))

        return "\n".join(filter(None, text_parts))

    def _extract_rich_text(self, element: dict) -> str:
        """Extract text from rich_text elements."""
        text_parts = []

        if element.get("type") == "rich_text_section":
            for item in element.get("elements", []):
                if item.get("type") == "text":
                    text_parts.append(item.get("text", ""))
                elif item.get("type") == "link":
                    text_parts.append(item.get("url", ""))

        elif element.get("type") == "rich_text_list":
            for item in element.get("elements", []):
                text_parts.append(f"• {self._extract_rich_text(item)}")

        return " ".join(text_parts)

    def get_channel_id_by_name(self, channel_name: str) -> str | None:
        """Get channel ID from channel name."""
        try:
            # Remove # if present
            channel_name = channel_name.lstrip("#")

            cursor = None
            while True:
                response = self.client.conversations_list(
                    types="public_channel,private_channel",
                    cursor=cursor,
                    limit=200
                )

                for channel in response.get("channels", []):
                    if channel.get("name") == channel_name:
                        return channel.get("id")

                cursor = response.get("response_metadata", {}).get("next_cursor")
                if not cursor:
                    break

            self.logger.warning("Channel not found", channel_name=channel_name)
        except SlackApiError as e:
            self.logger.error(
                "Failed to get channel ID",
                channel_name=channel_name,
                error=str(e)
            )

        return None

    def fetch_all_from_channels(
        self,
        channel_names: list[str],
        include_pinned: bool = True,
        include_announcements: bool = True,
        announcement_days: int = 90
    ) -> list[dict[str, Any]]:
        """Fetch all relevant messages from multiple channels."""
        documents = []

        for channel_name in channel_names:
            channel_id = self.get_channel_id_by_name(channel_name)
            if not channel_id:
                continue

            if include_pinned:
                documents.extend(self.fetch_pinned_messages(channel_id))

            if include_announcements:
                documents.extend(
                    self.fetch_recent_announcements(
                        channel_id, days=announcement_days
                    )
                )

        self.logger.info(
            "Fetched all Slack documents",
            total_count=len(documents),
            channels=channel_names
        )
        return documents
