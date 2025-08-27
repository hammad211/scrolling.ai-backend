from django.core.management.base import BaseCommand
from django.contrib.auth import get_user_model
from scrolling_ai_app.models import UserTikTokAccounts
from scrolling_ai_app.utils import refresh_tiktok_access_token, is_tiktok_token_expired
from django.utils import timezone

User = get_user_model()

class Command(BaseCommand):
    help = 'Refresh TikTok access tokens for all users or specific users'

    def add_arguments(self, parser):
        parser.add_argument(
            '--user-email',
            type=str,
            help='Email of specific user to refresh tokens for',
        )
        parser.add_argument(
            '--account-id',
            type=int,
            help='Specific TikTok account ID to refresh',
        )
        parser.add_argument(
            '--force',
            action='store_true',
            help='Force refresh even if token is not expired',
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Show what would be refreshed without actually doing it',
        )

    def handle(self, *args, **options):
        user_email = options.get('user_email')
        account_id = options.get('account_id')
        force = options.get('force')
        dry_run = options.get('dry_run')

        if dry_run:
            self.stdout.write(self.style.WARNING('DRY RUN MODE - No changes will be made'))

        # Get accounts to refresh
        if account_id:
            # Refresh specific account
            try:
                account = UserTikTokAccounts.objects.get(id=account_id)
                accounts = [account]
                self.stdout.write(f"Found account: {account.username} (ID: {account.id})")
            except UserTikTokAccounts.DoesNotExist:
                self.stdout.write(self.style.ERROR(f'Account with ID {account_id} not found'))
                return
        elif user_email:
            # Refresh all accounts for specific user
            try:
                user = User.objects.get(email=user_email)
                accounts = UserTikTokAccounts.objects.filter(user=user)
                self.stdout.write(f"Found {accounts.count()} accounts for user {user_email}")
            except User.DoesNotExist:
                self.stdout.write(self.style.ERROR(f'User with email {user_email} not found'))
                return
        else:
            # Refresh all accounts
            accounts = UserTikTokAccounts.objects.all()
            self.stdout.write(f"Found {accounts.count()} total TikTok accounts")

        if not accounts.exists():
            self.stdout.write(self.style.WARNING('No TikTok accounts found'))
            return

        # Process each account
        success_count = 0
        error_count = 0
        skipped_count = 0

        for account in accounts:
            self.stdout.write(f"\nProcessing account: {account.username} (ID: {account.id})")
            
            # Check if token needs refresh
            if not force and not is_tiktok_token_expired(account):
                self.stdout.write(self.style.WARNING(f"  Token not expired, skipping (use --force to override)"))
                skipped_count += 1
                continue

            if dry_run:
                self.stdout.write(self.style.WARNING(f"  Would refresh token for {account.username}"))
                continue

            # Attempt to refresh token
            try:
                success, new_access_token, new_refresh_token, error = refresh_tiktok_access_token(account)
                
                if success:
                    self.stdout.write(self.style.SUCCESS(f"  ✅ Successfully refreshed token for {account.username}"))
                    success_count += 1
                else:
                    self.stdout.write(self.style.ERROR(f"  ❌ Failed to refresh token for {account.username}: {error}"))
                    error_count += 1
                    
            except Exception as e:
                self.stdout.write(self.style.ERROR(f"  ❌ Exception while refreshing token for {account.username}: {str(e)}"))
                error_count += 1

        # Summary
        self.stdout.write(f"\n{'='*50}")
        self.stdout.write(self.style.SUCCESS(f"SUMMARY:"))
        self.stdout.write(f"  Successfully refreshed: {success_count}")
        self.stdout.write(f"  Failed to refresh: {error_count}")
        self.stdout.write(f"  Skipped (not expired): {skipped_count}")
        self.stdout.write(f"  Total processed: {success_count + error_count + skipped_count}")
        
        if dry_run:
            self.stdout.write(self.style.WARNING("DRY RUN - No actual changes were made")) 