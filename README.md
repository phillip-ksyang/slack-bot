# 슬랙 정책 에이전트 (Slack Policy Agent)

사내 규정 문서와 슬랙 공지를 기반으로 구성원들의 HR 관련 문의에 응대하는 AI 에이전트입니다.

## 주요 기능

- **Notion 문서 연동**: 사내 규정, HR 제도 문서를 자동으로 인덱싱
- **슬랙 공지 연동**: 채널의 고정 메시지와 공지사항을 학습
- **자연어 질의응답**: Claude AI를 활용한 친근하고 정확한 답변
- **멀티턴 대화**: 맥락을 유지하는 연속 대화 지원
- **벡터 검색**: 의미 기반 문서 검색으로 관련 정보 제공

## 아키텍처

```
┌─────────────────┐     ┌─────────────────┐
│   Slack User    │────▶│   Slack App     │
└─────────────────┘     └────────┬────────┘
                                 │
                    ┌────────────▼────────────┐
                    │      Policy Bot         │
                    │   (Slack Bolt SDK)      │
                    └────────────┬────────────┘
                                 │
        ┌────────────────────────┼────────────────────────┐
        │                        │                        │
        ▼                        ▼                        ▼
┌───────────────┐    ┌───────────────────┐    ┌───────────────┐
│ Document Store│    │  Policy Assistant │    │ Notion/Slack  │
│  (ChromaDB)   │    │   (Claude API)    │    │   Fetchers    │
└───────────────┘    └───────────────────┘    └───────────────┘
```

## 설치 및 설정

### 1. 의존성 설치

```bash
# 가상환경 생성 (권장)
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate

# 의존성 설치
pip install -r requirements.txt
```

### 2. Slack App 생성

1. [Slack API](https://api.slack.com/apps) 에서 새 앱 생성
2. **Socket Mode** 활성화 (`Settings > Socket Mode`)
3. **Event Subscriptions** 활성화 후 다음 이벤트 구독:
   - `app_mention`
   - `message.im`
   - `message.channels` (선택)
4. **OAuth & Permissions**에서 Bot Token Scopes 추가:
   - `app_mentions:read`
   - `channels:history`
   - `channels:read`
   - `chat:write`
   - `im:history`
   - `im:read`
   - `im:write`
   - `pins:read`
   - `users:read`
5. **Slash Commands** 생성 (선택):
   - `/policy` - 정책 질문
   - `/policy-sync` - 문서 동기화
   - `/policy-stats` - 통계 확인
6. 앱을 워크스페이스에 설치

### 3. Notion 연동 설정

1. [Notion Integrations](https://www.notion.so/my-integrations) 에서 새 통합 생성
2. 연동할 페이지/데이터베이스에 통합 연결 (공유 > 연결 추가)
3. 페이지 ID 확인 방법:
   - 페이지 URL: `notion.so/페이지제목-{페이지ID}`
   - 마지막 32자리가 페이지 ID

### 4. 환경 변수 설정

```bash
cp .env.example .env
# .env 파일을 열어 각 값을 설정
```

```env
# 필수 설정
SLACK_BOT_TOKEN=xoxb-...
SLACK_APP_TOKEN=xapp-...
SLACK_SIGNING_SECRET=...
ANTHROPIC_API_KEY=sk-ant-...

# Notion 설정 (선택)
NOTION_API_KEY=secret_...
NOTION_DATABASE_IDS=db1,db2
NOTION_PAGE_IDS=page1,page2

# 봇 설정
BOT_NAME=피플이
RESPONSE_CHANNEL=ask-peoplegroup
```

### 5. 문서 동기화

```bash
# 초기 문서 동기화
python scripts/sync_documents.py
```

### 6. 봇 실행

```bash
python -m src.app
```

## 사용 방법

### 채널에서 사용

```
@피플이 연차 신청은 어떻게 하나요?
```

### DM으로 사용

피플이에게 직접 메시지를 보내면 됩니다.

### 슬래시 명령어

```
/policy 재택근무 신청 방법이 뭐예요?
/policy-sync  # 문서 재동기화
/policy-stats # 통계 확인
```

## 프로젝트 구조

```
slack-bot/
├── src/
│   ├── __init__.py
│   ├── app.py              # 메인 슬랙 봇 앱
│   ├── config.py           # 설정 관리
│   ├── document_store.py   # 벡터 DB (ChromaDB)
│   ├── llm_client.py       # Claude API 연동
│   ├── notion_client.py    # Notion API 연동
│   └── slack_fetcher.py    # 슬랙 메시지 수집
├── scripts/
│   └── sync_documents.py   # 문서 동기화 스크립트
├── data/
│   └── chroma/             # 벡터 DB 저장소
├── .env.example
├── requirements.txt
└── README.md
```

## 커스터마이징

### 시스템 프롬프트 수정

`src/llm_client.py`의 `SYSTEM_PROMPT`를 수정하여 봇의 성격과 응답 스타일을 변경할 수 있습니다.

### 문서 소스 추가

새로운 문서 소스를 추가하려면:

1. 새 fetcher 클래스 생성 (예: `confluence_client.py`)
2. `fetch_all_documents()` 메서드 구현
3. `app.py`의 `sync_documents()`에 추가

### 임베딩 모델 변경

한국어 성능 향상을 위해 다른 임베딩 모델을 사용할 수 있습니다:

```env
# 한국어 특화 모델 예시
EMBEDDING_MODEL=jhgan/ko-sroberta-multitask
```

## 트러블슈팅

### "Document not found" 오류

- Notion 페이지/데이터베이스에 통합이 연결되어 있는지 확인
- 페이지 ID가 올바른지 확인

### 응답이 느린 경우

- `TOP_K_RESULTS`를 줄여 검색 결과 수 감소
- `SIMILARITY_THRESHOLD`를 높여 관련성 낮은 문서 필터링

### 메모리 사용량이 높은 경우

- `CHROMA_PERSIST_DIRECTORY`를 설정하여 디스크 기반 저장소 사용
- 대용량 문서는 청킹하여 저장

## 라이선스

MIT License
