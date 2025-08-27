#!/usr/bin/env python
"""
Campaign Removal Script
This script safely removes campaigns with different options
"""

import os
import sys
import django
from datetime import datetime

# Setup Django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'scrolling_ai.settings')
django.setup()

from scrolling_ai_app.models import Campaigns
from django_celery_beat.models import PeriodicTask
from scrolling_ai_app.scheduler import cleanup_campaign_tasks

def list_all_campaigns():
    """List all campaigns with their details"""
    
    print("📊 All Campaigns:")
    print("=" * 50)
    
    campaigns = Campaigns.objects.all().order_by('id')
    
    if not campaigns.exists():
        print("✅ No campaigns found")
        return
    
    for campaign in campaigns:
        print(f"ID: {campaign.id}")
        print(f"   Name: {campaign.name}")
        print(f"   User: {campaign.user.email}")
        print(f"   Status: {campaign.status}")
        print(f"   Created: {campaign.created_at}")
        print(f"   Next Video Interval: {campaign.next_video_interval}")
        print("-" * 30)

def remove_campaigns_by_status(status):
    """Remove campaigns by specific status"""
    
    campaigns = Campaigns.objects.filter(status=status)
    count = campaigns.count()
    
    if count == 0:
        print(f"✅ No campaigns found with status: {status}")
        return
    
    print(f"🗑️ Found {count} campaigns with status: {status}")
    
    for campaign in campaigns:
        print(f"   - Campaign {campaign.id}: {campaign.name}")
    
    confirm = input(f"\n⚠️ Are you sure you want to delete {count} campaigns with status '{status}'? (yes/no): ")
    
    if confirm.lower() == 'yes':
        # Clean up scheduled tasks first
        for campaign in campaigns:
            cleanup_campaign_tasks(campaign.id)
        
        # Delete campaigns
        deleted_count = campaigns.delete()[0]
        print(f"✅ Successfully deleted {deleted_count} campaigns")
    else:
        print("❌ Operation cancelled")

def remove_campaigns_by_user(email):
    """Remove campaigns by user email"""
    
    campaigns = Campaigns.objects.filter(user__email=email)
    count = campaigns.count()
    
    if count == 0:
        print(f"✅ No campaigns found for user: {email}")
        return
    
    print(f"🗑️ Found {count} campaigns for user: {email}")
    
    for campaign in campaigns:
        print(f"   - Campaign {campaign.id}: {campaign.name} (Status: {campaign.status})")
    
    confirm = input(f"\n⚠️ Are you sure you want to delete {count} campaigns for user '{email}'? (yes/no): ")
    
    if confirm.lower() == 'yes':
        # Clean up scheduled tasks first
        for campaign in campaigns:
            cleanup_campaign_tasks(campaign.id)
        
        # Delete campaigns
        deleted_count = campaigns.delete()[0]
        print(f"✅ Successfully deleted {deleted_count} campaigns")
    else:
        print("❌ Operation cancelled")

def remove_all_campaigns():
    """Remove ALL campaigns (nuclear option)"""
    
    campaigns = Campaigns.objects.all()
    count = campaigns.count()
    
    if count == 0:
        print("✅ No campaigns found")
        return
    
    print(f"💥 NUCLEAR OPTION: Remove ALL {count} campaigns")
    print("=" * 50)
    
    # Show all campaigns
    for campaign in campaigns:
        print(f"   - Campaign {campaign.id}: {campaign.name} (User: {campaign.user.email}, Status: {campaign.status})")
    
    print(f"\n⚠️ WARNING: This will permanently delete ALL {count} campaigns!")
    print("⚠️ This action cannot be undone!")
    print("⚠️ All scheduled tasks will be removed!")
    
    confirm1 = input(f"\nType 'DELETE ALL' to confirm: ")
    
    if confirm1 == 'DELETE ALL':
        confirm2 = input("Type 'YES I AM SURE' for final confirmation: ")
        
        if confirm2 == 'YES I AM SURE':
            print("🗑️ Cleaning up scheduled tasks...")
            
            # Clean up all scheduled tasks
            for campaign in campaigns:
                cleanup_campaign_tasks(campaign.id)
            
            print("🗑️ Deleting campaigns...")
            
            # Delete all campaigns
            deleted_count = campaigns.delete()[0]
            print(f"✅ Successfully deleted {deleted_count} campaigns")
            
            # Clean up any orphaned periodic tasks
            orphaned_tasks = PeriodicTask.objects.filter(name__startswith="Post video for campaign")
            if orphaned_tasks.exists():
                orphaned_count = orphaned_tasks.delete()[0]
                print(f"🧹 Cleaned up {orphaned_count} orphaned periodic tasks")
        else:
            print("❌ Final confirmation failed - operation cancelled")
    else:
        print("❌ Confirmation failed - operation cancelled")

def remove_campaign_by_id(campaign_id):
    """Remove a specific campaign by ID"""
    
    try:
        campaign = Campaigns.objects.get(id=campaign_id)
        
        print(f"🗑️ Campaign Details:")
        print(f"   ID: {campaign.id}")
        print(f"   Name: {campaign.name}")
        print(f"   User: {campaign.user.email}")
        print(f"   Status: {campaign.status}")
        print(f"   Created: {campaign.created_at}")
        
        confirm = input(f"\n⚠️ Are you sure you want to delete campaign {campaign_id}? (yes/no): ")
        
        if confirm.lower() == 'yes':
            # Clean up scheduled tasks first
            cleanup_campaign_tasks(campaign.id)
            
            # Delete the campaign
            campaign.delete()
            print(f"✅ Successfully deleted campaign {campaign_id}")
        else:
            print("❌ Operation cancelled")
            
    except Campaigns.DoesNotExist:
        print(f"❌ Campaign with ID {campaign_id} not found")

def cleanup_orphaned_tasks():
    """Clean up orphaned periodic tasks"""
    
    orphaned_tasks = PeriodicTask.objects.filter(name__startswith="Post video for campaign")
    count = orphaned_tasks.count()
    
    if count == 0:
        print("✅ No orphaned periodic tasks found")
        return
    
    print(f"🧹 Found {count} orphaned periodic tasks")
    
    for task in orphaned_tasks:
        print(f"   - {task.name}")
    
    confirm = input(f"\n⚠️ Clean up {count} orphaned tasks? (yes/no): ")
    
    if confirm.lower() == 'yes':
        deleted_count = orphaned_tasks.delete()[0]
        print(f"✅ Successfully cleaned up {deleted_count} orphaned tasks")
    else:
        print("❌ Operation cancelled")

def show_menu():
    """Show the main menu"""
    
    print("\n🗑️ Campaign Removal Script")
    print("=" * 30)
    print("1. List all campaigns")
    print("2. Remove campaigns by status")
    print("3. Remove campaigns by user email")
    print("4. Remove specific campaign by ID")
    print("5. Clean up orphaned periodic tasks")
    print("6. Remove ALL campaigns (NUCLEAR)")
    print("0. Exit")
    print("=" * 30)

def main():
    """Main function"""
    
    if len(sys.argv) > 1:
        # Command line mode
        command = sys.argv[1]
        
        if command == 'list':
            list_all_campaigns()
        elif command == 'status' and len(sys.argv) > 2:
            remove_campaigns_by_status(sys.argv[2])
        elif command == 'user' and len(sys.argv) > 2:
            remove_campaigns_by_user(sys.argv[2])
        elif command == 'id' and len(sys.argv) > 2:
            remove_campaign_by_id(int(sys.argv[2]))
        elif command == 'cleanup':
            cleanup_orphaned_tasks()
        elif command == 'all':
            remove_all_campaigns()
        else:
            print("Usage:")
            print("  python scripts/remove_campaigns.py list")
            print("  python scripts/remove_campaigns.py status <status>")
            print("  python scripts/remove_campaigns.py user <email>")
            print("  python scripts/remove_campaigns.py id <campaign_id>")
            print("  python scripts/remove_campaigns.py cleanup")
            print("  python scripts/remove_campaigns.py all")
    else:
        # Interactive mode
        while True:
            show_menu()
            choice = input("Enter your choice (0-6): ")
            
            if choice == '0':
                print("👋 Goodbye!")
                break
            elif choice == '1':
                list_all_campaigns()
            elif choice == '2':
                status = input("Enter status to remove (e.g., PENDING, SCHEDULING_DELAYED): ")
                remove_campaigns_by_status(status)
            elif choice == '3':
                email = input("Enter user email: ")
                remove_campaigns_by_user(email)
            elif choice == '4':
                try:
                    campaign_id = int(input("Enter campaign ID: "))
                    remove_campaign_by_id(campaign_id)
                except ValueError:
                    print("❌ Invalid campaign ID")
            elif choice == '5':
                cleanup_orphaned_tasks()
            elif choice == '6':
                remove_all_campaigns()
            else:
                print("❌ Invalid choice")
            
            input("\nPress Enter to continue...")

if __name__ == "__main__":
    main() 