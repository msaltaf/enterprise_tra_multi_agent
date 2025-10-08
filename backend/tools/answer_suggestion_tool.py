"""
Answer Suggestion Tool - RAG-powered answer recommendations
Suggests answers to TRA questions based on uploaded document context
"""

from typing import Dict, Any, Optional
from strands import tool

from backend.services.bedrock_kb_service import BedrockKnowledgeBaseService
from backend.services.dynamodb_service import DynamoDBService
from backend.core.config import get_settings


# Initialize services
_kb_service: Optional[BedrockKnowledgeBaseService] = None
_db_service: Optional[DynamoDBService] = None

def get_kb_service() -> BedrockKnowledgeBaseService:
    """Get singleton KB service."""
    global _kb_service
    if _kb_service is None:
        _kb_service = BedrockKnowledgeBaseService()
    return _kb_service

def get_db_service() -> DynamoDBService:
    """Get singleton DynamoDB service."""
    global _db_service
    if _db_service is None:
        _db_service = DynamoDBService()
    return _db_service


@tool
async def suggest_answer_from_context(
    assessment_id: str,
    question_text: str,
    question_type: str = "text",
    options: list = None
) -> dict:
    """
    Suggest answer to TRA question based on uploaded documents using RAG.
    
    Uses uploaded project documents to intelligently suggest the most appropriate
    answer based on document content, confidence level, and supporting evidence.
    
    Args:
        assessment_id: TRA assessment identifier
        question_text: The question being asked
        question_type: Type of question (text, select, multiselect, number)
        options: Available options for select/multiselect questions
    
    Returns:
        Dictionary with:
        - suggested_answer: Recommended answer
        - confidence: "high", "medium", "low"
        - supporting_context: Relevant document excerpts (max 3)
        - reasoning: Why this answer was suggested
        - has_suggestion: Boolean indicating if suggestion available
    """
    try:
        kb = get_kb_service()
        db = get_db_service()
        settings = get_settings()
        
        # Get assessment to check for linked documents
        assessment = await db.get_assessment(assessment_id)
        if not assessment:
            return {
                "success": False,
                "has_suggestion": False,
                "error": "Assessment not found"
            }
        
        # Get session_id from assessment metadata
        session_id = assessment.get("session_id", "")
        if not session_id:
            return {
                "success": True,
                "has_suggestion": False,
                "message": "No documents linked to this assessment"
            }
        
        # Query knowledge base with the question
        query = f"{question_text} (Context: {assessment.get('title', '')} project)"
        
        kb_results = await kb.retrieve_only(query=query, max_results=3)
        
        # Convert to expected format
        if kb_results and kb_results.get("results"):
            kb_results = [
                {
                    "content": result.get("snippet", result.get("text", "")),
                    "source": result.get("filename", "document"),
                    "score": 0.7  # Default score for local results
                }
                for result in kb_results.get("results", [])
            ]
        else:
            kb_results = []
        
        if not kb_results or len(kb_results) == 0:
            return {
                "success": True,
                "has_suggestion": False,
                "message": "No relevant context found in uploaded documents"
            }
        
        # Extract relevant context
        supporting_context = []
        confidence_score = 0.0
        
        for result in kb_results[:3]:
            score = float(result.get("score", 0))
            confidence_score = max(confidence_score, score)
            
            supporting_context.append({
                "text": result.get("content", "")[:300],  # First 300 chars
                "source": result.get("source", "Unknown"),
                "relevance_score": round(score, 2)
            })
        
        # Determine confidence level
        if confidence_score > 0.8:
            confidence = "high"
        elif confidence_score > 0.6:
            confidence = "medium"
        else:
            confidence = "low"
        
        # Generate answer suggestion based on question type and context
        suggested_answer = _generate_answer_suggestion(
            question_text=question_text,
            question_type=question_type,
            options=options,
            context=supporting_context,
            confidence=confidence
        )
        
        if not suggested_answer:
            return {
                "success": True,
                "has_suggestion": False,
                "message": "Could not generate confident suggestion from context"
            }
        
        # Generate reasoning
        reasoning = _generate_reasoning(
            question_text=question_text,
            suggested_answer=suggested_answer,
            context=supporting_context
        )
        
        return {
            "success": True,
            "has_suggestion": True,
            "suggested_answer": suggested_answer,
            "confidence": confidence,
            "supporting_context": supporting_context,
            "reasoning": reasoning,
            "message": f"Suggestion based on {len(supporting_context)} document excerpts"
        }
        
    except Exception as e:
        return {
            "success": False,
            "has_suggestion": False,
            "error": str(e)
        }


def _generate_answer_suggestion(
    question_text: str,
    question_type: str,
    options: list,
    context: list,
    confidence: str
) -> Optional[str]:
    """
    Generate answer suggestion based on context and question type.
    
    Uses simple keyword matching and context analysis.
    For production, this could use LLM for more sophisticated analysis.
    """
    if not context or confidence == "low":
        return None
    
    # Combine all context text
    combined_context = " ".join([c["text"].lower() for c in context])
    
    # For select questions, match against options
    if question_type in ["select", "multiselect"] and options:
        # Find best matching option
        best_match = None
        best_score = 0
        
        for option in options:
            option_value = option if isinstance(option, str) else option.get("value", "")
            option_label = option if isinstance(option, str) else option.get("label", "")
            
            # Count keyword matches
            keywords = option_label.lower().split()
            score = sum(1 for keyword in keywords if keyword in combined_context)
            
            if score > best_score:
                best_score = score
                best_match = option_value
        
        if best_score > 0:
            return best_match
    
    # For text questions, extract relevant snippet
    elif question_type == "text":
        # Look for key information patterns
        question_lower = question_text.lower()
        
        if "how many" in question_lower or "number of" in question_lower:
            # Extract numbers from context
            import re
            numbers = re.findall(r'\d+', combined_context)
            if numbers:
                return numbers[0]
        
        # Return most relevant excerpt (first 100 chars of highest scored context)
        if context:
            return context[0]["text"][:100].strip()
    
    return None


def _generate_reasoning(
    question_text: str,
    suggested_answer: str,
    context: list
) -> str:
    """Generate human-readable reasoning for the suggestion."""
    if not context:
        return "Based on general context"
    
    sources = [c.get("source", "document") for c in context]
    unique_sources = list(set(sources))
    
    if len(unique_sources) == 1:
        source_text = f"your {unique_sources[0]}"
    elif len(unique_sources) == 2:
        source_text = f"your {unique_sources[0]} and {unique_sources[1]}"
    else:
        source_text = "your uploaded documents"
    
    return f"Based on {source_text}, which mentions relevant information about this question"
