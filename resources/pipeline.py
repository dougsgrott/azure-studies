import logging
from typing import Optional, Dict, Any

# Import interfaces (Protocols) for type hinting
from blob import AzureStorageConnector
from document_intelligence import DocumentProcessor
from persistence import PersistenceStrategy
from ai_processor import SemanticAnalyzer
from ingestion import LocalFileIngester

logger = logging.getLogger(__name__)

class ExtractionPipeline:
    """
    Orchestrates the flow of document data from ingestion to semantic understanding.
    Uses Dependency Injection to allow optional stages.
    """
    def __init__(
        self,
        storage_connector: AzureStorageConnector,
        ingester: Optional[LocalFileIngester] = None,
        doc_processor: Optional[DocumentProcessor] = None,
        persistence: Optional[PersistenceStrategy] = None,
        semantic_analyzer: Optional[SemanticAnalyzer] = None
    ):
        """
        Args:
            storage_connector: Mandatory. Needed to read/write source files.
            ingester: Optional. If present, allows running ingestion from local disk.
            doc_processor: Optional. If present, runs OCR/Extraction.
            persistence: Optional. If present, saves results to DB/Blob.
            semantic_analyzer: Optional. If present, runs AI enrichment.
        """
        self.storage = storage_connector
        self.ingester = ingester
        self.processor = doc_processor
        self.persistence = persistence
        self.analyzer = semantic_analyzer

    def run_ingestion(self, local_folder: str) -> int:
        """
        Step 1: Uploads files from local disk to cloud.
        """
        if not self.ingester:
            logger.warning("🚫 SKIPPING INGESTION: No Ingester configured.")
            return 0
        
        logger.info(f"🚀 STARTING INGESTION from '{local_folder}'...")
        return self.ingester.ingest_folder(local_folder)

    def process_document(self, doc_id: str):
        """
        Main Pipeline: Run OCR -> Save Raw -> Run AI -> Save Enriched.
        Logic automatically adapts based on which components are available.
        """
        logger.info(f"⚡ PIPELINE STARTED for: {doc_id}")
        
        # State variable to hold the data as it moves through the pipe
        current_data: Optional[Dict[str, Any]] = None

        # --- STAGE A: DOCUMENT INTELLIGENCE (OCR) ---
        if self.processor:
            logger.info("--- Stage A: Document Intelligence ---")
            
            # 1. Download
            file_bytes = self.storage.download_bytes(doc_id)
            if not file_bytes:
                logger.error(f"❌ Aborting: Could not find file '{doc_id}' in storage.")
                return

            # 2. Extract
            current_data = self.processor.analyze_stream(file_bytes, doc_id)
            
            if current_data and self.persistence:
                self.persistence.save(current_data, doc_id)
                logger.info(f"💾 Checkpoint: Raw extraction saved.")
                
        elif self.persistence:
            # If no OCR processor, try to load existing data from DB to continue pipeline
            logger.info("--- Stage A: Skipped (Loading existing data) ---")
            current_data = self.persistence.load(doc_id)

        if not current_data:
            logger.error("❌ Pipeline Stopped: No data available (Extraction failed or no existing record found).")
            return

        # --- STAGE B: SEMANTIC ANALYSIS (AI) ---
        if self.analyzer:
            logger.info("--- Stage B: Semantic Analysis ---")
            
            # 1. Prepare text
            # (We handle the case where data might come from DB or fresh from Processor)
            raw_text = current_data.get("content", "")
            if not raw_text:
                logger.warning("⚠️  No text content found to analyze.")
            else:
                # 2. Analyze
                enrichment = self.analyzer.extract_structure(raw_text)
                
                # 3. Merge
                current_data["semantic_analysis"] = enrichment
                
                # 4. Save Final
                if self.persistence:
                    self.persistence.save(current_data, doc_id)
                    logger.info("💾 Checkpoint: Semantic enrichment saved.")
                    
                    # Optional: Print Summary
                    print(f"\n📝 AI Summary: {enrichment.get('summary', 'N/A')}\n")
        else:
            logger.info("--- Stage B: Skipped (No Semantic Analyzer configured) ---")

        logger.info(f"✅ PIPELINE COMPLETE for: {doc_id}")
