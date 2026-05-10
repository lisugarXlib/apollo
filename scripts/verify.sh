#!/bin/bash
# Apollo Verification Script
set -e
echo "🔍 Running Apollo Backend Tests..."
export PYTHONPATH=$PYTHONPATH:.
venv/bin/pytest
echo "✅ Apollo Verification Passed!"
