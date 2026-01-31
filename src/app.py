"""Main Slack bot application using Bolt SDK."""
import os
import re
import structlog
from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

from .config import get_settings
from .document_store import DocumentStore
from .llm_client import PolicyAssistant, ConversationManager
from .notion_client import NotionDocumentFetcher
from .slack_fetcher import SlackAnnouncementFetcher

logger = structlog.get_logger()


class PolicyBot:
    """Slack bot for answering policy questions."""

    def __init__(self):
        """Initialize the policy bot."""
        self.settings = get_settings()
        self.logger = logger.bind(component="policy_bot")

        # Initialize Slack app
        self.app = App(
            token=self.settings.slack_bot_token,
            signing_secret=self.settings.slack_signing_secret
        )

        # Initialize components
        self.document_store = DocumentStore(
            persist_directory=self.settings.chroma_persist_directory,
            embedding_model=self.settings.embedding_model
        )

        self.assistant = PolicyAssistant(
            api_key=self.settings.anthropic_api_key,
            model=self.settings.claude_model,
            bot_name=self.settings.bot_name
        )

        self.conversation_manager = ConversationManager()

        # Get bot user ID
        self.bot_user_id = None

        # Register event handlers
        self._register_handlers()

        self.logger.info("Policy bot initialized")

    def _register_handlers(self):
        """Register Slack event handlers."""

        @self.app.event("app_mention")
        def handle_mention(event, say, client):
            """Handle when bot is mentioned."""
            self._handle_question(event, say, client)

        @self.app.event("message")
        def handle_message(event, say, client):
            """Handle direct messages and channel messages."""
            # Ignore bot messages
            if event.get("bot_id"):
                return

            # Check if it's a DM
            channel_type = event.get("channel_type", "")
            if channel_type == "im":
                self._handle_question(event, say, client)
                return

            # Check if message is in monitored channel
            channel = event.get("channel", "")
            # For channel messages, only respond if mentioned
            # (handled by app_mention event)

        @self.app.command("/policy")
        def handle_policy_command(ack, command, say):
            """Handle /policy slash command."""
            ack()
            question = command.get("text", "").strip()

            if not question:
                say(
                    "안녕하세요! 궁금한 사내 규정이나 HR 제도에 대해 물어봐주세요. 😊\n"
                    "예: `/policy 연차 신청은 어떻게 하나요?`"
                )
                return

            user_id = command.get("user_id", "")
            channel_id = command.get("channel_id", "")

            response = self._generate_answer(
                question=question,
                user_id=user_id,
                channel_id=channel_id
            )

            say(response)

        @self.app.command("/policy-sync")
        def handle_sync_command(ack, command, say, client):
            """Handle /policy-sync command to refresh documents."""
            ack()

            # Check if user has admin permissions (optional)
            user_id = command.get("user_id", "")

            say("문서 동기화를 시작합니다... ⏳")

            try:
                count = self.sync_documents()
                say(f"✅ 문서 동기화가 완료되었습니다! ({count}개 문서)")
            except Exception as e:
                self.logger.error("Sync failed", error=str(e))
                say(f"❌ 동기화 중 오류가 발생했습니다: {str(e)}")

        @self.app.command("/policy-stats")
        def handle_stats_command(ack, command, say):
            """Handle /policy-stats command."""
            ack()
            stats = self.document_store.get_stats()
            say(
                f"📊 *문서 저장소 현황*\n"
                f"• 총 문서 수: {stats.get('total_documents', 0)}개\n"
                f"• 컬렉션: {stats.get('collection_name', 'N/A')}"
            )

    def _handle_question(self, event, say, client):
        """Handle a question from user."""
        text = event.get("text", "")
        user_id = event.get("user", "")
        channel_id = event.get("channel", "")
        thread_ts = event.get("thread_ts") or event.get("ts")

        # Remove bot mention from text
        if self.bot_user_id:
            text = re.sub(f"<@{self.bot_user_id}>", "", text).strip()

        # Skip if no actual question
        if not text or len(text) < 2:
            return

        # Get user info for personalization
        user_name = None
        try:
            user_info = client.users_info(user=user_id)
            user_name = user_info["user"].get("real_name") or \
                       user_info["user"].get("display_name")
        except Exception:
            pass

        # Show typing indicator
        # (Note: Slack Bolt handles this automatically in some cases)

        # Generate response
        response = self._generate_answer(
            question=text,
            user_id=user_id,
            channel_id=channel_id,
            user_name=user_name
        )

        # Reply in thread if in a channel
        if thread_ts and event.get("channel_type") != "im":
            say(text=response, thread_ts=thread_ts)
        else:
            say(response)

    def _generate_answer(
        self,
        question: str,
        user_id: str,
        channel_id: str,
        user_name: str | None = None
    ) -> str:
        """Generate an answer to a question."""
        conversation_id = f"{channel_id}_{user_id}"

        # Search for relevant documents
        documents = self.document_store.search(
            query=question,
            top_k=self.settings.top_k_results,
            min_score=self.settings.similarity_threshold
        )

        self.logger.info(
            "Searching for documents",
            question=question[:50],
            found=len(documents)
        )

        # Get conversation history
        history = self.conversation_manager.get_history(conversation_id)

        # Generate response
        response = self.assistant.generate_response(
            question=question,
            relevant_documents=documents,
            conversation_history=history,
            user_name=user_name
        )

        # Save to conversation history
        self.conversation_manager.add_exchange(
            conversation_id=conversation_id,
            user_message=question,
            assistant_message=response
        )

        return response

    def sync_documents(self) -> int:
        """Sync documents from Notion and Slack."""
        total_count = 0

        # Sync Notion documents
        if self.settings.notion_api_key:
            try:
                notion_fetcher = NotionDocumentFetcher(
                    api_key=self.settings.notion_api_key
                )
                notion_docs = notion_fetcher.fetch_all_documents(
                    page_ids=self.settings.notion_page_ids,
                    database_ids=self.settings.notion_database_ids
                )
                if notion_docs:
                    count = self.document_store.add_documents(notion_docs)
                    total_count += count
                    self.logger.info("Synced Notion documents", count=count)
            except Exception as e:
                self.logger.error("Failed to sync Notion", error=str(e))

        # Sync Slack announcements
        try:
            slack_fetcher = SlackAnnouncementFetcher(
                bot_token=self.settings.slack_bot_token
            )

            # Get channel IDs for configured channels
            channels_to_sync = [self.settings.response_channel]
            slack_docs = slack_fetcher.fetch_all_from_channels(
                channel_names=channels_to_sync,
                include_pinned=True,
                include_announcements=True,
                announcement_days=90
            )
            if slack_docs:
                count = self.document_store.add_documents(slack_docs)
                total_count += count
                self.logger.info("Synced Slack documents", count=count)
        except Exception as e:
            self.logger.error("Failed to sync Slack", error=str(e))

        return total_count

    def start(self):
        """Start the bot."""
        # Get bot user ID
        try:
            auth_response = self.app.client.auth_test()
            self.bot_user_id = auth_response["user_id"]
            self.logger.info("Bot authenticated", bot_user_id=self.bot_user_id)
        except Exception as e:
            self.logger.error("Failed to authenticate", error=str(e))

        # Start socket mode handler
        handler = SocketModeHandler(
            app=self.app,
            app_token=self.settings.slack_app_token
        )

        self.logger.info("Starting bot in socket mode...")
        handler.start()


def main():
    """Main entry point."""
    # Configure structured logging
    structlog.configure(
        processors=[
            structlog.stdlib.filter_by_level,
            structlog.stdlib.add_logger_name,
            structlog.stdlib.add_log_level,
            structlog.stdlib.PositionalArgumentsFormatter(),
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.UnicodeDecoder(),
            structlog.dev.ConsoleRenderer()
        ],
        wrapper_class=structlog.stdlib.BoundLogger,
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )

    # Load environment variables
    from dotenv import load_dotenv
    load_dotenv()

    # Create and start bot
    bot = PolicyBot()

    # Initial sync (optional, can be done via command)
    # bot.sync_documents()

    # Start the bot
    bot.start()


if __name__ == "__main__":
    main()
