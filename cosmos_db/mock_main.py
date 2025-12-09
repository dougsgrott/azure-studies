import uuid
from typing import List, Dict, Optional
from datetime import datetime
from pydantic import BaseModel, Field

# Mocking libraries for demonstration
# In production, use: from langchain_openai import OpenAIEmbeddings
# and from azure.cosmos import CosmosClient

class RFPQAPair(BaseModel):
    """Represents a raw Q&A pair extracted from the source"""
    question: str
    answer: str
    source_doc_id: str
    page_num: int
    category: str

class VectorRecord(BaseModel):
    """The schema for the record going into Cosmos DB"""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    document_id: str # Link to parent document
    content: str # The text to be embedded
    vector: List[float]
    metadata: Dict
    created_at: str = Field(default_factory=lambda: datetime.utcnow().isoformat())

class KnowledgeRepository:
    def __init__(self):
        # Initialize Azure OpenAI Client (Mocked)
        self.embedding_model = self._mock_openai_client()
        
        # Initialize Cosmos DB Client (Mocked)
        self.container = self._mock_cosmos_client()

    def _mock_openai_client(self):
        """Mock embedding generator"""
        class MockEmbedder:
            def embed_query(self, text):
                # Returns a fake 1536-dim vector
                return [0.1] * 1536
        return MockEmbedder()

    def _mock_cosmos_client(self):
        """Mock database container"""
        class MockContainer:
            def upsert_item(self, item):
                print(f"✅ [DB Insert] Stored chunk {item['id']} | Source: {item['metadata']['source']}")
        return MockContainer()

    def create_context_string(self, qa: RFPQAPair) -> str:
        """
        Strategy: For Q&A, we often want to embed the combination 
        so the semantic search finds the question, but the context 
        window gets the answer.
        """
        return f"Q: {qa.question}\nA: {qa.answer}"

    def ingest_qa_pairs(self, qa_list: List[RFPQAPair]):
        """
        Takes raw Q&A, chunks/formats them, vectors them, and stores them.
        """
        print(f"🚀 Starting ingestion of {len(qa_list)} Q&A pairs...")

        for qa in qa_list:
            # 1. Chunking Strategy
            # Since these are Q&A pairs, the "Chunk" is the pair itself.
            # We don't need to split by characters unless the Answer is massive.
            text_chunk = self.create_context_string(qa)

            # 2. Generate Embedding
            # We embed the Question AND Answer to capture semantic meaning of both.
            # Alternatively: Embed only the Question, store the Answer as metadata.
            # Here we embed both (Hybrid approach).
            vector = self.embedding_model.embed_query(text_chunk)

            # 3. Create Record (Denormalized)
            record = VectorRecord(
                document_id=qa.source_doc_id,
                content=text_chunk,
                vector=vector,
                metadata={
                    "source": qa.source_doc_id,
                    "category": qa.category,
                    "page": qa.page_num,
                    "type": "qa_pair"
                }
            )

            # 4. Upload to Cosmos DB
            # Converting Pydantic model to dict for Cosmos JSON compatibility
            self.container.upsert_item(record.model_dump())

        print("✨ Ingestion Complete")

# --- usage ---

# Mock Data coming from "RFP Data Source" (e.g., Excel or Parsed PDF)
raw_data = [
    RFPQAPair(
        question="What are your security protocols?",
        answer="We utilize AES-256 encryption at rest and TLS 1.3 in transit.",
        source_doc_id="RFP_Response_2023_Final.pdf",
        page_num=4,
        category="Security"
    ),
    RFPQAPair(
        question="Do you support SSO?",
        answer="Yes, we support SAML 2.0 and OIDC integration.",
        source_doc_id="RFP_Response_2023_Final.pdf",
        page_num=5,
        category="Authentication"
    )
]

# Run the pipeline
repo = KnowledgeRepository()
repo.ingest_qa_pairs(raw_data)