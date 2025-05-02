# myapp/urls.py

from django.urls import path
from . import views
from .views import CreateUserView, CancelSubscriptionView
from rest_framework_simplejwt.views import TokenObtainPairView

urlpatterns = [
    path("get-all-plans/", views.get_all_plans, name="get-all-plans"),
    path("upgrade-subscription/", views.upgrade_subscription, name="upgrade-subscription"),
    path('register/', CreateUserView.as_view(), name='user-register'),
    path("create-checkout-session/", views.create_checkout_session, name="create_checkout_session"),
    path('api/token/', TokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('stripe-webhook/', views.stripe_webhook, name='stripe-webhook'),
    path('get-subscriptions-by-email/', views.get_subscriptions_by_email, name='get user plan'),
    path("cancel-subscription/", CancelSubscriptionView.as_view(), name="cancel-subscription"),
]
