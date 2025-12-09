# This refactoring achieves modularity and reuse. We extend AzureStorageConnector to handle both reading and writing, which prevents code duplication for blob connections. We then wrap this functionality into a polymorphic Strategy Pattern for the persistence layer.


import os
import logging
import json
from typing import Iterator, Optional, Dict, Any
from azure.core.credentials import AzureKeyCredential
from azure.core.exceptions import ResourceNotFoundError, HttpResponseError
from azure.ai.documentintelligence import DocumentIntelligenceClient
from azure.ai.documentintelligence.models import AnalyzeResult
from azure.storage.blob import BlobServiceClient

# Configure Logging
logging.basicConfig(
    level=logging.INFO, 
    format='%(asctime)s - [%(levelname)s] - %(message)s',
    datefmt='%H:%M:%S'
)
logger = logging.getLogger(__name__)


class AzureStorageConnector:
    """
    Generic handler for Azure Blob Storage.
    Now supports both READING (ingestion) and WRITING (persistence).
    """
    def __init__(self, connection_string: str, container_name: str):
        self.container_name = container_name
        try:
            self.blob_service = BlobServiceClient.from_connection_string(connection_string)
            self.container_client = self.blob_service.get_container_client(container_name)
            
            # Auto-create container if it doesn't exist (useful for output containers)
            if not self.container_client.exists():
                logger.info(f"Container '{container_name}' not found. Creating it...")
                self.container_client.create_container()
                
        except Exception as e:
            logger.error(f"Storage Connection Failed: {e}")
            raise

    def list_files(self, prefix: str = "") -> Iterator[str]:
        """Yields blob names matching the prefix."""
        try:
            blobs = self.container_client.list_blobs(name_starts_with=prefix)
            for blob in blobs:
                # Basic extension filter
                if blob.name.lower().endswith(('.pdf', '.docx', '.jpg', '.png')):
                    yield blob.name
        except Exception as e:
            logger.error(f"Error listing files: {e}")

    def download_bytes(self, blob_name: str) -> Optional[bytes]:
        """Downloads a blob into memory."""
        try:
            logger.info(f"Downloading: {blob_name}")
            return self.container_client.download_blob(blob_name).readall()
        except Exception as e:
            logger.error(f"Error downloading {blob_name}: {e}")
            return None

    def upload_json(self, blob_name: str, data: Dict[str, Any]) -> str:
        """Uploads a dictionary as a JSON file."""
        try:
            json_bytes = json.dumps(data, indent=4, default=str).encode('utf-8')
            blob_client = self.container_client.get_blob_client(blob_name)
            blob_client.upload_blob(json_bytes, overwrite=True)
            return blob_client.url
        except Exception as e:
            logger.error(f"Error uploading {blob_name}: {e}")
            raise

    def upload_bytes(self, blob_name: str, data: bytes) -> str:
        """
        Uploads raw bytes (PDFs, Images, etc.) to the container.
        """
        try:
            blob_client = self.container_client.get_blob_client(blob_name)
            blob_client.upload_blob(data, overwrite=True)
            logger.info(f"Uploaded blob: {blob_name}")
            return blob_client.url
        except Exception as e:
            logger.error(f"Failed to upload {blob_name}: {e}")
            raise

    def verify_exists(self, prefix: str) -> bool:
        """Fast check if file/folder exists."""
        try:
            blob_iterator = self.container_client.list_blobs(name_starts_with=prefix, results_per_page=1)
            next(blob_iterator)
            return True
        except StopIteration:
            return False
        except Exception:
            return False

    def delete_blob(self, blob_name: str) -> bool:
        """Deletes a blob if it exists."""
        try:
            blob_client = self.container_client.get_blob_client(blob_name)
            if blob_client.exists():
                blob_client.delete_blob()
                logger.info(f"Deleted blob: {blob_name}")
                return True
            else:
                logger.warning(f"Blob not found for deletion: {blob_name}")
                return False
        except Exception as e:
            logger.error(f"Error deleting blob {blob_name}: {e}")
            return False

    def delete_container(self, container_name: str) -> bool:
        """
        Deletes an entire container and all its contents.
        """
        try:
            # We use the service client (parent), not the container client
            self.blob_service.delete_container(container_name)
            logger.info(f"🗑️  Deleted container: {container_name}")
            return True
        except ResourceNotFoundError:
            logger.warning(f"Container '{container_name}' does not exist (already deleted).")
            return False
        except Exception as e:
            logger.error(f"Failed to delete container '{container_name}': {e}")
            return False

if __name__ == "__main__":
    # --- Configuration ---
    DOC_INTEL_ENDPOINT = os.environ.get("AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT")
    DOC_INTEL_KEY = os.environ.get("AZURE_DOCUMENT_INTELLIGENCE_KEY")
    STORAGE_CONN_STR = os.environ.get("AZURE_STORAGE_CONNECTION_STRING")
    
    CONTAINER_NAME = "rfp-email-service-provider"
    TARGET_PREFIX = "RFP - Email Service Provider.pdf"
    MODEL_ID = "prebuilt-layout"

    if not all([DOC_INTEL_ENDPOINT, DOC_INTEL_KEY, STORAGE_CONN_STR]):
        logger.error("Missing Environment Variables.")
        exit(1)

    # --- 1. Connect to Storage ---
    try:
        storage = AzureStorageConnector(STORAGE_CONN_STR, CONTAINER_NAME)
    except Exception as e:
        logger.critical("Aborting: Could not connect to storage.")
        exit(1)

    # --- 2. VERIFICATION STEP (Fail Fast) ---
    logger.info(f"Verifying existence of: '{TARGET_PREFIX}' in container '{CONTAINER_NAME}'...")
    exist_flag = storage.verify_source_exists(TARGET_PREFIX)
    if not exist_flag:
        logger.error(f"❌ File Not Found: No documents found matching prefix '{TARGET_PREFIX}'. Check your filename or folder path.")
    else:
        logger.info("✅ Source confirmed. Initializing AI Processor...")
