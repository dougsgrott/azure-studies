import os
import logging
from typing import Optional

from blob import AzureStorageConnector
from document_intelligence import DocumentProcessor
from persistence import PersistenceStrategy, BlobPersistence, CosmosPersistence
from ai_processor import SemanticAnalyzer
from pipeline import ExtractionPipeline

logger = logging.getLogger(__name__)


class PipelineFactory:
    """
    Factory for creating pipeline instances with proper dependency injection.
    Reads configuration from environment variables (Azure Functions App Settings).
    """

    @staticmethod
    def create_pipeline(
        enable_extraction: bool = True,
        enable_semantic_analysis: bool = True,
        persistence_type: str = "blob"
    ) -> ExtractionPipeline:
        """
        Creates a fully configured ExtractionPipeline instance.

        Args:
            enable_extraction: Whether to enable Document Intelligence extraction
            enable_semantic_analysis: Whether to enable AI semantic analysis
            persistence_type: Type of persistence ("blob" or "cosmos")

        Returns:
            Configured ExtractionPipeline instance

        Raises:
            ValueError: If required environment variables are missing
        """
        logger.info("Initializing Pipeline Factory...")

        # --- 1. Storage Connector (Mandatory) ---
        storage_conn_str = os.environ.get("AZURE_STORAGE_CONNECTION_STRING")
        input_container = os.environ.get("INPUT_CONTAINER_NAME", "documents-input")

        if not storage_conn_str:
            raise ValueError("AZURE_STORAGE_CONNECTION_STRING environment variable is required")

        storage = AzureStorageConnector(storage_conn_str, input_container)
        logger.info(f"Storage connector initialized for container: {input_container}")

        # --- 2. Document Processor (Optional) ---
        doc_processor: Optional[DocumentProcessor] = None
        if enable_extraction:
            doc_intel_endpoint = os.environ.get("AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT")
            doc_intel_key = os.environ.get("AZURE_DOCUMENT_INTELLIGENCE_KEY")

            if doc_intel_endpoint and doc_intel_key:
                doc_processor = DocumentProcessor(doc_intel_endpoint, doc_intel_key)
                logger.info("Document Intelligence processor initialized")
            else:
                logger.warning("Document Intelligence credentials missing - extraction disabled")

        # --- 3. Persistence Strategy (Optional) ---
        persistence: Optional[PersistenceStrategy] = None

        if persistence_type.lower() == "blob":
            output_container = os.environ.get("OUTPUT_CONTAINER_NAME", "documents-output")
            persistence = BlobPersistence(storage_conn_str, output_container)
            logger.info(f"Blob persistence initialized for container: {output_container}")

        elif persistence_type.lower() == "cosmos":
            cosmos_conn_str = os.environ.get("COSMOS_CONNECTION_STRING")
            db_name = os.environ.get("COSMOS_DB_NAME", "doc_analysis_db")
            collection_name = os.environ.get("COSMOS_COLLECTION_NAME", "results")

            if cosmos_conn_str or all([
                os.environ.get("COSMOS_USER"),
                os.environ.get("COSMOS_PASSWORD"),
                os.environ.get("COSMOS_HOST")
            ]):
                persistence = CosmosPersistence(cosmos_conn_str, db_name, collection_name)
                logger.info(f"Cosmos persistence initialized for {db_name}/{collection_name}")
            else:
                logger.warning("Cosmos DB credentials missing - persistence disabled")

        # --- 4. Semantic Analyzer (Optional) ---
        analyzer: Optional[SemanticAnalyzer] = None
        if enable_semantic_analysis:
            openai_endpoint = os.environ.get("AZURE_OPENAI_ENDPOINT")
            openai_key = os.environ.get("AZURE_OPENAI_KEY")
            openai_deployment = os.environ.get("AZURE_OPENAI_DEPLOYMENT_NAME", "gpt-4o")
            openai_api_version = os.environ.get("AZURE_OPENAI_API_VERSION", "2023-12-01-preview")

            if openai_endpoint and openai_key:
                analyzer = SemanticAnalyzer(
                    openai_endpoint,
                    openai_key,
                    openai_deployment,
                    openai_api_version
                )
                logger.info("Azure OpenAI semantic analyzer initialized")
            else:
                logger.warning("Azure OpenAI credentials missing - semantic analysis disabled")

        # --- 5. Assemble Pipeline ---
        pipeline = ExtractionPipeline(
            storage_connector=storage,
            doc_processor=doc_processor,
            persistence=persistence,
            semantic_analyzer=analyzer
        )

        logger.info("Pipeline factory initialization complete")
        return pipeline


    @staticmethod
    def validate_configuration() -> dict:
        """
        Validates that required environment variables are set.

        Returns:
            Dictionary with validation results
        """
        required_vars = {
            "AZURE_STORAGE_CONNECTION_STRING": os.environ.get("AZURE_STORAGE_CONNECTION_STRING"),
        }

        optional_vars = {
            "AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT": os.environ.get("AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT"),
            "AZURE_DOCUMENT_INTELLIGENCE_KEY": os.environ.get("AZURE_DOCUMENT_INTELLIGENCE_KEY"),
            "AZURE_OPENAI_ENDPOINT": os.environ.get("AZURE_OPENAI_ENDPOINT"),
            "AZURE_OPENAI_KEY": os.environ.get("AZURE_OPENAI_KEY"),
            "COSMOS_CONNECTION_STRING": os.environ.get("COSMOS_CONNECTION_STRING"),
        }

        results = {
            "valid": all(required_vars.values()),
            "required": {k: bool(v) for k, v in required_vars.items()},
            "optional": {k: bool(v) for k, v in optional_vars.items()}
        }

        return results
