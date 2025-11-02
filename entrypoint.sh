#!/bin/sh
set -e
echo "Starting OCR API"
exec uvicorn main:app --host "0.0.0.0" --port "8000"