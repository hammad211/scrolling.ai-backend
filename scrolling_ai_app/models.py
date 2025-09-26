from django.db import models
from django.contrib.auth import get_user_model
from django.utils import timezone
from django.contrib.postgres.fields import ArrayField
import uuid 
import json

User = get_user_model()

class Plan(models.Model):
    price_id = models.CharField(max_length=100)
    name = models.CharField(max_length=100)
    currency = models.CharField(max_length=100) 
    interval = models.CharField(max_length=100)
    description = models.CharField(max_length=500)
    amount = models.DecimalField(max_digits=8, decimal_places=2)
    videos = models.IntegerField()
    campaigns = models.IntegerField()
    avatars = models.IntegerField()

    def __str__(self):
        return self.name

class User(models.Model):
#    username = models.CharField(max_length=150, unique=True, null=False)
    first_name = models.CharField(max_length=150, blank=True)
    last_name = models.CharField(max_length=150, blank=True)
    email = models.EmailField(max_length=150, unique=True, null=False)
    token = models.TextField(blank=True, null=True)
    uuid = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)
    stripe_customer_id = models.CharField(max_length=150, blank=True)
    is_active = models.BooleanField(default=True)
    date_joined = models.DateTimeField(default=timezone.now)

    selected_account = models.ForeignKey(
        'UserTikTokAccounts',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='selected_by_user'
    )

    def __str__(self):
        return self.email
    
class Subscription(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    plan = models.ForeignKey(Plan, on_delete=models.CASCADE)
    stripe_customer_id = models.CharField(max_length=100)
    stripe_subscription_id = models.CharField(max_length=100, blank=True, null=True)
    stripe_price_id = models.CharField(max_length=100)
    
    plan_name = models.CharField(max_length=100, blank=True, null=True)
    plan_amount = models.DecimalField(max_digits=8, decimal_places=2 , blank=True, null=True)
    plan_interval = models.CharField(max_length=10, blank=True, null=True) 
    payment_method = models.CharField(max_length=100, blank=True, null=True) 
    videos = models.IntegerField(blank=True, null=True)
    campaigns = models.IntegerField(blank=True, null=True)
    avatars = models.IntegerField(blank=True, null=True)
    
    status = models.CharField(max_length=20, default="incomplete")
    start_date = models.DateTimeField(null=True, blank=True)
    end_date = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.user.email} - {self.plan_name}"
    
def user_directory_path(instance, filename):
    folder = 'images' if instance.file_type == 'image' else 'videos'
    return f"generated/{folder}/{instance.user.id}/{filename}"

class GeneratedMedia(models.Model):
    FILE_TYPE_CHOICES = [
        ('image', 'Image'),
        ('video', 'Video'),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='generated_media')
    file = models.TextField()
    file_type = models.CharField(max_length=10, choices=FILE_TYPE_CHOICES)
    prompt = models.TextField()
    model = models.CharField(max_length=100, blank=True, null=True)
    task_id = models.CharField(max_length=100, blank=True, null=True)
    duration = models.IntegerField(blank=True, null=True)
    style = models.CharField(max_length=100, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    aspect_ratio = models.CharField(max_length=10, blank=True, null=True)
    status = models.CharField(max_length=100, blank=True, null=True)
    video_url = models.TextField(blank=True, null=True)
    image = models.ForeignKey('GeneratedMedia', on_delete=models.SET_NULL, null=True, blank=True, related_name='image_references')

    def __str__(self):
        return f"{self.file_type} for {self.user.email} - {self.created_at.strftime('%Y-%m-%d %H:%M:%S')}"

    @property
    def file_url(self):
        if self.file:
            return self.file.url
        return ""

class GeneratedUGCMedia(models.Model):
    FILE_TYPE_CHOICES = [
        ('image', 'Image'),
        ('video', 'Video'),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='generated_ugc_media')
    file = models.TextField()
    file_type = models.CharField(max_length=10, choices=FILE_TYPE_CHOICES)
    prompt = models.TextField()
    hook = models.TextField()
    model = models.CharField(max_length=100, blank=True, null=True)
    task_id = models.CharField(max_length=100, blank=True, null=True)
    duration = models.IntegerField(blank=True, null=True)
    style = models.CharField(max_length=100, blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    aspect_ratio = models.CharField(max_length=10, blank=True, null=True)
    status = models.CharField(max_length=100, blank=True, null=True)
    video_url = models.TextField(blank=True, null=True)
    temp_id = models.CharField(max_length=100, blank=True, null=True)  # Store temporary ID from frontend
    image = models.ForeignKey('GeneratedUGCMedia', on_delete=models.SET_NULL, null=True, blank=True, related_name='image_ugc_references')

    def __str__(self):
        return f"{self.file_type} for {self.user.email} - {self.created_at.strftime('%Y-%m-%d %H:%M:%S')}"

    @property
    def file_url(self):
        if self.file:
            return self.file.url
        return ""

class DemoVideos(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='demo_videos')
    file = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

class UploadedVideos(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='uploaded_videos')
    file = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Uploaded video for {self.user.email} - {self.created_at.strftime('%Y-%m-%d %H:%M:%S')}"

class Avatars(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='avatars', null=True, blank=True)
    file = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

class DefaultAvatars(models.Model):
    file = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Default Avatar - {self.created_at.strftime('%Y-%m-%d %H:%M:%S')}"

class Products(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='products')
    name = models.CharField(max_length=100, unique=True)
    description = models.CharField(max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)

class ProductHooks(models.Model):
    Products = models.ForeignKey(Products, on_delete=models.CASCADE, related_name='product_hooks')
    text = models.CharField(max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)

class Campaigns(models.Model):
    product = models.ForeignKey(Products, on_delete=models.CASCADE, related_name='product_campaigns', blank=True, null=True)
    name = models.CharField(max_length=100, blank=True, null=True, default="No Account")
    account = models.CharField(max_length=100)
    description = models.TextField()
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='capaign_users')
    status = models.CharField(max_length=100, blank=True, null=True)
    next_video_interval = ArrayField(
        models.CharField(max_length=100), 
        blank=True, 
        null=True
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    last_posted_at = models.DateTimeField(null=True, blank=True, help_text="Timestamp of the last successful post")
    
    # Keep original fields for backward compatibility
    video = models.ForeignKey(GeneratedMedia, on_delete=models.CASCADE, null=True, blank=True, related_name='video_references')
    demo = models.ForeignKey(DemoVideos, on_delete=models.CASCADE, null=True, blank=True, related_name='demo_references')
    uploaded_video = models.ForeignKey(UploadedVideos, on_delete=models.CASCADE, null=True, blank=True, related_name='uploaded_video_references')
    
    # Video arrays for random selection
    ugc_videos = models.ManyToManyField(GeneratedMedia, blank=True, related_name='ugc_campaigns')
    demo_videos = models.ManyToManyField(DemoVideos, blank=True, related_name='demo_campaigns')
    uploaded_videos = models.ManyToManyField(UploadedVideos, blank=True, related_name='uploaded_campaigns')
    default_avatars = models.ManyToManyField(DefaultAvatars, blank=True, related_name='default_avatar_campaigns')
    
    # Sound arrays for random selection
    tiktok_sounds = models.ManyToManyField('TikTokSound', blank=True, related_name='sound_campaigns')
    user_audios = models.ManyToManyField('UserAudio', blank=True, related_name='audio_campaigns')
    
    # Array to store generated video IDs for each scheduled post
    generated_video_ids = ArrayField(
        models.CharField(max_length=100), 
        blank=True, 
        null=True,
        default=list
    )
    
    # Array to store campaign-specific hooks
    hooks = ArrayField(
        models.CharField(max_length=500), 
        blank=True, 
        null=True,
        default=list
    )
    
    # Flag to indicate if campaign needs fresh video generation
    needs_fresh_video = models.BooleanField(default=True, help_text="Indicates if campaign needs fresh video generation for next post")
    
    # api type direct or draft
    api_type = models.BooleanField(default=True, help_text="Indicates if campaign post tiktok immediately or in draft")

    task_id = models.CharField(max_length=100, blank=True, null=True)
    file = models.TextField()
    selected_tiktok_account = models.ForeignKey(
        'UserTikTokAccounts',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='selected_for_campaigns'
    )
    
    def set_intervals(self, intervals):
        self.next_video_interval = json.dumps(intervals)

    def get_intervals(self):
        return json.loads(self.next_video_interval or "[]")
    
class UserTikTokAccounts(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='user_accounts', null=True, blank=True)
    account = models.CharField(max_length=100, null=True, blank=True)
    access_token = models.TextField(null=True, blank=True)
    refresh_token = models.TextField( null=True, blank=True)
    username = models.TextField( null=True, blank=True)
    avatar_url = models.TextField( null=True, blank=True)
    expires_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

class TikTokUploadHistory(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    video_id = models.CharField(max_length=255, null=True, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)


class TikTokSound(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='sounds')
    name = models.CharField(max_length=255, help_text="Name of the sound")
    audio_file = models.TextField(help_text="Path to the audio file in storage")
    image = models.TextField(help_text="Path to the sound image in storage")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.name} - {self.user.email}"

    class Meta:
        ordering = ['-created_at']


class UserAudio(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='user_audios')
    name = models.CharField(max_length=255, help_text="Name of the audio file")
    audio_file = models.TextField(help_text="Path to the audio file in storage")
    file_size = models.BigIntegerField(help_text="Size of the audio file in bytes", null=True, blank=True)
    duration = models.FloatField(help_text="Duration of the audio in seconds", null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.name} - {self.user.email}"

    class Meta:
        ordering = ['-created_at']


# class UserMediaMapping(models.Model):
#     user =  models.ForeignKey(User, on_delete=models.CASCADE, related_name='user_references')
#     image = models.ForeignKey('GeneratedMedia', on_delete=models.SET_NULL, null=True, blank=True, related_name='image_references')
#     video = models.ForeignKey('GeneratedMedia', on_delete=models.SET_NULL, null=True, blank=True, related_name='video_references')
#     created_at = models.DateTimeField(auto_now_add=True)

#     def __str__(self):
#         return f"User: {self.user.email} | Image ID: {self.image_id} | Video ID: {self.video_id}"

class TikTokRateLimit(models.Model):
    """
    Tracks TikTok API rate limits per account to enable smart scheduling
    """
    account = models.ForeignKey(UserTikTokAccounts, on_delete=models.CASCADE, related_name='rate_limits')
    
    # Rate limit tracking
    api_calls_last_minute = models.IntegerField(default=0, help_text="API calls made in the last minute")
    posts_today = models.IntegerField(default=0, help_text="Posts made today")
    
    # Timestamps for tracking
    last_api_call = models.DateTimeField(null=True, blank=True, help_text="Timestamp of last API call")
    last_post_time = models.DateTimeField(null=True, blank=True, help_text="Timestamp of last post")
    rate_limit_hit_at = models.DateTimeField(null=True, blank=True, help_text="When rate limit was last hit")
    
    # Rate limit status
    is_rate_limited = models.BooleanField(default=False, help_text="Whether account is currently rate limited")
    rate_limit_reset_time = models.DateTimeField(null=True, blank=True, help_text="When rate limit will reset")
    
    # Smart scheduling
    next_available_post_time = models.DateTimeField(null=True, blank=True, help_text="Next time a post can be made")
    cooldown_until = models.DateTimeField(null=True, blank=True, help_text="Cooldown period until next API call")
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        unique_together = ['account']
        ordering = ['-updated_at']
    
    def __str__(self):
        return f"Rate Limit - {self.account.username} ({self.account.user.email})"
    
    def can_make_api_call(self):
        """Check if account can make an API call without hitting rate limit"""
        from django.utils import timezone
        from datetime import timedelta
        
        now = timezone.now()
        
        # Check if currently rate limited
        if self.is_rate_limited and self.rate_limit_reset_time and now < self.rate_limit_reset_time:
            return False
        
        # Check minute-based rate limit (6 calls per minute)
        if self.last_api_call:
            time_since_last_call = now - self.last_api_call
            if time_since_last_call < timedelta(minutes=1) and self.api_calls_last_minute >= 6:
                return False
        
        # Check cooldown period
        if self.cooldown_until and now < self.cooldown_until:
            return False
        
        return True
    
    def can_make_post(self):
        """Check if account can make a post without hitting daily limit"""
        from django.utils import timezone
        from datetime import timedelta
        
        now = timezone.now()
        
        # Check daily post limit (15 posts per day)
        if self.posts_today >= 15:
            # Reset counter if it's a new day
            if self.last_post_time and self.last_post_time.date() < now.date():
                self.posts_today = 0
                self.save()
            else:
                return False
        
        # Check if next available post time has passed
        if self.next_available_post_time and now < self.next_available_post_time:
            return False
        
        return True
    
    def record_api_call(self):
        """Record an API call and update rate limit tracking"""
        from django.utils import timezone
        from datetime import timedelta
        
        now = timezone.now()
        
        # Reset minute counter if more than 1 minute has passed
        if self.last_api_call and (now - self.last_api_call) > timedelta(minutes=1):
            self.api_calls_last_minute = 0
        
        # Increment API call counter
        self.api_calls_last_minute += 1
        self.last_api_call = now
        
        # Set cooldown if approaching rate limit
        if self.api_calls_last_minute >= 5:  # Warning threshold
            self.cooldown_until = now + timedelta(minutes=1)
        
        self.save()
    
    def record_post(self):
        """Record a successful post and update daily tracking"""
        from django.utils import timezone
        from datetime import timedelta
        
        now = timezone.now()
        
        # Reset daily counter if it's a new day
        if self.last_post_time and self.last_post_time.date() < now.date():
            self.posts_today = 0
        
        # Increment post counter
        self.posts_today += 1
        self.last_post_time = now
        
        # Set next available post time (minimum 1 minute between posts)
        self.next_available_post_time = now + timedelta(minutes=1)
        
        self.save()
    
    def mark_rate_limited(self, reset_minutes=60):
        """Mark account as rate limited"""
        from django.utils import timezone
        from datetime import timedelta
        
        now = timezone.now()
        self.is_rate_limited = True
        self.rate_limit_hit_at = now
        self.rate_limit_reset_time = now + timedelta(minutes=reset_minutes)
        self.cooldown_until = self.rate_limit_reset_time
        self.save()
    
    def reset_rate_limit(self):
        """Reset rate limit status"""
        self.is_rate_limited = False
        self.rate_limit_hit_at = None
        self.rate_limit_reset_time = None
        self.cooldown_until = None
        self.save()