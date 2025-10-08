"""
Document Processing Tools - Strands 1.x Compatible
Tools for document analysis, RAG, and risk area identification
"""

from datetime import datetime
from typing import Dict, Any, List, Optional
from strands import tool

from backend.services.bedrock_kb_service import BedrockKnowledgeBaseService
from backend.services.file_tracking_service import FileTrackingService


# Initialize services
_kb_service: Optional[BedrockKnowledgeBaseService] = None
_file_tracker: Optional[FileTrackingService] = None

def get_kb_service() -> BedrockKnowledgeBaseService:
    """Get singleton Knowledge Base service."""
    global _kb_service
    if _kb_service is None:
        _kb_service = BedrockKnowledgeBaseService()
    return _kb_service

def get_file_tracker() -> FileTrackingService:
    """Get singleton File Tracking service."""
    global _file_tracker
    if _file_tracker is None:
        _file_tracker = FileTrackingService()
    return _file_tracker


@tool
async def search_knowledge_base(
    query: str,
    assessment_id: str,
    max_results: int = 5
) -> str:
    """
    Search uploaded documents using AWS Bedrock Knowledge Base.
    
    Args:
        query: Search query or question
        session_id: Session ID for context
        max_results: Maximum number of results to return
    
    Returns:
        String with search results and answer
    """
    try:
        kb = get_kb_service()
        # Enforce readiness check before querying KB
        # (Assume assessment_id is also the ingestion job id for simplicity, or adapt as needed)
        # In a real system, you may need to map assessment_id to the latest ingestion_job_id for the document(s)
        # Here, we check readiness for the whole assessment's KB folder
        # If you want per-file readiness, adapt to check by file/ingestion_job_id
        if hasattr(kb, 'get_knowledge_base_status'):
            kb_status = await kb.get_knowledge_base_status()
            if not kb_status.get('success'):
                return f"Knowledge base is not available: {kb_status.get('error', 'Unknown error')}"
        # Optionally, check for at least one indexed session/document
        # If not ready, return a clear message
        if hasattr(kb, 'get_knowledge_base_status') and kb_status.get('indexed_sessions', 0) == 0:
            return "⏳ The knowledge base is still ingesting documents. Please wait until the hourglass turns green (Ready) before searching."
        # Proceed with search
        result = await kb.retrieve_and_generate(
            query=query,
            assessment_id=assessment_id,
            context={"max_results": max_results}
        )
        if result.get("status") == "success":
            response = result.get("response", "No information found.")
            citations = result.get("citations", [])
            formatted_response = f"{response}\n\n"
            if citations:
                formatted_response += "**Sources:**\n"
                for i, citation in enumerate(citations[:3], 1):
                    source = citation.get("source", "Unknown")
                    formatted_response += f"{i}. {source}\n"
            return formatted_response
        else:
            return f"Search encountered an issue: {result.get('error', 'Unknown error')}"
    except Exception as e:
        return f"Error searching knowledge base: {str(e)}"


@tool
async def analyze_document_content(
    filename: str,
    assessment_id: str,
    analysis_type: str = "comprehensive"
) -> dict:
    """
    Analyze document content for specific information.
    
    Args:
        filename: Name of the document to analyze
        session_id: Session ID where document was uploaded
        analysis_type: Type of analysis (comprehensive, security, compliance, technical)
    
    Returns:
        Dictionary with analysis results
    """
    try:
        kb = get_kb_service()
        # Enforce readiness check before analysis
        if hasattr(kb, 'get_knowledge_base_status'):
            kb_status = await kb.get_knowledge_base_status()
            if not kb_status.get('success'):
                return {
                    "success": False,
                    "error": f"Knowledge base is not available: {kb_status.get('error', 'Unknown error')}"
                }
        if hasattr(kb, 'get_knowledge_base_status') and kb_status.get('indexed_sessions', 0) == 0:
            return {
                "success": False,
                "error": "⏳ The knowledge base is still ingesting documents. Please wait until the hourglass turns green (Ready) before analysis."
            }
        # Create analysis query based on type
        analysis_queries = {
            "comprehensive": f"Provide a comprehensive analysis of the document {filename}. Include key topics, important details, and main findings.",
            "security": f"Analyze {filename} for security-related information, including security controls, threats, vulnerabilities, and protective measures mentioned.",
            "compliance": f"Identify compliance requirements, regulatory standards, and legal obligations mentioned in {filename}.",
            "technical": f"Extract technical architecture details, system components, technologies, and infrastructure information from {filename}."
        }
        query = analysis_queries.get(analysis_type, analysis_queries["comprehensive"])
        result = await kb.retrieve_and_generate(
            query=query,
            assessment_id=assessment_id,
            context={"filename": filename, "analysis_type": analysis_type}
        )
        if result.get("status") == "success":
            return {
                "success": True,
                "filename": filename,
                "analysis_type": analysis_type,
                "analysis": result.get("response", ""),
                "confidence": result.get("confidence", 0.0)
            }
        else:
            return {
                "success": False,
                "error": result.get("error", "Analysis failed")
            }
    except Exception as e:
        return {
            "success": False,
            "error": str(e)
        }


@tool
async def suggest_risk_areas_from_documents(
    session_id: str,
    force_analysis: bool = False
) -> dict:
    """
    Analyze uploaded documents and suggest applicable TRA risk areas.
    
    This tool identifies which TRA risk areas apply based on document content:
    - Data Security (PII, sensitive data, privacy)
    - Infrastructure Security (cloud, networks, hosting)
    - Application Security (software, APIs, authentication)
    - Compliance (regulatory, standards, legal)
    - Business Continuity (DR, backup, availability)
    - Vendor Risk (third-party, suppliers, dependencies)
    
    Args:
        session_id: Session ID with uploaded documents
        force_analysis: Force re-analysis even if cached
    
    Returns:
        Dictionary with suggested risk areas and evidence
    """
    try:
        kb = get_kb_service()
        file_tracker = get_file_tracker()
        # Get uploaded files for this assessment (TRA)
        files = await file_tracker.get_assessment_files(session_id)
        if not files:
            return {
                "success": False,
                "error": "No documents found for this assessment",
                "suggested_risk_areas": []
            }
        
        # TRA risk areas to analyze
        risk_areas = {
            "Data Security": {
                "keywords": ["personal data", "PII", "sensitive", "privacy", "data classification", "confidential"],
                "description": "Personal data, sensitive information, data classification, privacy requirements"
            },
            "Infrastructure Security": {
                "keywords": ["cloud", "aws", "azure", "gcp", "server", "network", "infrastructure", "hosting"],
                "description": "Cloud services, networks, servers, hosting, system architecture"
            },
            "Application Security": {
                "keywords": ["application", "software", "api", "authentication", "authorization", "code", "development"],
                "description": "Software development, APIs, authentication, authorization, application security"
            },
            "Compliance": {
                "keywords": ["compliance", "regulatory", "regulation", "gdpr", "hipaa", "sox", "standard", "legal"],
                "description": "Regulatory requirements, industry standards, legal obligations, compliance frameworks"
            },
            "Business Continuity": {
                "keywords": ["disaster recovery", "backup", "availability", "resilience", "failover", "continuity"],
                "description": "Disaster recovery, backup systems, availability, business resilience"
            },
            "Vendor Risk": {
                "keywords": ["vendor", "third party", "supplier", "external", "partner", "integration"],
                "description": "Third-party services, external dependencies, vendor management, supplier risk"
            }
        }
        
        # Analyze documents for risk area identification
        risk_area_analysis_query = f"""
        Analyze ALL uploaded documents in this session and identify which TRA risk areas apply.
        
        For EACH of these risk areas, determine if it's mentioned or relevant:
        1. Data Security - Personal data, sensitive information, data classification, privacy
        2. Infrastructure Security - Cloud services, networks, servers, hosting, architecture
        3. Application Security - Software development, APIs, authentication, authorization
        4. Compliance - Regulatory requirements, industry standards, legal obligations
        5. Business Continuity - Disaster recovery, backup, availability, resilience
        6. Vendor Risk - Third-party services, external dependencies, supplier risk
        
        For each applicable risk area, provide:
        - WHY it applies (specific evidence from documents)
        - RISK LEVEL (High/Medium/Low) based on content
        - KEY CONCERNS mentioned in documents
        - SPECIFIC DETAILS from the documents (numbers, requirements, standards)
        
        Format as a clear analysis identifying ALL applicable risk areas.
        """
        
        result = await kb.retrieve_and_generate(
            query=risk_area_analysis_query,
            assessment_id=session_id,
            context={
                "operation": "risk_area_identification",
                "files": [f["filename"] for f in files]
            }
        )
        
        analysis_text = result.get("response", "")
        
        # Parse analysis to identify mentioned risk areas
        suggested_areas = []
        evidence_by_area = {}
        
        for area_name, area_info in risk_areas.items():
            # Check if risk area is mentioned in analysis
            area_mentioned = (
                area_name.lower() in analysis_text.lower() or
                any(keyword in analysis_text.lower() for keyword in area_info["keywords"])
            )
            
            if area_mentioned:
                # Extract evidence snippet for this area
                # Find paragraph mentioning this area
                sentences = analysis_text.split('.')
                evidence = []
                for sentence in sentences:
                    if area_name.lower() in sentence.lower() or any(kw in sentence.lower() for kw in area_info["keywords"][:3]):
                        evidence.append(sentence.strip())
                        if len(evidence) >= 2:
                            break
                
                suggested_areas.append(area_name)
                evidence_by_area[area_name] = {
                    "description": area_info["description"],
                    "evidence": " ".join(evidence[:2]) if evidence else f"{area_name} indicators found in documents",
                    "documents": [f["filename"] for f in files]
                }
        
        return {
            "success": True,
            "session_id": session_id,
            "files_analyzed": len(files),
            "suggested_risk_areas": suggested_areas,
            "evidence": evidence_by_area,
            "full_analysis": analysis_text,
            "message": f"Identified {len(suggested_areas)} applicable risk areas from {len(files)} documents"
        }
        
    except Exception as e:
        return {
            "success": False,
            "error": str(e),
            "suggested_risk_areas": []
        }


@tool
async def upload_document_metadata(
    filename: str,
    session_id: str,
    file_id: str,
    project_name: str = None,
    tags: List[str] = None
) -> dict:
    """
    Record document upload metadata for tracking.
    
    Args:
        filename: Original filename
        session_id: Session ID
        file_id: Unique file identifier
        project_name: Associated project name
        tags: Document tags for categorization
    
    Returns:
        Dictionary with metadata confirmation
    """
    try:
        file_tracker = get_file_tracker()
        
        # Create metadata record
        metadata = {
            "file_id": file_id,
            "filename": filename,
            "session_id": session_id,
            "project_name": project_name,
            "tags": tags or [],
            "uploaded_at": datetime.utcnow().isoformat(),
            "status": "uploaded"
        }
        
        return {
            "success": True,
            "file_id": file_id,
            "filename": filename,
            "metadata": metadata
        }
        
    except Exception as e:
        return {
            "success": False,
            "error": str(e)
        }
