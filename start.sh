#!/bin/bash
exec gunicorn main:app \
    --bind 0.0.0.0:${PORT:-8080} \
    --worker-class uvicorn.workers.UvicornWorker \
    --workers 1 \
    --timeout 0