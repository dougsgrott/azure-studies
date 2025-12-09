import os
import logging
from blob import AzureStorageConnector
from ingestion import LocalFileIngester

# Setup logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(message)s')
logger = logging.getLogger(__name__)

def main():
    # --- Configuration ---
    STORAGE_CONN_STR = os.environ.get("AZURE_STORAGE_CONNECTION_STRING")
    TARGET_CONTAINER = "rfp-email-service-provider"  # Where files will land in Azure
    LOCAL_SOURCE_FOLDER = r"C:\Users\douglas.sgrott_indic\Documents\Study\azure-studies\data\rfp" # Folder on your computer
    
    # --- Validation ---
    if not STORAGE_CONN_STR:
        logger.error("Missing AZURE_STORAGE_CONNECTION_STRING environment variable.")
        return

    try:
        # 1. Initialize Cloud Connector
        connector = AzureStorageConnector(STORAGE_CONN_STR, TARGET_CONTAINER)
        
        # 2. Initialize Local Ingester
        ingester = LocalFileIngester(connector)
        
        # 3. Execute Upload
        # We only want to upload documents, ignoring system files
        count = ingester.ingest_folder(
            LOCAL_SOURCE_FOLDER, 
            allowed_extensions=['.pdf', '.docx', '.doc']
        )
        
        if count > 0:
            logger.info(f"✅ Success! Uploaded {count} files to container '{TARGET_CONTAINER}'.")
        else:
            logger.warning("No files were uploaded. Check your folder path and extensions.")

    except Exception as e:
        logger.critical(f"Upload failed: {e}")

if __name__ == "__main__":
    # Create a dummy folder for testing if it doesn't exist
    # if not os.path.exists("./my_local_rfps"):
    #     os.makedirs("./my_local_rfps")
    #     print("Created './my_local_rfps' folder. Put some PDFs there and run this script again.")
    
    main()