"""Bedrock Knowledge Base service with optional AWS Bedrock integration.

When AWS is configured, this attempts to use Bedrock APIs (best-effort). If
not configured or Bedrock calls fail, it falls back to a local document store
under `backend/local_kb/` and a naive substring search for retrieval.

Implemented methods:
- upload_document_to_kb(file_content, filename, session_id)
- retrieve_and_generate(query, session_id, context)
- retrieve_only(query, max_results)
- get_knowledge_base_status()
- health_check()
"""

import os
from pathlib import Path
from typing import Dict, Any, List
from datetime import datetime
import aioboto3
import json

BASE = Path(__file__).parent.parent.joinpath('local_kb')
BASE.mkdir(parents=True, exist_ok=True)

class BedrockKnowledgeBaseService:
    def __init__(self):
        from core.config import get_settings

        settings = get_settings()
        self.kb_path = BASE
        # Detect AWS usage
        self._use_aws = bool(os.getenv('AWS_ACCESS_KEY_ID') or os.getenv('AWS_PROFILE') or os.getenv('AWS_DEFAULT_REGION') or settings.bedrock_region)
        self.bedrock_model_id = settings.bedrock_model_id
        self.region = settings.bedrock_region

    async def health_check(self) -> Dict[str, Any]:
        if not self._use_aws:
            return {"success": True, "message": "local KB available", "path": str(self.kb_path)}

        try:
            # Check Bedrock Knowledge Base
            kb_id = os.getenv('BEDROCK_KNOWLEDGE_BASE_ID')
            if kb_id:
                session = aioboto3.Session()
                async with session.client('bedrock-agent', region_name=self.region) as client:
                    resp = await client.get_knowledge_base(knowledgeBaseId=kb_id)
                    return {"success": True, "message": "bedrock KB available", "kb_id": kb_id, "status": resp.get("status")}
            else:
                return {"success": True, "message": "bedrock configured but no KB ID", "path": str(self.kb_path)}
        except Exception as e:
            return {"success": False, "error": str(e), "path": str(self.kb_path)}

    async def upload_document_to_kb(self, file_content: bytes, filename: str, session_id: str) -> Dict[str, Any]:
        sdir = self.kb_path.joinpath(session_id)
        sdir.mkdir(parents=True, exist_ok=True)
        dest = sdir.joinpath(filename)
        with open(dest, 'wb') as f:
            f.write(file_content)

        result = {
            "document_id": f"local-{session_id}-{filename}",
            "status": "processing",
            "s3_key": str(dest),
            "uploaded_at": datetime.utcnow().isoformat()
        }

        # If AWS is enabled, try to notify Bedrock / start ingestion job (best-effort)
        if self._use_aws:
            try:
                session = aioboto3.Session()
                async with session.client('bedrock-agent', region_name=self.region) as client:
                    # Start ingestion job for the knowledge base
                    kb_id = os.getenv('BEDROCK_KNOWLEDGE_BASE_ID')
                    ds_id = os.getenv('BEDROCK_DATA_SOURCE_ID')
                    if kb_id and ds_id:
                        resp = await client.start_ingestion_job(
                            knowledgeBaseId=kb_id,
                            dataSourceId=ds_id
                        )
                        result['ingestion_job'] = resp
            except Exception as e:
                # Non-fatal: keep local copy and continue
                print(f"Bedrock ingestion job failed: {e}")
                pass

        return result

    async def retrieve_and_generate(self, query: str, session_id: str, context: Dict[str, Any] = None) -> Dict[str, Any]:
        # If AWS Bedrock RetrieveAndGenerate is available, prefer that
        if self._use_aws:
            try:
                session = aioboto3.Session()
                async with session.client('bedrock-agent-runtime', region_name=self.region) as client:
                    # Use the proper Bedrock Agent Runtime API
                    kb_id = os.getenv('BEDROCK_KNOWLEDGE_BASE_ID')
                    if kb_id:
                        resp = await client.retrieve_and_generate(
                            input={'text': query},
                            retrieveAndGenerateConfiguration={
                                'type': 'KNOWLEDGE_BASE',
                                'knowledgeBaseConfiguration': {
                                    'knowledgeBaseId': kb_id,
                                    'modelArn': f'arn:aws:bedrock:{self.region}::foundation-model/{self.bedrock_model_id}'
                                }
                            }
                        )
                        return {
                            'response': resp.get('output', {}).get('text', ''),
                            'citations': resp.get('citations', []),
                            'session_id': session_id,
                            'confidence': 0.8
                        }
            except Exception as e:
                # fall through to local retrieval
                print(f"Bedrock retrieve_and_generate failed: {e}")
                pass

        # Local fallback: naive substring search in session folder
        session_dir = self.kb_path.joinpath(session_id)
        results = []
        if session_dir.exists():
            for f in session_dir.glob('**/*'):
                if f.is_file():
                    try:
                        text = f.read_text(encoding='utf-8', errors='ignore')
                        if query.lower() in text.lower():
                            results.append({
                                "filename": f.name,
                                "path": str(f),
                                "snippet": text[:400]
                            })
                    except Exception:
                        continue

        response_text = "".join([r['snippet'] for r in results]) or f"No local KB matches for '{query}'"

        return {
            "response": response_text,
            "citations": results[:5],
            "session_id": session_id,
            "confidence": 0.5 if results else 0.0
        }

    async def retrieve_only(self, query: str, max_results: int = 5) -> Dict[str, Any]:
        # For AWS-enabled mode this would call Bedrock search; fallback to local search
        matches = []
        for f in self.kb_path.glob('**/*'):
            if f.is_file():
                try:
                    text = f.read_text(encoding='utf-8', errors='ignore')
                    if query.lower() in text.lower():
                        matches.append({"filename": f.name, "path": str(f)})
                        if len(matches) >= max_results:
                            break
                except Exception:
                    continue
        return {"results": matches}

    async def get_knowledge_base_status(self) -> Dict[str, Any]:
        return {"success": True, "indexed_sessions": len([p for p in self.kb_path.iterdir() if p.is_dir()])}
