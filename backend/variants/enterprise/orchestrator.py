"""
Enterprise Orchestrator Agent
Routes requests to specialized domain agents using Strands 1.x patterns
"""


from typing import Dict, Any, AsyncIterator
from datetime import datetime
import re

from strands import Agent
from strands.models import BedrockModel
from strands.session import FileSessionManager

from backend.core.config import get_settings
from .agents.assessment_agent import AssessmentAgent
from .agents.document_agent import DocumentAgent
from .agents.question_agent import QuestionAgent
from .agents.status_agent import StatusAgent


class EnterpriseOrchestratorAgent:
    """
    Enterprise TRA Orchestrator - Multi-Agent Architecture
    
    Routes user requests to specialized domain agents:
    - Assessment Agent: Lifecycle management
    - Document Agent: RAG & analysis
    - Question Agent: Questionnaire flow
    - Status Agent: Reporting & export
    
    Features:
    - Intelligent routing based on user intent
    - Shared state management across agents
    - Strands 1.x native implementation
    - Production-ready error handling
    """
    
    def __init__(self, session_id: str = None):
        """
        Initialize Enterprise Orchestrator with specialized agents.
        
        Args:
            session_id: Session identifier for state management
        """
        self.settings = get_settings()
        self.session_id = session_id or f"enterprise_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}_{id(self)}"
        
        # Initialize Strands session manager (shared across agents)
        self.session_manager = FileSessionManager(
            session_id=self.session_id,
            storage_dir=self.settings.session_storage_dir
        )
        
        # Initialize specialized agents
        self.assessment_agent = AssessmentAgent(self.session_id, self.session_manager)
        self.document_agent = DocumentAgent(self.session_id, self.session_manager)
        self.question_agent = QuestionAgent(self.session_id, self.session_manager)
        self.status_agent = StatusAgent(self.session_id, self.session_manager)
        
        # Initialize Bedrock model for orchestrator
        model = BedrockModel(
            model_id=self.settings.bedrock_model_id,
            temperature=0.7,
            streaming=True
        )
        
        # Create orchestrator agent (meta-agent that routes)
        self.orchestrator = Agent(
            model=model,
            system_prompt=self._get_orchestrator_prompt(),
            tools=[],  # Orchestrator doesn't have tools, delegates to specialists
            callback_handler=None
        )
        
        # Routing patterns
        self.routing_patterns = {
            'assessment': [
                r'\b(create|new|start)\s+(assessment|tra)\b',
                r'\b(update|modify|change)\s+(assessment|tra)\b',
                r'\b(get|retrieve|load)\s+assessment\b',
                r'\b(switch|change)\s+to\s+assessment\b',
            ],
            'document': [
                r'\b(upload|add|attach)\s+(document|file|doc)\b',
                r'\b(analyze|review|examine)\s+(document|file)\b',
                r'\b(search|find|look\s+for)\s+.*(document|knowledge\s+base)\b',
                r'\b(suggest|recommend)\s+risk\s+areas?\b',
                r'\bwhat.*document\b',
            ],
            'question': [
                r'\b(continue|resume|start)\s+(questions?|assessment)\b',
                r'\b(answer|respond\s+to)\s+question\b',
                r'\b(next|get)\s+question\b',
                r'\bquestion\s+flow\b',
                r'^(continue|next)\s+TRA-\d{4}-[A-Z0-9]+',
            ],
            'status': [
                r'\b(status|state|progress)\b',
                r'\b(export|download|generate)\s+report\b',
                r'\b(assessor|reviewer)\s+link\b',
                r'\b(summary|overview)\s+of\s+assessment\b',
                r'\bhow\s+(far|much).*complete\b',
                r'\b(list|show|display|enumerate|get\s+all)\s+(assessments?|documents?|files?|knowledge\s*base|kb\s*items?)\b',
            ],
        }
    
    def _get_orchestrator_prompt(self) -> str:
        """Get orchestrator system prompt."""
        return """You are the Enterprise TRA Orchestrator coordinating specialized agents.

Your role is to understand user intent and route to the appropriate specialist:

**Assessment Agent** - For creating, updating, listing, and managing TRA assessments
**Document Agent** - For uploading, analyzing documents, and suggesting answers from context  
**Question Agent** - For answering TRA questions and managing question flow
**Status Agent** - For checking progress, generating reports, and exporting data

You analyze user requests and delegate to the right specialist, then synthesize their responses.

Session ID: {session_id}
""".format(session_id=self.session_id)
    
    async def _determine_agent(self, message: str, context: Dict[str, Any] = None):
        """
        Strands-agents-compliant intent extraction:
        - Use SLM (LLM) to extract intent, confidence, and reasoning.
        - If SLM is ambiguous or low confidence, prompt user for clarification.
        - Fallback to regex/keyword if SLM fails.
        - Log all steps in context.
        - Return: agent, updated context, and (if needed) a clarification prompt.
        """
        if context is None:
            context = {}
        print(f"[ORCH DEBUG] _determine_agent called with message: {message!r}")
        reasoning = ""
        intent = None
        confidence = 0.0
        clarification_prompt = None
        # Step 1: SLM intent extraction with confidence
        try:
            prompt = (
                "Classify the user request into one or more of these agent types: assessment, document, question, status. "
                "Respond in JSON: {intent: [agent_types], confidence: float (0-1), reasoning: string}. "
                "If ambiguous, set confidence < 0.7 and explain in reasoning.\n\n"
                "User message: '" + message + "'"
            )
            intent_response = await self.orchestrator.invoke_async(prompt)
            # Try to parse JSON response
            import json
            try:
                parsed = json.loads(intent_response.text if hasattr(intent_response, 'text') else str(intent_response))
                intent = parsed.get('intent')
                confidence = float(parsed.get('confidence', 0.0))
                reasoning = parsed.get('reasoning', '')
            except Exception as e:
                # Fallback: treat as plain text
                intent_text = intent_response.text if hasattr(intent_response, 'text') else str(intent_response)
                intent = [intent_text.strip().lower()]
                confidence = 0.5
                reasoning = f"SLM returned non-JSON, fallback to text: {intent_text.strip()}"
            print(f"[ORCH DEBUG] SLM intent extraction result: {intent!r}, confidence: {confidence}, reasoning: {reasoning}")
            context['intent_extraction'] = {
                'method': 'slm',
                'intent': intent,
                'confidence': confidence,
                'reasoning': reasoning,
                'raw_response': intent_response.text if hasattr(intent_response, 'text') else str(intent_response)
            }
            # If ambiguous or low confidence, prompt user for clarification
            if not intent or confidence < 0.7:
                clarification_prompt = (
                    "I'm not sure what you want to do. "
                    "Could you clarify if your request is about an assessment, document, question, or status? "
                    f"Reasoning: {reasoning}"
                )
                context['clarification_needed'] = True
                context['clarification_prompt'] = clarification_prompt
                print(f"[ORCH DEBUG] Clarification needed: {clarification_prompt}")
                return None, context, clarification_prompt
            # If multi-intent, prefer to prompt for clarification
            if isinstance(intent, list) and len(intent) > 1:
                clarification_prompt = (
                    f"Your request could relate to multiple areas: {', '.join(intent)}. "
                    "Please specify which you want to proceed with."
                )
                context['clarification_needed'] = True
                context['clarification_prompt'] = clarification_prompt
                print(f"[ORCH DEBUG] Multi-intent clarification needed: {clarification_prompt}")
                return None, context, clarification_prompt
            # Single intent, high confidence
            agent_type = intent[0] if isinstance(intent, list) else intent
            agent = self._get_agent_by_type(agent_type)
            context['clarification_needed'] = False
            context['clarification_prompt'] = None
            context['last_routed_agent'] = agent_type
            print(f"[ORCH DEBUG] Routing to agent (SLM): {agent_type}")
            return agent, context, None
        except Exception as e:
            reasoning += f"SLM intent extraction failed: {e}\n"
            print(f"[ORCH DEBUG] SLM intent extraction failed: {e}")
            context['intent_extraction'] = {
                'method': 'slm',
                'intent': None,
                'confidence': 0.0,
                'reasoning': reasoning,
                'raw_response': None
            }
        # Step 2: Fallback to regex/keyword
        message_lower = message.lower()
        for agent_type, patterns in self.routing_patterns.items():
            for pattern in patterns:
                if re.search(pattern, message_lower):
                    reasoning += f"Regex matched pattern '{pattern}' for agent '{agent_type}'. "
                    context['intent_extraction'] = {
                        'method': 'regex',
                        'intent': [agent_type],
                        'confidence': 0.8,
                        'reasoning': reasoning,
                        'raw_response': None
                    }
                    context['clarification_needed'] = False
                    context['clarification_prompt'] = None
                    context['last_routed_agent'] = agent_type
                    print(f"[ORCH DEBUG] Routing to agent (regex): {agent_type}")
                    return self._get_agent_by_type(agent_type), context, None
        # Step 3: Fallback to keywords
        if any(word in message_lower for word in ['create', 'new', 'start', 'list']):
            agent_type = 'assessment'
            reasoning += "Fallback keyword matched for 'assessment'. "
            context['intent_extraction'] = {
                'method': 'keyword',
                'intent': [agent_type],
                'confidence': 0.7,
                'reasoning': reasoning,
                'raw_response': None
            }
            context['clarification_needed'] = False
            context['clarification_prompt'] = None
            context['last_routed_agent'] = agent_type
            print("[ORCH DEBUG] Routing to agent (fallback): assessment")
            return self.assessment_agent, context, None
        elif any(word in message_lower for word in ['document', 'upload', 'file', 'analyze']):
            agent_type = 'document'
            reasoning += "Fallback keyword matched for 'document'. "
            context['intent_extraction'] = {
                'method': 'keyword',
                'intent': [agent_type],
                'confidence': 0.7,
                'reasoning': reasoning,
                'raw_response': None
            }
            context['clarification_needed'] = False
            context['clarification_prompt'] = None
            context['last_routed_agent'] = agent_type
            print("[ORCH DEBUG] Routing to agent (fallback): document")
            return self.document_agent, context, None
        elif any(word in message_lower for word in ['question', 'answer', 'continue', 'next']):
            agent_type = 'question'
            reasoning += "Fallback keyword matched for 'question'. "
            context['intent_extraction'] = {
                'method': 'keyword',
                'intent': [agent_type],
                'confidence': 0.7,
                'reasoning': reasoning,
                'raw_response': None
            }
            context['clarification_needed'] = False
            context['clarification_prompt'] = None
            context['last_routed_agent'] = agent_type
            print("[ORCH DEBUG] Routing to agent (fallback): question")
            return self.question_agent, context, None
        elif any(word in message_lower for word in ['status', 'progress', 'export', 'summary']):
            agent_type = 'status'
            reasoning += "Fallback keyword matched for 'status'. "
            context['intent_extraction'] = {
                'method': 'keyword',
                'intent': [agent_type],
                'confidence': 0.7,
                'reasoning': reasoning,
                'raw_response': None
            }
            context['clarification_needed'] = False
            context['clarification_prompt'] = None
            context['last_routed_agent'] = agent_type
            print("[ORCH DEBUG] Routing to agent (fallback): status")
            return self.status_agent, context, None
        # Step 4: No match, prompt for clarification
        clarification_prompt = (
            "I'm not sure what you want to do. "
            "Could you clarify if your request is about an assessment, document, question, or status?"
        )
        context['intent_extraction'] = {
            'method': 'none',
            'intent': None,
            'confidence': 0.0,
            'reasoning': reasoning,
            'raw_response': None
        }
        context['clarification_needed'] = True
        context['clarification_prompt'] = clarification_prompt
        print(f"[ORCH DEBUG] Routing to agent (fallback default): clarification needed")
        return None, context, clarification_prompt
    
    def _get_agent_by_type(self, agent_type: str) -> Agent:
        """Get agent instance by type."""
        agents = {
            'assessment': self.assessment_agent,
            'document': self.document_agent,
            'question': self.question_agent,
            'status': self.status_agent,
        }
        return agents.get(agent_type, self.assessment_agent)
    
    async def invoke_async(self, message: str, context: Dict[str, Any] = None) -> str:
        """
        Process message by routing to appropriate specialized agent, with enhanced support for list requests.
        Always uses and updates a shared context dict for Strands-agents best practice.
        """
        if context is None:
            context = {}
        # Always try to extract assessment_id from message and update context
        import re
        if isinstance(message, str):
            match = re.search(r"TRA-\d{4}-[A-Z0-9]+", message, re.IGNORECASE)
            if match:
                context['assessment_id'] = match.group(0)
        print(f"[ORCH CONTEXT DEBUG] Initial context: {context}")
        print(f"[ORCH DEBUG] Orchestrator.invoke_async called with message: {message!r}, context: {context!r}")
        try:
            # Enhanced: Recognize list/enumeration requests
            msg_lower = message.lower() if isinstance(message, str) else ""
            if re.search(r"\b(list|show|display|enumerate|get all)\s+(assessments?|documents?|files?|knowledge\s*base|kb\s*items?)\b", msg_lower):
                # Assessments
                if re.search(r"assessments?", msg_lower):
                    from backend.tools.assessment_tools import list_assessments
                    state = None
                # --- Option selection logic: map 'Option B', 'B', etc. to last system message options ---
                user_msg = message.strip().lower()
                last_msg = context.get('last_message', '')
                # Look for options in last system message (A), (B), (C), etc.
                option_pattern = re.compile(r'([A-Z])\)\s+(.+?)(?=\n[A-Z]\)|$)', re.DOTALL)
                options = dict(option_pattern.findall(last_msg)) if last_msg else {}
                # Acceptable user replies: 'Option B', 'B', 'b', '2', etc.
                selected_option = None
                if options:
                    # Try to match 'option X' or just 'X'
                    m = re.match(r'(option\s*)?([a-zA-Z])\b', user_msg)
                    if m:
                        letter = m.group(2).upper()
                        if letter in options:
                            selected_option = letter
                    # Try to match by number (A=1, B=2, ...)
                    if not selected_option:
                        m2 = re.match(r'(option\s*)?(\d+)\b', user_msg)
                        if m2:
                            idx = int(m2.group(2)) - 1
                            letters = list(options.keys())
                            if 0 <= idx < len(letters):
                                selected_option = letters[idx]
                if selected_option:
                    # Log selection in context
                    context['option_selected'] = selected_option
                    context['option_selected_text'] = options[selected_option]
                    print(f"[ORCH DEBUG] Option selection: '{selected_option}' -> '{options[selected_option]}'")
                    # Route to agent based on option text (simple heuristic: look for keywords)
                    opt_text = options[selected_option].lower()
                    if 'document' in opt_text:
                        target_agent = self.document_agent
                    elif 'standard risk' in opt_text or 'select' in opt_text:
                        target_agent = self.assessment_agent
                    elif 'question' in opt_text or 'ai question' in opt_text:
                        target_agent = self.question_agent
                    else:
                        # Default to assessment agent
                        target_agent = self.assessment_agent
                    # Pass the option text as the message to the agent
                    result = await target_agent.invoke_async(options[selected_option], context)
                    if isinstance(result, dict):
                        for k, v in result.items():
                            if k not in ("success", "message", "error"):
                                context[k] = v
                        if 'last_message' in context:
                            return context['last_message']
                        if 'message' in result:
                            return result['message']
                        return str(result)
                    return str(result)
                    match = re.search(r"status\s+(\w+)", msg_lower)
                    if match:
                        state = match.group(1)
                    # Only pass session_id if user explicitly requests session-specific ("my assessments", etc.)
                    session_specific = False
                    if re.search(r"my|this session|current session", msg_lower):
                        session_specific = True
                    # For global listing (default), do not pass session_id at all
                    result = await list_assessments(
                        session_id=self.session_id if session_specific else None,
                        status_filter=state
                    )
                    context['last_list_assessments'] = result
                    if result.get("success"):
                        if result["count"] == 0:
                            return "No assessments found."
                        lines = [f"Assessments ({result['count']}):"]
                        for a in result["assessments"]:
                            lines.append(f"- {a['assessment_id']} | {a.get('title','')} | State: {a.get('current_state','')} | Progress: {a.get('completion_percentage',0)}% | Created: {a.get('created_at','')}")
                        return "\n".join(lines)
                    else:
                        return f"Could not list assessments: {result.get('error','Unknown error')}"
                # Documents
                if re.search(r"documents?|files?", msg_lower):
                    from backend.tools.status_tools import list_documents
                    result = await list_documents()
                    context['last_list_documents'] = result
                    if result.get("success"):
                        if result["count"] == 0:
                            return "No documents found."
                        lines = [f"Documents ({result['count']}):"]
                        for d in result["documents"]:
                            lines.append(f"- {d['document_id']} | {d.get('filename','')} | Assessment: {d.get('assessment_id','')} | Uploaded: {d.get('uploaded_at','')} | Status: {d.get('status','')}")
                        return "\n".join(lines)
                    else:
                        return f"Could not list documents: {result.get('error','Unknown error')}"
                # Knowledge Base Items
                if re.search(r"knowledge\s*base|kb\s*items?", msg_lower):
                    from backend.tools.status_tools import list_kb_items
                    result = await list_kb_items()
                    context['last_list_kb_items'] = result
                    if result.get("success"):
                        if result["count"] == 0:
                            return "No knowledge base items found."
                        lines = [f"Knowledge Base Items ({result['count']}):"]
                        for k in result["kb_items"]:
                            lines.append(f"- {k['document_id']} | {k.get('filename','')} | Assessment: {k.get('assessment_id','')} | Uploaded: {k.get('uploaded_at','')} | Status: {k.get('status','')}")
                        return "\n".join(lines)
                    else:
                        return f"Could not list knowledge base items: {result.get('error','Unknown error')}"
                return "Listing for this entity type is not yet supported. You can list assessments, documents, or knowledge base items, or request details for a specific item."
            # Determine which agent should handle this
            target_agent, context, clarification_prompt = await self._determine_agent(message, context)
            # --- PATCH: If multi-intent (assessment, question) and assessment_id is present, default to QuestionAgent ---
            if clarification_prompt and context.get('assessment_id'):
                # If SLM returned multi-intent and we have assessment_id, prefer QuestionAgent for question-related requests
                last_intent = context.get('intent_extraction', {}).get('intent', [])
                if isinstance(last_intent, list) and 'question' in last_intent:
                    target_agent = self.question_agent
                    clarification_prompt = None
            if clarification_prompt:
                return clarification_prompt
            if target_agent is None:
                return "I'm not sure what you want to do. Please clarify if your request is about an assessment, document, question, or status."
            print(f"[ORCH DEBUG] Routing to agent: {type(target_agent).__name__}")
            # PATCH: Always inject last loaded assessment_id and risk_area into context if present
            if 'assessment' in context:
                a = context['assessment']
                if a.get('assessment_id'):
                    context['assessment_id'] = a['assessment_id']
                if a.get('active_risk_areas'):
                    context['active_risk_areas'] = a['active_risk_areas']
            # Guarantee assessment_id for QuestionAgent
            from .agents.question_agent import QuestionAgent
            if isinstance(target_agent, QuestionAgent):
                if not context.get('assessment_id'):
                    # Try to get from last assessment in context
                    if 'assessment' in context and context['assessment'].get('assessment_id'):
                        context['assessment_id'] = context['assessment']['assessment_id']
                print(f"[ORCH CONTEXT DEBUG] Passing to QuestionAgent: {context}")
            # Delegate to agent, always passing context
            result = await target_agent.invoke_async(message, context)
            print(f"[ORCH CONTEXT DEBUG] After agent call, context: {context}")
            # If agent returns a dict with context keys, merge them into context
            if isinstance(result, dict):
                for k, v in result.items():
                    # Only update context for non-message keys
                    if k not in ("success", "message", "error"):
                        context[k] = v
                # --- CONTEXT-AWARE NEXT-STEP LOGIC AFTER ASSESSMENT LOAD ---
                # If routed to AssessmentAgent and assessment is loaded, check risk areas and auto-route if needed
                from .agents.assessment_agent import AssessmentAgent
                if isinstance(target_agent, AssessmentAgent):
                    assessment = context.get('assessment')
                    if assessment and 'active_risk_areas' in assessment:
                        active_risk_areas = assessment['active_risk_areas']
                        if len(active_risk_areas) == 1:
                            # Auto-route to QuestionAgent to start questions for the only risk area
                            from .agents.question_agent import QuestionAgent
                            q_agent = self.question_agent
                            # Compose a message to load questions for the risk area
                            ra_id = active_risk_areas[0]
                            msg = f"start questions for risk area {ra_id}"
                            # Merge assessment_id into context for QuestionAgent
                            context['assessment_id'] = assessment.get('assessment_id')
                            q_result = await q_agent.invoke_async(msg, context)
                            # Merge context keys from q_result if dict
                            if isinstance(q_result, dict):
                                for k, v in q_result.items():
                                    if k not in ("success", "message", "error"):
                                        context[k] = v
                                if 'last_message' in context:
                                    return context['last_message']
                                if 'message' in q_result:
                                    return q_result['message']
                                return str(q_result)
                            return str(q_result)
                        elif len(active_risk_areas) == 0:
                            # No risk areas, prompt to add
                            return context.get('last_message', 'No risk areas attached. Please add a risk area to begin.')
                        # If multiple, let AssessmentAgent's message prompt user to select
                # Prefer returning last_message if present
                if 'last_message' in context:
                    return context['last_message']
                if 'message' in result:
                    return result['message']
                return str(result)
            # Fallback: just return string result
            return str(result)
        except Exception as e:
            print(f"[ORCH DEBUG] Orchestrator error: {e}")
            return f"I encountered an error: {str(e)}. Please try rephrasing your request."
    
    async def stream_async(self, message: str, context: Dict[str, Any] = None) -> AsyncIterator[Dict[str, Any]]:
        """
        Process message with streaming support.
        
        Args:
            message: User message
            context: Optional context dictionary
            
        Yields:
            Event dictionaries with streaming data
        """
        try:
            # Determine which agent should handle this
            target_agent = self._determine_agent(message)
            
            # Stream from specialist agent
            async for event in target_agent.stream_async(message, context):
                yield event
                
        except Exception as e:
            yield {
                "type": "error",
                "error": str(e),
                "message": "An error occurred during processing"
            }
    
    def get_system_status(self) -> Dict[str, Any]:
        """Get system status from all agents."""
        return {
            "system": "Enterprise TRA Multi-Agent",
            "version": "1.0.0",
            "framework": "Strands Agents 1.x",
            "session_id": self.session_id,
            "architecture": "Orchestrator + 4 Specialized Agents",
            "agents": {
                "orchestrator": "active",
                "assessment": self.assessment_agent.get_status(),
                "document": self.document_agent.get_status(),
                "question": self.question_agent.get_status(),
                "status": self.status_agent.get_status(),
            }
        }


def create_enterprise_agent(session_id: str = None) -> EnterpriseOrchestratorAgent:
    """
    Factory function to create Enterprise TRA Orchestrator.
    
    Args:
        session_id: Optional session identifier
        
    Returns:
        Configured EnterpriseOrchestratorAgent instance
    """
    return EnterpriseOrchestratorAgent(session_id=session_id)
