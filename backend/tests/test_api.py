import pytest
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock, MagicMock, patch
import json
import sys
import os

# Add the project root to the Python path
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, project_root)

from backend.api.main import app

client = TestClient(app)

class TestHealthCheck:
    def test_health_check(self):
        """Test the health check endpoint"""
        response = client.get("/api/health")
        assert response.status_code == 200
        data = response.json()
        assert data["ok"] is True
        assert "services" in data

class TestWebSocket:
    def test_websocket_connection(self):
        """Test WebSocket connection (basic connectivity test)"""
        # This is a basic test - in a real scenario you'd need a test WebSocket client
        # For now, we'll just verify the endpoint exists
        with client.websocket_connect("/ws/test-session") as websocket:
            # WebSocket should accept connection
            assert websocket

class TestDocumentUpload:
    @patch('backend.api.main._s3')
    @patch('backend.api.main._kb')
    @patch('backend.api.main._db')
    def test_document_upload_success(self, mock_db, mock_kb, mock_s3):
        """Test successful document upload"""
        # Mock the services
        mock_s3.upload_file = AsyncMock(return_value={"bucket": "test-bucket"})
        mock_kb.upload_document_to_kb = AsyncMock(return_value={"document_id": "test-doc-id", "status": "processing"})
        mock_db.create_event = AsyncMock()

        # Create test file
        test_content = b"test file content"
        files = {"file": ("test.txt", test_content, "text/plain")}

        response = client.post("/api/documents/upload", files=files, data={"session_id": "test-session"})

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert "document_id" in data

class TestAssessorAssessment:
    @patch('backend.api.main._db')
    def test_get_assessment_valid_token(self, mock_db):
        """Test getting assessment with valid token"""
        # Mock assessment data
        mock_assessment = {
            "assessment_id": "test-id",
            "title": "Test Assessment",
            "assessor_link": "http://example.com?token=test-token",
            "current_state": "submitted"
        }
        mock_db.get_assessment = AsyncMock(return_value=mock_assessment)

        response = client.get("/api/assessor/assessment/test-id?token=test-token")

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert "assessment" in data

    @patch('backend.api.main._db')
    def test_get_assessment_invalid_token(self, mock_db):
        """Test getting assessment with invalid token"""
        mock_assessment = {
            "assessment_id": "test-id",
            "assessor_link": "http://example.com?token=valid-token"
        }
        mock_db.get_assessment = AsyncMock(return_value=mock_assessment)

        response = client.get("/api/assessor/assessment/test-id?token=invalid-token")

        assert response.status_code == 401

    @patch('backend.api.main._db')
    def test_get_assessment_not_found(self, mock_db):
        """Test getting non-existent assessment"""
        mock_db.get_assessment = AsyncMock(return_value=None)

        response = client.get("/api/assessor/assessment/non-existent?token=test-token")

        assert response.status_code == 404

class TestAssessorAction:
    @patch('backend.api.main._db')
    @patch('backend.api.main._orchestrator')
    def test_assessor_action_approve(self, mock_orchestrator, mock_db):
        """Test assessor approve action"""
        mock_assessment = {
            "assessment_id": "test-id",
            "assessor_link": "http://example.com?token=test-token"
        }
        mock_db.get_assessment = AsyncMock(return_value=mock_assessment)
        mock_orchestrator.process_assessor_action = AsyncMock(return_value={"new_state": "approved"})

        payload = {
            "token": "test-token",
            "action": "approve",
            "data": {"comment": "Looks good"}
        }

        response = client.post("/api/assessor/assessment/test-id/action", json=payload)

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True

    @patch('backend.api.main._db')
    def test_assessor_action_invalid_token(self, mock_db):
        """Test assessor action with invalid token"""
        mock_assessment = {
            "assessment_id": "test-id",
            "assessor_link": "http://example.com?token=valid-token"
        }
        mock_db.get_assessment = AsyncMock(return_value=mock_assessment)

        payload = {
            "token": "invalid-token",
            "action": "approve",
            "data": {}
        }

        response = client.post("/api/assessor/assessment/test-id/action", json=payload)

        assert response.status_code == 401
