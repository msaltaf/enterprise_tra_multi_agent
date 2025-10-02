"""
Configuration settings for TRA system - Simplified version without SES
"""

import os
from typing import Optional
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings."""
    
    # Environment
    environment: str = "development"
    debug: bool = False
    log_level: str = "INFO"
    
    # AWS Configuration
    aws_region: str = "ap-southeast-2"
    aws_access_key_id: Optional[str] = None
    aws_secret_access_key: Optional[str] = None
    
    # DynamoDB Configuration
    dynamodb_table_name: str = "tra-system"
    dynamodb_region: str = "ap-southeast-2"
    
    # S3 Configuration
    s3_bucket_name: str = "tra-system-documents"
    s3_region: str = "ap-southeast-2"
    
    # Bedrock Configuration
    bedrock_region: str = "ap-southeast-2"
    # Model: Claude 3.5 Sonnet (using APAC cross-region inference profile)
    bedrock_model_id: str = "apac.anthropic.claude-3-5-sonnet-20240620-v1:0"
    # Embeddings: Titan Text Embeddings V2
    bedrock_embedding_model_id: str = "amazon.titan-embed-text-v2:0"
    bedrock_knowledge_base_id: Optional[str] = None
    bedrock_data_source_id: Optional[str] = None
    bedrock_execution_role_arn: Optional[str] = None
    
    # Application Configuration
    api_title: str = "TRA System API"
    api_version: str = "1.0.0"
    api_description: str = "Technology Risk Assessment System - Simplified Version"
    
    # Security
    jwt_secret_key: str = "your-jwt-secret-key-change-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expiration_hours: int = 24
    
    # Static Links Configuration
    base_url: str = "https://tra-system.company.com"
    assessor_base_url: str = "https://tra-system.company.com/assess"
    
    # WebSocket Configuration
    websocket_url: str = "wss://tra-system.company.com/ws"
    
    # CORS Configuration
    cors_origins: list = ["*"]
    cors_allow_credentials: bool = True
    cors_allow_methods: list = ["*"]
    cors_allow_headers: list = ["*"]
    
    class Config:
        env_file = ".env"
        case_sensitive = False


# Global settings instance
_settings: Optional[Settings] = None


def get_settings() -> Settings:
    """Get application settings singleton."""
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def reload_settings() -> Settings:
    """Reload settings (useful for testing)."""
    global _settings
    _settings = Settings()
    return _settings
