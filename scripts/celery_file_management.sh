#!/bin/bash

# File Management Worker Wrapper
cd /var/www/scrolling.ai-backend
source venv/bin/activate
export DJANGO_SETTINGS_MODULE=scrolling_ai.settings

exec venv/bin/celery -A scrolling_ai worker --loglevel=info --queues=file_management --concurrency=2 -n celery-file-management@scrolling-ai 