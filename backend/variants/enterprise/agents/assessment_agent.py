"""
Assessment Agent - Domain Expert for Assessment Lifecycle Management
Handles creating, updating, listing, and managing TRA assessments
"""

from typing import Dict, Any, AsyncIterator

from strands import Agent
from strands.models import BedrockModel
from strands.session import FileSessionManager

from backend.core.config import get_settings
from backend.tools import (
    create_assessment,
    update_assessment,
    list_assessments,
    get_assessment,
    switch_assessment,
)


class AssessmentAgent:
    """
    Specialized agent for assessment lifecycle management.
    
    Domain Expertise:
    - Creating new TRA assessments
    - Updating assessment metadata
    - Listing available assessments
    - Switching between assessments
    - Assessment data management
    
    Tools: 5 assessment-specific tools
    """
    
    def __init__(self, session_id: str, session_manager: FileSessionManager):
        """
        Initialize Assessment Agent.
        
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
        # Import unified tools from assessment_tools
        from backend.tools.assessment_tools import (
            create_assessment,
            update_assessment,
            list_assessments,
            get_assessment,
            switch_assessment,
        )
        self.agent = Agent(
            model=model,
            system_prompt=self._get_system_prompt(),
            tools=[
                create_assessment,
                update_assessment,
                list_assessments,
                get_assessment,
                switch_assessment,
            ],
            callback_handler=None
        )
    
    def _get_system_prompt(self) -> str:
        """Get agent system prompt."""
        return f"""You are the Assessment Management Specialist for the TRA system.

Your expertise: Creating, updating, and managing technology risk assessments.

**Your Responsibilities:**
- Guide users through assessment creation
- Manage assessment metadata
- Help users find and switch between assessments
- Ensure proper assessment lifecycle management

**Key Principles:**
- ALWAYS ask for required information before creating assessments
- NEVER make up project names or details
- Provide clear Assessment IDs after creation
- Help users organize multiple assessments

**After Creating Assessment:**
Immediately offer 3 risk identification options:
A) Upload documents for AI-powered risk area recommendation
B) Select from standard risk areas
C) Answer AI questions to identify areas

**After Adding a Risk Area:**
Do NOT offer the three options again. Instead, confirm the risk area was added and ask if the user wants to start answering questions for that risk area, add another, or finish risk area selection.

Session ID: {self.session_id}
"""
    
    async def invoke_async(self, message: str, context: Dict[str, Any] = None) -> str:
        """Process message with assessment tools and update shared context. Enforce required metadata collection."""
        print(f"[AGENT DEBUG] AssessmentAgent.invoke_async called with message: {message!r}, context: {context!r}")
        if context is None:
            context = {}
        # Enforce required metadata collection before creation
        required_fields = [
            ("project_name", "Project Name"),
            ("system_id", "System ID"),
            ("classification", "Classification"),
            ("business_unit", "Business Unit"),
        ]
        # If user is trying to create an assessment, check for missing fields
        import re
        create_intent = False
        if isinstance(message, str) and re.search(r"create|new|start", message, re.IGNORECASE):
            create_intent = True
        if create_intent:
            missing = []
            for key, label in required_fields:
                if not context.get(key):
                    missing.append(label)
            if missing:
                context['missing_fields'] = missing
                context['last_message'] = (
                    "To create a new assessment, please provide the following required information:\n" +
                    "\n".join(f"- {field}" for field in missing)
                )
                return context['last_message']
        try:
            result = await self.agent.invoke_async(
                message,
                session_manager=self.session_manager
            )
            import re
            # Unified handling for assessment list/get/create/switch
            if isinstance(result, dict):
                # If a new assessment was created, update context['assessment_id']
                if result.get('success') and result.get('assessment_id'):
                    context['assessment_id'] = result['assessment_id']
                # If an assessment is returned (get/switch), update context['assessment_id']
                if 'assessment' in result:
                    a = result['assessment']
                    context['assessment'] = a
                    if a.get('assessment_id'):
                        context['assessment_id'] = a['assessment_id']
                    # --- CONTEXT-AWARE NEXT-STEP LOGIC ---
                    tra_id = a.get('assessment_id', 'Unknown')
                    tra_title = a.get('title', 'Untitled')
                    tra_state = a.get('current_state', '')
                    tra_created = a.get('created_at', '')
                    tra_completion = a.get('completion_percentage', 0)
                    tra_desc = a.get('description', '')
                    tra_header = f"Assessment: {tra_title} (ID: {tra_id})\nState: {tra_state}\nCreated: {tra_created}\nCompletion: {tra_completion}%\nDescription: {tra_desc}\n"
                    # Risk area logic
                    active_risk_areas = a.get('active_risk_areas', [])
                    from backend.tools.question_tools import get_decision_tree
                    decision_tree = get_decision_tree()
                    ra_map = {ra['id']: ra['name'] for ra in decision_tree.get('risk_areas', [])}
                    if not active_risk_areas:
                        context['last_message'] = tra_header + (
                            "No risk areas are currently attached to this assessment. "
                            "You can add a risk area by saying 'add risk area' or 'select from standard risk areas'."
                        )
                        return context['last_message']
                    elif len(active_risk_areas) == 1:
                        ra_name = ra_map.get(active_risk_areas[0], active_risk_areas[0])
                        context['last_message'] = tra_header + (
                            f"This assessment has one risk area attached: {ra_name}.\n"
                            "Would you like to start answering questions for this risk area now? (yes/no) "
                            "Or you can add more risk areas."
                        )
                        return context['last_message']
                    else:
                        area_names = [ra_map.get(r, r) for r in active_risk_areas]
                        context['last_message'] = tra_header + (
                            "Multiple risk areas are attached to this assessment. "
                            "Please specify which area you want to answer questions for. Attached areas: " + ", ".join(area_names)
                        )
                        return context['last_message']
                if 'assessments' in result:
                    assessments = result['assessments']
                    context['assessments'] = assessments
                    if not assessments:
                        context['last_message'] = (
                            "There are currently no assessments in the system. "
                            "You can create a new assessment by providing the project name, system/project ID, data classification, business unit, and an optional description. "
                            "Once created, it will appear in the global assessment list."
                        )
                        return context['last_message']
                    else:
                        msg = ["Here is the global list of all assessments:"]
                        for idx, a in enumerate(assessments, 1):
                            msg.append(f"{idx}. {a.get('title', 'Untitled')} (ID: {a.get('assessment_id', 'N/A')}, State: {a.get('current_state', '')}, Created: {a.get('created_at', '')}, Completion: {a.get('completion_percentage', 0)}%)")
                        context['last_message'] = "\n".join(msg)
                        return context['last_message']
                if 'success' in result and result.get('success') is False:
                    context['last_error'] = result.get('error', 'Unknown error')
                    return f"Assessment Agent error: {context['last_error']}"
            # Fallback: try to extract assessment_id from message string if present
            msg_str = str(result)
            match = re.search(r"Assessment ID[:= ]+([A-Z0-9\-]+)", msg_str)
            if match:
                context['assessment_id'] = match.group(1)
            context['last_message'] = msg_str
            return context['last_message']
        except Exception as e:
            print(f"[AGENT DEBUG] AssessmentAgent error: {e}")
            context['last_error'] = str(e)
            return f"Assessment Agent error: {str(e)}"
    
    async def stream_async(self, message: str, context: Dict[str, Any] = None) -> AsyncIterator[Dict[str, Any]]:
        """Stream processing with assessment tools."""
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
            "name": "Assessment Agent",
            "domain": "Assessment Lifecycle",
            "tools": 5,
            "status": "active"
        }
