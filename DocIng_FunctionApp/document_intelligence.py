import logging
from typing import Dict, Any
from azure.core.credentials import AzureKeyCredential
from azure.ai.documentintelligence import DocumentIntelligenceClient
from azure.ai.documentintelligence.models import AnalyzeResult

logger = logging.getLogger(__name__)


class DocumentProcessor:
    """
    Generic Wrapper for Azure Document Intelligence.
    Optimized for Azure Functions environment.
    """
    def __init__(self, endpoint: str, key: str):
        self.client = DocumentIntelligenceClient(
            endpoint=endpoint,
            credential=AzureKeyCredential(key)
        )

    def analyze_stream(self, file_bytes: bytes, source_name: str, model_id: str = "prebuilt-layout") -> Dict[str, Any]:
        """
        Analyzes a document from bytes.

        Args:
            file_bytes: The document content as bytes
            source_name: Name of the source file
            model_id: Document Intelligence model to use

        Returns:
            Structured dictionary with extracted content
        """
        logger.info(f"Analyzing '{source_name}' with model '{model_id}'...")
        try:
            poller = self.client.begin_analyze_document(
                model_id=model_id,
                body=file_bytes,
                content_type="application/octet-stream"
            )
            result: AnalyzeResult = poller.result()
            return self._structure_output(result, source_name, model_id)
        except Exception as e:
            logger.error(f"Analysis failed for {source_name}: {e}")
            return {}

    def _structure_output(self, result: AnalyzeResult, filename: str, model_id: str) -> Dict[str, Any]:
        """
        Converts AnalyzeResult to a structured dictionary.

        Args:
            result: The analysis result from Document Intelligence
            filename: Source file name
            model_id: Model used for analysis

        Returns:
            Structured dictionary with extracted data
        """
        return {
            "source_id": filename,
            "page_count": len(result.pages) if result.pages else 0,
            "content": result.content if result.content else "",
            "tables": len(result.tables) if result.tables else 0,
            "metadata": {
                "model": model_id,
                "api_version": result.api_version
            }
        }
