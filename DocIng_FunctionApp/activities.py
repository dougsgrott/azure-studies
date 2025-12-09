import logging
import os
from datetime import datetime
from typing import Dict, Any

from blob import AzureStorageConnector
from document_intelligence import DocumentProcessor
from ai_processor import SemanticAnalyzer
from persistence import PersistenceStrategy, BlobPersistence, CosmosPersistence
from models import (
    ActivityResult,
    DownloadResult,
    ExtractionResult,
    SemanticResult
)

logger = logging.getLogger(__name__)


# ==================== ACTIVITY 1: DOWNLOAD DOCUMENT ====================

def activity_download_document(input_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Activity 1: Downloads the document from Blob Storage.

    Args:
        input_data: Dictionary containing blob_name and container_name

    Returns:
        ActivityResult with download metadata
    """
    blob_name = input_data["blob_name"]
    container_name = input_data.get("container_name", "documents-input")

    logger.info(f"[Activity: Download] Starting download for: {blob_name}")

    try:
        # Get storage connection
        storage_conn_str = os.environ.get("AZURE_STORAGE_CONNECTION_STRING")
        if not storage_conn_str:
            raise ValueError("AZURE_STORAGE_CONNECTION_STRING not configured")

        storage = AzureStorageConnector(storage_conn_str, container_name)

        # Download the file
        file_bytes = storage.download_bytes(blob_name)
        if not file_bytes:
            raise FileNotFoundError(f"Blob '{blob_name}' not found in container '{container_name}'")

        # Create result
        download_result = DownloadResult(
            blob_name=blob_name,
            file_size=len(file_bytes),
            content_type="application/pdf"  # Could be detected from blob properties
        )

        result = ActivityResult(
            success=True,
            activity_name="download_document",
            timestamp=datetime.utcnow().isoformat(),
            data=download_result.to_dict()
        )

        logger.info(f"[Activity: Download] Successfully downloaded {len(file_bytes)} bytes")
        return result.to_dict()

    except Exception as e:
        logger.error(f"[Activity: Download] Failed: {str(e)}")
        result = ActivityResult(
            success=False,
            activity_name="download_document",
            timestamp=datetime.utcnow().isoformat(),
            error=str(e)
        )
        return result.to_dict()


# ==================== ACTIVITY 2: EXTRACT WITH DOCUMENT INTELLIGENCE ====================

def activity_extract_document(input_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Activity 2: Extracts text and structure using Azure Document Intelligence.

    Args:
        input_data: Dictionary containing blob_name and container_name

    Returns:
        ActivityResult with extraction metadata and full extracted data
    """
    blob_name = input_data["blob_name"]
    container_name = input_data.get("container_name", "documents-input")

    logger.info(f"[Activity: Extract] Starting extraction for: {blob_name}")

    try:
        # Get credentials
        doc_intel_endpoint = os.environ.get("AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT")
        doc_intel_key = os.environ.get("AZURE_DOCUMENT_INTELLIGENCE_KEY")
        storage_conn_str = os.environ.get("AZURE_STORAGE_CONNECTION_STRING")

        if not all([doc_intel_endpoint, doc_intel_key, storage_conn_str]):
            raise ValueError("Document Intelligence credentials not configured")

        # Download file
        storage = AzureStorageConnector(storage_conn_str, container_name)
        file_bytes = storage.download_bytes(blob_name)
        if not file_bytes:
            raise FileNotFoundError(f"Blob '{blob_name}' not found")

        # Process with Document Intelligence
        processor = DocumentProcessor(doc_intel_endpoint, doc_intel_key)
        extracted_data = processor.analyze_stream(file_bytes, blob_name)

        if not extracted_data:
            raise ValueError("Document extraction returned empty result")

        # Create extraction result metadata
        extraction_result = ExtractionResult(
            source_id=blob_name,
            page_count=extracted_data.get("page_count", 0),
            tables=extracted_data.get("tables", 0),
            content_length=len(extracted_data.get("content", "")),
            model=extracted_data.get("metadata", {}).get("model", "unknown")
        )

        result = ActivityResult(
            success=True,
            activity_name="extract_document",
            timestamp=datetime.utcnow().isoformat(),
            data={
                "metadata": extraction_result.to_dict(),
                "extracted_data": extracted_data  # Full extraction for next steps
            }
        )

        logger.info(
            f"[Activity: Extract] Successfully extracted "
            f"{extraction_result.page_count} pages, "
            f"{extraction_result.content_length} chars"
        )
        return result.to_dict()

    except Exception as e:
        logger.error(f"[Activity: Extract] Failed: {str(e)}")
        result = ActivityResult(
            success=False,
            activity_name="extract_document",
            timestamp=datetime.utcnow().isoformat(),
            error=str(e)
        )
        return result.to_dict()


# ==================== ACTIVITY 3: PERSIST RAW EXTRACTION ====================

def activity_persist_extraction(input_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Activity 3: Saves the raw extraction results to storage.

    Args:
        input_data: Dictionary containing blob_name, extracted_data, and persistence_type

    Returns:
        ActivityResult with persistence confirmation
    """
    blob_name = input_data["blob_name"]
    extracted_data = input_data["extracted_data"]
    persistence_type = input_data.get("persistence_type", "blob")

    logger.info(f"[Activity: Persist Extraction] Saving raw extraction for: {blob_name}")

    try:
        # Create persistence strategy
        persistence = _get_persistence_strategy(persistence_type)

        if not persistence:
            logger.warning("[Activity: Persist Extraction] No persistence configured - skipping")
            result = ActivityResult(
                success=True,
                activity_name="persist_extraction",
                timestamp=datetime.utcnow().isoformat(),
                data={"message": "Persistence skipped - not configured"}
            )
            return result.to_dict()

        # Save the extraction
        unique_id = blob_name
        persistence.save(extracted_data, unique_id)

        result = ActivityResult(
            success=True,
            activity_name="persist_extraction",
            timestamp=datetime.utcnow().isoformat(),
            data={
                "blob_name": blob_name,
                "persistence_type": persistence_type,
                "record_id": unique_id
            }
        )

        logger.info(f"[Activity: Persist Extraction] Successfully saved to {persistence_type}")
        return result.to_dict()

    except Exception as e:
        logger.error(f"[Activity: Persist Extraction] Failed: {str(e)}")
        result = ActivityResult(
            success=False,
            activity_name="persist_extraction",
            timestamp=datetime.utcnow().isoformat(),
            error=str(e)
        )
        return result.to_dict()


# ==================== ACTIVITY 4: SEMANTIC ANALYSIS ====================

def activity_semantic_analysis(input_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Activity 4: Performs semantic analysis using Azure OpenAI.

    Args:
        input_data: Dictionary containing blob_name and extracted_data

    Returns:
        ActivityResult with semantic analysis results
    """
    blob_name = input_data["blob_name"]
    extracted_data = input_data["extracted_data"]

    logger.info(f"[Activity: Semantic Analysis] Starting analysis for: {blob_name}")

    try:
        # Get credentials
        openai_endpoint = os.environ.get("AZURE_OPENAI_ENDPOINT")
        openai_key = os.environ.get("AZURE_OPENAI_KEY")
        openai_deployment = os.environ.get("AZURE_OPENAI_DEPLOYMENT_NAME", "gpt-4o")
        openai_api_version = os.environ.get("AZURE_OPENAI_API_VERSION", "2023-12-01-preview")

        if not all([openai_endpoint, openai_key]):
            raise ValueError("Azure OpenAI credentials not configured")

        # Get the text content
        raw_text = extracted_data.get("content", "")
        if not raw_text:
            raise ValueError("No text content found in extracted data")

        # Perform semantic analysis
        analyzer = SemanticAnalyzer(
            openai_endpoint,
            openai_key,
            openai_deployment,
            openai_api_version
        )
        enrichment = analyzer.extract_structure(raw_text)

        # Create semantic result metadata
        semantic_result = SemanticResult(
            summary=enrichment.get("summary", "N/A"),
            key_entities=enrichment.get("key_entities", []),
            requirements_count=len(enrichment.get("requirements", [])),
            questions_count=len(enrichment.get("questions_to_answer", []))
        )

        result = ActivityResult(
            success=True,
            activity_name="semantic_analysis",
            timestamp=datetime.utcnow().isoformat(),
            data={
                "metadata": semantic_result.to_dict(),
                "enrichment": enrichment  # Full enrichment for next steps
            }
        )

        logger.info(
            f"[Activity: Semantic Analysis] Successfully analyzed - "
            f"{semantic_result.requirements_count} requirements, "
            f"{semantic_result.questions_count} questions"
        )
        return result.to_dict()

    except Exception as e:
        logger.error(f"[Activity: Semantic Analysis] Failed: {str(e)}")
        result = ActivityResult(
            success=False,
            activity_name="semantic_analysis",
            timestamp=datetime.utcnow().isoformat(),
            error=str(e)
        )
        return result.to_dict()


# ==================== ACTIVITY 5: PERSIST ENRICHED DATA ====================

def activity_persist_enriched(input_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Activity 5: Saves the enriched data (extraction + semantic analysis).

    Args:
        input_data: Dictionary containing blob_name, extracted_data, enrichment, and persistence_type

    Returns:
        ActivityResult with persistence confirmation
    """
    blob_name = input_data["blob_name"]
    extracted_data = input_data["extracted_data"]
    enrichment = input_data["enrichment"]
    persistence_type = input_data.get("persistence_type", "blob")

    logger.info(f"[Activity: Persist Enriched] Saving enriched data for: {blob_name}")

    try:
        # Merge extracted data with semantic analysis
        enriched_data = extracted_data.copy()
        enriched_data["semantic_analysis"] = enrichment

        # Create persistence strategy
        persistence = _get_persistence_strategy(persistence_type)

        if not persistence:
            logger.warning("[Activity: Persist Enriched] No persistence configured - skipping")
            result = ActivityResult(
                success=True,
                activity_name="persist_enriched",
                timestamp=datetime.utcnow().isoformat(),
                data={"message": "Persistence skipped - not configured"}
            )
            return result.to_dict()

        # Save the enriched data
        unique_id = blob_name
        persistence.save(enriched_data, unique_id)

        result = ActivityResult(
            success=True,
            activity_name="persist_enriched",
            timestamp=datetime.utcnow().isoformat(),
            data={
                "blob_name": blob_name,
                "persistence_type": persistence_type,
                "record_id": unique_id
            }
        )

        logger.info(f"[Activity: Persist Enriched] Successfully saved to {persistence_type}")
        return result.to_dict()

    except Exception as e:
        logger.error(f"[Activity: Persist Enriched] Failed: {str(e)}")
        result = ActivityResult(
            success=False,
            activity_name="persist_enriched",
            timestamp=datetime.utcnow().isoformat(),
            error=str(e)
        )
        return result.to_dict()


# ==================== HELPER FUNCTIONS ====================

def _get_persistence_strategy(persistence_type: str) -> PersistenceStrategy:
    """
    Creates the appropriate persistence strategy based on type.

    Args:
        persistence_type: "blob" or "cosmos"

    Returns:
        PersistenceStrategy instance or None
    """
    storage_conn_str = os.environ.get("AZURE_STORAGE_CONNECTION_STRING")

    if persistence_type.lower() == "blob":
        output_container = os.environ.get("OUTPUT_CONTAINER_NAME", "documents-output")
        if storage_conn_str:
            return BlobPersistence(storage_conn_str, output_container)

    elif persistence_type.lower() == "cosmos":
        cosmos_conn_str = os.environ.get("COSMOS_CONNECTION_STRING")
        db_name = os.environ.get("COSMOS_DB_NAME", "doc_analysis_db")
        collection_name = os.environ.get("COSMOS_COLLECTION_NAME", "results")

        if cosmos_conn_str or all([
            os.environ.get("COSMOS_USER"),
            os.environ.get("COSMOS_PASSWORD"),
            os.environ.get("COSMOS_HOST")
        ]):
            return CosmosPersistence(cosmos_conn_str, db_name, collection_name)

    return None
