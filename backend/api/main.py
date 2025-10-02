"""FastAPI application exposing endpoints used by the frontend.

Endpoints implemented:
- GET /api/health
- WebSocket /ws/{session_id}
- POST /api/documents/upload (multipart form: file, session_id)
- GET /api/assessor/assessment/{assessment_id}?token=...
- POST /api/assessor/assessment/{assessment_id}/action

This file wires the `SimpleTRAGraphOrchestrator` and the service wrappers.
"""

import json
import logging
from typing import Dict

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from core.config import get_settings
from agents.tra_graph_simple import SimpleTRAGraphOrchestrator
from services.s3_service import S3Service
from services.bedrock_kb_service import BedrockKnowledgeBaseService
from services.dynamodb_service import DynamoDBService

logger = logging.getLogger(__name__)

app = FastAPI(title=get_settings().api_title, version=get_settings().api_version)

# CORS
settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=settings.cors_allow_credentials,
    allow_methods=settings.cors_allow_methods,
    allow_headers=settings.cors_allow_headers,
)

# Singleton orchestrator and services
_orchestrator: SimpleTRAGraphOrchestrator = None
_s3: S3Service = None
_kb: BedrockKnowledgeBaseService = None
_db: DynamoDBService = None


def get_orchestrator() -> SimpleTRAGraphOrchestrator:
    global _orchestrator, _s3, _kb, _db
    if _orchestrator is None:
        _orchestrator = SimpleTRAGraphOrchestrator()
        _s3 = S3Service()
        _kb = BedrockKnowledgeBaseService()
        _db = DynamoDBService()
    return _orchestrator


@app.get("/api/health")
async def health_check():
    orch = get_orchestrator()
    s3_h = await _s3.health_check()
    db_h = await _db.health_check()
    kb_h = await _kb.health_check()
    return JSONResponse({"ok": True, "services": {"s3": s3_h, "dynamodb": db_h, "kb": kb_h}})


@app.websocket("/ws/{session_id}")
async def websocket_endpoint(websocket: WebSocket, session_id: str):
    await websocket.accept()
    orch = get_orchestrator()
    try:
        while True:
            data = await websocket.receive_text()
            try:
                payload = json.loads(data)
            except Exception:
                await websocket.send_text(json.dumps({"type": "error", "message": "invalid json"}))
                continue

            # Expected payload: {type: 'message'|'file_uploaded'|..., content: ...}
            if payload.get('type') == 'message':
                try:
                    # Use the orchestrator's process_message method
                    message_content = payload.get('content', '')
                    context = {
                        "session_id": session_id,
                        "timestamp": payload.get('timestamp', '')
                    }

                    result = await orch.process_message(message_content, session_id, context)

                    if result and result.get('success', False):
                        # Send response back to frontend
                        response_content = result.get('response', 'I received your message but am still learning to respond.')
                        await websocket.send_text(json.dumps({
                            "type": "message",
                            "content": response_content,
                            "metadata": result.get('context', {})
                        }))
                    else:
                        # Fallback response
                        await websocket.send_text(json.dumps({
                            "type": "message",
                            "content": f"I received your message: '{message_content}'. I'm still learning how to respond properly.",
                            "metadata": {}
                        }))

                except Exception as e:
                    logger.error(f"Error processing message: {e}")
                    await websocket.send_text(json.dumps({
                        "type": "error",
                        "message": "Sorry, I encountered an error processing your message."
                    }))

            elif payload.get('type') == 'file_uploaded':
                # Handle file upload notifications
                await websocket.send_text(json.dumps({
                    "type": "system",
                    "message": f"File {payload.get('filename', 'uploaded')} is being processed"
                }))

            else:
                # other event types can be forwarded to orchestrator if needed
                await websocket.send_text(json.dumps({"type": "system", "message": "event received"}))

    except WebSocketDisconnect:
        logger.info(f"WebSocket disconnected: {session_id}")


@app.post("/api/documents/upload")
async def upload_document(file: UploadFile = File(...), session_id: str = Form(...)):
    """Accept file upload and send to S3 and KB service."""
    orch = get_orchestrator()

    content = await file.read()
    key = f"knowledge-base/{session_id}/{file.filename}"
    s3_result = await _s3.upload_file(content, key)

    kb_result = await _kb.upload_document_to_kb(content, file.filename, session_id)

    # Create a document event in DB
    try:
        from models.tra_models import DocumentMetadata

        doc = DocumentMetadata(
            document_id=kb_result.get('document_id'),
            session_id=session_id,
            filename=file.filename,
            file_size=len(content),
            content_type=file.content_type or 'application/octet-stream',
            s3_key=key,
            s3_bucket=s3_result.get('bucket') if s3_result else None,
            pk=f"DOC#{kb_result.get('document_id')}",
            sk=f"METADATA#{kb_result.get('document_id')}"
        )
        await _db.create_event(doc)
    except Exception as e:
        logger.warning(f"Failed to create document event: {e}")
        # Continue processing even if DB event creation fails

    return JSONResponse({"success": True, "document_id": kb_result.get('document_id'), "processing": kb_result.get('status', 'processing')})


@app.get("/api/assessor/assessment/{assessment_id}")
async def get_assessor_assessment(assessment_id: str, token: str):
    """Validate token (naive) and return assessment data."""
    orch = get_orchestrator()
    # For now, token validation is naive: we check the assessment record's assessor_link contains token
    assessment = await _db.get_assessment(assessment_id)
    if not assessment:
        raise HTTPException(status_code=404, detail="Assessment not found")

    link = assessment.get('assessor_link')
    if not link or token not in link:
        raise HTTPException(status_code=401, detail="Invalid or missing token")

    return JSONResponse({"success": True, "assessment": assessment})


@app.post("/api/assessor/assessment/{assessment_id}/action")
async def post_assessor_action(assessment_id: str, payload: Dict):
    """Process assessor action (approve/send_back/finalize). Payload must include token and action."""
    orch = get_orchestrator()
    token = payload.get('token')
    action = payload.get('action')
    data = payload.get('data', {})

    assessment = await _db.get_assessment(assessment_id)
    if not assessment:
        raise HTTPException(status_code=404, detail="Assessment not found")

    link = assessment.get('assessor_link')
    if not link or token not in link:
        raise HTTPException(status_code=401, detail="Invalid or missing token")

    result = await orch.process_assessor_action(assessment_id, action, data)
    return JSONResponse({"success": True, "result": result})
