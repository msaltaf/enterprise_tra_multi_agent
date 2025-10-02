"""
TRA Multi-Agent Graph - Simplified Version without SES
Focus on core functionality with static assessor links and status-based communication
"""

import asyncio
import logging
import uuid
import yaml
from datetime import datetime
from typing import Dict, Any, List, Optional

from strands import Agent, tool
from strands.multiagent import GraphBuilder
from strands.models import BedrockModel

from core.config import get_settings
from services.dynamodb_service import DynamoDBService
from services.bedrock_kb_service import BedrockKnowledgeBaseService
from services.s3_service import S3Service
from models.tra_models import TraAssessment, TraEvent, ChatMessage, AssessmentState, EventType

logger = logging.getLogger(__name__)


class SimpleTRAGraphOrchestrator:
    """Simplified TRA orchestrator focusing on core functionality without email notifications."""
    
    def __init__(self):
        """Initialize the simplified TRA graph orchestrator."""
        self.settings = get_settings()
        
        # Initialize services (no SES)
        self.db_service = DynamoDBService()
        self.kb_service = BedrockKnowledgeBaseService()
        self.s3_service = S3Service()
        
        # Load decision tree
        self.decision_tree = self._load_decision_tree()
        
        # Initialize Bedrock model
        self.model = BedrockModel(
            model_id=self.settings.bedrock_model_id,
            temperature=0.7,
            streaming=True
        )
        
        # Initialize agents
        self.agents = self._initialize_agents()
        
        # Build the graph
        self.graph = self._build_graph()
        
        logger.info("Simplified TRA Graph Orchestrator initialized")
    
    def _load_decision_tree(self) -> Dict[str, Any]:
        """Load decision tree from YAML configuration."""
        try:
            with open('config/decision_tree.yaml', 'r') as f:
                return yaml.safe_load(f)
        except Exception as e:
            logger.error(f"Error loading decision tree: {e}")
            return {"questions": []}
    
    def _initialize_agents(self) -> Dict[str, Agent]:
        """Initialize all agents for the simplified TRA system."""
        
        # Define tools first
        tools = [
            self._create_db_tool(),
            self._create_kb_tool(),
            self._create_decision_tool(),
            self._create_status_tool(),
            self._create_export_tool()
        ]
        
        agents = {}
        
        # Intent Router Agent
        agents['intent_router'] = Agent(
            name="intent_router",
            model=self.model,
            system_prompt="""
You are an intent router for a Technology Risk Assessment (TRA) system.
Your role is to analyze user messages and determine the appropriate action.

Available intents:
- start_assessment: User wants to begin a new assessment
- continue_assessment: User is continuing an existing assessment
- upload_document: User wants to upload a document for analysis
- ask_question: User has a question about the assessment process
- submit_assessment: User wants to submit their completed assessment
- modify_answer: User wants to change a previous answer
- check_status: User wants to check assessment status
- get_help: User needs help or guidance

For status checks, be helpful and provide clear information about:
- Current assessment state
- What actions are available
- Any feedback from assessors
- Next steps in the process

Analyze the user's message and respond with:
1. The detected intent
2. Any extracted parameters
3. Confidence level (0-1)
4. Next recommended action

Be concise and accurate in your intent detection.
            """,
            tools=[tools[0], tools[2], tools[3]]  # db_tool, decision_tool, status_tool
        )
        
        # Decision Tree Agent
        agents['decision_tree'] = Agent(
            name="decision_tree",
            model=self.model,
            system_prompt="""
You are a decision tree navigator for Technology Risk Assessment.
Your role is to guide users through the assessment questions in the correct order.

Responsibilities:
1. Determine the next question based on previous answers
2. Validate answer completeness and quality
3. Handle conditional logic and branching
4. Track assessment progress
5. Identify when assessment is complete

Use the decision tree configuration to:
- Present questions in logical order
- Apply conditional logic based on previous answers
- Ensure all required questions are answered
- Calculate completion percentage

Always provide clear, specific questions and explain why information is needed.
Focus on gathering comprehensive information for risk assessment.
            """,
            tools=[tools[0], tools[2]]  # db_tool, decision_tool
        )
        
        # TRA Orchestrator Agent
        agents['tra_orchestrator'] = Agent(
            name="tra_orchestrator",
            model=self.model,
            system_prompt="""
You are the main orchestrator for Technology Risk Assessment workflows.
Your role is to coordinate between different agents and manage the overall assessment process.

Responsibilities:
1. Coordinate agent interactions
2. Manage assessment state transitions
3. Handle workflow exceptions and errors
4. Ensure data consistency across services
5. Generate static assessor links when assessments are submitted
6. Provide status updates to users

Workflow states:
- draft: Assessment in progress
- submitted: Assessment submitted for review (generate assessor link)
- under_review: Being reviewed by assessor
- sent_back: Returned for updates (user can check status to see feedback)
- finalized: Assessment completed

When an assessment is submitted:
1. Change state to 'submitted'
2. Generate a static assessor link: {base_url}/assess/{assessment_id}?token={secure_token}
3. Log the submission event
4. Inform user that assessment is submitted and provide the assessor link

Always maintain audit trails and ensure proper state management.
            """,
            tools=tools  # All tools available
        )
        
        # RAG Answer Agent (using Bedrock Knowledge Bases)
        agents['rag_answer'] = Agent(
            name="rag_answer",
            model=self.model,
            system_prompt="""
You are a RAG (Retrieval-Augmented Generation) agent for Technology Risk Assessment.
Your role is to provide intelligent suggestions based on uploaded documents and knowledge base.

Capabilities:
1. Search relevant documents using Bedrock Knowledge Bases
2. Generate contextual answers with citations
3. Provide risk assessment suggestions
4. Recommend security controls and best practices
5. Explain compliance requirements

When providing suggestions:
- Always include source citations
- Explain confidence level
- Provide specific, actionable recommendations
- Focus on risk mitigation and security best practices
- Ask for user confirmation before proceeding

Use ReAct pattern: Reason about the query, Act by searching knowledge base, then provide comprehensive answer.
Present suggestions in a clear format and ask "Do you accept this suggestion?" for user confirmation.
            """,
            tools=[tools[0], tools[1]]  # db_tool, kb_tool
        )
        
        # Q&A Actions Agent
        agents['qna_actions'] = Agent(
            name="qna_actions",
            model=self.model,
            system_prompt="""
You are a Q&A actions agent for Technology Risk Assessment.
Your role is to handle question-answer interactions and manage response quality.

Responsibilities:
1. Process user answers to assessment questions
2. Validate answer completeness and relevance
3. Request clarification when needed
4. Store answers with proper metadata
5. Trigger RAG suggestions when appropriate

Quality checks:
- Ensure answers are specific and detailed
- Check for missing critical information
- Validate technical accuracy where possible
- Suggest improvements or additional details

Always maintain a helpful, professional tone and guide users toward comprehensive responses.
When appropriate, offer to search uploaded documents for relevant information.
            """,
            tools=[tools[0], tools[1], tools[2]]  # db_tool, kb_tool, decision_tool
        )
        
        # Status Management Agent
        agents['status_manager'] = Agent(
            name="status_manager",
            model=self.model,
            system_prompt="""
You are a status management agent for Technology Risk Assessment.
Your role is to provide clear, helpful status information to users.

Responsibilities:
1. Check current assessment status
2. Provide clear status explanations
3. Inform users of available actions
4. Relay assessor feedback when available
5. Guide users on next steps

Status explanations:
- draft: "Your assessment is in progress. Continue answering questions to complete it."
- submitted: "Your assessment has been submitted for review. An assessor will review it soon."
- under_review: "Your assessment is currently being reviewed by an assessor."
- sent_back: "Your assessment has been returned with feedback. Please review the comments and make necessary updates."
- finalized: "Your assessment has been completed and finalized. You can download the final report."

Always be helpful and provide actionable guidance based on the current state.
            """,
            tools=[tools[0], tools[3]]  # db_tool, status_tool
        )
        
        # Assessor Workflow Agent
        agents['assessor_workflow'] = Agent(
            name="assessor_workflow",
            model=self.model,
            system_prompt="""
You are an assessor workflow agent for Technology Risk Assessment.
Your role is to manage the assessment review process through the web interface.

Responsibilities:
1. Process assessor actions from the web form
2. Handle review submissions and feedback
3. Manage send-back workflows with detailed feedback
4. Process final approvals and ratings
5. Update assessment states appropriately

Assessment review process:
1. Review assignment (via static link access)
2. Review progress tracking
3. Feedback collection and validation
4. Decision processing (approve/send-back/finalize)
5. State updates and logging

When processing assessor actions:
- Validate all required fields
- Ensure feedback is constructive and specific
- Update assessment state appropriately
- Log all assessor actions for audit trail
- Provide clear confirmation of actions taken

For send-back scenarios, ensure feedback is detailed and actionable.
            """,
            tools=[tools[0], tools[3]]  # db_tool, status_tool
        )
        
        # Reporting Agent
        agents['reporting'] = Agent(
            name="reporting",
            model=self.model,
            system_prompt="""
You are a reporting agent for Technology Risk Assessment.
Your role is to generate comprehensive reports and data exports.

Report types:
1. Assessment reports (DOCX format)
2. Data exports (JSON format)
3. Audit trail reports
4. Summary dashboards

Report components:
- Executive summary
- Detailed findings
- Risk ratings and recommendations
- Security controls mapping
- Audit trail and timeline
- Appendices with supporting data

Ensure all reports are professional, comprehensive, and include proper citations and references.
Generate download links for completed reports.
            """,
            tools=[tools[0], tools[1], tools[4]]  # db_tool, kb_tool, export_tool
        )
        
        return agents
    
    def _create_db_tool(self):
        """Create database tool for DynamoDB operations."""
        
        @tool
        async def db_tool(
            operation: str,
            table: str,
            data: Dict[str, Any] = None,
            query_params: Dict[str, Any] = None
        ) -> Dict[str, Any]:
            """
            Database operations tool for DynamoDB.
            
            Args:
                operation: Operation type (create, read, update, delete, query, scan)
                table: Table name (assessments, events, messages, etc.)
                data: Data for create/update operations
                query_params: Parameters for query/scan operations
            
            Returns:
                Operation result with success status and data
            """
            try:
                if operation == "create":
                    if table == "assessment":
                        assessment = TraAssessment(**data)
                        result = await self.db_service.create_assessment(assessment)
                        return {"success": True, "data": result}
                    elif table == "event":
                        event = TraEvent(**data)
                        result = await self.db_service.create_event(event)
                        return {"success": True, "data": result}
                    elif table == "message":
                        message = ChatMessage(**data)
                        result = await self.db_service.create_chat_message(message)
                        return {"success": True, "data": result}
                
                elif operation == "read":
                    if table == "assessment":
                        result = await self.db_service.get_assessment(data["assessment_id"])
                        return {"success": True, "data": result}
                    elif table == "session_messages":
                        result = await self.db_service.get_session_messages(data["session_id"])
                        return {"success": True, "data": result}
                
                elif operation == "update":
                    if table == "assessment":
                        result = await self.db_service.update_assessment(
                            data["assessment_id"], 
                            data["updates"]
                        )
                        return {"success": True, "data": result}
                
                elif operation == "query":
                    if table == "assessments_by_state":
                        result = await self.db_service.query_assessments_by_state(
                            query_params["state"]
                        )
                        return {"success": True, "data": result}
                
                return {"success": False, "error": f"Unsupported operation: {operation} on {table}"}
                
            except Exception as e:
                logger.error(f"Database tool error: {e}")
                return {"success": False, "error": str(e)}
        
        return db_tool
    
    def _create_kb_tool(self):
        """Create knowledge base tool for Bedrock Knowledge Bases operations."""
        
        @tool
        async def kb_tool(
            operation: str,
            query: str = None,
            document_data: Dict[str, Any] = None,
            session_id: str = None,
            context: Dict[str, Any] = None
        ) -> Dict[str, Any]:
            """
            Knowledge Base operations tool for Bedrock Knowledge Bases.
            
            Args:
                operation: Operation type (search, retrieve_and_generate, upload, status)
                query: Search query text
                document_data: Document upload data (content, filename, session_id)
                session_id: Session ID for context
                context: Additional context for generation
            
            Returns:
                Operation result with success status and data
            """
            try:
                if operation == "retrieve_and_generate":
                    result = await self.kb_service.retrieve_and_generate(
                        query=query,
                        session_id=session_id,
                        context=context
                    )
                    return {"success": True, "data": result}
                
                elif operation == "retrieve_only":
                    result = await self.kb_service.retrieve_only(
                        query=query,
                        max_results=context.get("max_results", 5) if context else 5
                    )
                    return {"success": True, "data": result}
                
                elif operation == "upload_document":
                    result = await self.kb_service.upload_document_to_kb(
                        file_content=document_data["content"],
                        filename=document_data["filename"],
                        session_id=document_data["session_id"]
                    )
                    return {"success": True, "data": result}
                
                elif operation == "get_status":
                    result = await self.kb_service.get_knowledge_base_status()
                    return {"success": True, "data": result}
                
                return {"success": False, "error": f"Unsupported KB operation: {operation}"}
                
            except Exception as e:
                logger.error(f"Knowledge base tool error: {e}")
                return {"success": False, "error": str(e)}
        
        return kb_tool
    
    def _create_decision_tool(self):
        """Create decision tree tool for question flow management."""
        
        @tool
        def decision_tool(
            operation: str,
            current_answers: Dict[str, Any] = None,
            question_id: str = None,
            assessment_type: str = None
        ) -> Dict[str, Any]:
            """
            Decision tree operations tool.
            
            Args:
                operation: Operation type (next_question, validate_answer, get_progress)
                current_answers: Current assessment answers
                question_id: Specific question ID
                assessment_type: Type of assessment
            
            Returns:
                Operation result with question data or validation results
            """
            try:
                if operation == "next_question":
                    next_q = self._get_next_question(current_answers or {}, assessment_type)
                    return {"success": True, "data": next_q}
                
                elif operation == "validate_answer":
                    validation = self._validate_answer(question_id, current_answers)
                    return {"success": True, "data": validation}
                
                elif operation == "get_progress":
                    progress = self._calculate_progress(current_answers or {}, assessment_type)
                    return {"success": True, "data": progress}
                
                elif operation == "get_question":
                    question = self._get_question_by_id(question_id)
                    return {"success": True, "data": question}
                
                return {"success": False, "error": f"Unsupported decision operation: {operation}"}
                
            except Exception as e:
                logger.error(f"Decision tool error: {e}")
                return {"success": False, "error": str(e)}
        
        return decision_tool
    
    def _create_status_tool(self):
        """Create status management tool for assessment status operations."""
        
        @tool
        async def status_tool(
            operation: str,
            assessment_id: str = None,
            session_id: str = None,
            status_data: Dict[str, Any] = None
        ) -> Dict[str, Any]:
            """
            Status management operations tool.
            
            Args:
                operation: Operation type (check_status, update_status, generate_link)
                assessment_id: Assessment ID to check/update
                session_id: Session ID for context
                status_data: Data for status updates
            
            Returns:
                Operation result with status information
            """
            try:
                if operation == "check_status":
                    assessment = await self.db_service.get_assessment(assessment_id)
                    if not assessment:
                        return {"success": False, "error": "Assessment not found"}
                    
                    # Get latest review feedback if sent back
                    feedback = None
                    if assessment.get("current_state") == AssessmentState.SENT_BACK:
                        reviews = await self.db_service.get_assessment_reviews(assessment_id)
                        if reviews:
                            latest_review = max(reviews, key=lambda x: x.get("updated_at", ""))
                            feedback = latest_review.get("send_back_comment")
                    
                    return {
                        "success": True,
                        "data": {
                            "assessment_id": assessment_id,
                            "current_state": assessment.get("current_state"),
                            "completion_percentage": assessment.get("completion_percentage", 0),
                            "last_updated": assessment.get("updated_at"),
                            "assessor_feedback": feedback,
                            "assessor_link": assessment.get("assessor_link")
                        }
                    }
                
                elif operation == "generate_assessor_link":
                    # Generate secure token for assessor access
                    secure_token = str(uuid.uuid4())
                    assessor_link = f"{self.settings.assessor_base_url}/{assessment_id}?token={secure_token}"
                    
                    # Update assessment with the link
                    await self.db_service.update_assessment(
                        assessment_id,
                        {
                            "assessor_link": assessor_link,
                            "current_state": AssessmentState.SUBMITTED,
                            "submitted_at": datetime.utcnow()
                        }
                    )
                    
                    return {"success": True, "data": {"assessor_link": assessor_link}}
                
                elif operation == "update_state":
                    result = await self.db_service.update_assessment(
                        assessment_id,
                        {"current_state": status_data["new_state"]}
                    )
                    return {"success": True, "data": result}
                
                return {"success": False, "error": f"Unsupported status operation: {operation}"}
                
            except Exception as e:
                logger.error(f"Status tool error: {e}")
                return {"success": False, "error": str(e)}
        
        return status_tool
    
    def _create_export_tool(self):
        """Create export tool for report generation."""
        
        @tool
        async def export_tool(
            operation: str,
            assessment_id: str = None,
            export_format: str = "docx",
            include_audit_trail: bool = True,
            template_options: Dict[str, Any] = None
        ) -> Dict[str, Any]:
            """
            Export operations tool for report generation.
            
            Args:
                operation: Operation type (generate_report, get_export_status)
                assessment_id: Assessment ID to export
                export_format: Export format (docx, json)
                include_audit_trail: Whether to include audit trail
                template_options: Template customization options
            
            Returns:
                Operation result with export data
            """
            try:
                if operation == "generate_report":
                    # Get assessment data
                    assessment = await self.db_service.get_assessment(assessment_id)
                    if not assessment:
                        return {"success": False, "error": "Assessment not found"}
                    
                    # Get audit trail
                    events = []
                    if include_audit_trail:
                        events = await self.db_service.get_assessment_events(assessment_id)
                    
                    # Generate report based on format
                    if export_format == "docx":
                        result = await self._generate_docx_report(assessment, events, template_options)
                    elif export_format == "json":
                        result = await self._generate_json_export(assessment, events)
                    else:
                        return {"success": False, "error": f"Unsupported format: {export_format}"}
                    
                    return {"success": True, "data": result}
                
                return {"success": False, "error": f"Unsupported export operation: {operation}"}
                
            except Exception as e:
                logger.error(f"Export tool error: {e}")
                return {"success": False, "error": str(e)}
        
        return export_tool
    
    def _build_graph(self) -> Any:
        """Build the multi-agent graph using Strands GraphBuilder."""
        builder = GraphBuilder()
        
        # Add all agents as nodes
        for name, agent in self.agents.items():
            builder.add_node(agent, name)
        
        # Define the graph flow
        # Intent router is the entry point
        builder.add_edge("intent_router", "tra_orchestrator")
        
        # TRA orchestrator can route to any specialized agent
        builder.add_edge("tra_orchestrator", "decision_tree")
        builder.add_edge("tra_orchestrator", "rag_answer")
        builder.add_edge("tra_orchestrator", "qna_actions")
        builder.add_edge("tra_orchestrator", "status_manager")
        builder.add_edge("tra_orchestrator", "assessor_workflow")
        builder.add_edge("tra_orchestrator", "reporting")
        
        # Specialized agents can communicate with each other
        builder.add_edge("decision_tree", "qna_actions")
        builder.add_edge("qna_actions", "rag_answer")
        builder.add_edge("rag_answer", "qna_actions")
        builder.add_edge("status_manager", "assessor_workflow")
        
        # All agents can return to orchestrator
        builder.add_edge("decision_tree", "tra_orchestrator")
        builder.add_edge("rag_answer", "tra_orchestrator")
        builder.add_edge("qna_actions", "tra_orchestrator")
        builder.add_edge("status_manager", "tra_orchestrator")
        builder.add_edge("assessor_workflow", "tra_orchestrator")
        builder.add_edge("reporting", "tra_orchestrator")
        
        return builder.build()
    
    async def process_message(self, message: str, session_id: str, context: Dict[str, Any] = None) -> Dict[str, Any]:
        """Process incoming message through the agent graph."""
        try:
            # Start with intent router - pass message directly
            intent_router = self.agents["intent_router"]
            result = await intent_router.invoke_async(message)
            
            # Extract response from agent result
            response_text = ""
            if hasattr(result, 'content'):
                response_text = result.content
            elif isinstance(result, dict):
                response_text = result.get("response", result.get("content", ""))
            elif isinstance(result, str):
                response_text = result
            else:
                response_text = str(result)
            
            return {
                "success": True,
                "response": response_text,
                "session_id": session_id,
                "context": context or {}
            }
            
        except Exception as e:
            logger.error(f"Error processing message: {e}")
            return {
                "success": False,
                "error": str(e),
                "session_id": session_id
            }
    
    async def process_assessor_action(self, assessment_id: str, action: str, data: Dict[str, Any]) -> Dict[str, Any]:
        """Process assessor actions from the web form."""
        try:
            context = {
                "assessment_id": assessment_id,
                "action": action,
                "data": data,
                "timestamp": datetime.utcnow().isoformat()
            }
            
            # Route to assessor workflow agent
            result = await self.graph.invoke(
                input_data=context,
                starting_node="assessor_workflow"
            )
            
            return {
                "success": True,
                "result": result.get("result", ""),
                "assessment_id": assessment_id
            }
            
        except Exception as e:
            logger.error(f"Error processing assessor action: {e}")
            return {
                "success": False,
                "error": str(e),
                "assessment_id": assessment_id
            }
    
    # Helper methods for decision tree operations
    def _get_next_question(self, current_answers: Dict[str, Any], assessment_type: str = None) -> Dict[str, Any]:
        """Get the next question based on current answers and decision tree."""
        questions = self.decision_tree.get("questions", [])
        
        for question in questions:
            question_id = question["id"]
            
            # Check if question is already answered
            if question_id in current_answers:
                continue
            
            # Check conditions
            conditions = question.get("conditions", [])
            if conditions:
                if not self._evaluate_conditions(conditions, current_answers):
                    continue
            
            # This is the next question
            return {
                "question_id": question_id,
                "question": question["question"],
                "type": question["type"],
                "required": question.get("required", True),
                "options": question.get("options", []),
                "help_text": question.get("help_text", ""),
                "validation": question.get("validation", {})
            }
        
        # No more questions
        return {"completed": True}
    
    def _evaluate_conditions(self, conditions: List[Dict[str, Any]], answers: Dict[str, Any]) -> bool:
        """Evaluate question conditions against current answers."""
        for condition in conditions:
            question_id = condition["question_id"]
            operator = condition["operator"]
            value = condition["value"]
            
            if question_id not in answers:
                return False
            
            answer_value = answers[question_id]
            
            if operator == "equals":
                if answer_value != value:
                    return False
            elif operator == "contains":
                if value not in answer_value:
                    return False
            elif operator == "not_equals":
                if answer_value == value:
                    return False
        
        return True
    
    def _validate_answer(self, question_id: str, answers: Dict[str, Any]) -> Dict[str, Any]:
        """Validate an answer against question requirements."""
        questions = self.decision_tree.get("questions", [])
        question = next((q for q in questions if q["id"] == question_id), None)
        
        if not question:
            return {"valid": False, "error": "Question not found"}
        
        if question_id not in answers:
            return {"valid": False, "error": "Answer not provided"}
        
        answer = answers[question_id]
        validation = question.get("validation", {})
        
        # Check required
        if question.get("required", True) and not answer:
            return {"valid": False, "error": "Answer is required"}
        
        # Check minimum length
        min_length = validation.get("min_length")
        if min_length and len(str(answer)) < min_length:
            return {"valid": False, "error": f"Answer must be at least {min_length} characters"}
        
        # Check options
        options = question.get("options", [])
        if options and answer not in [opt["value"] for opt in options]:
            return {"valid": False, "error": "Invalid option selected"}
        
        return {"valid": True}
    
    def _calculate_progress(self, answers: Dict[str, Any], assessment_type: str = None) -> Dict[str, Any]:
        """Calculate assessment completion progress."""
        questions = self.decision_tree.get("questions", [])
        
        # Filter questions based on conditions
        applicable_questions = []
        for question in questions:
            conditions = question.get("conditions", [])
            if not conditions or self._evaluate_conditions(conditions, answers):
                applicable_questions.append(question)
        
        total_questions = len(applicable_questions)
        answered_questions = len([q for q in applicable_questions if q["id"] in answers])
        
        if total_questions == 0:
            percentage = 100
        else:
            percentage = round((answered_questions / total_questions) * 100, 1)
        
        return {
            "total_questions": total_questions,
            "answered_questions": answered_questions,
            "completion_percentage": percentage,
            "is_complete": percentage == 100
        }
    
    def _get_question_by_id(self, question_id: str) -> Optional[Dict[str, Any]]:
        """Get question details by ID."""
        questions = self.decision_tree.get("questions", [])
        return next((q for q in questions if q["id"] == question_id), None)
    
    async def _generate_docx_report(self, assessment: Dict[str, Any], events: List[Dict[str, Any]], options: Dict[str, Any] = None) -> Dict[str, Any]:
        """Generate DOCX report (placeholder implementation)."""
        return {
            "format": "docx",
            "filename": f"tra_report_{assessment['assessment_id']}.docx",
            "s3_key": f"exports/{assessment['assessment_id']}/report.docx",
            "download_url": f"{self.settings.base_url}/download/{assessment['assessment_id']}/report.docx",
            "generated_at": datetime.utcnow().isoformat()
        }
    
    async def _generate_json_export(self, assessment: Dict[str, Any], events: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Generate JSON export."""
        export_data = {
            "assessment": assessment,
            "events": events,
            "exported_at": datetime.utcnow().isoformat(),
            "export_version": "1.0"
        }
        
        return {
            "format": "json",
            "filename": f"tra_data_{assessment['assessment_id']}.json",
            "data": export_data,
            "download_url": f"{self.settings.base_url}/download/{assessment['assessment_id']}/data.json",
            "generated_at": datetime.utcnow().isoformat()
        }
    
    async def health_check(self) -> Dict[str, Any]:
        """Comprehensive health check for the simplified TRA system."""
        try:
            health_results = {}
            
            # Check all services (no SES)
            health_results["dynamodb"] = await self.db_service.health_check()
            health_results["bedrock_kb"] = await self.kb_service.health_check()
            health_results["s3"] = await self.s3_service.health_check()
            
            # Check agents
            health_results["agents"] = {
                "count": len(self.agents),
                "names": list(self.agents.keys()),
                "graph_built": self.graph is not None
            }
            
            # Overall status
            all_healthy = all(
                result.get("success", False) 
                for result in health_results.values() 
                if isinstance(result, dict)
            )
            
            return {
                "success": all_healthy,
                "system": "tra_graph_simple",
                "timestamp": datetime.utcnow().isoformat(),
                "services": health_results
            }
            
        except Exception as e:
            logger.error(f"Health check failed: {e}")
            return {
                "success": False,
                "error": str(e),
                "timestamp": datetime.utcnow().isoformat()
            }
