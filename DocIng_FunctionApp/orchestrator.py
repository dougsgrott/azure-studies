import logging
from datetime import datetime
from typing import Dict, Any
import azure.durable_functions as df

from models import (
    DocumentInput,
    ActivityResult,
    OrchestrationState,
    DownloadResult,
    ExtractionResult,
    SemanticResult
)

logger = logging.getLogger(__name__)


def document_processing_orchestrator(context: df.DurableOrchestrationContext) -> Dict[str, Any]:
    """
    Durable Functions Orchestrator for document processing pipeline.

    This orchestrator manages a stateful workflow with automatic checkpointing.
    If any activity fails, the framework knows which steps already succeeded
    and can resume from the point of failure.

    Workflow:
        1. Download document from Blob Storage
        2. Extract text with Document Intelligence
        3. Persist raw extraction (checkpoint)
        4. Perform semantic analysis with Azure OpenAI
        5. Persist enriched data (final checkpoint)

    Args:
        context: The orchestration context provided by Durable Functions

    Returns:
        Final orchestration state with all results
    """
    # Get input from the context
    input_dict = context.get_input()
    doc_input = DocumentInput.from_dict(input_dict)

    logger.info(f"[Orchestrator] Starting orchestration for: {doc_input.blob_name}")

    # Initialize orchestration state
    state = OrchestrationState(
        instance_id=context.instance_id,
        blob_name=doc_input.blob_name,
        started_at=datetime.utcnow().isoformat(),
        status="started"
    )

    try:
        # ==================== ACTIVITY 1: DOWNLOAD DOCUMENT ====================
        logger.info(f"[Orchestrator] Scheduling Activity 1: Download Document")
        state.status = "downloading"

        download_input = {
            "blob_name": doc_input.blob_name,
            "container_name": doc_input.container_name
        }

        download_result_dict = yield context.call_activity(
            "activity_download_document",
            download_input
        )

        download_activity = ActivityResult.from_dict(download_result_dict)

        if not download_activity.success:
            state.status = "failed"
            state.error = f"Download failed: {download_activity.error}"
            logger.error(f"[Orchestrator] {state.error}")
            return state.to_dict()

        state.download_result = DownloadResult.from_dict(download_activity.data)
        state.stages_completed.append("download")
        logger.info(f"[Orchestrator] Activity 1 completed successfully")

        # ==================== ACTIVITY 2: EXTRACT DOCUMENT ====================
        if doc_input.enable_extraction:
            logger.info(f"[Orchestrator] Scheduling Activity 2: Extract Document")
            state.status = "extracting"

            extract_input = {
                "blob_name": doc_input.blob_name,
                "container_name": doc_input.container_name
            }

            extract_result_dict = yield context.call_activity(
                "activity_extract_document",
                extract_input
            )

            extract_activity = ActivityResult.from_dict(extract_result_dict)

            if not extract_activity.success:
                state.status = "failed"
                state.error = f"Extraction failed: {extract_activity.error}"
                logger.error(f"[Orchestrator] {state.error}")
                return state.to_dict()

            # Store extraction metadata and full data for next steps
            state.extraction_result = ExtractionResult.from_dict(
                extract_activity.data["metadata"]
            )
            extracted_data = extract_activity.data["extracted_data"]
            state.stages_completed.append("extraction")
            logger.info(f"[Orchestrator] Activity 2 completed successfully")

            # ==================== ACTIVITY 3: PERSIST RAW EXTRACTION ====================
            logger.info(f"[Orchestrator] Scheduling Activity 3: Persist Extraction")
            state.status = "persisting_extraction"

            persist_extract_input = {
                "blob_name": doc_input.blob_name,
                "extracted_data": extracted_data,
                "persistence_type": doc_input.persistence_type
            }

            persist_extract_result_dict = yield context.call_activity(
                "activity_persist_extraction",
                persist_extract_input
            )

            persist_extract_activity = ActivityResult.from_dict(persist_extract_result_dict)

            if not persist_extract_activity.success:
                # Log warning but don't fail the entire orchestration
                logger.warning(
                    f"[Orchestrator] Persist extraction failed: {persist_extract_activity.error}"
                )
            else:
                state.stages_completed.append("persist_extraction")
                logger.info(f"[Orchestrator] Activity 3 completed successfully")

        else:
            logger.info(f"[Orchestrator] Extraction disabled - skipping Activities 2 and 3")
            # If extraction is disabled, we need to load existing data
            # This would require an additional activity to load from persistence
            extracted_data = None

        # ==================== ACTIVITY 4: SEMANTIC ANALYSIS ====================
        if doc_input.enable_semantic_analysis and extracted_data:
            logger.info(f"[Orchestrator] Scheduling Activity 4: Semantic Analysis")
            state.status = "analyzing"

            semantic_input = {
                "blob_name": doc_input.blob_name,
                "extracted_data": extracted_data
            }

            semantic_result_dict = yield context.call_activity(
                "activity_semantic_analysis",
                semantic_input
            )

            semantic_activity = ActivityResult.from_dict(semantic_result_dict)

            if not semantic_activity.success:
                # Log warning but don't fail - raw extraction is still saved
                logger.warning(
                    f"[Orchestrator] Semantic analysis failed: {semantic_activity.error}"
                )
            else:
                state.semantic_result = SemanticResult.from_dict(
                    semantic_activity.data["metadata"]
                )
                enrichment = semantic_activity.data["enrichment"]
                state.stages_completed.append("semantic_analysis")
                logger.info(f"[Orchestrator] Activity 4 completed successfully")

                # ==================== ACTIVITY 5: PERSIST ENRICHED DATA ====================
                logger.info(f"[Orchestrator] Scheduling Activity 5: Persist Enriched")
                state.status = "persisting_enriched"

                persist_enriched_input = {
                    "blob_name": doc_input.blob_name,
                    "extracted_data": extracted_data,
                    "enrichment": enrichment,
                    "persistence_type": doc_input.persistence_type
                }

                persist_enriched_result_dict = yield context.call_activity(
                    "activity_persist_enriched",
                    persist_enriched_input
                )

                persist_enriched_activity = ActivityResult.from_dict(persist_enriched_result_dict)

                if not persist_enriched_activity.success:
                    logger.warning(
                        f"[Orchestrator] Persist enriched failed: {persist_enriched_activity.error}"
                    )
                else:
                    state.stages_completed.append("persist_enriched")
                    logger.info(f"[Orchestrator] Activity 5 completed successfully")

        else:
            if not doc_input.enable_semantic_analysis:
                logger.info(f"[Orchestrator] Semantic analysis disabled - skipping Activities 4 and 5")
            else:
                logger.warning(f"[Orchestrator] No extracted data available - skipping semantic analysis")

        # ==================== ORCHESTRATION COMPLETE ====================
        state.status = "completed"
        state.completed_at = datetime.utcnow().isoformat()

        logger.info(
            f"[Orchestrator] Orchestration completed successfully for {doc_input.blob_name}\n"
            f"Stages completed: {', '.join(state.stages_completed)}\n"
            f"Duration: {context.current_utc_datetime - context.current_utc_datetime}"
        )

        return state.to_dict()

    except Exception as e:
        # Unhandled exception in orchestration
        state.status = "failed"
        state.error = f"Orchestration error: {str(e)}"
        state.completed_at = datetime.utcnow().isoformat()
        logger.error(f"[Orchestrator] Orchestration failed: {str(e)}", exc_info=True)
        return state.to_dict()


def get_orchestration_status_message(state: Dict[str, Any]) -> str:
    """
    Generates a human-readable status message from orchestration state.

    Args:
        state: Orchestration state dictionary

    Returns:
        Formatted status message
    """
    status = state.get("status", "unknown")
    blob_name = state.get("blob_name", "unknown")
    stages = state.get("stages_completed", [])

    if status == "completed":
        message = f"Document '{blob_name}' processed successfully.\n"
        message += f"Completed stages: {', '.join(stages)}\n"

        if state.get("extraction_result"):
            ext = state["extraction_result"]
            message += f"Extraction: {ext['page_count']} pages, {ext['content_length']} chars\n"

        if state.get("semantic_result"):
            sem = state["semantic_result"]
            message += f"Analysis: {sem['requirements_count']} requirements, {sem['questions_count']} questions\n"
            message += f"Summary: {sem['summary'][:100]}...\n"

        return message

    elif status == "failed":
        return f"Processing failed for '{blob_name}': {state.get('error', 'Unknown error')}"

    else:
        return f"Document '{blob_name}' is currently {status}. Stages completed: {', '.join(stages)}"
