import os
import logging
from typing import List
from blob import AzureStorageConnector

logger = logging.getLogger(__name__)

class LocalFileIngester:
    """
    Scans a local directory and uploads files to Azure Blob Storage
    using the AzureStorageConnector.
    """
    def __init__(self, storage_connector: AzureStorageConnector):
        self.storage = storage_connector

    def ingest_folder(self, folder_path: str, allowed_extensions: List[str] = None) -> int:
        """
        Recursively finds files in a local folder and uploads them.
        
        Args:
            folder_path: Local path (e.g., "./sample_rfps")
            allowed_extensions: List of filters (e.g., ['.pdf', '.docx'])
            
        Returns:
            Count of successfully uploaded files.
        """
        if not os.path.exists(folder_path):
            logger.error(f"Local folder not found: {folder_path}")
            return 0

        logger.info(f"Scanning local folder: {folder_path}")
        
        success_count = 0
        
        # Walk through directory (recursive)
        for root, _, files in os.walk(folder_path):
            for filename in files:
                
                # 1. Filter by extension (Optional)
                if allowed_extensions:
                    if not any(filename.lower().endswith(ext) for ext in allowed_extensions):
                        continue

                # 2. Construct paths
                local_file_path = os.path.join(root, filename)
                
                # Create a relative path for the blob name to preserve folder structure
                # e.g., "local_folder/subdir/file.pdf" -> "subdir/file.pdf"
                relative_path = os.path.relpath(local_file_path, folder_path)
                
                # Normalize slashes for cloud storage (Windows uses \, cloud uses /)
                blob_name = relative_path.replace("\\", "/")

                # 3. Read and Upload
                try:
                    with open(local_file_path, "rb") as f:
                        file_data = f.read()
                        
                    self.storage.upload_bytes(blob_name, file_data)
                    success_count += 1
                    
                except Exception as e:
                    logger.error(f"Skipping {filename}: {e}")

        return success_count