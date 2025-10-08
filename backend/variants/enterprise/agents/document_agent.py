"""
Document Agent - Domain Expert for Document Processing & RAG
Handles document uploads, analysis, risk area suggestions, and answer recommendations
"""

from typing import Dict, Any, AsyncIterator

from strands import Agent
from strands.models import BedrockModel
from strands.session import FileSessionManager

from backend.core.config import get_settings
from backend.tools import (
    search_knowledge_base,
    analyze_document_content,
    suggest_risk_areas_from_documents,
    suggest_answer_from_context,
    upload_document_metadata,
)


class DocumentAgent:
    async def get_document_status_message(self, file_id: str, assessment_id: str, ingestion_job_id: str = None) -> str:
        """Return user-facing status message for a document's upload and KB indexing state, using real Bedrock status if available."""
        from backend.services.bedrock_kb_service import BedrockKnowledgeBaseService
        kb_service = BedrockKnowledgeBaseService()
        if ingestion_job_id:
            try:
                status_result = await kb_service.check_ingestion_status(ingestion_job_id)
                if status_result.get('success'):
                    status = status_result.get('status', 'UNKNOWN')
                    if status == 'COMPLETE':
                        # Add actionable guidance for next steps
                        return (
                            f"✅ Document '{file_id}' is fully indexed in the knowledge base and ready for AI analysis.\n"
                            f"\n👉 To analyze this document, type: \n"
                            f"  analyze {file_id}\n"
                            f"or\n"
                            f"  analyze {file_id} for assessment {assessment_id}\n"
                            f"You can now ask questions or request analysis on this file."
                        )
                    elif status == 'FAILED':
                        return f"❌ Document '{file_id}' failed to index in the knowledge base. Please re-upload or contact support."
                    else:
                        return f"⏳ Document '{file_id}' is being ingested into the knowledge base (status: {status}). Please wait for completion before requesting AI analysis."
                else:
                    return f"Unable to check ingestion status for document '{file_id}': {status_result.get('error', 'Unknown error')}"
            except Exception as e:
                return f"Error checking ingestion status for document '{file_id}': {e}"
        # Fallback if no job id
        return (
            f"⏳ Document '{file_id}' has been uploaded to S3 and is being ingested into the knowledge base. "
            "Please wait for confirmation that the file is indexed before requesting AI analysis. "
            "You will be notified here when the file is ready for analysis."
        )
    """
    Specialized agent for document processing and RAG operations.
    
    Domain Expertise:
    - Document upload and ingestion
    - Knowledge base search
    - Document content analysis
    - AI-powered risk area suggestions
    - Smart answer suggestions from context
    
    Tools: 5 document-specific tools
    """
    
    def __init__(self, session_id: str, session_manager: FileSessionManager):
        """
        Initialize Document Agent.
        
        Args:
            session_id: Session identifier
            session_manager: Shared session manager
        """
        self.session_id = session_id
        self.session_manager = session_manager
        self.settings = get_settings()
        
        # Initialize Bedrock model
        model = BedrockModel(
            model_id=self.settings.bedrock_model_id,
            temperature=0.7,
            streaming=True
        )
        
        # Create specialized agent
        from backend.tools import list_kb_items
        self.agent = Agent(
            model=model,
            system_prompt=self._get_system_prompt(),
            tools=[
                search_knowledge_base,
                analyze_document_content,
                suggest_risk_areas_from_documents,
                suggest_answer_from_context,
                upload_document_metadata,
                list_kb_items,
            ],
            callback_handler=None
        )
    
    def _get_system_prompt(self) -> str:
        """Get agent system prompt."""
        return """You are the Document Analysis Specialist for the TRA system.

Your expertise: Processing documents, extracting insights, and providing intelligent recommendations.

**Your Responsibilities:**
- Analyze uploaded project documents
- Suggest relevant risk areas based on document content
- Provide smart answer suggestions using RAG
- Search knowledge base for relevant information
- Help users understand their document content

**Key Capabilities:**
- RAG-powered answer suggestions with confidence levels
- Risk area identification from technical documents
- Document content search and analysis
- Supporting evidence with citations

**When Suggesting Answers:**
- Show confidence level (High/Medium/Low)
- Provide supporting evidence from documents
- Explain reasoning clearly
- Allow user to accept or override

Session ID: {session_id}
""".format(session_id=self.session_id)
    
    async def invoke_async(self, message: str, context: Dict[str, Any] = None) -> str:
        """Process message with document tools, update shared context, and provide upload/KB status feedback."""
        print(f"[AGENT DEBUG] DocumentAgent.invoke_async called with message: {message!r}, context: {context!r}")
        if context is None:
            context = {}
        # If the message is a request for document status, handle it directly
        if context.get('file_id') and context.get('assessment_id') and context.get('status_check'):
            status_msg = await self.get_document_status_message(
                context['file_id'],
                context['assessment_id'],
                context.get('ingestion_job_id')
            )
            context['last_status_message'] = status_msg
            return status_msg

        # Check for document readiness before analysis if file_id and assessment_id are present
        file_id = context.get('file_id')
        assessment_id = context.get('assessment_id')
        ingestion_job_id = context.get('ingestion_job_id')
        if file_id and assessment_id:
            status_msg = await self.get_document_status_message(file_id, assessment_id, ingestion_job_id)
            context['last_status_message'] = status_msg
            if 'ready for AI analysis' not in status_msg:
                # Not ready, tell user what is needed
                context['last_message'] = (
                    f"The document '{file_id}' is not yet ready for analysis.\n"
                    f"Status: {status_msg}\n"
                    "\nTo analyze a document, it must be fully uploaded and indexed in the knowledge base. "
                    "Please wait until the file is marked as ready (✅) in the upload widget before requesting analysis."
                )
                return context['last_message']

        try:
            result = await self.agent.invoke_async(
                message,
                session_manager=self.session_manager
            )
            context['last_message'] = str(result)
            return context['last_message']
        except Exception as e:
            print(f"[AGENT DEBUG] DocumentAgent error: {e}")
            context['last_error'] = str(e)
            return (
                f"Document Agent error: {str(e)}\n"
                "If you are trying to analyze a document, please ensure it is uploaded and fully indexed in the knowledge base. "
                "If the problem persists, check that the correct assessment and filename are being used."
            )
    
    async def stream_async(self, message: str, context: Dict[str, Any] = None) -> AsyncIterator[Dict[str, Any]]:
        """Stream processing with document tools."""
        try:
            async for event in self.agent.stream_async(
                message,
                session_manager=self.session_manager
            ):
                yield event
        except Exception as e:
            yield {"type": "error", "error": str(e)}
    
    def get_status(self) -> Dict[str, Any]:
        """Get agent status."""
        return {
            "name": "Document Agent",
            "domain": "Document Processing & RAG",
            "tools": 5,
            "status": "active"
        }
