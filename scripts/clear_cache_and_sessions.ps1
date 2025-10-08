# PowerShell script to clear all cache and session data for Strands TRA system
# WARNING: This will delete all local knowledge base, session, and Python cache data!

# Stop any running backend/frontend servers before running this script.

# Remove all local knowledge base cache
get-childitem -Path "backend/local_kb" -Directory | Remove-Item -Recurse -Force

# Remove all session data
get-childitem -Path "sessions" -Directory | Remove-Item -Recurse -Force

# Remove all __pycache__ folders recursively in backend
Get-ChildItem -Path "backend" -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force

Write-Host "All cache and session data cleared."
