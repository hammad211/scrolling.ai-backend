# myapp/urls.py

from django.urls import path
from . import views
from .views import CreateUserView, CancelSubscriptionView
from django.conf.urls.static import static
from django.conf import settings

urlpatterns = [
    path("api/get-all-plans/", views.get_all_plans, name="get-all-plans"),
    path("api/upgrade-subscription/", views.upgrade_subscription, name="upgrade-subscription"),
    path('api/register/', CreateUserView.as_view(), name='user-register'),
    path("api/cancel-subscription/", CancelSubscriptionView.as_view(), name="cancel-subscription"),
    path("api/create-checkout-session/", views.create_checkout_session, name="create_checkout_session"),
    path('api/stripe-webhook/', views.stripe_webhook, name='stripe-webhook'),
    path('api/get-subscriptions-by-email/', views.get_subscriptions_by_email, name='get user plan'),
    path('api/generate-image/', views.generate_image, name='generate-image'),
    path('api/generate-video/', views.generate_video, name='generate-video'),
    path('api/generate-video-from-image/', views.generate_video_from_image, name='generate-video-from-image'),
    path('api/get-all-images/', views.get_all_images, name='get-all-images'),
    path('api/get-all-videos/', views.get_all_videos, name='get-all-videos'),
    path('api/get-video-from-id/', views.get_video_from_id, name='get-video-from-id'),
    path('api/upload-files/', views.upload_files, name='upload files'),
    path("api/gallery/delete/<int:media_id>/", views.delete_image_from_gallery, name="delete_image_from_gallery"),
    path("api/get-videos-by-image/", views.get_user_videos, name="get_video_by_image"),
    path('api/get-all-avatars/', views.get_all_avatars, name='get-all-avatars'),
    path('api/get-all-avatars-by-id/', views.get_all_avatars_by_id, name='get-all-avatars-by-id'),
    path('api/upload-avatars/', views.upload_avatars, name='upload-avatars'),
    path('api/get-all-demos-by-id/', views.get_all_demos_by_id, name='get-all-demos-by-id'),
    path('api/upload-demos/', views.upload_demos, name='upload-demos'),
    path('api/create-video/', views.create_ad_video, name='create-video'),
    path('api/check-ad-video-status/<str:task_id>/', views.check_video_status, name='check-ad-video-status'),
    path('api/check-campaign-video-status/<str:task_id>/', views.check_campaign_video_status, name='check-campaign-video-status'),
    path('api/products/create/', views.create_new_product, name='create_new_product'),
    path('api/products/user/', views.get_all_user_products, name='get_all_user_products'),
    path('api/products/delete/<int:product_id>/', views.delete_product, name='delete_product'),
    path('api/products/hooks/create/', views.create_product_hooks, name='create_product_hooks'),
    path('api/products/hooks/delete/<int:hook_id>/', views.delete_product_hooks, name='delete_product_hooks'),
    path('api/products/hooks/', views.get_all_product_hooks, name='get_all_product_hooks'),
    path('api/products/hooks/edit/', views.edit_hook, name='edit_hook'),
    path('api/products/edit/', views.edit_product, name='edit_product'),
    path('api/generate-hooks/', views.generate_hooks, name='generate_hooks'),
    path('api/get-user-campaigns/', views.get_all_campaigns, name='get_all_campiagns'),
    path('api/get-campaign-by-id/<int:campaign_id>/', views.get_campaign_by_id, name='get_campaign_by_id'),
    path('api/create-campaign/', views.create_campaign, name='create_campaign'),
    path('api/update-campaign/<int:campaign_id>/', views.update_campaign, name="update_campaign"),
    path('api/delete-campaign/<int:campaign_id>/', views.delete_campaign, name='delete_campaign'),
    path('api/post-video/', views.post_video, name='post_video'),
    path('api/get-all-ugc/', views.get_all_ugc, name='get-all-ugc'),
    path('api/add-account/', views.add_accounts, name='add_accounts'),
    path('api/get-all-accounts/', views.get_all_accounts, name='get_all_accounts'),
    path('api/update-selected-account/', views.update_selected_account, name='update_selected_account'),
]+ static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
