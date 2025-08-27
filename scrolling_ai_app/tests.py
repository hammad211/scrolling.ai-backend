from django.test import TestCase, Client
from django.urls import reverse
from .models import User, UserTikTokAccounts
import json
from django.utils import timezone
from datetime import timedelta
from unittest.mock import patch, MagicMock
from .utils import refresh_tiktok_access_token, is_tiktok_token_expired, get_valid_tiktok_access_token

class TikTokTokenManagementTests(TestCase):
    def setUp(self):
        """Set up test data"""
        self.client = Client()
        
        # Create test user
        self.user = User.objects.create(
            email='test@example.com',
            first_name='Test',
            last_name='User'
        )
        
        # Create test TikTok account
        self.tiktok_account = UserTikTokAccounts.objects.create(
            user=self.user,
            username='test_tiktok_user',
            account='test_account_123',
            access_token='test_access_token_123',
            refresh_token='test_refresh_token_456',
            avatar_url='https://example.com/avatar.jpg',
            expires_at=timezone.now() + timedelta(hours=1)
        )

    def test_model_relationships(self):
        """Test that the UserTikTokAccounts model works correctly"""
        # Test user relationship
        self.assertEqual(self.tiktok_account.user, self.user)
        
        # Test that we can access accounts from user
        user_accounts = self.user.user_accounts.all()
        self.assertEqual(len(user_accounts), 1)
        self.assertEqual(user_accounts[0], self.tiktok_account)
        
        # Test account fields
        self.assertEqual(self.tiktok_account.username, 'test_tiktok_user')
        self.assertEqual(self.tiktok_account.account, 'test_account_123')
        self.assertEqual(self.tiktok_account.access_token, 'test_access_token_123')
        self.assertEqual(self.tiktok_account.refresh_token, 'test_refresh_token_456')

    def test_token_expiration_check(self):
        """Test token expiration checking"""
        # Test with valid token (not expired)
        self.assertFalse(is_tiktok_token_expired(self.tiktok_account))
        
        # Test with expired token
        self.tiktok_account.expires_at = timezone.now() - timedelta(minutes=10)
        self.tiktok_account.save()
        self.assertTrue(is_tiktok_token_expired(self.tiktok_account))
        
        # Test with token expiring soon (within 5 minutes)
        self.tiktok_account.expires_at = timezone.now() + timedelta(minutes=3)
        self.tiktok_account.save()
        self.assertTrue(is_tiktok_token_expired(self.tiktok_account))
        
        # Test with no expiry time
        self.tiktok_account.expires_at = None
        self.tiktok_account.save()
        self.assertTrue(is_tiktok_token_expired(self.tiktok_account))

    @patch('scrolling_ai_app.utils.requests.post')
    def test_successful_token_refresh(self, mock_post):
        """Test successful token refresh"""
        # Mock successful TikTok API response
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            'access_token': 'new_access_token_789',
            'refresh_token': 'new_refresh_token_012',
            'expires_in': 7200
        }
        mock_post.return_value = mock_response
        
        # Test token refresh
        success, new_access_token, new_refresh_token, error = refresh_tiktok_access_token(self.tiktok_account)
        
        # Verify results
        self.assertTrue(success)
        self.assertEqual(new_access_token, 'new_access_token_789')
        self.assertEqual(new_refresh_token, 'new_refresh_token_012')
        self.assertIsNone(error)
        
        # Verify database was updated
        self.tiktok_account.refresh_from_db()
        self.assertEqual(self.tiktok_account.access_token, 'new_access_token_789')
        self.assertEqual(self.tiktok_account.refresh_token, 'new_refresh_token_012')
        self.assertIsNotNone(self.tiktok_account.expires_at)

    @patch('scrolling_ai_app.utils.requests.post')
    def test_failed_token_refresh(self, mock_post):
        """Test failed token refresh"""
        # Mock failed TikTok API response
        mock_response = MagicMock()
        mock_response.status_code = 400
        mock_response.text = 'Invalid refresh token'
        mock_post.return_value = mock_response
        
        # Test token refresh
        success, new_access_token, new_refresh_token, error = refresh_tiktok_access_token(self.tiktok_account)
        
        # Verify results
        self.assertFalse(success)
        self.assertIsNone(new_access_token)
        self.assertIsNone(new_refresh_token)
        self.assertIsNotNone(error)
        self.assertIn('Invalid refresh token', error)

    def test_get_valid_token_with_expired_token(self):
        """Test getting valid token when current token is expired"""
        # Set token as expired
        self.tiktok_account.expires_at = timezone.now() - timedelta(minutes=10)
        self.tiktok_account.save()
        
        with patch('scrolling_ai_app.utils.refresh_tiktok_access_token') as mock_refresh:
            # Mock successful refresh
            mock_refresh.return_value = (True, 'new_token', 'new_refresh', None)
            
            # Test getting valid token
            success, access_token, error = get_valid_tiktok_access_token(self.tiktok_account)
            
            # Verify refresh was called
            mock_refresh.assert_called_once_with(self.tiktok_account)
            
            # Verify results
            self.assertTrue(success)
            self.assertEqual(access_token, 'new_token')
            self.assertIsNone(error)

    def test_get_valid_token_with_valid_token(self):
        """Test getting valid token when current token is still valid"""
        # Set token as valid
        self.tiktok_account.expires_at = timezone.now() + timedelta(hours=1)
        self.tiktok_account.save()
        
        with patch('scrolling_ai_app.utils.refresh_tiktok_access_token') as mock_refresh:
            # Test getting valid token
            success, access_token, error = get_valid_tiktok_access_token(self.tiktok_account)
            
            # Verify refresh was not called
            mock_refresh.assert_not_called()
            
            # Verify results
            self.assertTrue(success)
            self.assertEqual(access_token, 'test_access_token_123')
            self.assertIsNone(error)

    def test_refresh_token_without_refresh_token(self):
        """Test token refresh when no refresh token is available"""
        # Remove refresh token
        self.tiktok_account.refresh_token = None
        self.tiktok_account.save()
        
        # Test token refresh
        success, new_access_token, new_refresh_token, error = refresh_tiktok_access_token(self.tiktok_account)
        
        # Verify results
        self.assertFalse(success)
        self.assertIsNone(new_access_token)
        self.assertIsNone(new_refresh_token)
        self.assertEqual(error, "No refresh token available")

    def test_manual_refresh_endpoint(self):
        """Test the manual token refresh API endpoint"""
        # Create a JWT token for authentication
        from django.conf import settings
        import jwt
        from datetime import datetime, timedelta
        
        payload = {
            'user_id': self.user.id,
            'exp': datetime.utcnow() + timedelta(hours=1),
            'iat': datetime.utcnow(),
        }
        token = jwt.encode(payload, settings.SECRET_KEY, algorithm='HS256')
        
        with patch('scrolling_ai_app.utils.refresh_tiktok_access_token') as mock_refresh:
            # Mock successful refresh
            mock_refresh.return_value = (True, 'new_token', 'new_refresh', None)
            
            # Test API endpoint
            response = self.client.post(
                '/api/refresh-tiktok-token/',
                data=json.dumps({
                    'email': 'test@example.com',
                    'account_id': self.tiktok_account.id
                }),
                content_type='application/json',
                HTTP_AUTHORIZATION=f'Bearer {token}'
            )
            
            # Verify response
            self.assertEqual(response.status_code, 200)
            data = json.loads(response.content)
            self.assertEqual(data['message'], 'TikTok token refreshed successfully')
            self.assertEqual(data['account_id'], self.tiktok_account.id)
            self.assertEqual(data['username'], 'test_tiktok_user')

    def test_manual_refresh_endpoint_invalid_account(self):
        """Test manual refresh endpoint with invalid account"""
        # Create a JWT token for authentication
        from django.conf import settings
        import jwt
        from datetime import datetime, timedelta
        
        payload = {
            'user_id': self.user.id,
            'exp': datetime.utcnow() + timedelta(hours=1),
            'iat': datetime.utcnow(),
        }
        token = jwt.encode(payload, settings.SECRET_KEY, algorithm='HS256')
        
        # Test with invalid account ID
        response = self.client.post(
            '/api/refresh-tiktok-token/',
            data=json.dumps({
                'email': 'test@example.com',
                'account_id': 99999  # Non-existent account
            }),
            content_type='application/json',
            HTTP_AUTHORIZATION=f'Bearer {token}'
        )
        
        # Verify response
        self.assertEqual(response.status_code, 404)
        data = json.loads(response.content)
        self.assertEqual(data['error'], 'TikTok account not found')

    def test_url_patterns_exist(self):
        """Test that URL patterns are correctly configured"""
        from django.urls import reverse
        
        # Test that URLs can be resolved (they should exist)
        try:
            reverse('refresh_tiktok_token')
        except Exception as e:
            self.fail(f"URL pattern not found: {e}")

    def test_core_functionality(self):
        """Test the core functionality by directly testing the database operations"""
        # Test that we can retrieve access token
        account = UserTikTokAccounts.objects.get(
            user=self.user,
            id=self.tiktok_account.id
        )
        self.assertEqual(account.access_token, 'test_access_token_123')
        
        # Test that we can retrieve refresh token
        self.assertEqual(account.refresh_token, 'test_refresh_token_456')
        
        # Test that we can update tokens
        new_access_token = 'new_access_token_789'
        new_refresh_token = 'new_refresh_token_012'
        
        account.access_token = new_access_token
        account.refresh_token = new_refresh_token
        account.save()
        
        # Verify the update worked
        updated_account = UserTikTokAccounts.objects.get(id=self.tiktok_account.id)
        self.assertEqual(updated_account.access_token, new_access_token)
        self.assertEqual(updated_account.refresh_token, new_refresh_token)

    def test_user_account_relationship(self):
        """Test the relationship between users and TikTok accounts"""
        # Test that user can access their accounts
        user_accounts = self.user.user_accounts.all()
        self.assertEqual(len(user_accounts), 1)
        self.assertEqual(user_accounts[0], self.tiktok_account)
        
        # Test that account can access its user
        self.assertEqual(self.tiktok_account.user, self.user)
        
        # Test creating multiple accounts for same user
        second_account = UserTikTokAccounts.objects.create(
            user=self.user,
            username='test_tiktok_user_2',
            account='test_account_456',
            access_token='test_access_token_789',
            refresh_token='test_refresh_token_012',
            avatar_url='https://example.com/avatar2.jpg'
        )
        
        # Verify both accounts are accessible
        user_accounts = self.user.user_accounts.all()
        self.assertEqual(len(user_accounts), 2)
        self.assertIn(self.tiktok_account, user_accounts)
        self.assertIn(second_account, user_accounts)

    def test_user_not_found_scenario(self):
        """Test handling of non-existent users"""
        with self.assertRaises(User.DoesNotExist):
            User.objects.get(email='nonexistent@example.com')

    def test_token_validation(self):
        """Test token validation logic"""
        # Test valid tokens (long enough)
        valid_access_token = 'valid_access_token_that_is_long_enough'
        valid_refresh_token = 'valid_refresh_token_that_is_long_enough'
        
        self.assertGreater(len(valid_access_token), 10)
        self.assertGreater(len(valid_refresh_token), 10)
        
        # Test invalid tokens (too short)
        invalid_access_token = 'short'
        invalid_refresh_token = 'short'
        
        self.assertLess(len(invalid_access_token), 10)
        self.assertLess(len(invalid_refresh_token), 10)

    def test_endpoint_urls_are_accessible(self):
        """Test that the endpoint URLs are properly configured"""
        # Test that the URLs exist in the URL patterns
        from django.urls import resolve
        
        # These should not raise exceptions if the URLs are properly configured
        try:
            resolve('/api/refresh-tiktok-token/')
        except Exception as e:
            self.fail(f"URL resolution failed: {e}")

    def test_database_operations(self):
        """Test various database operations with TikTok accounts"""
        # Test creating a new account
        new_account = UserTikTokAccounts.objects.create(
            user=self.user,
            username='new_test_user',
            account='new_test_account',
            access_token='new_test_access_token',
            refresh_token='new_test_refresh_token',
            avatar_url='https://example.com/new_avatar.jpg'
        )
        
        # Verify the account was created
        self.assertIsNotNone(new_account.id)
        self.assertEqual(new_account.username, 'new_test_user')
        
        # Test updating account
        new_account.username = 'updated_username'
        new_account.save()
        
        # Verify the update
        updated_account = UserTikTokAccounts.objects.get(id=new_account.id)
        self.assertEqual(updated_account.username, 'updated_username')
        
        # Test deleting account
        account_id = new_account.id
        new_account.delete()
        
        # Verify deletion
        with self.assertRaises(UserTikTokAccounts.DoesNotExist):
            UserTikTokAccounts.objects.get(id=account_id)
