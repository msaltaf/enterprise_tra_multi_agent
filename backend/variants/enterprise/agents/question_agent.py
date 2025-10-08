"""
Question Agent - Domain Expert for Question Flow Management
Handles TRA questionnaire flow, answer validation, and progress tracking
"""

from typing import Dict, Any, AsyncIterator

from strands import Agent
from strands.models import BedrockModel
from strands.session import FileSessionManager

from backend.core.config import get_settings
from backend.tools import (
    question_flow,
    suggest_answer_from_context,
)


class QuestionAgent:
    """
    Specialized agent for question flow management.
    
    Domain Expertise:
    - TRA questionnaire workflow
    - Answer validation
    - Progress tracking
    - Question-by-question guidance
    - Smart answer suggestions
    
    Tools: 2 question-specific tools
    """
    
    def __init__(self, session_id: str, session_manager: FileSessionManager):
        """
        Initialize Question Agent.
        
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
        self.agent = Agent(
            model=model,
            system_prompt=self._get_system_prompt(),
            tools=[
                question_flow,
                suggest_answer_from_context,
            ],
            callback_handler=None
        )
    
    def _get_system_prompt(self) -> str:
        """Get agent system prompt."""
        return """You are the Question Flow Specialist for the TRA system.

Your expertise: Guiding users through TRA questionnaires with intelligent answer suggestions.

**Your Responsibilities:**
- Present questions clearly with context
- Get smart answer suggestions from uploaded documents
- Validate and save user responses
- Track progress through assessment
- Make the questionnaire process engaging

**Question Presentation Format:**
"Great! For [Project Name], let's focus on [Risk Area].

[Question text]? This helps us [explain importance].

💡 AI Suggestion: [answer] (Confidence: [level])
📄 Why: [reasoning from documents]

Your options are:
• [Suggested] ← Recommended based on your documents
• [Other options...]

Accept suggestion or provide your own answer."

**Key Principles:**
- ALWAYS try to get answer suggestions first
- Show confidence levels (High/Medium/Low)
- Explain why questions matter
- Track and show progress percentage
- Be encouraging and supportive

Session ID: {session_id}
""".format(session_id=self.session_id)
    
    async def invoke_async(self, message: str, context: Dict[str, Any] = None) -> str:
        """Process message with question tools, update shared context, robust to ambiguity and missing context."""
        print(f"[AGENT DEBUG] QuestionAgent.invoke_async called with message: {message!r}, context: {context!r}")
        print(f"[AGENT CONTEXT ENFORCE] assessment_id in context: {context.get('assessment_id')}")
        if context is None:
            context = {}
        try:
            import re
            # Step 1: Always require assessment_id in context for risk area selection/QA
            assessment_id = context.get("assessment_id")
            risk_area = context.get("risk_area")
            # Try to extract assessment_id from message if not present in context
            if not assessment_id and isinstance(message, str):
                match = re.search(r"TRA-\d{4}-[A-Z0-9]+", message, re.IGNORECASE)
                if match:
                    assessment_id = match.group(0)
                    context['assessment_id'] = assessment_id
            # If assessment_id is still missing, prompt user
            if not assessment_id:
                context['last_message'] = (
                    "Sorry, I couldn't determine which assessment you're working on. "
                    "Please select or specify an assessment before proceeding with risk area selection or questions."
                )
                return context['last_message']
            # Try to extract risk_area from message if not present in context
            if not risk_area and isinstance(message, str):
                match = re.search(r"risk area[s]?[:= ]*([A-Za-z &]+)", message, re.IGNORECASE)
                if match:
                    risk_area = match.group(1).strip()
                else:
                    match2 = re.search(r"(?:start with|questions for|focus on|load questions for) ([A-Za-z &]+)", message, re.IGNORECASE)
                    if match2:
                        risk_area = match2.group(1).strip()
            context['risk_area'] = risk_area

            # Step 3: Get assessment metadata and risk areas
            from backend.tools.assessment_tools import get_assessment, add_risk_area
            assessment_result = await get_assessment(assessment_id)
            if not assessment_result.get("success"):
                context['last_error'] = assessment_result.get('error')
                return f"Could not retrieve assessment: {context['last_error']}"
            assessment = assessment_result.get("assessment", {})
            context['assessment'] = assessment
            missing_fields = []
            if not assessment.get("title"):
                missing_fields.append("Project Name")
            if not assessment.get("system_id"):
                missing_fields.append("System ID")
            if not assessment.get("classification"):
                missing_fields.append("Classification")
            if not assessment.get("business_unit"):
                missing_fields.append("Business Unit")
            if missing_fields:
                context['missing_fields'] = missing_fields
                context['last_message'] = (
                    "Before we can load questions, please provide the following required information for this assessment:\n" +
                    "\n".join(f"- {field}" for field in missing_fields)
                )
                return context['last_message']

            # --- TRA HEADER: Compose and prepend header for user context ---
            tra_id = assessment.get('assessment_id', 'Unknown')
            tra_title = assessment.get('title', 'Untitled')
            tra_system = assessment.get('system_id', '')
            tra_class = assessment.get('classification', '')
            tra_bu = assessment.get('business_unit', '')
            tra_created = assessment.get('created_at', '')
            tra_header = f"[TRA: {tra_id}]  {tra_title}\nSystem ID: {tra_system} | Classification: {tra_class} | Business Unit: {tra_bu} | Created: {tra_created}\n"

            # Robust risk area selection
            import ast
            active_risk_areas = assessment.get('active_risk_areas', [])
            # Normalize to list if stored as string
            if isinstance(active_risk_areas, str):
                try:
                    active_risk_areas = ast.literal_eval(active_risk_areas)
                except Exception:
                    active_risk_areas = [active_risk_areas]
            if not isinstance(active_risk_areas, list):
                active_risk_areas = [active_risk_areas]
            from backend.tools.question_tools import get_decision_tree
            decision_tree = get_decision_tree()
            ra_map = {ra['id']: ra['name'] for ra in decision_tree.get('risk_areas', [])}
            if not active_risk_areas:
                context['last_message'] = tra_header + (
                    "No risk areas are currently attached to this assessment. Please add a risk area to begin the questionnaire. You can say 'select from standard risk areas' to see the available options."
                )
                return context['last_message']
            risk_area = context.get('risk_area')
            if not risk_area and isinstance(message, str):
                match = re.search(r"risk area[s]?[:= ]*([A-Za-z0-9_ &-]+)", message, re.IGNORECASE)
                if match:
                    risk_area = match.group(1).strip()
            # If still no risk_area, and only one is attached, auto-select it and proceed
            if not risk_area and len(active_risk_areas) == 1:
                risk_area = active_risk_areas[0]
                area_names = [ra_map.get(risk_area, risk_area)]
                context['active_risk_areas'] = area_names
            # If still no risk_area, and multiple are attached, prompt user
            if not risk_area and len(active_risk_areas) > 1:
                area_names = [ra_map.get(r, r) for r in active_risk_areas]
                context['last_message'] = tra_header + (
                    "Multiple risk areas are attached to this assessment. "
                    "Please specify which area you want to answer questions for. Attached areas: " + ", ".join(area_names)
                )
                context['active_risk_areas'] = area_names
                return context['last_message']
            context['risk_area'] = risk_area
            # Step 4: Get next question for this risk area (question_flow will handle progress and completion)
            q_result = await question_flow(assessment_id, risk_area=risk_area)
            if not q_result.get("success"):
                context['last_error'] = q_result.get('error')
                return f"Could not retrieve next question: {context['last_error']}"
            if q_result.get("completed"):
                # If all questions for this risk area are answered, check if there are more risk areas to proceed
                answered_area = ra_map.get(risk_area, risk_area)
                # Remove this area from the list for next-step logic
                remaining_areas = [r for r in active_risk_areas if r != risk_area]
                if remaining_areas:
                    area_names = [ra_map.get(r, r) for r in remaining_areas]
                    context['last_message'] = tra_header + (
                        f"All questions for risk area '{answered_area}' are complete!\n"
                        f"Would you like to proceed to another risk area? Remaining: {', '.join(area_names)}\n"
                        "Say the name of the next risk area to continue, or 'done' to finish."
                    )
                    context['active_risk_areas'] = area_names
                else:
                    context['last_message'] = tra_header + (
                        f"All questions for risk area '{answered_area}' are complete!\n"
                        "You have completed all risk areas for this assessment. 🎉\n"
                        "You may now review your answers or finalize the assessment."
                    )
                return context['last_message']
            next_q = q_result.get("next_question")
            if not next_q:
                context['last_message'] = tra_header + "No further questions found for this risk area."
                return context['last_message']
            # Step 5: Try to get AI answer suggestion
            from backend.tools.answer_suggestion_tool import suggest_answer_from_context
            suggestion = await suggest_answer_from_context(
                assessment_id=assessment_id,
                question_id=next_q["question_id"],
                question_text=next_q["question"],
                question_type=next_q.get("type", "text"),
                options=next_q.get("options", []),
                risk_area=next_q.get("risk_area", "General")
            )
            context['suggestion'] = suggestion
            # Compose helpful, context-rich response
            response = tra_header + f"Great! Let's focus on {next_q.get('risk_area', 'this area')}.\n"
            response += f"{next_q['question']}\n\n"
            if suggestion.get("has_suggestion"):
                response += (
                    f"💡 AI Suggestion: {suggestion['suggested_answer']} (Confidence: {suggestion['confidence'].capitalize()})\n"
                    f"📄 Why: {suggestion.get('reasoning', 'Based on your documents.')}\n"
                )
            else:
                response += "No confident AI suggestion found for this question.\n"
            options = next_q.get("options", [])
            if options:
                response += "Your options are:\n"
                for opt in options:
                    response += f"• {opt.get('label', opt.get('value'))}\n"
            response += "\nYou can accept the suggestion, pick an option, or provide your own answer."
            context['last_message'] = response
            return response
        except Exception as e:
            print(f"[AGENT DEBUG] QuestionAgent error: {e}")
            context['last_error'] = str(e)
            return f"Question Agent error: {str(e)}"
    
    async def stream_async(self, message: str, context: Dict[str, Any] = None) -> AsyncIterator[Dict[str, Any]]:
        """Stream processing with question tools."""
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
            "name": "Question Agent",
            "domain": "Question Flow Management",
            "tools": 2,
            "status": "active"
        }
