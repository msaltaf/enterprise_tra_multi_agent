import pytest
from unittest.mock import AsyncMock, MagicMock, patch, mock_open
import json
import sys
import os

# Add the backend directory to the Python path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

class TestS3Service:
    @patch('backend.services.s3_service.boto3')
    def test_health_check(self, mock_boto3):
        """Test S3 service health check"""
        from backend.services.s3_service import S3Service

        # Mock successful S3 client creation
        mock_s3_client = MagicMock()
        mock_boto3.client.return_value = mock_s3_client

        service = S3Service()
        result = service.health_check()

        assert result["status"] == "healthy"

    @patch('backend.services.s3_service.boto3')
    def test_upload_file(self, mock_boto3):
        """Test file upload to S3"""
        from backend.services.s3_service import S3Service

        # Mock S3 client and upload response
        mock_s3_client = MagicMock()
        mock_s3_client.put_object.return_value = {"ETag": "test-etag"}
        mock_boto3.client.return_value = mock_s3_client

        service = S3Service()
        test_content = b"test file content"
        result = service.upload_file(test_content, "test-key")

        assert result["success"] is True
        assert "bucket" in result

class TestDynamoDBService:
    @patch('backend.services.dynamodb_service.boto3')
    def test_health_check(self, mock_boto3):
        """Test DynamoDB service health check"""
        from backend.services.dynamodb_service import DynamoDBService

        # Mock successful DynamoDB client creation
        mock_dynamodb_client = MagicMock()
        mock_boto3.resource.return_value = mock_dynamodb_client

        service = DynamoDBService()
        result = service.health_check()

        assert result["status"] == "healthy"

    @patch('backend.services.dynamodb_service.boto3')
    def test_get_assessment(self, mock_boto3):
        """Test getting assessment from DynamoDB"""
        from backend.services.dynamodb_service import DynamoDBService

        # Mock DynamoDB table and response
        mock_table = MagicMock()
        mock_table.get_item.return_value = {
            "Item": {
                "assessment_id": "test-id",
                "title": "Test Assessment",
                "current_state": "submitted"
            }
        }
        mock_dynamodb_client = MagicMock()
        mock_dynamodb_client.Table.return_value = mock_table
        mock_boto3.resource.return_value = mock_dynamodb_client

        service = DynamoDBService()
        result = service.get_assessment("test-id")

        assert result["assessment_id"] == "test-id"
        assert result["title"] == "Test Assessment"

class TestBedrockKnowledgeBaseService:
    @patch('backend.services.bedrock_kb_service.boto3')
    def test_health_check(self, mock_boto3):
        """Test Bedrock KB service health check"""
        from backend.services.bedrock_kb_service import BedrockKnowledgeBaseService

        # Mock successful Bedrock client creation
        mock_bedrock_client = MagicMock()
        mock_boto3.client.return_value = mock_bedrock_client

        service = BedrockKnowledgeBaseService()
        result = service.health_check()

        assert result["status"] == "healthy"

    @patch('backend.services.bedrock_kb_service.boto3')
    def test_upload_document(self, mock_boto3):
        """Test document upload to Bedrock Knowledge Base"""
        from backend.services.bedrock_kb_service import BedrockKnowledgeBaseService

        # Mock Bedrock agent client
        mock_bedrock_agent = MagicMock()
        mock_bedrock_agent.start_ingestion_job.return_value = {
            "ingestionJob": {"jobId": "test-job-id"}
        }
        mock_boto3.client.return_value = mock_bedrock_agent

        service = BedrockKnowledgeBaseService()
        test_content = b"test document content"
        result = service.upload_document_to_kb(test_content, "test.txt", "test-session")

        assert result["document_id"] is not None
        assert result["status"] == "processing"

class TestTRAGraphOrchestrator:
    def test_process_message(self):
        """Test message processing in TRA orchestrator"""
        from backend.agents.tra_graph_simple import SimpleTRAGraphOrchestrator

        orchestrator = SimpleTRAGraphOrchestrator()

        # Test basic message processing
        result = orchestrator.process_message("What is a technology risk assessment?", "test-session")

        assert "response" in result
        assert "context" in result

    def test_process_assessor_action(self):
        """Test assessor action processing"""
        from backend.agents.tra_graph_simple import SimpleTRAGraphOrchestrator

        orchestrator = SimpleTRAGraphOrchestrator()

        # Test assessor approve action
        result = orchestrator.process_assessor_action("test-assessment", "approve", {"comment": "Approved"})

        assert "new_state" in result
        assert result["new_state"] == "approved"
