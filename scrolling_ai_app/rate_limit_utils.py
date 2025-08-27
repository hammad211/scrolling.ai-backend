"""
TikTok Rate Limit Management Utilities

This module provides utilities for tracking and managing TikTok API rate limits
to enable smart scheduling and prevent rate limit violations.
"""

from django.utils import timezone
from django.db import transaction
from datetime import timedelta
from .models import TikTokRateLimit, UserTikTokAccounts, Campaigns
import logging

logger = logging.getLogger(__name__)

def get_or_create_rate_limit(account):
    """
    Get or create a rate limit tracker for a TikTok account
    """
    rate_limit, created = TikTokRateLimit.objects.get_or_create(
        account=account,
        defaults={
            'api_calls_last_minute': 0,
            'posts_today': 0,
        }
    )
    
    if created:
        logger.info(f"Created rate limit tracker for account {account.username}")
    
    return rate_limit

def check_account_availability(account_id):
    """
    Check if a TikTok account is available for posting
    Returns: (can_post, reason, next_available_time)
    """
    try:
        account = UserTikTokAccounts.objects.get(id=account_id)
        rate_limit = get_or_create_rate_limit(account)
        
        # Check if account can make API calls
        if not rate_limit.can_make_api_call():
            if rate_limit.is_rate_limited:
                return False, "Account is rate limited", rate_limit.rate_limit_reset_time
            elif rate_limit.cooldown_until:
                return False, "Account is in cooldown period", rate_limit.cooldown_until
            else:
                return False, "API call rate limit exceeded", rate_limit.last_api_call + timedelta(minutes=1)
        
        # Check if account can make posts
        if not rate_limit.can_make_post():
            if rate_limit.posts_today >= 15:
                return False, "Daily post limit reached", timezone.now().replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
            elif rate_limit.next_available_post_time:
                return False, "Post cooldown period", rate_limit.next_available_post_time
        
        return True, "Account available", None
        
    except UserTikTokAccounts.DoesNotExist:
        return False, "Account not found", None
    except Exception as e:
        logger.error(f"Error checking account availability: {str(e)}")
        return False, f"Error: {str(e)}", None

def record_api_call(account_id):
    """
    Record an API call for rate limit tracking
    """
    try:
        account = UserTikTokAccounts.objects.get(id=account_id)
        rate_limit = get_or_create_rate_limit(account)
        rate_limit.record_api_call()
        logger.info(f"Recorded API call for account {account.username}")
        return True
    except Exception as e:
        logger.error(f"Error recording API call: {str(e)}")
        return False

def record_successful_post(account_id):
    """
    Record a successful post for rate limit tracking
    """
    try:
        account = UserTikTokAccounts.objects.get(id=account_id)
        rate_limit = get_or_create_rate_limit(account)
        rate_limit.record_post()
        logger.info(f"Recorded successful post for account {account.username}")
        return True
    except Exception as e:
        logger.error(f"Error recording successful post: {str(e)}")
        return False

def mark_account_rate_limited(account_id, reset_minutes=60):
    """
    Mark an account as rate limited
    """
    try:
        account = UserTikTokAccounts.objects.get(id=account_id)
        rate_limit = get_or_create_rate_limit(account)
        rate_limit.mark_rate_limited(reset_minutes)
        logger.warning(f"Marked account {account.username} as rate limited for {reset_minutes} minutes")
        return True
    except Exception as e:
        logger.error(f"Error marking account as rate limited: {str(e)}")
        return False

def get_available_accounts_for_user(user_id):
    """
    Get all available TikTok accounts for a user that can make posts
    Returns list of (account_id, username, next_available_time)
    """
    try:
        user_accounts = UserTikTokAccounts.objects.filter(user_id=user_id)
        available_accounts = []
        
        for account in user_accounts:
            can_post, reason, next_available = check_account_availability(account.id)
            if can_post:
                available_accounts.append((account.id, account.username, None))
            else:
                available_accounts.append((account.id, account.username, next_available))
        
        # Sort by availability (available first, then by next available time)
        available_accounts.sort(key=lambda x: (x[2] is not None, x[2] or timezone.now()))
        
        return available_accounts
        
    except Exception as e:
        logger.error(f"Error getting available accounts for user {user_id}: {str(e)}")
        return []

def smart_schedule_campaign(campaign_id):
    """
    Smart scheduling for campaigns based on rate limit availability
    Returns: (can_schedule, reason, next_available_time, suggested_account_id)
    """
    try:
        campaign = Campaigns.objects.get(id=campaign_id)
        
        # Check if campaign has a specific account selected
        if campaign.selected_tiktok_account:
            account_id = campaign.selected_tiktok_account.id
            can_post, reason, next_available = check_account_availability(account_id)
            
            if can_post:
                return True, "Account available", None, account_id
            else:
                return False, reason, next_available, account_id
        
        # If no specific account, check user's default account
        elif campaign.user.selected_account:
            account_id = campaign.user.selected_account.id
            can_post, reason, next_available = check_account_availability(account_id)
            
            if can_post:
                return True, "Default account available", None, account_id
            else:
                return False, reason, next_available, account_id
        
        # If no default account, check all user accounts
        else:
            available_accounts = get_available_accounts_for_user(campaign.user.id)
            
            if available_accounts:
                # Find first available account
                for account_id, username, next_available in available_accounts:
                    if next_available is None:  # Available now
                        return True, f"Account {username} available", None, account_id
                
                # If no account available now, return the one with earliest availability
                account_id, username, next_available = available_accounts[0]
                return False, f"Next available account: {username}", next_available, account_id
            
            return False, "No accounts available", None, None
            
    except Campaigns.DoesNotExist:
        return False, "Campaign not found", None, None
    except Exception as e:
        logger.error(f"Error in smart scheduling campaign {campaign_id}: {str(e)}")
        return False, f"Error: {str(e)}", None, None

def get_rate_limit_status(account_id):
    """
    Get detailed rate limit status for an account
    """
    try:
        account = UserTikTokAccounts.objects.get(id=account_id)
        rate_limit = get_or_create_rate_limit(account)
        
        return {
            'account_id': account_id,
            'username': account.username,
            'api_calls_last_minute': rate_limit.api_calls_last_minute,
            'posts_today': rate_limit.posts_today,
            'is_rate_limited': rate_limit.is_rate_limited,
            'rate_limit_reset_time': rate_limit.rate_limit_reset_time,
            'cooldown_until': rate_limit.cooldown_until,
            'next_available_post_time': rate_limit.next_available_post_time,
            'last_api_call': rate_limit.last_api_call,
            'last_post_time': rate_limit.last_post_time,
        }
        
    except UserTikTokAccounts.DoesNotExist:
        return None
    except Exception as e:
        logger.error(f"Error getting rate limit status: {str(e)}")
        return None

def cleanup_expired_rate_limits():
    """
    Clean up expired rate limits and reset counters
    """
    try:
        now = timezone.now()
        
        # Reset rate limits that have expired
        expired_rate_limits = TikTokRateLimit.objects.filter(
            is_rate_limited=True,
            rate_limit_reset_time__lt=now
        )
        
        for rate_limit in expired_rate_limits:
            rate_limit.reset_rate_limit()
            logger.info(f"Reset expired rate limit for account {rate_limit.account.username}")
        
        # Reset daily counters for new day
        today = now.date()
        rate_limits_to_reset = TikTokRateLimit.objects.filter(
            last_post_time__date__lt=today
        )
        
        for rate_limit in rate_limits_to_reset:
            rate_limit.posts_today = 0
            rate_limit.save()
            logger.info(f"Reset daily post counter for account {rate_limit.account.username}")
        
        return len(expired_rate_limits), len(rate_limits_to_reset)
        
    except Exception as e:
        logger.error(f"Error cleaning up expired rate limits: {str(e)}")
        return 0, 0 