import os
import logging
from azure.core.credentials import AzureKeyCredential
from azure.core.exceptions import HttpResponseError
from azure.search.documents.indexes import SearchIndexClient, SearchIndexerClient
from azure.search.documents.indexes.models import (
    SearchIndex,
    SearchIndexer,
    SearchIndexerDataSourceConnection,
    SearchIndexerDataContainer,
    SimpleField,
    SearchableField,
    SearchFieldDataType,
    FieldMapping,
    FieldMappingFunction
)

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


class AzureSearchPipeline:
    def __init__(self, service_endpoint, admin_key):
        """
        Initialize clients for managing Indexes and Indexers.
        """
        self.credential = AzureKeyCredential(admin_key)
        self.service_endpoint = service_endpoint
        
        try:
            self.index_client = SearchIndexClient(endpoint=service_endpoint, credential=self.credential)
            self.indexer_client = SearchIndexerClient(endpoint=service_endpoint, credential=self.credential)
        except Exception as e:
            logger.error(f"Failed to initialize Azure Search clients: {e}")
            raise

    def create_blob_datasource(self, datasource_name, connection_string, container_name):
        """
        Creates or updates a Data Source connection to Azure Blob Storage.
        """
        logger.info(f"Creating/Updating data source '{datasource_name}'...")
        container = SearchIndexerDataContainer(name=container_name)
        data_source = SearchIndexerDataSourceConnection(
            name=datasource_name,
            type="azureblob",
            connection_string=connection_string,
            container=container
        )
        try:
            result = self.indexer_client.create_or_update_data_source_connection(data_source)
            logger.info(f"Data source '{result.name}' created/updated successfully.")
            return result
        except HttpResponseError as e:
            logger.error(f"Error creating data source: {e.message}")
            raise

    def create_blob_datasource_for_single_blob(self, datasource_name, connection_string, container_name, blob_path):
        """
        Creates a Data Source that indexes only a single blob by using a prefix query.
        Example blob_path: 'myfolder/singlefile.pdf' or just 'singlefile.pdf'
        """
        logger.info(f"Creating/Updating single-blob data source '{datasource_name}'...")

        container = SearchIndexerDataContainer(
            name=container_name,
            query=blob_path  # <-- This is the key change
        )

        data_source = SearchIndexerDataSourceConnection(
            name=datasource_name,
            type="azureblob",
            connection_string=connection_string,
            container=container
        )

        try:
            result = self.indexer_client.create_or_update_data_source_connection(data_source)
            logger.info(f"Single-blob data source '{result.name}' created/updated successfully.")
            return result
        except HttpResponseError as e:
            logger.error(f"Error creating data source: {e.message}")
            raise

    def create_index(self, index_name):
        """
        Creates or updates the Search Index schema.
        Defines fields for content (extracted text) and metadata.
        """
        logger.info(f"Creating/Updating index '{index_name}'...")
        
        fields = [
            # The key field must be a string. We will map base64 encoded URL to this.
            SimpleField(name="id", type=SearchFieldDataType.String, key=True),
            
            # The 'content' field will hold the text extracted from the PDF/Word doc.
            SearchableField(name="content", type=SearchFieldDataType.String, analyzer_name="en.microsoft"),
            
            # Metadata fields useful for RFPs
            SimpleField(name="metadata_storage_name", type=SearchFieldDataType.String),
            SimpleField(name="metadata_storage_path", type=SearchFieldDataType.String),
            SimpleField(name="metadata_storage_last_modified", type=SearchFieldDataType.DateTimeOffset),
            SimpleField(name="metadata_storage_size", type=SearchFieldDataType.Int64),
        ]

        index = SearchIndex(name=index_name, fields=fields)
        
        try:
            result = self.index_client.create_or_update_index(index)
            logger.info(f"Index '{result.name}' created/updated successfully.")
            return result
        except HttpResponseError as e:
            logger.error(f"Error creating index: {e.message}")
            raise

    def create_indexer(self, indexer_name, datasource_name, index_name):
        """
        Creates or updates the Indexer which runs the pipeline.
        Maps blob metadata path to the index 'id' field using base64 encoding.
        """
        logger.info(f"Creating/Updating indexer '{indexer_name}'...")

        # Field mappings allow us to transform data before it hits the index.
        # We MUST base64 encode the storage path to ensure it is a valid document key.
        field_mappings = [
            FieldMapping(
                source_field_name="metadata_storage_path",
                target_field_name="id",
                mapping_function=FieldMappingFunction(name="base64Encode")
            ),
            # The blob indexer automatically extracts text into a field named 'content' if it exists.
            # Explicitly mapping it ensures clarity.
            FieldMapping(source_field_name="content", target_field_name="content")
        ]

        indexer = SearchIndexer(
            name=indexer_name,
            data_source_name=datasource_name,
            target_index_name=index_name,
            field_mappings=field_mappings,
            # 'parameters' can be used to tweak PDF extraction (e.g., fail on unsupported types)
            parameters={"configuration": {"parsingMode": "default"}} 
        )

        try:
            result = self.indexer_client.create_or_update_indexer(indexer)
            logger.info(f"Indexer '{result.name}' created/updated successfully.")
            return result
        except HttpResponseError as e:
            logger.error(f"Error creating indexer: {e.message}")
            raise

    def run_indexer(self, indexer_name):
        """
        Manually triggers the indexer to run immediately.
        """
        logger.info(f"Running indexer '{indexer_name}'...")
        try:
            self.indexer_client.run_indexer(indexer_name)
            logger.info("Indexer run triggered successfully.")
        except HttpResponseError as e:
            logger.error(f"Error running indexer: {e.message}")

def main():
    # Configuration - Load from Environment Variables for security
    # In a real scenario, never hardcode keys in the script.
    SEARCH_ENDPOINT = os.environ.get("AZURE_SEARCH_ENDPOINT")
    SEARCH_KEY = os.environ.get("AZURE_SEARCH_ADMIN_KEY")
    BLOB_CONNECTION_STRING = os.environ.get("AZURE_STORAGE_CONNECTION_STRING")
    
    # Based on the URL provided: 
    # https://rfpblob8001.blob.core.windows.net/rfp-email-service-provider/
    BLOB_CONTAINER_NAME = "rfp-email-service-provider"

    SINGLE_BLOB_PATH = "final-rfp.pdf"  # or "subfolder/final-rfp.pdf"

    # Naming resources
    DATA_SOURCE_NAME = "rfp-blob-datasource"
    INDEX_NAME = "rfp-index"
    INDEXER_NAME = "rfp-indexer"

    if not all([SEARCH_ENDPOINT, SEARCH_KEY, BLOB_CONNECTION_STRING]):
        logger.error("Missing required environment variables. Please set AZURE_SEARCH_ENDPOINT, AZURE_SEARCH_ADMIN_KEY, and AZURE_STORAGE_CONNECTION_STRING.")
        return

    try:
        pipeline = AzureSearchPipeline(SEARCH_ENDPOINT, SEARCH_KEY)

        pipeline.create_blob_datasource_for_single_blob(
            DATA_SOURCE_NAME,
            BLOB_CONNECTION_STRING,
            BLOB_CONTAINER_NAME,
            SINGLE_BLOB_PATH
        )

        # 1. Create Data Source
        pipeline.create_blob_datasource(DATA_SOURCE_NAME, BLOB_CONNECTION_STRING, BLOB_CONTAINER_NAME)

        # 2. Create Index
        pipeline.create_index(INDEX_NAME)

        # 3. Create Indexer
        pipeline.create_indexer(INDEXER_NAME, DATA_SOURCE_NAME, INDEX_NAME)

        # 4. Run Indexer
        pipeline.run_indexer(INDEXER_NAME)
        
        logger.info("Pipeline execution completed. Check Azure Portal for indexer status.")

    except Exception as e:
        logger.error(f"Pipeline failed: {e}")

if __name__ == "__main__":
    main()