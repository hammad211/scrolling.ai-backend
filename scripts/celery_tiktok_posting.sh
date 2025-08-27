#!/bin/bash

# TikTok Posting Worker Wrapper
cd /var/www/scrolling.ai-backend
source venv/bin/activate
export DJANGO_SETTINGS_MODULE=scrolling_ai.settings

exec venv/bin/celery -A scrolling_ai worker --loglevel=info --queues=tiktok_posting --concurrency=3 -n celery-tiktok-posting@scrolling-ai 