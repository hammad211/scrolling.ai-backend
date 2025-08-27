#!/usr/bin/env python
"""
Debug Campaign Scheduling Issues
"""

import os
import sys
import django
from datetime import datetime, timedelta

# Setup Django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'scrolling_ai.settings')
django.setup()

from scrolling_ai_app.models import Campaigns
from django.utils import timezone

def debug_campaign_scheduling():
    """Debug campaign scheduling issues"""
    
    print("🔍 Campaign Scheduling Debug")
    print("=" * 50)
    
    # Get all campaigns with SCHEDULING_DELAYED status
    delayed_campaigns = Campaigns.objects.filter(status='SCHEDULING_DELAYED')
    print(f"📊 Found {delayed_campaigns.count()} campaigns with SCHEDULING_DELAYED status")
    print()
    
    for campaign in delayed_campaigns:
        print(f"🔍 Campaign ID: {campaign.id}")
        print(f"   Name: {campaign.name}")
        print(f"   User: {campaign.user.email}")
        print(f"   Status: {campaign.status}")
        print(f"   Created: {campaign.created_at}")
        print(f"   Next Video Interval: {campaign.next_video_interval}")
        print(f"   Has TikTok Account: {'✅ Yes' if campaign.selected_tiktok_account or campaign.user.selected_account else '❌ No'}")
        print(f"   Has Video File: {'✅ Yes' if campaign.file else '❌ No'}")
        print(f"   Has UGC Videos: {'✅ Yes' if campaign.ugc_videos.exists() else '❌ No'}")
        print(f"   Has Demo Videos: {'✅ Yes' if campaign.demo_videos.exists() else '❌ No'}")
        print("-" * 50)
        print()
    
    # Check all campaign statuses
    print("📊 All Campaign Statuses:")
    status_counts = {}
    for campaign in Campaigns.objects.all():
        status = campaign.status
        status_counts[status] = status_counts.get(status, 0) + 1
    
    for status, count in status_counts.items():
        print(f"   {status}: {count}")
    
    print()
    
    # Check for stuck campaigns (PENDING for too long)
    timeout_threshold = timezone.now() - timedelta(minutes=30)
    stuck_campaigns = Campaigns.objects.filter(
        status="PENDING",
        created_at__lt=timeout_threshold
    )
    
    if stuck_campaigns.exists():
        print(f"⚠️ Found {stuck_campaigns.count()} campaigns stuck in PENDING status for more than 30 minutes")
        for campaign in stuck_campaigns:
            print(f"   - Campaign {campaign.id}: {campaign.name} (Created: {campaign.created_at})")
    
    print()
    
    # Check system resources
    print("🔧 System Check:")
    
    # Check if Celery workers are running
    try:
        import subprocess
        result = subprocess.run(['pm2', 'list'], capture_output=True, text=True)
        if 'celery-scheduler' in result.stdout:
            print("   ✅ Celery scheduler worker is running")
        else:
            print("   ❌ Celery scheduler worker is not running")
    except:
        print("   ⚠️ Could not check PM2 status")
    
    # Check Redis connectivity
    try:
        import redis
        r = redis.Redis(host='localhost', port=6379, db=0)
        r.ping()
        print("   ✅ Redis is connected")
    except:
        print("   ❌ Redis connection failed")
    
    print()

def fix_delayed_campaigns():
    """Fix delayed campaigns by resetting their status"""
    
    print("🔧 Fixing Delayed Campaigns")
    print("=" * 50)
    
    delayed_campaigns = Campaigns.objects.filter(status='SCHEDULING_DELAYED')
    count = delayed_campaigns.count()
    print(f"Found {count} delayed campaigns")
    
    if count > 0:
        # Reset to PENDING status
        updated_count = delayed_campaigns.update(status='PENDING')
        print(f"✅ Reset {updated_count} campaigns to PENDING status")
        
        # Show the fixed campaigns
        fixed_campaigns = Campaigns.objects.filter(id__in=delayed_campaigns.values_list('id', flat=True))
        for campaign in fixed_campaigns:
            print(f"   - Campaign {campaign.id}: {campaign.name} (Status: {campaign.status})")
    else:
        print("✅ No delayed campaigns found")

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == '--fix':
        fix_delayed_campaigns()
    else:
        debug_campaign_scheduling() 