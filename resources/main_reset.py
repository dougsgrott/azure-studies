import os
import logging
from blob import AzureStorageConnector
from persistence import CosmosPersistence

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(message)s')
logger = logging.getLogger(__name__)

def reset_cloud_infrastructure():
    # --- Configuration ---
    BLOB_CONN_STR = os.environ.get("AZURE_STORAGE_CONNECTION_STRING")
    COSMOS_CONN_STR = os.environ.get("COSMOS_CONNECTION_STRING")
    
    # 1. DEFINE TARGETS TO DESTROY
    # Based on your screenshot, these are the containers you have
    blob_containers_to_wipe = [
        "output-json-results", 
        "raw-documents", 
        "rfp-email-service-provider"
        # Note: Avoid deleting "$logs" as it is a system container
    ]

    print("\n" + "!"*50)
    print("WARNING: THIS WILL DELETE ALL DATA IN:")
    print(f"Blobs: {blob_containers_to_wipe}")
    print("Cosmos: Collection 'results'")
    print("!"*50 + "\n")
    
    confirm = input("Type 'DELETE' to confirm: ")
    if confirm != "DELETE":
        print("Aborted.")
        return

    # --- 2. NUKE BLOB STORAGE ---
    if BLOB_CONN_STR:
        print("\n--- Wiping Blob Storage ---")
        # We initialize with a dummy container name because we will access the parent service
        connector = AzureStorageConnector(BLOB_CONN_STR, "dummy")
        
        for container in blob_containers_to_wipe:
            connector.delete_container(container)
    else:
        logger.error("Missing Blob Connection String")

    # --- 3. NUKE COSMOS DB ---
    if COSMOS_CONN_STR:
        print("\n--- Wiping Cosmos DB ---")
        try:
            # Reuse your persistence class to find the collection
            db_handler = CosmosPersistence(COSMOS_CONN_STR, "doc_analysis_db", "results")
            db_handler.nuke_collection()
        except Exception as e:
            logger.error(f"Cosmos nuke failed: {e}")
    else:
        logger.warning("Skipping Cosmos DB (No Connection String found)")

    print("\n✅ System Reset Complete. You can now re-run ingestion.")

if __name__ == "__main__":
    reset_cloud_infrastructure()