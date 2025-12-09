# Document Extraction Pipeline - Azure Durable Functions

A serverless, **stateful** document processing pipeline built with **Azure Durable Functions** that extracts text and performs semantic analysis on documents using Azure Document Intelligence and Azure OpenAI.

## Architecture: Durable Functions Orchestrator Pattern

This application uses **Durable Functions** to implement a stateful orchestration with automatic checkpointing and retry logic.

### Key Benefits

- **Stateful Execution**: The framework automatically checkpoints progress to storage
- **Automatic Recovery**: If Activity 2 fails, the orchestrator knows Activity 1 already succeeded and can resume from the point of failure
- **Async Signaling**: Blob upload → Signal Orchestrator → Schedule tasks
- **Long-Running Workflows**: Support for workflows that take minutes or hours
- **Retry Logic**: Built-in retry policies for transient failures

### Components

```
┌─────────────────────────────────────────────────────────────────┐
│                    BLOB TRIGGER (Client)                         │
│  Document Upload → Signals Orchestrator → Returns Immediately   │
└──────────────────────┬──────────────────────────────────────────┘
                       │
                       ▼
┌─────────────────────────────────────────────────────────────────┐
│                   ORCHESTRATOR (Stateful)                        │
│         Manages Workflow + Automatic Checkpointing               │
└──────────────────────┬──────────────────────────────────────────┘
                       │
       ┌───────────────┼───────────────┬───────────────┬──────────┐
       ▼               ▼               ▼               ▼          ▼
┌──────────┐  ┌──────────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐
│Activity 1│  │  Activity 2  │  │Activity 3│  │Activity 4│  │Activity 5│
│ Download │→ │   Extract    │→ │  Persist │→ │ Semantic │→ │  Persist │
│ Document │  │(Doc Intel)   │  │   Raw    │  │ Analysis │  │ Enriched │
└──────────┘  └──────────────┘  └──────────┘  └──────────┘  └──────────┘
```

## Features

- **Stateful Orchestration**: Automatic state management and checkpointing
- **Async Signaling**: Non-blocking document ingestion
- **Activity-Based Pipeline**: Each step is an independent, retriable activity
- **Automatic Recovery**: Resume from last successful checkpoint on failure
- **Status Tracking**: Query orchestration status and history
- **Multiple Triggers**: Blob upload (automatic) or HTTP (manual)
- **Configurable Pipeline**: Enable/disable extraction and semantic analysis
- **Flexible Persistence**: Blob Storage (JSON) or Cosmos DB

## Workflow

### Activity 1: Download Document
- Downloads document bytes from Blob Storage
- **Checkpoint**: If this succeeds, it never needs to be repeated

### Activity 2: Extract Document
- Processes document with Azure Document Intelligence (OCR)
- Extracts text, tables, and structure
- **Checkpoint**: If extraction succeeds but later steps fail, extraction won't be repeated

### Activity 3: Persist Raw Extraction
- Saves raw extraction results to Blob/Cosmos
- **Checkpoint**: Raw data is safe even if semantic analysis fails

### Activity 4: Semantic Analysis
- Sends text to Azure OpenAI for analysis
- Extracts summary, entities, requirements, questions
- **Checkpoint**: If persistence fails, analysis won't be repeated

### Activity 5: Persist Enriched Data
- Saves final enriched data (extraction + semantic analysis)
- **Final Checkpoint**: Complete workflow state

## Prerequisites

- Python 3.9+
- Azure Functions Core Tools (v4)
- Azure Storage Account (for Durable Functions state storage)
- Azure subscription with:
  - Azure Document Intelligence resource
  - Azure OpenAI resource
  - Azure Cosmos DB (optional)

## Local Development Setup

### 1. Install Dependencies

```bash
cd DocIng_FunctionApp
pip install -r requirements.txt
```

### 2. Configure Settings

Edit [local.settings.json](local.settings.json) with your Azure credentials:

```json
{
  "Values": {
    "AZURE_STORAGE_CONNECTION_STRING": "your_storage_connection_string",
    "INPUT_CONTAINER_NAME": "documents-input",
    "OUTPUT_CONTAINER_NAME": "documents-output",
    "AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT": "your_endpoint",
    "AZURE_DOCUMENT_INTELLIGENCE_KEY": "your_key",
    "AZURE_OPENAI_ENDPOINT": "your_openai_endpoint",
    "AZURE_OPENAI_KEY": "your_openai_key",
    "AZURE_OPENAI_DEPLOYMENT_NAME": "gpt-4o",
    "PERSISTENCE_TYPE": "blob",
    "ENABLE_EXTRACTION": "true",
    "ENABLE_SEMANTIC_ANALYSIS": "true"
  }
}
```

### 3. Create Storage Containers

```bash
az storage container create --name documents-input --account-name YOUR_ACCOUNT
az storage container create --name documents-output --account-name YOUR_ACCOUNT
```

### 4. Run Locally

```bash
func start
```

## Usage

### 1. Automatic Processing (Blob Trigger → Async Signal)

Upload a document to trigger automatic processing:

```bash
az storage blob upload \
  --account-name YOUR_ACCOUNT \
  --container-name documents-input \
  --name document.pdf \
  --file ./document.pdf
```

**What Happens:**
1. Blob trigger fires → Signals orchestrator → Returns immediately
2. Orchestrator starts → Schedules Activity 1
3. Activities execute sequentially with automatic checkpointing
4. Query status using the instance ID from logs

### 2. Manual Processing (HTTP Start)

Start processing via HTTP endpoint:

```bash
curl -X POST http://localhost:7071/api/start-processing \
  -H "Content-Type: application/json" \
  -d '{
    "blob_name": "document.pdf",
    "enable_extraction": true,
    "enable_semantic_analysis": true,
    "persistence_type": "blob"
  }'
```

**Response:**
```json
{
  "id": "abc123def456",
  "statusQueryGetUri": "http://localhost:7071/runtime/webhooks/durabletask/instances/abc123def456",
  "sendEventPostUri": "...",
  "terminatePostUri": "...",
  "purgeHistoryDeleteUri": "..."
}
```

### 3. Check Orchestration Status

Using the instance ID from the response:

```bash
curl "http://localhost:7071/api/orchestration-status?instanceId=abc123def456"
```

**Response:**
```json
{
  "instanceId": "abc123def456",
  "runtimeStatus": "Completed",
  "createdTime": "2025-12-08T10:30:00Z",
  "lastUpdatedTime": "2025-12-08T10:32:15Z",
  "output": {
    "status": "completed",
    "blob_name": "document.pdf",
    "stages_completed": ["download", "extraction", "persist_extraction", "semantic_analysis", "persist_enriched"],
    "extraction_result": {
      "page_count": 42,
      "content_length": 125000
    },
    "semantic_result": {
      "summary": "This document outlines...",
      "requirements_count": 15,
      "questions_count": 8
    }
  }
}
```

### 4. Terminate Running Orchestration

```bash
curl -X POST http://localhost:7071/api/terminate-orchestration \
  -H "Content-Type: application/json" \
  -d '{
    "instanceId": "abc123def456",
    "reason": "User requested cancellation"
  }'
```

## API Endpoints

| Endpoint | Method | Auth | Description |
|----------|--------|------|-------------|
| `/api/start-processing` | POST | Function | Manually start orchestration |
| `/api/orchestration-status` | GET | Function | Get orchestration status by instance ID |
| `/api/terminate-orchestration` | POST | Function | Terminate a running orchestration |
| `/api/health` | GET | Anonymous | Health check endpoint |
| `/api/config` | GET | Function | Get configuration status |

## Orchestration Runtime Status

The orchestrator can be in the following states:

- **Running**: Orchestration is actively executing
- **Completed**: All activities completed successfully
- **Failed**: An activity failed and couldn't recover
- **Terminated**: Orchestration was manually terminated
- **Pending**: Waiting to start

## Stateful Execution Example

### Scenario: Activity 4 Fails

```
✅ Activity 1: Download     [COMPLETED - Checkpointed]
✅ Activity 2: Extract      [COMPLETED - Checkpointed]
✅ Activity 3: Persist Raw  [COMPLETED - Checkpointed]
❌ Activity 4: Semantic     [FAILED - OpenAI quota exceeded]
```

**What happens next:**
1. Orchestration status → Failed
2. Framework knows Activities 1-3 succeeded (checkpointed)
3. When issue is resolved, you can:
   - Restart orchestration → Skips to Activity 4
   - Activities 1-3 are NOT re-executed
   - Only Activity 4 runs again

## File Structure

```
DocIng_FunctionApp/
├── function_app.py           # Main entry: Orchestrator + Activities + Clients
├── orchestrator.py           # Orchestration logic (stateful workflow)
├── activities.py             # Individual activity functions (steps)
├── models.py                 # Data models for state management
├── factory.py                # Dependency injection factory
├── pipeline.py               # Legacy pipeline (kept for reference)
├── blob.py                   # Azure Blob Storage connector
├── document_intelligence.py  # Document Intelligence wrapper
├── ai_processor.py           # Azure OpenAI wrapper
├── persistence.py            # Persistence strategies (Blob/Cosmos)
├── requirements.txt          # Python dependencies (includes durable-functions)
├── host.json                 # Function host configuration
├── local.settings.json       # Local configuration
├── .funcignore              # Deployment ignore list
├── .gitignore               # Git ignore patterns
└── README.md                 # This file
```

## Configuration

### Environment Variables

**Required:**
- `AZURE_STORAGE_CONNECTION_STRING`: Storage for Durable Functions state + documents
- `AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT`: Document Intelligence endpoint
- `AZURE_DOCUMENT_INTELLIGENCE_KEY`: Document Intelligence key
- `AZURE_OPENAI_ENDPOINT`: Azure OpenAI endpoint
- `AZURE_OPENAI_KEY`: Azure OpenAI key

**Optional:**
- `INPUT_CONTAINER_NAME`: Input container (default: "documents-input")
- `OUTPUT_CONTAINER_NAME`: Output container (default: "documents-output")
- `PERSISTENCE_TYPE`: "blob" or "cosmos" (default: "blob")
- `ENABLE_EXTRACTION`: "true" or "false" (default: "true")
- `ENABLE_SEMANTIC_ANALYSIS`: "true" or "false" (default: "true")

## Deployment to Azure

### 1. Create Function App with Durable Functions Support

```bash
az functionapp create \
  --resource-group YOUR_RG \
  --consumption-plan-location eastus \
  --runtime python \
  --runtime-version 3.9 \
  --functions-version 4 \
  --name YOUR_FUNCTION_APP_NAME \
  --storage-account YOUR_STORAGE_ACCOUNT
```

**Important:** Durable Functions requires `AzureWebJobsStorage` to be a real storage account (not `UseDevelopmentStorage=true`).

### 2. Configure App Settings

```bash
az functionapp config appsettings set \
  --name YOUR_FUNCTION_APP_NAME \
  --resource-group YOUR_RG \
  --settings \
    AZURE_STORAGE_CONNECTION_STRING="your_connection_string" \
    INPUT_CONTAINER_NAME="documents-input" \
    OUTPUT_CONTAINER_NAME="documents-output" \
    AZURE_DOCUMENT_INTELLIGENCE_ENDPOINT="your_endpoint" \
    AZURE_DOCUMENT_INTELLIGENCE_KEY="your_key" \
    AZURE_OPENAI_ENDPOINT="your_openai_endpoint" \
    AZURE_OPENAI_KEY="your_openai_key" \
    AZURE_OPENAI_DEPLOYMENT_NAME="gpt-4o" \
    PERSISTENCE_TYPE="blob" \
    ENABLE_EXTRACTION="true" \
    ENABLE_SEMANTIC_ANALYSIS="true"
```

### 3. Deploy

```bash
func azure functionapp publish YOUR_FUNCTION_APP_NAME
```

## Monitoring

### View Orchestration History

Durable Functions automatically stores orchestration history in Azure Storage Tables:
- Check `<StorageAccount>/Tables/` for orchestration history
- Use Application Insights for detailed telemetry

### View Logs in Azure

```bash
func azure functionapp logstream YOUR_FUNCTION_APP_NAME
```

### Application Insights Queries

Query orchestration executions:
```kusto
traces
| where customDimensions.Category == "Host.Orchestrator"
| project timestamp, message, customDimensions
| order by timestamp desc
```

## Retry Policies

Activities can be configured with retry policies in [orchestrator.py](orchestrator.py:32):

```python
retry_options = df.RetryOptions(
    first_retry_interval_in_milliseconds=5000,
    max_number_of_attempts=3
)

result = yield context.call_activity_with_retry(
    "activity_extract_document",
    retry_options,
    extract_input
)
```

## Troubleshooting

### Issue: Orchestration stuck in "Running" state
- Check activity logs for errors
- Verify all activities are properly registered in [function_app.py](function_app.py)
- Ensure storage account is accessible

### Issue: Activities not executing
- Verify activity function names match orchestrator calls
- Check that activities are decorated with `@app.activity_trigger`
- Ensure input/output serialization is working

### Issue: State not persisting
- Verify `AzureWebJobsStorage` is set to a real storage account
- Check that storage account has necessary tables created
- Ensure storage connection string is valid

### Issue: Blob trigger not starting orchestration
- Verify blob trigger path matches container name
- Check that `AZURE_STORAGE_CONNECTION_STRING` is configured
- Ensure durable client is properly injected

## Cost Optimization

- **Consumption Plan**: Pay only for execution time
- **Automatic Checkpointing**: Reduces redundant processing after failures
- **Activity Pattern**: Each activity is billed separately
- **State Storage**: Minimal cost for orchestration state in Table Storage

## Security Best Practices

- Store credentials in Azure Key Vault
- Use Managed Identity when possible
- Enable HTTPS only
- Restrict function access with API keys
- Monitor orchestration history for sensitive data
- Set appropriate retention policies for state storage

## Advanced Features

### Custom Status Updates

Update orchestration status for real-time tracking:

```python
context.set_custom_status("Processing page 15 of 42")
```

### Sub-Orchestrations

Break complex workflows into sub-orchestrations:

```python
result = yield context.call_sub_orchestrator(
    "child_orchestrator",
    input_data
)
```

### Human Interaction Pattern

Wait for external events (approval workflows):

```python
approval = yield context.wait_for_external_event("approval_event")
```

## Performance Considerations

- **Activity Size**: Keep activities focused and small
- **Serialization**: All data passed between orchestrator and activities must be JSON-serializable
- **Long-Running**: For very long tasks (hours), consider breaking into sub-orchestrations
- **Parallelization**: Use `yield context.task_all()` for parallel activities

## License

MIT
