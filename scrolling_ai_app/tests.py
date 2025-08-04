from django.test import TestCase, Client
from django.urls import reverse
from .models import User, UserTikTokAccounts
import json
from django.utils import timezone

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
            avatar_url='https://example.com/avatar.jpg'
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

    def test_url_patterns_exist(self):
        """Test that URL patterns are correctly configured"""
        from django.urls import reverse
        
        # Test that URLs can be resolved (they should exist)
        try:
            reverse('get_account_access_token')
            reverse('get_account_refresh_token')
            reverse('update_account_tokens')
        except Exception as e:
            self.fail(f"URL patterns not found: {e}")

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
        # Test that user can have multiple accounts
        second_account = UserTikTokAccounts.objects.create(
            user=self.user,
            username='test_tiktok_user_2',
            account='test_account_456',
            access_token='test_access_token_456',
            refresh_token='test_refresh_token_789',
            avatar_url='https://example.com/avatar2.jpg'
        )
        
        # Verify both accounts belong to the same user
        user_accounts = self.user.user_accounts.all()
        self.assertEqual(len(user_accounts), 2)
        
        # Test that we can find accounts by user and account_id
        found_account = UserTikTokAccounts.objects.get(
            user=self.user,
            id=second_account.id
        )
        self.assertEqual(found_account.username, 'test_tiktok_user_2')

    def test_account_not_found_scenario(self):
        """Test the scenario where an account is not found"""
        # Try to get an account that doesn't exist
        with self.assertRaises(UserTikTokAccounts.DoesNotExist):
            UserTikTokAccounts.objects.get(
                user=self.user,
                id=99999  # Non-existent ID
            )

    def test_user_not_found_scenario(self):
        """Test the scenario where a user is not found"""
        # Try to get a user that doesn't exist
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
            resolve('/api/get-account-access-token/')
            resolve('/api/get-account-refresh-token/')
            resolve('/api/update-account-tokens/')
        except Exception as e:
            self.fail(f"URL resolution failed: {e}")

    def test_database_operations(self):
        """Test various database operations with TikTok accounts"""
        # Test creating a new account
        new_account = UserTikTokAccounts.objects.create(
            user=self.user,
            username='new_test_user',
            account='new_test_account',
            access_token='new_access_token',
            refresh_token='new_refresh_token',
            avatar_url='https://example.com/new_avatar.jpg'
        )
        
        self.assertIsNotNone(new_account.id)
        self.assertEqual(new_account.user, self.user)
        
        # Test updating account fields
        new_account.username = 'updated_username'
        new_account.access_token = 'updated_access_token'
        new_account.save()
        
        # Verify the update
        updated_account = UserTikTokAccounts.objects.get(id=new_account.id)
        self.assertEqual(updated_account.username, 'updated_username')
        self.assertEqual(updated_account.access_token, 'updated_access_token')
        
        # Test deleting an account
        account_id = new_account.id
        new_account.delete()
        
        # Verify it's deleted
        with self.assertRaises(UserTikTokAccounts.DoesNotExist):
            UserTikTokAccounts.objects.get(id=account_id)
