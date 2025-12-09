import os
import logging
import argparse
from persistence import CosmosPersistence, BlobPersistence

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(message)s')
logger = logging.getLogger(__name__)

def get_configured_storage():
    """Factory to get the active storage backend."""
    mode = os.environ.get("STORAGE_MODE", "BLOB").upper()
    
    if mode == "COSMOS":
        conn = os.environ.get("COSMOS_CONNECTION_STRING")
        if not conn: raise ValueError("Missing Cosmos Connection String")
        # Ensure these match your main_semantic.py config
        return CosmosPersistence(conn, "doc_analysis_db", "results")
    else:
        conn = os.environ.get("AZURE_STORAGE_CONNECTION_STRING")
        if not conn: raise ValueError("Missing Storage Connection String")
        return BlobPersistence(conn, "output-json-results")

def nuke_resource_blob(target_id: str):
    """
    Orchestrates the deletion of a specific resource to allow a restart.
    """
    logger.info(f"☢️  INITIATING NUKE SEQUENCE FOR: '{target_id}'")
    
    try:
        conn = os.environ.get("AZURE_STORAGE_CONNECTION_STRING")
        if not conn: raise ValueError("Missing Storage Connection String")
        storage = BlobPersistence(conn, "output-json-results")
    except Exception as e:
        logger.error(f"Configuration failed: {e}")
        return

    success = storage.delete(target_id)
    if success:
        print(f"\n✅ SUCCESS: '{target_id}' has been vaporized from the persistence layer.")
        print("   You may now re-run the ingestion pipeline.")
    else:
        print(f"\n⚠️  WARNING: Could not find or delete '{target_id}'. It may already be gone.")



def nuke_resource_cosmos(target_id: str):
    """
    Orchestrates the deletion of a specific resource to allow a restart.
    """
    logger.info(f"☢️  INITIATING NUKE SEQUENCE FOR: '{target_id}'")
    
    try:
        conn = os.environ.get("COSMOS_CONNECTION_STRING")
        if not conn: raise ValueError("Missing Cosmos Connection String")
        storage = CosmosPersistence(conn, "doc_analysis_db", "results")
    except Exception as e:
        logger.error(f"Configuration failed: {e}")
        return

    success = storage.delete(target_id)
    if success:
        print(f"\n✅ SUCCESS: '{target_id}' has been vaporized from the persistence layer.")
        print("   You may now re-run the ingestion pipeline.")
    else:
        print(f"\n⚠️  WARNING: Could not find or delete '{target_id}'. It may already be gone.")


if __name__ == "__main__":
    # # Allow running from command line: python nuke.py "RFP - Email Service Provider.pdf"
    # parser = argparse.ArgumentParser(description="Delete processed RFP data to allow a restart.")
    # parser.add_argument("target_id", nargs="?", default="RFP - Email Service Provider.pdf", 
    #                     help="The ID (filename) of the document to delete.")
    # args = parser.parse_args()
    nuke_resource_blob("output-json-results")
    nuke_resource_blob("raw-documents")
    nuke_resource_blob("rfp-email-service-provider")

