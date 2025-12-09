# This is the correct architectural approach. In the Repository Pattern, the class responsible for persisting data (saving) is also responsible for reconstituting it (loading). This keeps your business logic clean; it just asks the repository for "Document X," regardless of whether it comes from a Blob or a NoSQL database.

import logging
import datetime
from abc import ABC, abstractmethod
from typing import Dict, Any, Optional
from pymongo import MongoClient
from urllib.parse import quote_plus
import os
import json


# Reuse the class we just created to avoid redundant connection code
from blob import AzureStorageConnector 

logger = logging.getLogger(__name__)

class PersistenceStrategy(ABC):
    """Abstract Base Class for Saving AND Loading data."""
    
    @abstractmethod
    def save(self, data: Dict[str, Any], unique_id: str) -> str:
        """Persist data."""
        pass

    @abstractmethod
    def load(self, unique_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve data by ID."""
        pass

    @abstractmethod
    def delete(self, unique_id: str) -> bool:
        """Permanently removes the record."""
        pass


class BlobPersistence(PersistenceStrategy):

    def __init__(self, connection_string: str, container_name: str):
        self.storage_service = AzureStorageConnector(connection_string, container_name)

    def save(self, data: Dict[str, Any], unique_id: str) -> str:
        # Append .json to the original filename
        target_name = f"{unique_id}.json"
        url = self.storage_service.upload_json(target_name, data)
        logger.info(f"Saved JSON to Blob: {target_name}")
        return url

    def load(self, unique_id: str) -> Optional[Dict[str, Any]]:
        target_name = f"{unique_id}.json"
        logger.info(f"Loading JSON from Blob: {target_name}")
        
        file_bytes = self.storage_service.download_bytes(target_name)
        if not file_bytes:
            return None
            
        try:
            return json.loads(file_bytes.decode('utf-8'))
        except json.JSONDecodeError as e:
            logger.error(f"Failed to decode JSON from {target_name}: {e}")
            return None

    def delete(self, unique_id: str) -> bool:
        target_name = f"{unique_id}.json"
        return self.storage_service.delete_blob(target_name)


class CosmosPersistence(PersistenceStrategy):

    def __init__(self, connection_string: str = None, database_name: str = "doc_analysis_db", collection_name: str = "results"):
        
        # 1. OPTION A: If full connection string is provided (and correctly formatted)
        final_connection_string = connection_string

        # 2. OPTION B: Construct it safely if components are in Env Vars (Recommended)
        # This handles special characters in passwords automatically.
        db_user = os.environ.get("COSMOS_USER")
        db_pass = os.environ.get("COSMOS_PASSWORD")
        db_host = os.environ.get("COSMOS_HOST") # e.g., "my-cluster.mongocluster.cosmos.azure.com"

        if db_user and db_pass and db_host:
            logger.info("Constructing Cosmos connection string from separate components...")
            safe_user = quote_plus(db_user)
            safe_pass = quote_plus(db_pass)
            
            # Construct standard MongoDB vCore string
            final_connection_string = (
                f"mongodb://{safe_user}:{safe_pass}@{db_host}:10260/"
                "?tls=true&authMechanism=SCRAM-SHA-256&retrywrites=false&maxIdleTimeMS=120000"
            )

        if not final_connection_string:
            raise ValueError("Missing Cosmos DB credentials. Set COSMOS_CONNECTION_STRING or (COSMOS_USER, COSMOS_PASSWORD, COSMOS_HOST).")

        try:
            self.client = MongoClient(final_connection_string)
            # Force a connection check immediately to fail fast if auth is wrong
            self.client.admin.command('ping')
            self.collection = self.client[database_name][collection_name]
            logger.info("✅ Connected to Cosmos DB successfully.")
            
        except Exception as e:
            logger.error(f"Failed to connect to Cosmos DB: {e}")
            raise

    def save(self, data: Dict[str, Any], unique_id: str) -> str:
        document = {
            "_id": unique_id,
            "ingested_at": datetime.datetime.utcnow(),
            "status": "extracted",
            "data": data
        }
        self.collection.replace_one({"_id": unique_id}, document, upsert=True)
        return unique_id

    def load(self, unique_id: str) -> Optional[Dict[str, Any]]:
        logger.info(f"Loading document from Cosmos DB: {unique_id}")
        doc = self.collection.find_one({"_id": unique_id})
        
        if doc and "data" in doc:
            # Return just the payload, hiding the DB specific fields like '_id'
            return doc["data"]
        elif doc:
            # Fallback for legacy documents structure
            return doc
        return None

    def delete(self, unique_id: str) -> bool:
        try:
            result = self.collection.delete_one({"_id": unique_id})
            if result.deleted_count > 0:
                logger.info(f"Deleted document from Cosmos: {unique_id}")
                return True
            else:
                logger.warning(f"Document {unique_id} not found in Cosmos.")
                return False
        except Exception as e:
            logger.error(f"Cosmos delete failed: {e}")
            return False

    def nuke_collection(self) -> bool:
        """
        Drops the entire collection. 
        """
        try:
            self.collection.drop()
            logger.info(f"🗑️  Dropped Cosmos Collection: {self.collection.name}")
            return True
        except Exception as e:
            logger.error(f"Failed to drop collection: {e}")
            return False