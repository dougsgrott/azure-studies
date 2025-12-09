import os
import logging
import json
# Import our modular classes
from persistence import CosmosPersistence, BlobPersistence
from ai_processor import SemanticAnalyzer

# Setup logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(message)s')
logger = logging.getLogger(__name__)

def main():
    # --- Configuration ---
    # Storage Config
    COSMOS_CONN = os.environ.get("COSMOS_CONNECTION_STRING")
    
    # OpenAI Config
    AOAI_ENDPOINT = os.environ.get("AZURE_OPENAI_ENDPOINT")
    AOAI_KEY = os.environ.get("AZURE_OPENAI_KEY")
    AOAI_DEPLOYMENT = "gpt-4o-rfp" # Or "gpt-35-turbo"

    # The ID we processed in the previous step
    TARGET_DOC_ID = "RFP - Email Service Provider.pdf"

    # --- Initialization ---
    try:
        # 1. Initialize Storage (To LOAD the raw data)
        # Note: Ideally use the factory pattern from previous turns
        storage = CosmosPersistence(COSMOS_CONN, "doc_analysis_db", "results")
        
        # 2. Initialize AI Processor
        ai_analyzer = SemanticAnalyzer(AOAI_ENDPOINT, AOAI_KEY, AOAI_DEPLOYMENT)
        
    except Exception as e:
        logger.critical(f"Init failed: {e}")
        return

    # --- Execution Pipeline ---
    
    # Step 1: LOAD raw data
    raw_record = storage.load(TARGET_DOC_ID)
    
    if not raw_record:
        logger.error(f"Document '{TARGET_DOC_ID}' not found in storage. Did you run ingestion?")
        return

    # Extract the text content from the loaded record
    # (Matches the structure we saved: {"content": "...", "tables": ...})
    raw_text = raw_record.get("content", "")
    
    if not raw_text:
        logger.warning("Document found, but 'content' field is empty.")
        return

    # Step 2: UNDERSTAND (Semantic Analysis)
    logger.info("Raw text loaded. Sending to AI...")
    semantic_data = ai_analyzer.extract_structure(raw_text, context="Request for Proposal (RFP)")
    
    # Step 3: DISPLAY (or Save again)
    print("\n" + "="*40)
    print(f"SEMANTIC ANALYSIS FOR: {TARGET_DOC_ID}")
    print("="*40)




    logger.info("Merging semantic analysis into document record...")
    
    raw_record["semantic_analysis"] = semantic_data
    
    # Optionally: Update a status field inside the data if your UI tracks it
    raw_record["metadata"]["enrichment_status"] = "completed"

    try:
        # We pass the modified dictionary back to save().
        # The CosmosPersistence class handles wrapping it into the final DB structure.
        saved_id = storage.save(raw_record, TARGET_DOC_ID)
        
        print("\n" + "="*50)
        print(f"✅ SUCCESS: Analysis saved to Database")
        print(f"   ID: {saved_id}")
        print("="*50)
        
        # Print a snippet of what was learned
        summary = semantic_data.get('summary', 'No summary generated.')
        print(f"\nAI Summary:\n{summary}\n")
        
    except Exception as e:
        logger.error(f"Failed to save updated record: {e}")

if __name__ == "__main__":
    main()