import os
import uuid
import time
from typing import List, Dict, Any
from dotenv import load_dotenv
from pymongo import MongoClient
from openai import AzureOpenAI

# Load environment variables
load_dotenv()

# --- Configuration ---
COSMOS_CONNECTION_STRING = os.getenv("AZURE_COSMOS_CONNECTION_STRING")
DB_NAME = "RfpKnowledgeBase"
COLLECTION_NAME = "VectorStore"
AZURE_OPENAI_ENDPOINT = os.getenv("AZURE_OPENAI_ENDPOINT")
AZURE_OPENAI_KEY = os.getenv("AZURE_OPENAI_API_KEY")
DEPLOYMENT_NAME = "text-embedding-3-small" # or your specific deployment name

# --- Clients ---
# Initialize Azure OpenAI Client
ai_client = AzureOpenAI(
    api_key=AZURE_OPENAI_KEY,
    api_version="2023-05-15",
    azure_endpoint=AZURE_OPENAI_ENDPOINT
)

# Initialize Cosmos DB (MongoDB vCore) Client
mongo_client = MongoClient(COSMOS_CONNECTION_STRING)
db = mongo_client[DB_NAME]
collection = db[COLLECTION_NAME]

def setup_vector_index():
    """
    Creates the vector index in Cosmos DB if it doesn't exist.
    This is CRITICAL for the vector search to work.
    """
    # Define the index model for Cosmos DB MongoDB vCore
    # 'cosmosSearch' is the specific operator for vector search
    index_name = "VectorSearchIndex"
    
    # Check if index exists to avoid errors
    existing_indexes = collection.list_indexes()
    if any(idx['name'] == index_name for idx in existing_indexes):
        print(f"Index '{index_name}' already exists.")
        return

    # Create the HNSW (Hierarchical Navigable Small World) index
    # Note: 'dimensions' must match your model (1536 for ada-002/3-small)
    cmd = {
        "createIndexes": COLLECTION_NAME,
        "indexes": [
            {
                "name": index_name,
                "key": {"vector_embedding": "cosmosSearch"},
                "cosmosSearchOptions": {
                    "kind": "vector-hnsw", 
                    "m": 16, # Max connections per layer
                    "efConstruction": 64, # Size of dynamic candidate list
                    "similarity": "COS", # Cosine Similarity
                    "dimensions": 1536
                }
            }
        ]
    }
    db.command(cmd)
    print(f"Created vector index: {index_name}")

def generate_embedding(text: str) -> List[float]:
    """Generates a vector embedding using Azure OpenAI."""
    response = ai_client.embeddings.create(
        input=text,
        model=DEPLOYMENT_NAME
    )
    return response.data[0].embedding

def ingest_document(doc_id: str, full_text: str, metadata: Dict[str, Any]):
    """
    Ingests a single large document (like an RFP Answer) by chunking it
    and uploading the chunks + parent link.
    """
    print(f"Processing document: {doc_id}...")
    
    # 1. Chunking Strategy (Simple example - ideally use a text splitter)
    # Splitting simply by newlines for demonstration
    chunks = [c for c in full_text.split('\n\n') if c.strip()]
    
    records_to_insert = []
    
    for i, chunk_text in enumerate(chunks):
        if not chunk_text: continue
        
        # 2. Vectorize the chunk
        vector = generate_embedding(chunk_text)
        
        # 3. Create the "Rich Record"
        record = {
            "_id": str(uuid.uuid4()), # Unique ID for the chunk
            "parent_doc_id": doc_id,  # LINK to the original parent question/answer
            "chunk_index": i,
            "text_content": chunk_text,
            "vector_embedding": vector,
            "metadata": metadata, # Inherit metadata (e.g. category, author)
            "created_at": time.time()
        }
        records_to_insert.append(record)

    # 4. Bulk Upload to Cosmos DB
    if records_to_insert:
        collection.insert_many(records_to_insert)
        print(f" -> Uploaded {len(records_to_insert)} chunks for {doc_id}")

def search_knowledge_base(query: str, limit: int = 3):
    """
    Performs a vector search on the Cosmos DB collection.
    """
    query_vector = generate_embedding(query)
    
    # MongoDB vCore Vector Search Pipeline
    pipeline = [
        {
            "$search": {
                "cosmosSearch": {
                    "vector": query_vector,
                    "path": "vector_embedding",
                    "k": limit # Number of nearest neighbors
                },
                "returnStoredSource": True
            }
        },
        # Optional: Project only specific fields to save bandwidth
        {
            "$project": {
                "similarityScore": {"$meta": "searchScore"},
                "text_content": 1,
                "metadata": 1,
                "parent_doc_id": 1
            }
        }
    ]
    
    results = list(collection.aggregate(pipeline))
    return results

# --- Execution Mock ---
if __name__ == "__main__":
    # 1. One-time setup
    setup_vector_index()
    
    # 2. Ingest a sample RFP Q&A
    sample_id = "rfp_answer_001"
    sample_text = """
    Our security architecture is based on Zero Trust principles.
    We encrypt all data at rest using AES-256 and in transit using TLS 1.3.
    
    For access control, we utilize Azure Entra ID with MFA enforced for all administrative accounts.
    Regular penetration testing is conducted annually by third-party auditors.
    """
    sample_meta = {"category": "Security", "source": "2024_Security_Addendum.pdf"}
    
    ingest_document(sample_id, sample_text, sample_meta)
    
    # 3. Search
    query = "What encryption standards do you use?"
    matches = search_knowledge_base(query)
    
    print("\n--- Search Results ---")
    for doc in matches:
        print(f"Score: {doc['similarityScore']:.4f} | Text: {doc['text_content'][:50]}...")