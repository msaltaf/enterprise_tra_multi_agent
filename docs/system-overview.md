# TRA System - Simplified Version Documentation

## Overview

This is a streamlined version of the Technology Risk Assessment (TRA) system that focuses on core functionality without email notifications. The system uses **static assessor links** and **status-based communication** to maintain workflow efficiency while reducing complexity.

## Table of Contents

1. [System Architecture](#system-architecture)
2. [Key Features](#key-features)
3. [Workflow Design](#workflow-design)
4. [Technical Implementation](#technical-implementation)
5. [Deployment Guide](#deployment-guide)
6. [Testing Procedures](#testing-procedures)
7. [User Guides](#user-guides)

## System Architecture

### Core Components

```mermaid
graph TB
    A[Chat Interface] --> B[FastAPI Backend]
    B --> C[Strands Agents Graph]
    C --> D[DynamoDB]
    C --> E[Bedrock Knowledge Bases]
    C --> F[S3 Storage]
    
    G[Assessor Interface] --> B
    
    subgraph "Multi-Agent System"
        C1[Intent Router]
        C2[Decision Tree]
        C3[TRA Orchestrator]
        C4[RAG Answer]
        C5[Q&A Actions]
        C6[Status Manager]
        C7[Assessor Workflow]
        C8[Reporting]
    end
    
    C --> C1
    C1 --> C2
    C2 --> C3
    C3 --> C4
    C4 --> C5
    C5 --> C6
    C6 --> C7
    C7 --> C8
```

### Simplified Workflow

**No Email Notifications**: Instead of sending emails, the system:
- Generates **static assessor links** when assessments are submitted
- Provides **status checking** through the chat interface
- Shows **feedback directly** in status responses

## Key Features

### 1. Chat-Only Requestor Interface

**Real-time WebSocket Communication**:
- Instant message delivery and responses
- Typing indicators and live updates
- File upload with drag-and-drop support
- Progress tracking and status display

**AI-Powered Assistance**:
- ReAct RAG suggestions from uploaded documents
- Decision tree-driven question flow
- Contextual help and guidance
- Smart answer validation

### 2. Static Assessor Links

**Secure Access**:
- Unique tokens for each assessment
- Direct link access without login requirements
- Token-based authentication for security

**Link Format**:
```
https://tra-system.company.com/assess/{assessment_id}?token={secure_token}
```

### 3. Status-Based Communication

**Requestor Status Checking**:
```
User: "Check my assessment status"
Bot: "Your assessment TRA-001 is currently 'sent_back' with feedback:
      'Please provide more details about data encryption methods.'
      You can continue updating your assessment now."
```

**Status States**:
- `draft`: Assessment in progress
- `submitted`: Submitted for review (assessor link available)
- `under_review`: Being reviewed by assessor
- `sent_back`: Returned with feedback
- `finalized`: Completed and immutable

### 4. Bedrock Knowledge Bases Integration

**Automatic Document Processing**:
- Upload PDF, DOCX, TXT files
- Automatic chunking and embedding
- Vector search with citations
- ReAct pattern for intelligent suggestions

**RAG Workflow**:
1. User uploads documents
2. System processes and indexes content
3. During Q&A, system searches relevant content
4. Provides suggestions with citations
5. User accepts, rejects, or modifies suggestions

## Workflow Design

### 1. Assessment Creation and Completion

```mermaid
sequenceDiagram
    participant U as User
    participant C as Chat Interface
    participant A as Agents
    participant D as DynamoDB
    participant K as Bedrock KB
    
    U->>C: "Start new assessment"
    C->>A: Process intent
    A->>D: Create assessment record
    A->>C: "What technology are you assessing?"
    
    U->>C: Upload documents
    C->>K: Process and index documents
    K->>C: Processing complete
    
    U->>C: Answer questions
    A->>K: Search for relevant content
    K->>A: Return suggestions with citations
    A->>C: Present RAG suggestion
    U->>C: Accept/reject/modify suggestion
    A->>D: Store answer and metadata
    
    U->>C: "Submit assessment"
    A->>D: Update status to 'submitted'
    A->>D: Generate assessor link
    A->>C: "Assessment submitted. Assessor link: [link]"
```

### 2. Assessor Review Process

```mermaid
sequenceDiagram
    participant A as Assessor
    participant W as Web Interface
    participant API as Backend API
    participant D as DynamoDB
    
    A->>W: Access assessor link
    W->>API: Validate token and load assessment
    API->>D: Fetch assessment data
    D->>API: Return assessment and answers
    API->>W: Display assessment for review
    
    A->>W: Review answers and provide feedback
    A->>W: Choose action (approve/send_back/finalize)
    W->>API: Submit review
    API->>D: Update assessment status and store review
    
    Note over D: Status changed to 'sent_back' or 'finalized'
```

### 3. Status Checking and Feedback Loop

```mermaid
sequenceDiagram
    participant U as User
    participant C as Chat Interface
    participant A as Agents
    participant D as DynamoDB
    
    U->>C: "Check my assessment status"
    C->>A: Process status request
    A->>D: Query assessment and reviews
    D->>A: Return current status and feedback
    A->>C: Format status response with feedback
    C->>U: "Status: sent_back. Feedback: [details]"
    
    U->>C: "I'll update my answers"
    A->>D: Change status back to 'draft'
    C->>U: "You can now continue updating your assessment"
```

## Technical Implementation

### 1. Strands Agents Configuration

**Proper SDK Usage**:
```python
from strands import Agent, tool
from strands.multiagent import GraphBuilder
from strands.models import BedrockModel

# Agent initialization
agent = Agent(
    name="intent_router",
    model=BedrockModel(model_id="anthropic.claude-3-sonnet-20240229-v1:0"),
    system_prompt="...",
    tools=[db_tool, status_tool]
)

# Graph building
builder = GraphBuilder()
builder.add_node(agent, "intent_router")
graph = builder.build()
```

**Tool Definitions**:
```python
@tool
async def status_tool(
    operation: str,
    assessment_id: str = None,
    session_id: str = None
) -> Dict[str, Any]:
    """Status management operations."""
    if operation == "check_status":
        assessment = await db_service.get_assessment(assessment_id)
        # Get feedback if sent back
        feedback = None
        if assessment.get("current_state") == "sent_back":
            reviews = await db_service.get_assessment_reviews(assessment_id)
            if reviews:
                latest_review = max(reviews, key=lambda x: x.get("updated_at"))
                feedback = latest_review.get("send_back_comment")
        
        return {
            "success": True,
            "data": {
                "assessment_id": assessment_id,
                "current_state": assessment.get("current_state"),
                "assessor_feedback": feedback,
                "assessor_link": assessment.get("assessor_link")
            }
        }
```

### 2. WebSocket Implementation

**Real-time Chat**:
```python
@app.websocket("/ws/{session_id}")
async def websocket_endpoint(websocket: WebSocket, session_id: str):
    await websocket.accept()
    
    try:
        while True:
            data = await websocket.receive_json()
            
            # Process message through agents
            result = await orchestrator.process_message(
                message=data["content"],
                session_id=session_id
            )
            
            # Send response
            await websocket.send_json({
                "type": "message",
                "content": result["response"],
                "metadata": result.get("context", {})
            })
            
    except WebSocketDisconnect:
        logger.info(f"WebSocket disconnected: {session_id}")
```

### 3. Static Link Generation

**Secure Token Creation**:
```python
async def generate_assessor_link(assessment_id: str) -> str:
    # Generate secure token
    secure_token = str(uuid.uuid4())
    
    # Create assessor link
    assessor_link = f"{settings.assessor_base_url}/{assessment_id}?token={secure_token}"
    
    # Store token in database for validation
    await db_service.store_assessor_token(assessment_id, secure_token)
    
    # Update assessment with link
    await db_service.update_assessment(
        assessment_id,
        {
            "assessor_link": assessor_link,
            "current_state": AssessmentState.SUBMITTED,
            "submitted_at": datetime.utcnow()
        }
    )
    
    return assessor_link
```

### 4. Bedrock Knowledge Bases Integration

**Document Processing**:
```python
async def upload_document_to_kb(
    self,
    file_content: bytes,
    filename: str,
    session_id: str
) -> Dict[str, Any]:
    """Upload document to Bedrock Knowledge Base."""
    
    # Upload to S3 in knowledge base prefix
    s3_key = f"knowledge-base/{session_id}/{filename}"
    await self.s3_service.upload_file(file_content, s3_key)
    
    # Trigger ingestion job
    response = await self.bedrock_agent_client.start_ingestion_job(
        knowledgeBaseId=self.knowledge_base_id,
        dataSourceId=self.data_source_id
    )
    
    return {
        "document_id": response["ingestionJob"]["ingestionJobId"],
        "status": "processing",
        "s3_key": s3_key
    }
```

**ReAct RAG Implementation**:
```python
async def retrieve_and_generate(
    self,
    query: str,
    session_id: str,
    context: Dict[str, Any] = None
) -> Dict[str, Any]:
    """Retrieve relevant content and generate response."""
    
    # Use Bedrock's RetrieveAndGenerate API
    response = await self.bedrock_agent_runtime_client.retrieve_and_generate(
        input={
            "text": query
        },
        retrieveAndGenerateConfiguration={
            "type": "KNOWLEDGE_BASE",
            "knowledgeBaseConfiguration": {
                "knowledgeBaseId": self.knowledge_base_id,
                "modelArn": f"arn:aws:bedrock:{self.region}::foundation-model/{self.model_id}",
                "retrievalConfiguration": {
                    "vectorSearchConfiguration": {
                        "numberOfResults": 5
                    }
                }
            }
        },
        sessionId=session_id
    )
    
    return {
        "response": response["output"]["text"],
        "citations": response.get("citations", []),
        "session_id": response.get("sessionId"),
        "confidence": self._calculate_confidence(response)
    }
```

## Deployment Guide

### 1. Prerequisites

**AWS Services Required**:
- DynamoDB (single table design)
- S3 (document storage)
- Bedrock (Claude 3 Sonnet + Titan Embeddings)
- Bedrock Knowledge Bases
- Lambda (for API)
- API Gateway (for REST endpoints)
- CloudFront (for frontend distribution)

**Development Tools**:
- AWS CDK for infrastructure
- Python 3.11+ for backend
- Node.js 18+ for CDK

### 2. Infrastructure Deployment

```bash
# Clone and setup
git clone <repository>
cd strands-tra-simple

# Deploy infrastructure
cd infrastructure
npm install
npx cdk bootstrap
npx cdk deploy TRASimpleStack

# Deploy backend
cd ../backend
pip install -r requirements.txt
zip -r tra-simple-lambda.zip . -x "tests/*" "__pycache__/*"
aws lambda update-function-code --function-name tra-simple-api --zip-file fileb://tra-simple-lambda.zip

# Deploy frontend
cd ../frontend
aws s3 sync . s3://tra-simple-frontend-bucket/
aws cloudfront create-invalidation --distribution-id <DISTRIBUTION_ID> --paths "/*"
```

### 3. Configuration

**Environment Variables**:
```bash
# .env file
AWS_REGION=us-east-1
BEDROCK_KNOWLEDGE_BASE_ID=<KB_ID>
BEDROCK_DATA_SOURCE_ID=<DS_ID>
DYNAMODB_TABLE_NAME=tra-simple
S3_BUCKET_NAME=tra-simple-documents
BASE_URL=https://tra-simple.company.com
ASSESSOR_BASE_URL=https://tra-simple.company.com/assess
```

## Testing Procedures

### 1. End-to-End Testing

**Complete Assessment Flow**:
```python
async def test_complete_flow():
    """Test complete assessment workflow."""
    
    # 1. Start assessment
    result = await orchestrator.process_message(
        message="I want to start a new assessment",
        session_id="test-session"
    )
    assert "assessment" in result["response"].lower()
    
    # 2. Upload document
    with open("test_policy.pdf", "rb") as f:
        upload_result = await kb_service.upload_document_to_kb(
            file_content=f.read(),
            filename="test_policy.pdf",
            session_id="test-session"
        )
    assert upload_result["status"] == "processing"
    
    # 3. Answer questions with RAG
    result = await orchestrator.process_message(
        message="I'm implementing an AI chatbot",
        session_id="test-session"
    )
    # Should trigger RAG suggestion
    
    # 4. Submit assessment
    result = await orchestrator.process_message(
        message="Submit my assessment",
        session_id="test-session"
    )
    assert "assessor link" in result["response"].lower()
    
    # 5. Check status
    result = await orchestrator.process_message(
        message="Check my assessment status",
        session_id="test-session"
    )
    assert "submitted" in result["response"].lower()
```

### 2. Assessor Interface Testing

**Review Workflow**:
```python
async def test_assessor_workflow():
    """Test assessor review process."""
    
    # 1. Access assessment via static link
    response = await client.get(f"/api/assessor/assessment/TRA-001?token=test-token")
    assert response.status_code == 200
    
    # 2. Submit review with send-back
    review_data = {
        "action": "send_back",
        "review": {
            "send_back_comment": "Please provide more details about encryption",
            "risk_rating": 3
        }
    }
    response = await client.post(f"/api/assessor/assessment/TRA-001/review", json=review_data)
    assert response.status_code == 200
    
    # 3. Check status change
    assessment = await db_service.get_assessment("TRA-001")
    assert assessment["current_state"] == "sent_back"
```

### 3. Status Communication Testing

**Feedback Loop**:
```python
async def test_status_feedback():
    """Test status checking and feedback delivery."""
    
    # Set up sent-back assessment
    await db_service.update_assessment("TRA-001", {"current_state": "sent_back"})
    await db_service.create_review({
        "assessment_id": "TRA-001",
        "send_back_comment": "Need more encryption details"
    })
    
    # Check status
    result = await orchestrator.process_message(
        message="What's the status of my assessment?",
        session_id="test-session"
    )
    
    assert "sent_back" in result["response"].lower()
    assert "encryption details" in result["response"].lower()
```

## User Guides

### 1. Requestor Guide

**Starting an Assessment**:
1. Open the chat interface
2. Type "I want to start a new assessment"
3. Follow the guided questions
4. Upload relevant documents when prompted
5. Accept or modify AI suggestions
6. Submit when complete

**Checking Status**:
1. Type "Check my assessment status"
2. Review any feedback provided
3. Continue updating if sent back
4. Download final report when finalized

### 2. Assessor Guide

**Reviewing an Assessment**:
1. Click the assessor link provided
2. Review all questions and answers
3. Provide ratings and feedback
4. Choose appropriate action:
   - **Save Draft**: Save progress
   - **Send Back**: Return with feedback
   - **Approve**: Mark as approved
   - **Finalize**: Complete the assessment

**Best Practices**:
- Provide specific, actionable feedback
- Use the question-specific feedback feature
- Select appropriate security controls
- Include overall assessment comments

### 3. System Administrator Guide

**Monitoring**:
- Check CloudWatch metrics for system health
- Monitor DynamoDB capacity and performance
- Review Bedrock Knowledge Base ingestion status
- Track assessment completion rates

**Maintenance**:
- Update decision tree YAML as needed
- Monitor S3 storage usage
- Review and update security controls list
- Backup DynamoDB data regularly

## Benefits of Simplified Approach

### 1. Reduced Complexity

**No Email Infrastructure**:
- No SES configuration required
- No email template management
- No delivery failure handling
- Simplified deployment process

### 2. Improved User Experience

**Real-time Communication**:
- Instant status updates
- Immediate feedback delivery
- No email delays or spam issues
- Direct link sharing capability

### 3. Cost Optimization

**Lower AWS Costs**:
- No SES charges
- Reduced Lambda execution time
- Simplified monitoring requirements
- Fewer moving parts to maintain

### 4. Enhanced Security

**Token-based Access**:
- Secure assessor links
- No email interception risks
- Direct authentication
- Audit trail maintained

## Conclusion

This simplified TRA system provides all core functionality while eliminating email complexity. The static link approach combined with status-based communication creates an efficient workflow that's easier to deploy, maintain, and use.

The system maintains full audit trails, provides comprehensive RAG capabilities, and supports the complete assessment lifecycle while being significantly simpler to implement and operate than the email-based version.
