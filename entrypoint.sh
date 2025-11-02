#!/bin/sh
set -e
echo "Starting OCR API on host=$HOST"
exec uvicorn main:app --host "$HOST" --port "8000"