#!/usr/bin/env python3
"""
Quick test of basic tool fixes
"""

import asyncio

from tests.test_utils_shared import setup_test_environment
setup_test_environment()

setup_test_environment()
from backend.variants.enterprise.orchestrator import EnterpriseOrchestratorAgent

async def test_fixed_tools():
    """Test only the tools we fixed."""
    orchestrator = EnterpriseOrchestratorAgent()
    print("Testing orchestrator message routing and tool integration...")

    # Example: Test status check via message
    test_message = "Check the status of assessment test_assessment_123."
    result = await orchestrator.invoke_async(test_message, context={"session_id": "test_session"})
    print("\nStatus check result:")
    print(result)

    # Example: Test export via message
    test_message = "Export the assessment test_assessment_123 as a JSON report."
    result = await orchestrator.invoke_async(test_message, context={"session_id": "test_session"})
    print("\nExport result:")
    print(result)

    # Example: Test knowledge base search via message
    test_message = "Search the knowledge base for 'test security query'."
    result = await orchestrator.invoke_async(test_message, context={"session_id": "test_session"})
    print("\nKnowledge base search result:")
    print(result)

    print("\n✅ Orchestrator message-based tool testing complete!")

if __name__ == "__main__":
    asyncio.run(test_fixed_tools())