
"""
FastAPI Application - Strands 1.x Native TRA System
Provides WebSocket endpoints for Simple and Enhanced TRA variants
"""

import json
import logging
from typing import Dict, Optional

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from datetime import datetime
from websockets.exceptions import ConnectionClosedError

from backend.core.config import get_settings
 
from backend.variants.enterprise import create_enterprise_agent
from backend.services.s3_service import S3Service
from backend.services.bedrock_kb_service import BedrockKnowledgeBaseService
from backend.services.dynamodb_service import DynamoDBService
from backend.services.file_tracking_service import FileTrackingService

logger = logging.getLogger(__name__)

app = FastAPI(title="TRA System API", version="2.0.0")


def _serialize_datetimes(obj):
    if isinstance(obj, dict):
        return {k: _serialize_datetimes(v) for k, v in obj.items()}
    elif isinstance(obj, list):
        return [_serialize_datetimes(v) for v in obj]
    elif isinstance(obj, datetime):
        return obj.isoformat()
    else:
        return obj

@app.get("/api/documents/ingestion_status/{ingestion_job_id}")
async def get_ingestion_status(ingestion_job_id: str):
    kb = get_kb()
    status = await kb.check_ingestion_status(ingestion_job_id)
    status = _serialize_datetimes(status)
    # Always return top-level 'ready' and 'complete' flags for frontend polling
    response = dict(status)
    # For compatibility, add 'ready' and 'complete' at the top level
    response['ready'] = bool(status.get('is_ready', False))
    response['complete'] = bool(status.get('is_complete', False))
    print(f"[DEBUG] Ingestion status API for job {ingestion_job_id}: status={status.get('status')}, is_ready={status.get('is_ready')}, is_complete={status.get('is_complete')}, response={response}")
    return JSONResponse(response)

# CORS
settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=settings.cors_allow_credentials,
    allow_methods=settings.cors_allow_methods,
    allow_headers=settings.cors_allow_headers,
)

# Singleton services
_s3: Optional[S3Service] = None
_kb: Optional[BedrockKnowledgeBaseService] = None
_db: Optional[DynamoDBService] = None
_file_tracker: Optional[FileTrackingService] = None


def get_s3() -> S3Service:
    global _s3
    if _s3 is None:
        _s3 = S3Service()
    return _s3


def get_kb() -> BedrockKnowledgeBaseService:
    global _kb
    if _kb is None:
        _kb = BedrockKnowledgeBaseService()
    return _kb


def get_db() -> DynamoDBService:
    global _db
    if _db is None:
        _db = DynamoDBService()
    return _db


def get_file_tracker() -> FileTrackingService:
    global _file_tracker
    if _file_tracker is None:
        _file_tracker = FileTrackingService()
    return _file_tracker


@app.get("/api/health")
async def health_check():
    """Basic health check endpoint."""
    return JSONResponse({
        "ok": True,
        "status": "running",
        "message": "TRA System is operational",
        "version": "2.0.0 - Strands 1.x Native"
    })




@app.websocket("/ws/enterprise/{session_id}")
async def enterprise_tra_websocket(websocket: WebSocket, session_id: str):
    """
    Enterprise TRA WebSocket - Multi-agent architecture with intelligent routing
    Uses Strands 1.x native orchestration: Orchestrator + 4 Specialized Agents
    """
    await websocket.accept()
    
    try:
        # Create Enterprise TRA orchestrator
        tra_orchestrator = create_enterprise_agent(session_id)
        logger.info(f"Enterprise TRA orchestrator initialized for session: {session_id}")
        # Persistent context dict for this WebSocket session
        persistent_context = {}
    except Exception as e:
        logger.error(f"Failed to initialize Enterprise TRA: {e}")
        await websocket.send_text(json.dumps({
            "type": "error",
            "message": f"Initialization error: {str(e)}"
        }))
        await websocket.close()
        return
    
    async def safe_send(data: dict):
        try:
            if websocket.client_state.value == 1:  # CONNECTED
                await websocket.send_text(json.dumps(data))
        except Exception as e:
            logger.warning(f"WebSocket send failed: {e}")
    
    while True:
        print("[WS DEBUG] Waiting for message from client...")
        try:
            data = await websocket.receive_text()
            print(f"[WS DEBUG] Received from client: {data!r}")
        except Exception as e:
            print(f"[WS DEBUG] Exception on receive_text: {e}")
            break
        try:
            payload = json.loads(data)
        except Exception:
            print(f"[WS DEBUG] Invalid JSON: {data!r}")
            await safe_send({"type": "error", "message": "Invalid JSON"})
            continue
        if payload.get('type') == 'message':
            message = payload.get('content', '')
            # Merge incoming context into persistent_context, with incoming taking precedence
            incoming_context = payload.get('context', {})
            if incoming_context:
                persistent_context.update(incoming_context)
            print(f"[WS DEBUG] Routing message to orchestrator: {message!r}, context: {persistent_context!r}")
            response = await tra_orchestrator.invoke_async(message, persistent_context)
            print(f"[WS DEBUG] Sending response to client: {response!r}")
            # Optionally, send back updated context for client-side state
            try:
                await websocket.send_json({"type": "message", "content": response, "context": persistent_context})
            except Exception as e:
                print(f"[WS DEBUG] Exception on send_json: {e}")
                break

@app.post("/api/documents/upload")
async def upload_document(
    file: UploadFile = File(...),
    session_id: str = Form(...),
    assessment_id: str = Form(...),
    project_name: Optional[str] = Form(None)
):
    """Upload document to S3 and Bedrock Knowledge Base, linking to assessment_id (TRA)."""
    try:
        print(f"[UPLOAD DEBUG] Received upload: filename={file.filename}, session_id={session_id}, assessment_id={assessment_id}, project_name={project_name}")
        s3 = get_s3()
        kb = get_kb()
        db = get_db()
        file_tracker = get_file_tracker()
        content = await file.read()
        print(f"[UPLOAD DEBUG] File size: {len(content)} bytes")
        # Create file metadata (now requires assessment_id)
        file_metadata = await file_tracker.create_file_metadata(
            filename=file.filename,
            file_content=content,
            session_id=session_id,
            assessment_id=assessment_id,
            project_name=project_name
        )
        print(f"[UPLOAD DEBUG] File metadata: {file_metadata}")

        # Write file metadata to DynamoDB
        metadata_dict = file_metadata['metadata'].model_dump() if hasattr(file_metadata['metadata'], 'model_dump') else dict(file_metadata['metadata'])
        # Set GSI keys for assessment lookup
        metadata_dict['gsi1_pk'] = f"ASSESSMENT#{assessment_id}"
        metadata_dict['gsi1_sk'] = f"DOC#{file_metadata['file_id']}"
        await db.put_item(db.table_name, metadata_dict)
        print(f"[UPLOAD DEBUG] Metadata written to DynamoDB for file_id={file_metadata['file_id']}")

        # Link file to assessment (ensures GSI and assessment_id are always set)
        await file_tracker.link_file_to_assessment(file_metadata['file_id'], assessment_id)
        print(f"[UPLOAD DEBUG] File linked to assessment in DynamoDB: file_id={file_metadata['file_id']}, assessment_id={assessment_id}")

        # Upload to S3
        s3_result = await s3.upload_file(content, file_metadata['s3_key'])
        print(f"[UPLOAD DEBUG] S3 upload result: {s3_result}")
        # Upload to Knowledge Base (pass assessment_id for context)
        kb_result = await kb.upload_document_to_kb(content, file.filename, assessment_id)
        print(f"[UPLOAD DEBUG] KB upload result: {kb_result}")
        # Build user-facing status message
        s3_success = s3_result.get('success', False)
        kb_started = kb_result.get('bedrock_ingestion_started', False)
        ingestion_job_id = kb_result.get('ingestion_job_id')
        status_message = ""
        if s3_success:
            status_message += "Upload to S3 completed. "
        else:
            status_message += "Upload to S3 failed. "
        if kb_started:
            status_message += "File is being ingested into the knowledge base. Please wait for confirmation before requesting AI analysis."
        else:
            status_message += "Knowledge base ingestion did not start. File will not be available for AI analysis until indexed."
        return JSONResponse({
            "success": True,
            "file_id": file_metadata['file_id'],
            "s3_key": file_metadata['s3_key'],
            "upload_status": {
                "s3": s3_success,
                "kb": kb_started,
                "ingestion_job_id": ingestion_job_id
            },
            "message": status_message
        })
        
    except Exception as e:
        logger.error(f"Upload failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/documents/session/{session_id}")
async def list_session_documents(session_id: str):
    """List documents for a session."""
    try:
        file_tracker = get_file_tracker()
        files = await file_tracker.get_session_files(session_id)
        
        return JSONResponse({
            "success": True,
            "session_id": session_id,
            "files": files,
            "count": len(files)
        })
        
    except Exception as e:
        logger.error(f"List files failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/system/status")
async def system_status():
    """Get system status and capabilities."""
    return JSONResponse({
        "system": "TRA System",
        "version": "2.0.0",
        "framework": "Strands Agents 1.x",
        "orchestrator": {
            "endpoint": "/ws/enterprise/{session_id}",
            "description": "Enterprise orchestrator (Strands-agents 1.x)",
            "agents": 4,
            "architecture": "orchestrator + agents",
            "pattern": "intelligent_routing",
            "status": "production"
        },
        "features": [
            "Assessment Lifecycle Management",
            "Document Processing & RAG",
            "Risk Area Suggestions",
            "Dynamic Questionnaire Flow",
            "Real-Time Collaboration",
            "Export & Reporting",
            "Observability & Analytics"
        ]
    })
