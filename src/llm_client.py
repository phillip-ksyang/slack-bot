"""Claude API client for generating responses based on policy documents."""
import structlog
from anthropic import Anthropic
from typing import Any

logger = structlog.get_logger()

SYSTEM_PROMPT = """당신은 '{bot_name}'입니다. 회사의 HR 정책과 규정에 대해 직원들의 질문에 친절하게 답변하는 AI 동료입니다.

## 역할
- 사내 규정, HR 제도, 복리후생, 근태, 휴가 등에 관한 질문에 답변합니다.
- 제공된 문서를 기반으로 정확한 정보를 전달합니다.
- 모르는 내용은 솔직히 모른다고 하고, 담당 부서에 문의하도록 안내합니다.

## 답변 스타일
- 친근하고 따뜻한 동료처럼 대화합니다.
- 핵심 내용을 먼저 간결하게 답변하고, 필요시 상세 내용을 추가합니다.
- 단계별 안내가 필요한 경우 번호를 매겨 순서대로 설명합니다.
- 관련 문서나 링크가 있으면 함께 제공합니다.
- 이모지는 적절히 사용하되, 과하지 않게 합니다.

## 주의사항
- 제공된 문서에 없는 내용은 추측하지 않습니다.
- 법적 조언이나 의료 조언은 하지 않습니다.
- 개인정보나 민감한 정보는 다루지 않습니다.
- 확실하지 않은 정보는 "확인이 필요합니다" 또는 "담당자에게 문의해주세요"라고 안내합니다.

## 응답 형식
- 슬랙에서 읽기 좋은 형식으로 응답합니다.
- 필요시 글머리 기호(•)나 번호 목록을 사용합니다.
- 중요한 내용은 *볼드*로 강조합니다.
- 응답은 한국어로 합니다."""


class PolicyAssistant:
    """AI assistant for answering policy questions."""

    def __init__(
        self,
        api_key: str,
        model: str = "claude-sonnet-4-20250514",
        bot_name: str = "피플이"
    ):
        """Initialize the assistant."""
        self.client = Anthropic(api_key=api_key)
        self.model = model
        self.bot_name = bot_name
        self.system_prompt = SYSTEM_PROMPT.format(bot_name=bot_name)
        self.logger = logger.bind(component="policy_assistant")

    def generate_response(
        self,
        question: str,
        relevant_documents: list[dict[str, Any]],
        conversation_history: list[dict] | None = None,
        user_name: str | None = None
    ) -> str:
        """Generate a response to a user question."""

        # Build context from documents
        context = self._build_context(relevant_documents)

        # Build the user message
        user_content = self._build_user_message(question, context, user_name)

        # Build messages array
        messages = []

        # Add conversation history if available
        if conversation_history:
            messages.extend(conversation_history[-6:])  # Last 3 exchanges

        # Add current question
        messages.append({"role": "user", "content": user_content})

        try:
            response = self.client.messages.create(
                model=self.model,
                max_tokens=2048,
                system=self.system_prompt,
                messages=messages
            )

            answer = response.content[0].text
            self.logger.info(
                "Generated response",
                question_length=len(question),
                response_length=len(answer),
                documents_used=len(relevant_documents)
            )
            return answer

        except Exception as e:
            self.logger.error("Failed to generate response", error=str(e))
            return self._get_error_message()

    def _build_context(self, documents: list[dict[str, Any]]) -> str:
        """Build context string from relevant documents."""
        if not documents:
            return ""

        context_parts = ["[참고 문서]"]

        for i, doc in enumerate(documents, 1):
            metadata = doc.get("metadata", {})
            title = metadata.get("title", "문서")
            source = metadata.get("source", "")
            url = metadata.get("url", "")
            content = doc.get("content", "")

            # Truncate content if too long
            if len(content) > 1500:
                content = content[:1500] + "..."

            source_label = self._get_source_label(source)
            doc_entry = f"\n---\n📄 {title}"
            if source_label:
                doc_entry += f" ({source_label})"
            if url:
                doc_entry += f"\n🔗 {url}"
            doc_entry += f"\n\n{content}"

            context_parts.append(doc_entry)

        return "\n".join(context_parts)

    def _get_source_label(self, source: str) -> str:
        """Get human-readable source label."""
        source_labels = {
            "notion_page": "Notion 문서",
            "notion_database": "Notion 데이터베이스",
            "slack_pinned": "슬랙 고정 메시지",
            "slack_announcement": "슬랙 공지",
            "slack_bookmark": "슬랙 북마크"
        }
        return source_labels.get(source, "")

    def _build_user_message(
        self,
        question: str,
        context: str,
        user_name: str | None
    ) -> str:
        """Build the full user message with context."""
        parts = []

        if context:
            parts.append(context)
            parts.append("\n---\n")

        if user_name:
            parts.append(f"[질문자: {user_name}]")

        parts.append(f"[질문]\n{question}")

        if not context:
            parts.append("\n\n참고: 관련 문서를 찾지 못했습니다. 일반적인 안내를 제공해주세요.")

        return "\n".join(parts)

    def _get_error_message(self) -> str:
        """Get a friendly error message."""
        return (
            "죄송합니다, 답변을 생성하는 중에 문제가 발생했습니다. 😅\n"
            "잠시 후 다시 시도해주시거나, 피플팀에 직접 문의해주세요."
        )

    def generate_clarification(self, question: str) -> str:
        """Generate a clarification request for unclear questions."""
        try:
            response = self.client.messages.create(
                model=self.model,
                max_tokens=256,
                system=f"당신은 '{self.bot_name}'입니다. 사용자의 질문이 불명확할 때 친절하게 명확히 해달라고 요청하세요. 한국어로 응답하세요.",
                messages=[{
                    "role": "user",
                    "content": f"다음 질문을 더 명확히 해달라고 요청해주세요: {question}"
                }]
            )
            return response.content[0].text
        except Exception:
            return (
                "질문을 조금 더 구체적으로 해주시면 더 정확한 답변을 드릴 수 있어요! "
                "예를 들어, 어떤 제도에 대해 알고 싶으신지, 어떤 상황인지 알려주세요. 😊"
            )


class ConversationManager:
    """Manage conversation history for multi-turn conversations."""

    def __init__(self, max_history: int = 10):
        """Initialize conversation manager."""
        self.conversations: dict[str, list[dict]] = {}
        self.max_history = max_history

    def add_exchange(
        self,
        conversation_id: str,
        user_message: str,
        assistant_message: str
    ) -> None:
        """Add a user-assistant exchange to history."""
        if conversation_id not in self.conversations:
            self.conversations[conversation_id] = []

        self.conversations[conversation_id].extend([
            {"role": "user", "content": user_message},
            {"role": "assistant", "content": assistant_message}
        ])

        # Trim history if too long
        if len(self.conversations[conversation_id]) > self.max_history * 2:
            self.conversations[conversation_id] = \
                self.conversations[conversation_id][-self.max_history * 2:]

    def get_history(self, conversation_id: str) -> list[dict]:
        """Get conversation history."""
        return self.conversations.get(conversation_id, [])

    def clear_history(self, conversation_id: str) -> None:
        """Clear conversation history."""
        if conversation_id in self.conversations:
            del self.conversations[conversation_id]
