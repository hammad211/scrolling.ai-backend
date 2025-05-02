from django.db import models
from django.contrib.auth import get_user_model
from django.utils import timezone
import uuid 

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

    def __str__(self):
        return self.username
    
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