#!/usr/bin/env python
"""
Debug TikTok API directly
"""

import os
import sys
import django
import requests
import json

# Setup Django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'scrolling_ai.settings')
django.setup()

from scrolling_ai_app.models import UserTikTokAccounts
from django.conf import settings

def debug_tiktok_api():
    """Debug TikTok API directly"""
    
    print("🔍 Debugging TikTok API directly")
    print("=" * 50)
    
    # Get the scrollingai3 account (ID: 80)
    try:
        account = UserTikTokAccounts.objects.get(id=80)
        print(f"Account: {account.username} (ID: {account.id})")
        print(f"Access Token: {account.access_token[:50]}..." if account.access_token else "None")
        print(f"Refresh Token: {account.refresh_token[:50]}..." if account.refresh_token else "None")
        print()
        
        if not account.refresh_token:
            print("❌ No refresh token available")
            return
        
        # Test the refresh token
        refresh_url = "https://open.tiktokapis.com/v2/oauth/token/"
        
        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "Cache-Control": "no-cache"
        }
        
        data = {
            "client_key": settings.TIKTOK_CLIENT_KEY,
            "client_secret": settings.TIKTOK_CLIENT_SECRET,
            "grant_type": "refresh_token",
            "refresh_token": account.refresh_token
        }
        
        print("📤 Request Details:")
        print(f"URL: {refresh_url}")
        print(f"Headers: {json.dumps(headers, indent=2)}")
        print(f"Data: {json.dumps(data, indent=2)}")
        print()
        
        print("📡 Making request...")
        response = requests.post(refresh_url, headers=headers, data=data, timeout=30)
        
        print(f"📥 Response Status: {response.status_code}")
        print(f"📥 Response Headers: {dict(response.headers)}")
        print()
        
        print("📥 Response Body:")
        try:
            response_json = response.json()
            print(json.dumps(response_json, indent=2))
            
            # Check for specific fields
            access_token = response_json.get('access_token')
            refresh_token = response_json.get('refresh_token')
            expires_in = response_json.get('expires_in')
            
            print()
            print("🔍 Field Analysis:")
            print(f"  access_token: {'✅ Present' if access_token else '❌ Missing'}")
            print(f"  refresh_token: {'✅ Present' if refresh_token else '❌ Missing'}")
            print(f"  expires_in: {'✅ Present' if expires_in else '❌ Missing'}")
            
            # Check for error fields
            error = response_json.get('error')
            error_description = response_json.get('error_description')
            
            if error:
                print(f"  error: {error}")
            if error_description:
                print(f"  error_description: {error_description}")
                
        except json.JSONDecodeError:
            print("❌ Response is not valid JSON")
            print(f"Raw response: {response.text}")
        
    except UserTikTokAccounts.DoesNotExist:
        print("❌ Account with ID 80 not found")
    except Exception as e:
        print(f"❌ Error: {str(e)}")

if __name__ == "__main__":
    debug_tiktok_api() 