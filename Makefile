# TRA System - Development Makefile

.PHONY: help install test clean run-backend run-frontend dev lint format check-deps

# Default target
help:
	@echo "Available commands:"
	@echo "  install      - Install dependencies"
	@echo "  test         - Run all tests"
	@echo "  test-unit    - Run unit tests only"
	@echo "  test-integration - Run integration tests only"
	@echo "  clean        - Clean cache files and temporary data"
	@echo "  run-backend  - Start backend server"
	@echo "  run-frontend - Start frontend server"
	@echo "  dev          - Start both backend and frontend in development mode"
	@echo "  lint         - Run code linting"
	@echo "  format       - Format code with black and isort"
	@echo "  check-deps   - Check for dependency issues"
	@echo "  inspect-db   - Inspect DynamoDB data"

# Installation
install:
	pip install -r requirements.txt

# Testing
test:
	pytest tests/ -v

test-unit:
	pytest tests/unit/ -v

test-integration:
	pytest tests/integration/ -v

test-bedrock:
	pytest tests/integration/ -k "bedrock" -v

# Development servers
run-backend:
	python -m uvicorn backend.api.main:app --reload --port 8000

run-frontend:
	cd frontend && python -m http.server 3000

dev:
	@echo "Starting TRA System in development mode..."
	@echo "Backend: http://localhost:8000"
	@echo "Frontend: http://localhost:3000/chat.html"
	@echo "API Docs: http://localhost:8000/docs"
	@echo ""
	@echo "Press Ctrl+C to stop both servers"
	@(trap 'kill 0' SIGINT; \
	 cd frontend && python -m http.server 3000 & \
	 python -m uvicorn backend.api.main:app --reload --port 8000 & \
	 wait)

# Code quality
lint:
	@echo "Running linting checks..."
	black --check backend/ tests/ scripts/
	isort --check-only backend/ tests/ scripts/

format:
	@echo "Formatting code..."
	black backend/ tests/ scripts/
	isort backend/ tests/ scripts/

# Maintenance
clean:
	@echo "Cleaning cache files..."
	find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name ".pytest_cache" -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete 2>/dev/null || true
	find . -type f -name "*.pyo" -delete 2>/dev/null || true

# Database utilities
inspect-db:
	python scripts/inspect_dynamodb.py

query-assessments:
	python scripts/query_tras.py

# Dependency management
check-deps:
	pip check
	pip list --outdated