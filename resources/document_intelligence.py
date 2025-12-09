import os
import logging
from typing import Iterator, Optional, Dict, Any
from azure.core.credentials import AzureKeyCredential
from azure.core.exceptions import ResourceNotFoundError, HttpResponseError
from azure.ai.documentintelligence import DocumentIntelligenceClient
from azure.ai.documentintelligence.models import AnalyzeResult
from azure.storage.blob import BlobServiceClient

from blob import AzureStorageConnector

# Configure Logging
logging.basicConfig(
    level=logging.INFO, 
    format='%(asctime)s - [%(levelname)s] - %(message)s',
    datefmt='%H:%M:%S'
)
logger = logging.getLogger(__name__)


class DocumentProcessor:
    """
    Generic Wrapper for Azure Document Intelligence.
    """
    def __init__(self, endpoint: str, key: str):
        self.client = DocumentIntelligenceClient(
            endpoint=endpoint, 
            credential=AzureKeyCredential(key)
        )

    def analyze_stream(self, file_bytes: bytes, source_name: str, model_id: str = "prebuilt-layout") -> Dict[str, Any]:
        logger.info(f"Analyzing '{source_name}' with model '{model_id}'...")
        try:
            poller = self.client.begin_analyze_document(
                model_id=model_id,
                body=file_bytes,
                content_type="application/octet-stream"
            )
            result: AnalyzeResult = poller.result()
            return self._structure_output(result, source_name, model_id)
        except Exception as e:
            logger.error(f"Analysis failed for {source_name}: {e}")
            return {}

    def _structure_output(self, result: AnalyzeResult, filename: str, model_id: str) -> Dict[str, Any]:
        return {
            "source_id": filename,
            "page_count": len(result.pages) if result.pages else 0,
            "content": result.content if result.content else "",
            "tables": len(result.tables) if result.tables else 0,
            "metadata": {
                "model": model_id,
                "api_version": result.api_version
            }
        }

def main():
    # --- Configuration ---
    DOC_INTEL_ENDPOINT = os.environ.get("AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT")
    DOC_INTEL_KEY = os.environ.get("AZURE_DOCUMENT_INTELLIGENCE_KEY")
    STORAGE_CONN_STR = os.environ.get("AZURE_STORAGE_CONNECTION_STRING")
    
    CONTAINER_NAME = "rfp-email-service-provider"
    TARGET_PREFIX = "RFP - Email Service Provider.pdf"
    MODEL_ID = "prebuilt-layout"

    if not all([DOC_INTEL_ENDPOINT, DOC_INTEL_KEY, STORAGE_CONN_STR]):
        logger.error("Missing Environment Variables.")
        return

    # --- 1. Connect to Storage ---
    try:
        storage = AzureStorageConnector(STORAGE_CONN_STR, CONTAINER_NAME)
    except Exception as e:
        logger.critical("Aborting: Could not connect to storage.")
        return

    # --- 2. VERIFICATION STEP (Fail Fast) ---
    logger.info(f"Verifying existence of: '{TARGET_PREFIX}' in container '{CONTAINER_NAME}'...")
    if not storage.verify_source_exists(TARGET_PREFIX):
        logger.error(f"❌ File Not Found: No documents found matching prefix '{TARGET_PREFIX}'. Check your filename or folder path.")
        return # Stop execution here
    
    logger.info("✅ Source confirmed. Initializing AI Processor...")

    # --- 3. Initialize AI (Only if file exists) ---
    try:
        processor = DocumentProcessor(DOC_INTEL_ENDPOINT, DOC_INTEL_KEY)
    except Exception as e:
        logger.critical(f"Aborting: Could not connect to AI Service. {e}")
        return

    # --- 4. Processing Loop ---
    success_count = 0
    for blob_name in storage.get_blob_iterator(TARGET_PREFIX):
        file_bytes = storage.download_bytes(blob_name)
        if file_bytes:
            data = processor.analyze_stream(file_bytes, blob_name, MODEL_ID)
            if data:
                success_count += 1
                print(f"\n--- SUCCESS: {data['source']} ---")
                print(f"Stats: {data['page_count']} Pages | {data['tables']} Tables")

    logger.info(f"Job complete. Processed {success_count} files.")

if __name__ == "__main__":
    main()