# myapp/urls.py

from django.urls import path
from . import views
from .views import CreateUserView, CancelSubscriptionView
from django.conf.urls.static import static
from django.conf import settings

urlpatterns = [
    path("get-all-plans/", views.get_all_plans, name="get-all-plans"),
    path("upgrade-subscription/", views.upgrade_subscription, name="upgrade-subscription"),
    path('register/', CreateUserView.as_view(), name='user-register'),
    path("cancel-subscription/", CancelSubscriptionView.as_view(), name="cancel-subscription"),
    path("create-checkout-session/", views.create_checkout_session, name="create_checkout_session"),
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
    path('get-all-avatars/', views.get_all_avatars, name='get-all-avatars'),
    path('get-all-avatars-by-id/', views.get_all_avatars_by_id, name='get-all-avatars-by-id'),
    path('upload-avatars/', views.upload_avatars, name='upload-avatars'),
    path('get-all-demos-by-id/', views.get_all_demos_by_id, name='get-all-demos-by-id'),
    path('upload-demos/', views.upload_demos, name='upload-demos'),
    path('create-video/', views.create_ad_video, name='create-video'),
    path('check-ad-video-status/<str:task_id>/', views.check_video_status, name='check-ad-video-status'),
    path('products/create/', views.create_new_product, name='create_new_product'),
    path('products/user/', views.get_all_user_products, name='get_all_user_products'),
    path('products/delete/<int:product_id>/', views.delete_product, name='delete_product'),
    path('products/hooks/create/', views.create_product_hooks, name='create_product_hooks'),
    path('products/hooks/delete/<int:hook_id>/', views.delete_product_hooks, name='delete_product_hooks'),
    path('products/hooks/', views.get_all_product_hooks, name='get_all_product_hooks'),
    path('products/hooks/edit/', views.edit_hook, name='edit_hook'),
    path('products/edit/', views.edit_product, name='edit_product'),
    path('generate-hooks/', views.generate_hooks, name='generate_hooks'),
    path('get-user-campaigns/', views.get_all_campaigns, name='get_all_campiagns'),
    path('create-campaign/', views.create_campaign, name='create_campaign'),
    path('update-campaign/<int:campaign_id>/', views.update_campaign, name="update_campaign")
]+ static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
