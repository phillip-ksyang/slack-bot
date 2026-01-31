"""Document store with vector search using ChromaDB."""
import os
import structlog
import chromadb
from chromadb.config import Settings as ChromaSettings
from chromadb.utils import embedding_functions
from typing import Any

logger = structlog.get_logger()


class DocumentStore:
    """Store and search documents using vector embeddings."""

    def __init__(
        self,
        persist_directory: str = "./data/chroma",
        embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        collection_name: str = "policy_documents"
    ):
        """Initialize the document store."""
        self.logger = logger.bind(component="document_store")
        self.persist_directory = persist_directory
        self.collection_name = collection_name

        # Ensure directory exists
        os.makedirs(persist_directory, exist_ok=True)

        # Initialize ChromaDB client
        self.client = chromadb.PersistentClient(
            path=persist_directory,
            settings=ChromaSettings(anonymized_telemetry=False)
        )

        # Initialize embedding function (multilingual for Korean)
        self.embedding_fn = embedding_functions.SentenceTransformerEmbeddingFunction(
            model_name=embedding_model
        )

        # Get or create collection
        self.collection = self.client.get_or_create_collection(
            name=collection_name,
            embedding_function=self.embedding_fn,
            metadata={"hnsw:space": "cosine"}
        )

        self.logger.info(
            "Document store initialized",
            persist_directory=persist_directory,
            collection_name=collection_name
        )

    def add_documents(
        self,
        documents: list[dict[str, Any]],
        batch_size: int = 100
    ) -> int:
        """Add documents to the store."""
        if not documents:
            return 0

        added_count = 0

        for i in range(0, len(documents), batch_size):
            batch = documents[i:i + batch_size]

            ids = []
            contents = []
            metadatas = []

            for doc in batch:
                doc_id = doc.get("id", "")
                content = doc.get("content", "")

                if not doc_id or not content:
                    continue

                # Prepare metadata (ChromaDB only accepts str, int, float, bool)
                metadata = {
                    "title": str(doc.get("title", ""))[:500],
                    "source": str(doc.get("source", "unknown")),
                    "url": str(doc.get("url", "")),
                }

                # Add optional fields
                if doc.get("last_edited"):
                    metadata["last_edited"] = str(doc["last_edited"])
                if doc.get("channel_id"):
                    metadata["channel_id"] = str(doc["channel_id"])
                if doc.get("timestamp"):
                    metadata["timestamp"] = str(doc["timestamp"])

                ids.append(doc_id)
                contents.append(content)
                metadatas.append(metadata)

            if ids:
                # Upsert to handle duplicates
                self.collection.upsert(
                    ids=ids,
                    documents=contents,
                    metadatas=metadatas
                )
                added_count += len(ids)

        self.logger.info("Added documents", count=added_count)
        return added_count

    def search(
        self,
        query: str,
        top_k: int = 5,
        min_score: float = 0.3,
        source_filter: str | None = None
    ) -> list[dict[str, Any]]:
        """Search for relevant documents."""
        where_filter = None
        if source_filter:
            where_filter = {"source": {"$contains": source_filter}}

        try:
            results = self.collection.query(
                query_texts=[query],
                n_results=top_k,
                where=where_filter,
                include=["documents", "metadatas", "distances"]
            )
        except Exception as e:
            self.logger.error("Search failed", error=str(e))
            return []

        documents = []
        if results and results.get("ids") and results["ids"][0]:
            for i, doc_id in enumerate(results["ids"][0]):
                # ChromaDB returns distances, convert to similarity
                # For cosine distance: similarity = 1 - distance
                distance = results["distances"][0][i] if results.get("distances") else 0
                similarity = 1 - distance

                if similarity < min_score:
                    continue

                doc = {
                    "id": doc_id,
                    "content": results["documents"][0][i] if results.get("documents") else "",
                    "metadata": results["metadatas"][0][i] if results.get("metadatas") else {},
                    "score": similarity
                }
                documents.append(doc)

        self.logger.debug(
            "Search completed",
            query=query[:50],
            results_count=len(documents)
        )
        return documents

    def delete_by_source(self, source: str) -> int:
        """Delete all documents from a specific source."""
        try:
            # Get all IDs with this source
            results = self.collection.get(
                where={"source": source},
                include=[]
            )

            if results and results.get("ids"):
                self.collection.delete(ids=results["ids"])
                count = len(results["ids"])
                self.logger.info("Deleted documents", source=source, count=count)
                return count
        except Exception as e:
            self.logger.error("Delete failed", source=source, error=str(e))

        return 0

    def get_stats(self) -> dict[str, Any]:
        """Get statistics about the document store."""
        try:
            count = self.collection.count()
            return {
                "total_documents": count,
                "collection_name": self.collection_name,
                "persist_directory": self.persist_directory
            }
        except Exception as e:
            self.logger.error("Failed to get stats", error=str(e))
            return {}

    def clear(self) -> None:
        """Clear all documents from the store."""
        try:
            self.client.delete_collection(self.collection_name)
            self.collection = self.client.create_collection(
                name=self.collection_name,
                embedding_function=self.embedding_fn,
                metadata={"hnsw:space": "cosine"}
            )
            self.logger.info("Document store cleared")
        except Exception as e:
            self.logger.error("Failed to clear store", error=str(e))


def chunk_document(
    document: dict[str, Any],
    chunk_size: int = 1000,
    overlap: int = 200
) -> list[dict[str, Any]]:
    """Split a document into smaller chunks for better retrieval."""
    content = document.get("content", "")
    if len(content) <= chunk_size:
        return [document]

    chunks = []
    start = 0
    chunk_idx = 0

    while start < len(content):
        end = start + chunk_size

        # Try to break at sentence boundary
        if end < len(content):
            # Look for sentence endings
            for sep in [". ", ".\n", "\n\n", "\n", " "]:
                last_sep = content[start:end].rfind(sep)
                if last_sep > chunk_size // 2:
                    end = start + last_sep + len(sep)
                    break

        chunk_content = content[start:end].strip()
        if chunk_content:
            chunk_doc = document.copy()
            chunk_doc["id"] = f"{document['id']}_chunk_{chunk_idx}"
            chunk_doc["content"] = chunk_content
            chunk_doc["chunk_index"] = chunk_idx
            chunk_doc["original_id"] = document["id"]
            chunks.append(chunk_doc)
            chunk_idx += 1

        start = end - overlap

    return chunks
