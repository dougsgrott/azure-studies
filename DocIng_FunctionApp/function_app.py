import logging
import json
import os
import azure.functions as func
import azure.durable_functions as df

from models import DocumentInput
from orchestrator import document_processing_orchestrator, get_orchestration_status_message
from activities import (
    activity_download_document,
    activity_extract_document,
    activity_persist_extraction,
    activity_semantic_analysis,
    activity_persist_enriched
)
from factory import PipelineFactory

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - [%(levelname)s] - %(name)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Create the Durable Functions App instance
app = df.DFApp(http_auth_level=func.AuthLevel.FUNCTION)


# ==================== ORCHESTRATOR ====================

@app.orchestration_trigger(context_name="context")
def document_orchestrator(context: df.DurableOrchestrationContext):
    """
    Main orchestrator for document processing pipeline.
    Manages stateful execution with automatic checkpointing.
    """
    return document_processing_orchestrator(context)


# ==================== ACTIVITIES ====================

@app.activity_trigger(input_name="activityInput")
def activity_download_document_func(activityInput: dict):
    """Activity 1: Download document from Blob Storage."""
    return activity_download_document(activityInput)


@app.activity_trigger(input_name="activityInput")
def activity_extract_document_func(activityInput: dict):
    """Activity 2: Extract text using Document Intelligence."""
    return activity_extract_document(activityInput)


@app.activity_trigger(input_name="activityInput")
def activity_persist_extraction_func(activityInput: dict):
    """Activity 3: Persist raw extraction results."""
    return activity_persist_extraction(activityInput)


@app.activity_trigger(input_name="activityInput")
def activity_semantic_analysis_func(activityInput: dict):
    """Activity 4: Perform semantic analysis with Azure OpenAI."""
    return activity_semantic_analysis(activityInput)


@app.activity_trigger(input_name="activityInput")
def activity_persist_enriched_func(activityInput: dict):
    """Activity 5: Persist enriched data."""
    return activity_persist_enriched(activityInput)


# ==================== CLIENT FUNCTIONS ====================

@app.blob_trigger(
    arg_name="myblob",
    path="documents-input/{name}",
    connection="AZURE_STORAGE_CONNECTION_STRING"
)
@app.durable_client_input(client_name="client")
async def blob_trigger_start_orchestration(
    myblob: func.InputStream,
    client: df.DurableOrchestrationClient
) -> None:
    """
    Blob Trigger: Async signaling pattern.

    When a document is uploaded to Blob Storage:
    1. This function is triggered
    2. It signals the orchestrator to start processing
    3. Returns immediately (async pattern)
    4. Orchestrator manages the workflow independently

    Args:
        myblob: The uploaded blob
        client: Durable orchestration client
    """
    logger.info(
        f"[Blob Trigger] New document uploaded\n"
        f"Name: {myblob.name}\n"
        f"Size: {myblob.length} bytes"
    )

    try:
        # Extract blob name from path
        blob_name = myblob.name.split('/')[-1]

        # Skip if not a supported document type
        if not blob_name.lower().endswith(('.pdf', '.docx', '.jpg', '.png')):
            logger.info(f"[Blob Trigger] Skipping unsupported file type: {blob_name}")
            return

        # Get configuration from environment
        container_name = os.environ.get("INPUT_CONTAINER_NAME", "documents-input")
        persistence_type = os.environ.get("PERSISTENCE_TYPE", "blob")
        enable_extraction = os.environ.get("ENABLE_EXTRACTION", "true").lower() == "true"
        enable_semantic = os.environ.get("ENABLE_SEMANTIC_ANALYSIS", "true").lower() == "true"

        # Create input for orchestrator
        doc_input = DocumentInput(
            blob_name=blob_name,
            container_name=container_name,
            enable_extraction=enable_extraction,
            enable_semantic_analysis=enable_semantic,
            persistence_type=persistence_type
        )

        # Start the orchestration (async signal)
        instance_id = await client.start_new(
            "document_orchestrator",
            client_input=doc_input.to_dict()
        )

        logger.info(
            f"[Blob Trigger] Started orchestration for {blob_name}\n"
            f"Instance ID: {instance_id}\n"
            f"Check status at: /api/orchestration-status?instanceId={instance_id}"
        )

    except Exception as e:
        logger.error(f"[Blob Trigger] Failed to start orchestration: {str(e)}", exc_info=True)


@app.route(
    route="start-processing",
    methods=["POST"]
)
@app.durable_client_input(client_name="client")
async def http_start_orchestration(
    req: func.HttpRequest,
    client: df.DurableOrchestrationClient
) -> func.HttpResponse:
    """
    HTTP Client: Manually start document processing orchestration.

    POST /api/start-processing
    Body: {
        "blob_name": "document.pdf",
        "container_name": "documents-input",
        "enable_extraction": true,
        "enable_semantic_analysis": true,
        "persistence_type": "blob"
    }

    Returns instance_id and status query URLs.

    Args:
        req: HTTP request
        client: Durable orchestration client

    Returns:
        HTTP response with orchestration details
    """
    logger.info("[HTTP Start] Processing request to start orchestration")

    try:
        # Parse request body
        req_body = req.get_json()

        # Create document input
        doc_input = DocumentInput(
            blob_name=req_body.get("blob_name"),
            container_name=req_body.get("container_name", "documents-input"),
            enable_extraction=req_body.get("enable_extraction", True),
            enable_semantic_analysis=req_body.get("enable_semantic_analysis", True),
            persistence_type=req_body.get("persistence_type", "blob")
        )

        if not doc_input.blob_name:
            return func.HttpResponse(
                json.dumps({"error": "Missing 'blob_name' in request body"}),
                mimetype="application/json",
                status_code=400
            )

        # Start the orchestration
        instance_id = await client.start_new(
            "document_orchestrator",
            client_input=doc_input.to_dict()
        )

        # Get management URLs
        response = client.create_check_status_response(req, instance_id)

        logger.info(f"[HTTP Start] Started orchestration {instance_id} for {doc_input.blob_name}")

        return response

    except ValueError as e:
        logger.error(f"[HTTP Start] Invalid request: {str(e)}")
        return func.HttpResponse(
            json.dumps({"error": "Invalid JSON in request body"}),
            mimetype="application/json",
            status_code=400
        )
    except Exception as e:
        logger.error(f"[HTTP Start] Error: {str(e)}", exc_info=True)
        return func.HttpResponse(
            json.dumps({"error": str(e)}),
            mimetype="application/json",
            status_code=500
        )


@app.route(
    route="orchestration-status",
    methods=["GET"]
)
@app.durable_client_input(client_name="client")
async def get_orchestration_status(
    req: func.HttpRequest,
    client: df.DurableOrchestrationClient
) -> func.HttpResponse:
    """
    Get orchestration status by instance ID.

    GET /api/orchestration-status?instanceId={id}

    Args:
        req: HTTP request
        client: Durable orchestration client

    Returns:
        HTTP response with orchestration status
    """
    instance_id = req.params.get('instanceId')

    if not instance_id:
        return func.HttpResponse(
            json.dumps({"error": "Missing 'instanceId' query parameter"}),
            mimetype="application/json",
            status_code=400
        )

    try:
        status = await client.get_status(instance_id)

        if not status:
            return func.HttpResponse(
                json.dumps({"error": f"Orchestration instance '{instance_id}' not found"}),
                mimetype="application/json",
                status_code=404
            )

        # Build response
        response_data = {
            "instanceId": status.instance_id,
            "runtimeStatus": status.runtime_status.name,
            "createdTime": status.created_time.isoformat() if status.created_time else None,
            "lastUpdatedTime": status.last_updated_time.isoformat() if status.last_updated_time else None,
            "input": status.input,
            "output": status.output,
            "customStatus": status.custom_status
        }

        # Add human-readable message if completed
        if status.output and isinstance(status.output, dict):
            response_data["message"] = get_orchestration_status_message(status.output)

        return func.HttpResponse(
            json.dumps(response_data, indent=2, default=str),
            mimetype="application/json",
            status_code=200
        )

    except Exception as e:
        logger.error(f"[Status Check] Error: {str(e)}", exc_info=True)
        return func.HttpResponse(
            json.dumps({"error": str(e)}),
            mimetype="application/json",
            status_code=500
        )


@app.route(
    route="terminate-orchestration",
    methods=["POST"]
)
@app.durable_client_input(client_name="client")
async def terminate_orchestration(
    req: func.HttpRequest,
    client: df.DurableOrchestrationClient
) -> func.HttpResponse:
    """
    Terminate a running orchestration.

    POST /api/terminate-orchestration
    Body: { "instanceId": "abc123", "reason": "User requested termination" }

    Args:
        req: HTTP request
        client: Durable orchestration client

    Returns:
        HTTP response with termination confirmation
    """
    try:
        req_body = req.get_json()
        instance_id = req_body.get('instanceId')
        reason = req_body.get('reason', 'Terminated by user')

        if not instance_id:
            return func.HttpResponse(
                json.dumps({"error": "Missing 'instanceId' in request body"}),
                mimetype="application/json",
                status_code=400
            )

        await client.terminate(instance_id, reason)

        logger.info(f"[Terminate] Terminated orchestration {instance_id}: {reason}")

        return func.HttpResponse(
            json.dumps({
                "status": "terminated",
                "instanceId": instance_id,
                "reason": reason
            }),
            mimetype="application/json",
            status_code=200
        )

    except Exception as e:
        logger.error(f"[Terminate] Error: {str(e)}", exc_info=True)
        return func.HttpResponse(
            json.dumps({"error": str(e)}),
            mimetype="application/json",
            status_code=500
        )


# ==================== UTILITY ENDPOINTS ====================

@app.route(
    route="health",
    methods=["GET"],
    auth_level=func.AuthLevel.ANONYMOUS
)
def health_check(req: func.HttpRequest) -> func.HttpResponse:
    """
    Health check endpoint.

    GET /api/health

    Args:
        req: HTTP request

    Returns:
        HTTP response with health status
    """
    logger.info("[Health] Health check endpoint called")

    try:
        config_status = PipelineFactory.validate_configuration()

        response_data = {
            "status": "healthy",
            "mode": "durable_functions",
            "configuration": config_status
        }

        return func.HttpResponse(
            json.dumps(response_data, indent=2),
            mimetype="application/json",
            status_code=200
        )

    except Exception as e:
        logger.error(f"[Health] Health check failed: {str(e)}")
        return func.HttpResponse(
            json.dumps({"status": "unhealthy", "error": str(e)}),
            mimetype="application/json",
            status_code=500
        )


@app.route(
    route="config",
    methods=["GET"]
)
def get_config(req: func.HttpRequest) -> func.HttpResponse:
    """
    Get current configuration status.

    GET /api/config

    Args:
        req: HTTP request

    Returns:
        HTTP response with configuration details
    """
    logger.info("[Config] Configuration endpoint called")

    try:
        config_status = PipelineFactory.validate_configuration()

        return func.HttpResponse(
            json.dumps(config_status, indent=2),
            mimetype="application/json",
            status_code=200
        )

    except Exception as e:
        logger.error(f"[Config] Failed to retrieve configuration: {str(e)}")
        return func.HttpResponse(
            json.dumps({"error": str(e)}),
            mimetype="application/json",
            status_code=500
        )
