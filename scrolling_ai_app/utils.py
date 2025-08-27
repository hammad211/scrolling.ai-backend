import jwt
from django.http import JsonResponse
from django.conf import settings
from scrolling_ai_app.models import User
import requests
import json
from .models import UserTikTokAccounts
from django.utils import timezone
from datetime import timedelta

def authenticate_request(request):
    auth_header = request.headers.get('Authorization', '')
    if not auth_header.startswith('Bearer '):
        return None, 'Authorization header missing or malformed'

    token = auth_header.split(' ')[1]
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=['HS256'])
    except jwt.ExpiredSignatureError:
        return None, 'Token has expired'
    except jwt.InvalidTokenError:
        return None, 'Invalid token'

    try:
        user = User.objects.get(id=payload['user_id'])
    except User.DoesNotExist:
        return None, 'User not found'

    return user, None

def jwt_auth_required(view_func):
    def wrapper(request, *args, **kwargs):
        user, error = authenticate_request(request)
        if error:
            return JsonResponse({'error': error}, status=401)
        request.user = user
        return view_func(request, *args, **kwargs)
    return wrapper

def decode_jwt_token(token):
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=['HS256'])
        return payload, None
    except jwt.ExpiredSignatureError:
        return None, 'Token expired'
    except jwt.InvalidTokenError:
        return None, 'Invalid token'

def refresh_tiktok_access_token(account):
    """
    Refresh TikTok access token using refresh token.
    
    Args:
        account: UserTikTokAccounts instance
        
    Returns:
        tuple: (success: bool, new_access_token: str, new_refresh_token: str, error_message: str)
    """
    if not account.refresh_token:
        return False, None, None, "No refresh token available"
    
    try:
        # TikTok OAuth 2.0 token refresh endpoint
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
        
        print(f"🔄 Refreshing TikTok access token for account {account.username} (ID: {account.id})")
        
        response = requests.post(refresh_url, headers=headers, data=data, timeout=30)
        
        if response.status_code == 200:
            token_data = response.json()
            
            # Extract new tokens
            new_access_token = token_data.get('access_token')
            new_refresh_token = token_data.get('refresh_token')
            expires_in = token_data.get('expires_in', 7200)  # Default to 2 hours
            
            if new_access_token and new_refresh_token:
                # Calculate expiry time
                expires_at = timezone.now() + timedelta(seconds=expires_in)
                
                # Update the account with new tokens
                account.access_token = new_access_token
                account.refresh_token = new_refresh_token
                account.expires_at = expires_at
                account.save()
                
                print(f"✅ Successfully refreshed TikTok access token for account {account.username}")
                print(f"📅 Token expires at: {expires_at}")
                
                return True, new_access_token, new_refresh_token, None
            else:
                error_msg = "TikTok API response missing required tokens"
                print(f"❌ {error_msg}")
                return False, None, None, error_msg
                
        else:
            error_msg = f"TikTok token refresh failed: {response.status_code} - {response.text}"
            print(f"❌ {error_msg}")
            
            # Handle specific error cases
            if response.status_code == 400:
                try:
                    error_data = response.json()
                    error_code = error_data.get('error', {}).get('code')
                    if error_code == 'access_token_expired':
                        return False, None, None, "Refresh token is also expired"
                    elif error_code == 'invalid_refresh_token':
                        return False, None, None, "Invalid refresh token"
                except (ValueError, KeyError):
                    pass
            
            return False, None, None, error_msg
            
    except requests.exceptions.RequestException as e:
        error_msg = f"Network error during token refresh: {str(e)}"
        print(f"❌ {error_msg}")
        return False, None, None, error_msg
    except Exception as e:
        error_msg = f"Unexpected error during token refresh: {str(e)}"
        print(f"❌ {error_msg}")
        return False, None, None, error_msg

def is_tiktok_token_expired(account):
    """
    Check if TikTok access token is expired or will expire soon.
    
    Args:
        account: UserTikTokAccounts instance
        
    Returns:
        bool: True if token is expired or will expire within 5 minutes
    """
    if not account.expires_at:
        # If no expiry time is set, assume token might be expired
        return True
    
    # Consider token expired if it expires within 5 minutes
    buffer_time = timedelta(minutes=5)
    return timezone.now() + buffer_time >= account.expires_at

def get_valid_tiktok_access_token(account):
    """
    Get a valid TikTok access token, refreshing if necessary.
    
    Args:
        account: UserTikTokAccounts instance
        
    Returns:
        tuple: (success: bool, access_token: str, error_message: str)
    """
    # Check if token is expired or will expire soon
    if is_tiktok_token_expired(account):
        print(f"🔄 TikTok access token for account {account.username} is expired or expiring soon")
        
        # Try to refresh the token
        success, new_access_token, new_refresh_token, error = refresh_tiktok_access_token(account)
        
        if success:
            return True, new_access_token, None
        else:
            return False, None, error
    
    # Token is still valid
    return True, account.access_token, None

def make_tiktok_api_request_with_retry(account, method, url, headers=None, data=None, json_data=None, max_retries=1):
    """
    Make a TikTok API request with automatic token refresh on 401 errors.
    
    Args:
        account: UserTikTokAccounts instance
        method: HTTP method ('GET', 'POST', 'PUT', etc.)
        url: API endpoint URL
        headers: Request headers (will be updated with access token)
        data: Form data for POST requests
        json_data: JSON data for POST requests
        max_retries: Maximum number of retry attempts (default: 1)
        
    Returns:
        tuple: (success: bool, response: requests.Response, error_message: str)
    """
    from .models import UserTikTokAccounts
    
    # Ensure we have a valid access token
    success, access_token, error = get_valid_tiktok_access_token(account)
    if not success:
        return False, None, f"Failed to get valid access token: {error}"
    
    # Prepare headers with access token
    if headers is None:
        headers = {}
    
    headers["Authorization"] = f"Bearer {access_token}"
    
    # Make the API request
    for attempt in range(max_retries + 1):
        try:
            print(f"🔄 Making TikTok API request (attempt {attempt + 1}/{max_retries + 1})")
            print(f"📡 {method} {url}")
            
            if method.upper() == 'GET':
                response = requests.get(url, headers=headers, timeout=30)
            elif method.upper() == 'POST':
                if json_data:
                    response = requests.post(url, headers=headers, json=json_data, timeout=30)
                else:
                    response = requests.post(url, headers=headers, data=data, timeout=30)
            elif method.upper() == 'PUT':
                response = requests.put(url, headers=headers, data=data, timeout=30)
            else:
                return False, None, f"Unsupported HTTP method: {method}"
            
            # Check if we got a 401 Unauthorized error
            if response.status_code == 401:
                print(f"❌ TikTok API returned 401 Unauthorized (attempt {attempt + 1})")
                
                if attempt < max_retries:
                    print("🔄 Attempting to refresh access token and retry...")
                    
                    # Try to refresh the token
                    refresh_success, new_access_token, new_refresh_token, refresh_error = refresh_tiktok_access_token(account)
                    
                    if refresh_success:
                        # Update headers with new access token
                        headers["Authorization"] = f"Bearer {new_access_token}"
                        print("✅ Token refreshed successfully, retrying request...")
                        continue  # Retry the request
                    else:
                        print(f"❌ Failed to refresh token: {refresh_error}")
                        return False, response, f"Token refresh failed: {refresh_error}"
                else:
                    # Max retries reached
                    return False, response, "Max retries reached after 401 error"
            
            # For any other status code, return the response
            return True, response, None
            
        except requests.exceptions.RequestException as e:
            error_msg = f"Network error during TikTok API request: {str(e)}"
            print(f"❌ {error_msg}")
            
            if attempt < max_retries:
                print(f"🔄 Retrying request (attempt {attempt + 2})...")
                continue
            else:
                return False, None, error_msg
    
    return False, None, "Max retries exceeded"
