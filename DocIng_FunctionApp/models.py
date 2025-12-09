from dataclasses import dataclass, field
from typing import Dict, Any, List, Optional
from datetime import datetime


@dataclass
class DocumentInput:
    """
    Input model for document processing orchestration.
    """
    blob_name: str
    container_name: str
    enable_extraction: bool = True
    enable_semantic_analysis: bool = True
    persistence_type: str = "blob"  # "blob" or "cosmos"

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "blob_name": self.blob_name,
            "container_name": self.container_name,
            "enable_extraction": self.enable_extraction,
            "enable_semantic_analysis": self.enable_semantic_analysis,
            "persistence_type": self.persistence_type
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'DocumentInput':
        """Create from dictionary."""
        return cls(**data)


@dataclass
class ActivityResult:
    """
    Result model for activity execution.
    """
    success: bool
    activity_name: str
    timestamp: str
    data: Optional[Dict[str, Any]] = None
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "success": self.success,
            "activity_name": self.activity_name,
            "timestamp": self.timestamp,
            "data": self.data,
            "error": self.error
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'ActivityResult':
        """Create from dictionary."""
        return cls(**data)


@dataclass
class DownloadResult:
    """
    Result from download activity.
    """
    blob_name: str
    file_size: int
    content_type: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "blob_name": self.blob_name,
            "file_size": self.file_size,
            "content_type": self.content_type
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'DownloadResult':
        """Create from dictionary."""
        return cls(**data)


@dataclass
class ExtractionResult:
    """
    Result from document intelligence extraction activity.
    """
    source_id: str
    page_count: int
    tables: int
    content_length: int
    model: str

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "source_id": self.source_id,
            "page_count": self.page_count,
            "tables": self.tables,
            "content_length": self.content_length,
            "model": self.model
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'ExtractionResult':
        """Create from dictionary."""
        return cls(**data)


@dataclass
class SemanticResult:
    """
    Result from semantic analysis activity.
    """
    summary: str
    key_entities: List[str] = field(default_factory=list)
    requirements_count: int = 0
    questions_count: int = 0

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "summary": self.summary,
            "key_entities": self.key_entities,
            "requirements_count": self.requirements_count,
            "questions_count": self.questions_count
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'SemanticResult':
        """Create from dictionary."""
        return cls(**data)


@dataclass
class OrchestrationState:
    """
    Complete state of the orchestration workflow.
    Checkpointed automatically by Durable Functions.
    """
    instance_id: str
    blob_name: str
    started_at: str
    status: str = "started"  # started, downloading, extracting, analyzing, persisting, completed, failed
    download_result: Optional[DownloadResult] = None
    extraction_result: Optional[ExtractionResult] = None
    semantic_result: Optional[SemanticResult] = None
    completed_at: Optional[str] = None
    error: Optional[str] = None
    stages_completed: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for serialization."""
        return {
            "instance_id": self.instance_id,
            "blob_name": self.blob_name,
            "started_at": self.started_at,
            "status": self.status,
            "download_result": self.download_result.to_dict() if self.download_result else None,
            "extraction_result": self.extraction_result.to_dict() if self.extraction_result else None,
            "semantic_result": self.semantic_result.to_dict() if self.semantic_result else None,
            "completed_at": self.completed_at,
            "error": self.error,
            "stages_completed": self.stages_completed
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'OrchestrationState':
        """Create from dictionary."""
        download_result = DownloadResult.from_dict(data["download_result"]) if data.get("download_result") else None
        extraction_result = ExtractionResult.from_dict(data["extraction_result"]) if data.get("extraction_result") else None
        semantic_result = SemanticResult.from_dict(data["semantic_result"]) if data.get("semantic_result") else None

        return cls(
            instance_id=data["instance_id"],
            blob_name=data["blob_name"],
            started_at=data["started_at"],
            status=data.get("status", "started"),
            download_result=download_result,
            extraction_result=extraction_result,
            semantic_result=semantic_result,
            completed_at=data.get("completed_at"),
            error=data.get("error"),
            stages_completed=data.get("stages_completed", [])
        )
