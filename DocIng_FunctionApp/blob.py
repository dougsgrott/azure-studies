import os
import logging
import json
from typing import Iterator, Optional, Dict, Any
from azure.storage.blob import BlobServiceClient

logger = logging.getLogger(__name__)


class AzureStorageConnector:
    """
    Generic handler for Azure Blob Storage.
    Supports both READING (ingestion) and WRITING (persistence).
    Optimized for Azure Functions environment.
    """
    def __init__(self, connection_string: str, container_name: str):
        self.container_name = container_name
        try:
            self.blob_service = BlobServiceClient.from_connection_string(connection_string)
            self.container_client = self.blob_service.get_container_client(container_name)

            # Auto-create container if it doesn't exist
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
        """Uploads raw bytes (PDFs, Images, etc.) to the container."""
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
        """Deletes an entire container and all its contents."""
        try:
            self.blob_service.delete_container(container_name)
            logger.info(f"Deleted container: {container_name}")
            return True
        except Exception as e:
            logger.error(f"Failed to delete container '{container_name}': {e}")
            return False
