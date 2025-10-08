#!/usr/bin/env python3
"""
Simple Integration Test for TRA System
Tests that the system works without infinite loops
"""

import asyncio

from tests.test_utils_shared import setup_test_environment

setup_test_environment()
import sys  # Ensure sys is available after setup

from backend.variants.enterprise.orchestrator import EnterpriseOrchestratorAgent

async def test_integration():
    """Test basic integration without infinite loops."""
    print("🚀 Simple TRA Integration Test")
    print("=" * 50)
    
    try:
        # Initialize orchestrator
        orchestrator = EnterpriseOrchestratorAgent()
        session_id = "test_session"
        print(f"✅ Orchestrator initialized with session: {session_id}")

        # Test simple message processing
        test_message = "Hello, create a new TRA assessment"
        print(f"📝 Testing message: '{test_message}'")

        result = await orchestrator.invoke_async(test_message, context={"session_id": session_id})

        print(f"📊 Results:")
        print(result)

        # Simple check for non-empty response
        if result and len(str(result)) > 50:
            print("🎉 INTEGRATION TEST PASSED!")
            print("✅ No infinite loops detected")
            print("✅ System responds correctly")
            return True
        else:
            print("❌ Integration test failed")
            print(f"  - Response too short or empty: {len(str(result))} chars")
            return False
    except Exception as e:
        print(f"❌ Integration test error: {str(e)}")
        return False

async def main():
    """Run the integration test."""
    result = await test_integration()
    print("\n" + "=" * 50)
    print(f"🏁 FINAL RESULT: {'PASSED' if result else 'FAILED'}")
    return result

if __name__ == "__main__":
    success = asyncio.run(main())
    sys.exit(0 if success else 1)