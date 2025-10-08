#!/usr/bin/env python3
"""
TRA System Health Check

Validates the codebase structure and dependencies after housekeeping.
"""

import sys
from pathlib import Path
from typing import List, Tuple

def check_file_exists(filepath: str) -> bool:
    """Check if a file exists."""
    return Path(filepath).exists()

def check_directory_structure() -> List[Tuple[str, bool]]:
    """Check if required directories exist."""
    required_dirs = [
        "backend",
        "backend/agents",
        "backend/api", 
        "backend/config",
        "backend/core",
        "backend/models",
        "backend/services",
        "docs",
        "frontend",
        "infrastructure",
        "tests",
        "tests/unit",
        "tests/integration",
        "scripts",
        "tests",
    ]
    
    results = []
    for dir_path in required_dirs:
        exists = Path(dir_path).is_dir()
        results.append((dir_path, exists))
    
    return results

def check_required_files() -> List[Tuple[str, bool]]:
    """Check if required files exist."""
    required_files = [
        "README.md",
        "requirements.txt",
        "pyproject.toml",
        "Makefile",
        ".gitignore",
        "backend/core/config.py",
        "backend/core/errors.py",
        "backend/api/main.py",
        "backend/models/tra_models.py",
        "scripts/__init__.py",
        "tests/__init__.py",
    ]
    
    results = []
    for filepath in required_files:
        exists = check_file_exists(filepath)
        results.append((filepath, exists))
    
    return results

def check_python_imports() -> List[Tuple[str, bool]]:
    """Check if key Python modules can be imported."""
    modules_to_test = [
        "backend.core.config",
        "backend.core.errors", 
        "backend.models.tra_models",
        "backend.services.dynamodb_service",
        "backend.api.main",
    ]
    
    results = []
    for module in modules_to_test:
        try:
            __import__(module)
            results.append((module, True))
        except ImportError as e:
            results.append((module, False))
    
    return results

def main():
    """Run all health checks."""
    print("🏥 TRA System Health Check")
    print("=" * 50)
    
    # Check directory structure
    print("\n📁 Directory Structure:")
    dir_results = check_directory_structure()
    dir_issues = 0
    for dir_path, exists in dir_results:
        status = "✅" if exists else "❌"
        print(f"  {status} {dir_path}")
        if not exists:
            dir_issues += 1
    
    # Check required files
    print("\n📄 Required Files:")
    file_results = check_required_files()
    file_issues = 0
    for filepath, exists in file_results:
        status = "✅" if exists else "❌"
        print(f"  {status} {filepath}")
        if not exists:
            file_issues += 1
    
    # Check Python imports
    print("\n🐍 Python Module Imports:")
    import_results = check_python_imports()
    import_issues = 0
    for module, success in import_results:
        status = "✅" if success else "❌"
        print(f"  {status} {module}")
        if not success:
            import_issues += 1
    
    # Check for cache files (should be cleaned)
    print("\n🧹 Cache Cleanup:")
    cache_patterns = ["__pycache__", ".pytest_cache", "*.pyc"]
    cache_found = False
    
    for pattern in cache_patterns:
        if pattern == "__pycache__":
            pycache_dirs = list(Path(".").rglob("__pycache__"))
            if pycache_dirs:
                print(f"  ❌ Found {len(pycache_dirs)} __pycache__ directories")
                cache_found = True
            else:
                print("  ✅ No __pycache__ directories found")
        elif pattern == ".pytest_cache":
            pytest_dirs = list(Path(".").rglob(".pytest_cache"))
            if pytest_dirs:
                print(f"  ❌ Found {len(pytest_dirs)} .pytest_cache directories")
                cache_found = True
            else:
                print("  ✅ No .pytest_cache directories found")
        elif pattern == "*.pyc":
            pyc_files = list(Path(".").rglob("*.pyc"))
            if pyc_files:
                print(f"  ❌ Found {len(pyc_files)} .pyc files")
                cache_found = True
            else:
                print("  ✅ No .pyc files found")
    
    # Summary
    print("\n📋 Health Check Summary:")
    total_issues = dir_issues + file_issues + import_issues + (1 if cache_found else 0)
    
    if total_issues == 0:
        print("  🎉 All health checks passed! Codebase is clean and organized.")
        return 0
    else:
        print(f"  ⚠️  Found {total_issues} issues:")
        if dir_issues > 0:
            print(f"    - {dir_issues} missing directories")
        if file_issues > 0:
            print(f"    - {file_issues} missing required files")
        if import_issues > 0:
            print(f"    - {import_issues} import failures")
        if cache_found:
            print("    - Cache files need cleanup")
        return 1

if __name__ == "__main__":
    sys.exit(main())