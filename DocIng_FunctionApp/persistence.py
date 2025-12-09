import logging
import datetime
import json
from abc import ABC, abstractmethod
from typing import Dict, Any, Optional
from pymongo import MongoClient
from urllib.parse import quote_plus
import os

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
    """
    Saves extracted data as JSON files in Azure Blob Storage.
    """

    def __init__(self, connection_string: str, container_name: str):
        self.storage_service = AzureStorageConnector(connection_string, container_name)

    def save(self, data: Dict[str, Any], unique_id: str) -> str:
        """
        Saves data as a JSON blob.

        Args:
            data: The data to save
            unique_id: Unique identifier for the record

        Returns:
            URL of the saved blob
        """
        target_name = f"{unique_id}.json"
        url = self.storage_service.upload_json(target_name, data)
        logger.info(f"Saved JSON to Blob: {target_name}")
        return url

    def load(self, unique_id: str) -> Optional[Dict[str, Any]]:
        """
        Loads data from a JSON blob.

        Args:
            unique_id: Unique identifier for the record

        Returns:
            The loaded data or None if not found
        """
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
        """
        Deletes a JSON blob.

        Args:
            unique_id: Unique identifier for the record

        Returns:
            True if deleted, False otherwise
        """
        target_name = f"{unique_id}.json"
        return self.storage_service.delete_blob(target_name)


class CosmosPersistence(PersistenceStrategy):
    """
    Saves extracted data to Azure Cosmos DB (MongoDB API).
    """

    def __init__(
        self,
        connection_string: str = None,
        database_name: str = "doc_analysis_db",
        collection_name: str = "results"
    ):
        """
        Initialize Cosmos DB connection.

        Args:
            connection_string: Full connection string (optional if env vars are set)
            database_name: Name of the database
            collection_name: Name of the collection
        """
        final_connection_string = connection_string

        # Construct connection string from environment variables if not provided
        db_user = os.environ.get("COSMOS_USER")
        db_pass = os.environ.get("COSMOS_PASSWORD")
        db_host = os.environ.get("COSMOS_HOST")

        if db_user and db_pass and db_host:
            logger.info("Constructing Cosmos connection string from separate components...")
            safe_user = quote_plus(db_user)
            safe_pass = quote_plus(db_pass)

            final_connection_string = (
                f"mongodb://{safe_user}:{safe_pass}@{db_host}:10260/"
                "?tls=true&authMechanism=SCRAM-SHA-256&retrywrites=false&maxIdleTimeMS=120000"
            )

        if not final_connection_string:
            raise ValueError(
                "Missing Cosmos DB credentials. Set COSMOS_CONNECTION_STRING or "
                "(COSMOS_USER, COSMOS_PASSWORD, COSMOS_HOST)."
            )

        try:
            self.client = MongoClient(final_connection_string)
            # Force a connection check immediately to fail fast if auth is wrong
            self.client.admin.command('ping')
            self.collection = self.client[database_name][collection_name]
            logger.info("Connected to Cosmos DB successfully.")

        except Exception as e:
            logger.error(f"Failed to connect to Cosmos DB: {e}")
            raise

    def save(self, data: Dict[str, Any], unique_id: str) -> str:
        """
        Saves data to Cosmos DB.

        Args:
            data: The data to save
            unique_id: Unique identifier for the record

        Returns:
            The unique_id
        """
        document = {
            "_id": unique_id,
            "ingested_at": datetime.datetime.utcnow(),
            "status": "extracted",
            "data": data
        }
        self.collection.replace_one({"_id": unique_id}, document, upsert=True)
        logger.info(f"Saved document to Cosmos: {unique_id}")
        return unique_id

    def load(self, unique_id: str) -> Optional[Dict[str, Any]]:
        """
        Loads data from Cosmos DB.

        Args:
            unique_id: Unique identifier for the record

        Returns:
            The loaded data or None if not found
        """
        logger.info(f"Loading document from Cosmos DB: {unique_id}")
        doc = self.collection.find_one({"_id": unique_id})

        if doc and "data" in doc:
            # Return just the payload, hiding DB-specific fields
            return doc["data"]
        elif doc:
            # Fallback for legacy document structure
            return doc
        return None

    def delete(self, unique_id: str) -> bool:
        """
        Deletes a document from Cosmos DB.

        Args:
            unique_id: Unique identifier for the record

        Returns:
            True if deleted, False otherwise
        """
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

        Returns:
            True if successful, False otherwise
        """
        try:
            self.collection.drop()
            logger.info(f"Dropped Cosmos Collection: {self.collection.name}")
            return True
        except Exception as e:
            logger.error(f"Failed to drop collection: {e}")
            return False
