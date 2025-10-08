#!/usr/bin/env python3
"""
List all assessments in the TRA system.
"""

import asyncio
import os
from datetime import datetime

# Use shared test utils for path setup
from tests.test_utils import setup_project_path
setup_project_path()

from backend.services.dynamodb_service import DynamoDBService


async def list_all_assessments():
    """List all assessments in a formatted way."""
    print("📋 TRA System - All Assessments")
    print("=" * 60)
    
    db_service = DynamoDBService()
    
    try:
        # Get health check to see if we're using AWS or in-memory
        health = await db_service.health_check()
        print(f"Database Status: {health.get('message', 'Unknown')}")
        print()
        
        if not health.get('success'):
            print("❌ Database connection failed. Using in-memory fallback.")
            # For in-memory, we need to manually check if there are any assessments
            if hasattr(db_service, '_assessments') and db_service._assessments:
                print(f"Found {len(db_service._assessments)} assessments in memory:")
                for assessment_id, assessment in db_service._assessments.items():
                    print(f"  📋 {assessment_id}")
                    print(f"     Title: {assessment.get('project_name', 'Untitled')}")
                    print(f"     Status: {assessment.get('current_state', 'unknown')}")
                    print(f"     Created: {assessment.get('created_at', 'unknown')}")
                    print()
            else:
                print("No assessments found in memory.")
            return
        
        # Query all assessments by scanning for ASSESSMENT# prefix
        import aioboto3
        from backend.core.config import get_settings
        
        settings = get_settings()
        table_name = os.getenv('DYNAMODB_TABLE_NAME') or settings.dynamodb_table_name
        
        session = aioboto3.Session()
        async with session.client('dynamodb') as client:
            # Scan for all assessment items
            response = await client.scan(
                TableName=table_name,
                FilterExpression='begins_with(pk, :pk_prefix)',
                ExpressionAttributeValues={
                    ':pk_prefix': {'S': 'ASSESSMENT#'}
                }
            )
            
            items = response.get('Items', [])
            
            if not items:
                print("No assessments found.")
                return
            
            print(f"Found {len(items)} assessments:")
            print()
            
            # Process and display each assessment
            for item in items:
                try:
                    # Extract values from DynamoDB format
                    assessment_data = {k: list(v.values())[0] for k, v in item.items()}
                    
                    assessment_id = assessment_data.get('pk', '').replace('ASSESSMENT#', '')
                    title = assessment_data.get('project_name', assessment_data.get('title', 'Untitled'))
                    status = assessment_data.get('current_state', assessment_data.get('status', 'unknown'))
                    created_at = assessment_data.get('created_at', 'unknown')
                    business_unit = assessment_data.get('business_unit', 'Not specified')
                    
                    # Format the created date
                    try:
                        if created_at != 'unknown':
                            created_date = datetime.fromisoformat(created_at.replace('Z', '+00:00'))
                            formatted_date = created_date.strftime('%Y-%m-%d %H:%M:%S')
                        else:
                            formatted_date = 'Unknown'
                    except:
                        formatted_date = str(created_at)
                    
                    print(f"📋 Assessment ID: {assessment_id}")
                    print(f"   Title: {title}")
                    print(f"   Business Unit: {business_unit}")
                    print(f"   Status: {status}")
                    print(f"   Created: {formatted_date}")
                    
                    # Additional fields if available
                    if assessment_data.get('completion_percentage'):
                        print(f"   Progress: {assessment_data['completion_percentage']}%")
                    
                    print()
                    
                except Exception as e:
                    print(f"   ⚠️  Error processing assessment: {e}")
                    print()
                    
    except Exception as e:
        print(f"❌ Error listing assessments: {e}")


if __name__ == "__main__":
    asyncio.run(list_all_assessments())