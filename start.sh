#!/bin/bash

# Activate virtual environment
source .venv/bin/activate

# Start the application
echo "Starting backup application..."
echo "Application will be available at: http://localhost:8301"
echo ""
echo "Press CTRL+C to stop"
echo ""

uvicorn app.main:app --host 0.0.0.0 --port 8301 --reload
