#!/bin/bash

# High Priority Worker Wrapper
cd /var/www/scrolling.ai-backend
source venv/bin/activate
export DJANGO_SETTINGS_MODULE=scrolling_ai.settings

exec venv/bin/celery -A scrolling_ai worker --loglevel=info --queues=high_priority --concurrency=2 -n celery-high-priority@scrolling-ai 