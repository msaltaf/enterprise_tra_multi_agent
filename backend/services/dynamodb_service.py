"""DynamoDB-backed service using aioboto3 with a safe in-memory fallback.

This implements the async methods expected by `tra_graph_simple.SimpleTRAGraphOrchestrator`.
If AWS credentials or the configured table are not available, the class falls back to
an in-memory store to keep local development convenient.
"""

import os
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

import aioboto3


class DynamoDBService:
    def __init__(self):
        from core.config import get_settings

        settings = get_settings()
        self.table_name = os.getenv('DYNAMODB_TABLE_NAME') or settings.dynamodb_table_name
        self._use_aws = bool(os.getenv('AWS_ACCESS_KEY_ID') or os.getenv('AWS_PROFILE') or os.getenv('AWS_DEFAULT_REGION') or settings.aws_region)

        # Local in-memory fallback stores
        self._assessments: Dict[str, Dict[str, Any]] = {}
        self._events: List[Dict[str, Any]] = []
        self._messages: List[Dict[str, Any]] = []
        self._assessment_reviews: Dict[str, List[Dict[str, Any]]] = {}

    async def health_check(self) -> Dict[str, Any]:
        if not self._use_aws:
            return {"success": True, "message": "dynamodb fallback (in-memory)"}

        try:
            session = aioboto3.Session()
            async with session.client('dynamodb') as client:
                # perform a harmless call
                await client.list_tables(Limit=1)
            return {"success": True, "message": "dynamodb reachable"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def create_assessment(self, assessment_obj: Any) -> Dict[str, Any]:
        assessment_id = getattr(assessment_obj, 'assessment_id', str(uuid.uuid4()))
        data = assessment_obj.dict() if hasattr(assessment_obj, 'dict') else dict(assessment_obj)
        data.setdefault('assessment_id', assessment_id)
        data.setdefault('created_at', datetime.utcnow().isoformat())
        data.setdefault('updated_at', data['created_at'])
        data.setdefault('current_state', 'draft')
        data.setdefault('completion_percentage', 0)

        if not self._use_aws:
            self._assessments[assessment_id] = data
            return data

        # AWS path: put item
        session = aioboto3.Session()
        async with session.resource('dynamodb') as resource:
            table = await resource.Table(self.table_name)
            # DynamoDB expects native types; use boto3's put_item via client for simplicity
            async with session.client('dynamodb') as client:
                item = {k: {'S': str(v)} for k, v in data.items() if v is not None}
                await client.put_item(TableName=self.table_name, Item=item)

        return data

    async def get_assessment(self, assessment_id: str) -> Optional[Dict[str, Any]]:
        if not self._use_aws:
            return self._assessments.get(assessment_id)

        session = aioboto3.Session()
        async with session.client('dynamodb') as client:
            key = {'assessment_id': {'S': assessment_id}}
            resp = await client.get_item(TableName=self.table_name, Key=key)
            item = resp.get('Item')
            if not item:
                return None
            # convert simple string-only item back to dict
            return {k: list(v.values())[0] for k, v in item.items()}

    async def update_assessment(self, assessment_id: str, updates: Dict[str, Any]) -> Dict[str, Any]:
        if not self._use_aws:
            item = self._assessments.get(assessment_id)
            if not item:
                raise KeyError("Assessment not found")
            item.update(updates)
            item['updated_at'] = datetime.utcnow().isoformat()
            return item

        # AWS: perform update_item with simple SET expressions for string values
        session = aioboto3.Session()
        async with session.client('dynamodb') as client:
            update_expr = []
            expr_attr_values = {}
            for k, v in updates.items():
                placeholder = f":{k}"
                update_expr.append(f"{k} = {placeholder}")
                expr_attr_values[placeholder] = {'S': str(v)}

            expr = "SET " + ", ".join(update_expr)
            key = {'assessment_id': {'S': assessment_id}}
            await client.update_item(TableName=self.table_name, Key=key, UpdateExpression=expr, ExpressionAttributeValues=expr_attr_values)

        # Return merged view (best-effort)
        updated = await self.get_assessment(assessment_id)
        return updated or {"assessment_id": assessment_id, **updates}

    async def create_event(self, event_obj: Any) -> Dict[str, Any]:
        data = event_obj.dict() if hasattr(event_obj, 'dict') else dict(event_obj)
        data.setdefault('event_id', str(uuid.uuid4()))
        data.setdefault('created_at', datetime.utcnow().isoformat())
        if not self._use_aws:
            self._events.append(data)
            if data.get('event_type') == 'assessment_review':
                aid = data.get('assessment_id')
                self._assessment_reviews.setdefault(aid, []).append(data)
            return data

        session = aioboto3.Session()
        async with session.client('dynamodb') as client:
            item = {k: {'S': str(v)} for k, v in data.items() if v is not None}
            await client.put_item(TableName=self.table_name, Item=item)

        return data

    async def create_chat_message(self, message_obj: Any) -> Dict[str, Any]:
        data = message_obj.dict() if hasattr(message_obj, 'dict') else dict(message_obj)
        data.setdefault('message_id', str(uuid.uuid4()))
        data.setdefault('timestamp', datetime.utcnow().isoformat())
        if not self._use_aws:
            self._messages.append(data)
            return data

        session = aioboto3.Session()
        async with session.client('dynamodb') as client:
            item = {k: {'S': str(v)} for k, v in data.items() if v is not None}
            await client.put_item(TableName=self.table_name, Item=item)

        return data

    async def get_session_messages(self, session_id: str) -> List[Dict[str, Any]]:
        if not self._use_aws:
            return [m for m in self._messages if m.get('session_id') == session_id]

        # For a production DynamoDB single-table design you'd query a GSI. Here we do a scan for simplicity.
        session = aioboto3.Session()
        async with session.client('dynamodb') as client:
            resp = await client.scan(TableName=self.table_name, FilterExpression="#s = :sid", ExpressionAttributeNames={'#s': 'session_id'}, ExpressionAttributeValues={':sid': {'S': session_id}})
            items = resp.get('Items', [])
            return [{k: list(v.values())[0] for k, v in it.items()} for it in items]

    async def get_assessment_reviews(self, assessment_id: str) -> List[Dict[str, Any]]:
        if not self._use_aws:
            return self._assessment_reviews.get(assessment_id, [])

        session = aioboto3.Session()
        async with session.client('dynamodb') as client:
            resp = await client.scan(TableName=self.table_name, FilterExpression="#t = :typ AND #a = :aid", ExpressionAttributeNames={'#t': 'event_type', '#a': 'assessment_id'}, ExpressionAttributeValues={':typ': {'S': 'assessment_review'}, ':aid': {'S': assessment_id}})
            items = resp.get('Items', [])
            return [{k: list(v.values())[0] for k, v in it.items()} for it in items]

    async def get_assessment_events(self, assessment_id: str) -> List[Dict[str, Any]]:
        if not self._use_aws:
            return [e for e in self._events if e.get('assessment_id') == assessment_id]

        session = aioboto3.Session()
        async with session.client('dynamodb') as client:
            resp = await client.scan(TableName=self.table_name, FilterExpression="#a = :aid", ExpressionAttributeNames={'#a': 'assessment_id'}, ExpressionAttributeValues={':aid': {'S': assessment_id}})
            items = resp.get('Items', [])
            return [{k: list(v.values())[0] for k, v in it.items()} for it in items]

    async def query_assessments_by_state(self, state: str) -> List[Dict[str, Any]]:
        if not self._use_aws:
            return [a for a in self._assessments.values() if a.get('current_state') == state]

        session = aioboto3.Session()
        async with session.client('dynamodb') as client:
            resp = await client.scan(TableName=self.table_name, FilterExpression="#s = :st", ExpressionAttributeNames={'#s': 'current_state'}, ExpressionAttributeValues={':st': {'S': state}})
            items = resp.get('Items', [])
            return [{k: list(v.values())[0] for k, v in it.items()} for it in items]
