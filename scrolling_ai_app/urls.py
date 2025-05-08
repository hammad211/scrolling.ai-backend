# myapp/urls.py

from django.urls import path
from . import views
from .views import CreateUserView, CancelSubscriptionView
from rest_framework_simplejwt.views import TokenObtainPairView
from django.conf.urls.static import static
from django.conf import settings

urlpatterns = [
    path("get-all-plans/", views.get_all_plans, name="get-all-plans"),
    path("upgrade-subscription/", views.upgrade_subscription, name="upgrade-subscription"),
    path('register/', CreateUserView.as_view(), name='user-register'),
    path("cancel-subscription/", CancelSubscriptionView.as_view(), name="cancel-subscription"),
    path("create-checkout-session/", views.create_checkout_session, name="create_checkout_session"),
    path('api/token/', TokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('stripe-webhook/', views.stripe_webhook, name='stripe-webhook'),
    path('get-subscriptions-by-email/', views.get_subscriptions_by_email, name='get user plan'),
    path('api/generate-image/', views.generate_image, name='generate-image'),
    path('api/generate-video/', views.generate_video, name='generate-video'),
    path('api/generate-video-from-image/', views.generate_video_from_image, name='generate-video-from-image'),
    path('get-all-images/', views.get_all_images, name='get-all-images'),
    path('get-all-videos/', views.get_all_videos, name='get-all-videos'),
    path('get-video-from-id/', views.get_video_from_id, name='get-video-from-id'),
    path('upload-files/', views.upload_files, name='upload files'),
    path("gallery/delete/<int:media_id>/", views.delete_image_from_gallery, name="delete_image_from_gallery"),
    path("get-videos-by-image/", views.get_user_videos, name="get_video_by_image"),
]+ static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
