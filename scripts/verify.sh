#!/bin/bash
# Apollo Verification Script
set -e
echo "🔍 Running Apollo Backend Tests..."
export PYTHONPATH=$PYTHONPATH:.
export APP_ENV=test
export DATABASE_URL="${TEST_DATABASE_URL:-sqlite:///./test_verify.db}"
venv/bin/python -m pytest tests
echo "✅ Apollo Verification Passed!"
