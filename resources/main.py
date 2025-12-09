import os
import logging
# Import all our building blocks
from blob import AzureStorageConnector
from document_intelligence import DocumentProcessor
from persistence import CosmosPersistence, BlobPersistence
from ai_processor import SemanticAnalyzer
from ingestion import LocalFileIngester
from pipeline import ExtractionPipeline

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(message)s')


if __name__ == "__main__":
    blob_conn_str = os.environ.get("AZURE_STORAGE_CONNECTION_STRING")
    doc_endpoint = os.environ.get("AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT")
    doc_key = os.environ.get("AZURE_DOCUMENT_INTELLIGENCE_KEY")
    cosmos_conn = os.environ.get("COSMOS_CONNECTION_STRING")
    ai_endpoint = os.environ.get("AZURE_OPENAI_ENDPOINT")
    ai_key = os.environ.get("AZURE_OPENAI_KEY")
    ai_deploy = os.environ.get("AZURE_OPENAI_DEPLOYMENT")
    container_name = "rfp-email-service-provider"

    storage = AzureStorageConnector(blob_conn_str, container_name)

    # ingester = LocalFileIngester(storage)
    ingester = None

    # OCR Processor (PDF -> Text): If set to None, pipeline assumes data is already in database.
    processor = DocumentProcessor(doc_endpoint, doc_key) if doc_endpoint else None

    # Persistence (Saving Results): Choose Blob OR Cosmos
    if cosmos_conn:
        persistence = CosmosPersistence(cosmos_conn, "doc_analysis_db", "results")
    else:
        persistence = BlobPersistence(blob_conn_str, "output-json-results")

    # Semantic AI
    analyzer = None
    if ai_endpoint and ai_deploy:
        analyzer = SemanticAnalyzer(ai_endpoint, ai_key, ai_deploy)

    extraction_pipeline = ExtractionPipeline(
        storage_connector=storage,
        ingester=ingester,
        doc_processor=processor,
        persistence=persistence,
        semantic_analyzer=analyzer
    )

    # ----------------------------------------

    # B. Define Scope
    # Example: "RFP - Email Service Provider.pdf"
    TARGET_FILE = "RFP - Email Service Provider.pdf"
    
    # C. Run Ingestion (Optional Step)
    # rfp_system.run_ingestion("./my_local_rfps")
    
    # D. Run Processing (The main event)
    extraction_pipeline.process_document(TARGET_FILE)