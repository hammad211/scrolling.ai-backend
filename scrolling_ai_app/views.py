# users/views.py

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework_simplejwt.tokens import RefreshToken

from django.forms.models import model_to_dict
from django.utils import timezone
from django.http import JsonResponse, HttpResponse
from django.utils.decorators import method_decorator
from django.utils.timezone import make_aware, now
from django.views.decorators.csrf import csrf_exempt
from django.db.models import Count
from django.conf import settings
from .models import User, Subscription, Plan, GeneratedMedia, GeneratedUGCMedia, Avatars, DefaultAvatars, DemoVideos, Products, ProductHooks, Campaigns, UserTikTokAccounts, TikTokUploadHistory, UploadedVideos, TikTokSound, UserAudio
from .helpers.create_video import add_multiline_text_to_video, download_video, encode_video, create_concat_file, concatenate_videos, remove_folders_and_files
from .serializers import UserCreateSerializer
from scrolling_ai_app.utils import jwt_auth_required, make_tiktok_api_request_with_retry
from .scheduler import schedule_post, cleanup_campaign_tasks
from .utils import get_valid_tiktok_access_token

from urllib3.exceptions import SSLError, ProtocolError
from requests.exceptions import SSLError as RequestsSSLError
from datetime import datetime, timedelta
from minio import Minio
from minio.error import S3Error
from tempfile import NamedTemporaryFile
from io import BytesIO
from celery import shared_task
from dotenv import load_dotenv
import json
import requests
import os
import base64
import mimetypes
import jwt
import stripe
import openai
import shutil
import replicate
import pytz
import time
import urllib3
import subprocess
import smtplib
from email.mime.text import MIMEText
from jwt import ExpiredSignatureError, InvalidTokenError
import hashlib
import re
import hmac

load_dotenv()
stripe.api_key = settings.STRIPE_SECRET_KEY
ENDPOINT_HETZNER = os.getenv('ENDPOINT_HETZNER')
ACCESS_KEY_HETZNER = os.getenv('ACCESS_KEY_HETZNER')
SECRET_KEY_HETZNER = os.getenv('SECRET_KEY_HETZNER')
BUCKET_HETZNER = os.getenv('BUCKET_HETZNER')
MAIL = os.getenv('MAIL')
MAIL_PASSWORD = os.getenv('MAIL_PASSWORD')
MAIL_PORT = os.getenv('MAIL_PORT')
FRONTEND_URL = os.getenv('FRONTEND_URL')

minio_client = Minio(
    ENDPOINT_HETZNER,
    access_key=ACCESS_KEY_HETZNER,
    secret_key=SECRET_KEY_HETZNER,
    secure=True
)


def get_audio_duration(file_path):
    """
    Extract audio duration using ffprobe
    Returns duration in seconds as float
    """
    try:
        # Use ffprobe to get duration
        cmd = [
            'ffprobe',
            '-v', 'quiet',
            '-show_entries', 'format=duration',
            '-of', 'csv=p=0',
            file_path
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)

        if result.returncode == 0 and result.stdout.strip():
            duration = float(result.stdout.strip())
            return duration
        else:
            print(f"ffprobe error: {result.stderr}")
            return None
    except subprocess.TimeoutExpired:
        print("ffprobe timeout")
        return None
    except Exception as e:
        print(f"Error getting audio duration: {str(e)}")
        return None

def create_robust_minio_client():
    """
    Create a MinIO client with robust SSL configuration to handle connection issues
    """
    # Disable SSL warnings for better logging
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

    client = Minio(
        ENDPOINT_HETZNER,
        access_key=ACCESS_KEY_HETZNER,
        secret_key=SECRET_KEY_HETZNER,
        secure=True,
        http_client=urllib3.PoolManager(
            timeout=urllib3.Timeout.DEFAULT_TIMEOUT,
            retries=urllib3.Retry(
                total=3,
                backoff_factor=0.3,
                status_forcelist=[500, 502, 503, 504]
            )
        )
    )
    return client

def upload_to_minio_with_retry(client, bucket_name, object_name, file_path, content_type="video/mp4", max_retries=3, base_delay=2):
    """
    Upload file to MinIO with robust retry mechanism for SSL errors
    """
    for attempt in range(max_retries + 1):
        try:
            print(f"Uploading to MinIO (attempt {attempt + 1}/{max_retries + 1}): {object_name}")

            client.fput_object(
                bucket_name=bucket_name,
                object_name=object_name,
                file_path=file_path,
                content_type=content_type
            )

            # Validate upload by checking if file exists in MinIO
            try:
                client.stat_object(bucket_name, object_name)
                print(f"✅ Upload successful: {object_name}")
                return True
            except Exception as validation_error:
                print(f"❌ Upload validation failed: {str(validation_error)}")
                if attempt == max_retries:
                    raise validation_error
                continue

        except (S3Error, SSLError, ProtocolError, RequestsSSLError) as e:
            error_msg = f"SSL/Connection error during upload (attempt {attempt + 1}/{max_retries + 1}): {str(e)}"
            print(f"⚠️ {error_msg}")

            if attempt == max_retries:
                print(f"❌ Max retries reached. Upload failed permanently: {object_name}")
                raise Exception(f"Upload failed after {max_retries + 1} attempts: {str(e)}")

            # Exponential backoff with jitter
            delay = base_delay * (2 ** attempt) + (time.time() % 1)
            print(f"⏳ Retrying in {delay:.2f} seconds...")
            time.sleep(delay)

        except Exception as e:
            error_msg = f"Unexpected error during upload (attempt {attempt + 1}/{max_retries + 1}): {str(e)}"
            print(f"❌ {error_msg}")

            if attempt == max_retries:
                print(f"❌ Max retries reached. Upload failed permanently: {object_name}")
                raise Exception(f"Upload failed after {max_retries + 1} attempts: {str(e)}")

            # For non-SSL errors, use shorter delay
            delay = base_delay * (1.5 ** attempt)
            print(f"⏳ Retrying in {delay:.2f} seconds...")
            time.sleep(delay)

    return False

class CreateUserView(APIView):
    def post(self, request):
        email = request.data.get("email")
        if not email:
            return Response({"error": "Email is required."}, status=status.HTTP_400_BAD_REQUEST)

        user = User.objects.filter(email=email).first()

        if user:
            refresh = RefreshToken.for_user(user)
            serializer = UserCreateSerializer(user)
            payload = {
                'user_id': user.id,
                'exp': datetime.utcnow() + timedelta(hours=1),
                'iat': datetime.utcnow(),
            }
            token = jwt.encode(payload, settings.SECRET_KEY, algorithm='HS256')
            return Response({
                'user': serializer.data,
                'refresh': str(refresh),
                'access': str(token),
            }, status=status.HTTP_200_OK)

        serializer = UserCreateSerializer(data=request.data)
        if serializer.is_valid():
            user = serializer.save()
            refresh = RefreshToken.for_user(user)
            payload = {
                'user_id': user.id,
                'exp': datetime.utcnow() + timedelta(days=1),
                'iat': datetime.utcnow(),
            }
            token = jwt.encode(payload, settings.SECRET_KEY, algorithm='HS256')
            return Response({
                'user': serializer.data,
                'refresh': str(refresh),
                'access': str(token),
            }, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

@csrf_exempt
@jwt_auth_required
def get_all_plans(request):
    try:
        # Get all active products first
        products = stripe.Product.list(active=True)

        plans = []
        for product in products['data']:
            # Get the active price for each product
            prices = stripe.Price.list(product=product.id, active=True, limit=1)
            if prices['data']:
                price = prices['data'][0]
                plans.append({
                    "id": price.id,
                    "currency": price.currency,
                    "interval": price.recurring['interval'] if 'recurring' in price else None,
                    "amount": price.unit_amount / 100,
                    "product_name": product.name,
                    "product_description": product.description,
                })

        # Sort plans by amount to ensure consistent order
        plans.sort(key=lambda x: x['amount'], reverse=True)

        return JsonResponse({"plans": plans})

    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)

@csrf_exempt
@jwt_auth_required
def create_checkout_session(request):
    if request.method == "POST":
        data = json.loads(request.body)
        email = data.get("email")
        price_id = data.get("price_id")

        try:
            user = User.objects.get(email=email)
        except User.DoesNotExist:
            return JsonResponse({"error": "User not found"}, status=404)

        try:
            plan = Plan.objects.get(price_id=price_id)
        except Plan.DoesNotExist:
            return JsonResponse({"error": "Plan not found"}, status=404)

        customer = stripe.Customer.create(email=email)
        user.stripe_customer_id = customer.id
        user.save(update_fields=["stripe_customer_id"])

        session = stripe.checkout.Session.create(
            payment_method_types=["card"],
            customer=customer.id,
            line_items=[{
                "price": price_id,
                "quantity": 1,
            }],
            mode="subscription",
            subscription_data={
                "metadata": {
                    "user_id": str(user.stripe_customer_id)
                }
            },
            # success_url="http://localhost:3000/dashboard",
            # cancel_url="http://localhost:3000/cancel",
            success_url="https://scrolling.ai/dashboard",
            cancel_url="https://scrolling.ai/cancel",
        )

        return JsonResponse({"sessionUrl": session.url})


@csrf_exempt
#@jwt_auth_required
def stripe_webhook(request):
    payload = request.body
    sig_header = request.META.get("HTTP_STRIPE_SIGNATURE")
    endpoint_secret = settings.STRIPE_WEBHOOK_SECRET

    try:
        event = stripe.Webhook.construct_event(payload, sig_header, endpoint_secret)
    except ValueError:
        return HttpResponse(status=400)
    except stripe.error.SignatureVerificationError:
        return HttpResponse(status=400)

    if event['type'] == 'checkout.session.completed':
        session = event['data']['object']

        customer_id = session.get("customer")
        subscription_id = session.get("subscription")

        subscription = stripe.Subscription.retrieve(subscription_id)
        default_payment_method = subscription.get('default_payment_method')
        try:
            stripe_subscription = stripe.Subscription.retrieve(subscription_id)
            interval = stripe_subscription['items']['data'][0]['plan']['interval']
            price_id = stripe_subscription['items']['data'][0]['plan']['id']
            amount = stripe_subscription['items']['data'][0]['price']['unit_amount'] / 100
            start_ts = stripe_subscription['items']['data'][0]['current_period_start']
            end_ts = stripe_subscription['items']['data'][0]['current_period_end']

            start_date = make_aware(datetime.fromtimestamp(start_ts))
            end_date = make_aware(datetime.fromtimestamp(end_ts))

            customer_id = session.get('customer')
            user = User.objects.get(stripe_customer_id=customer_id)
            plan = Plan.objects.get(price_id=price_id)

            # Check if the subscription already exists for the same user and plan
            existing_subscription = Subscription.objects.filter(
                user=user,
                plan=plan
            ).first()

            if existing_subscription:
                # Update the existing subscription if found
                existing_subscription.stripe_subscription_id = subscription_id
                existing_subscription.stripe_price_id = price_id
                existing_subscription.plan_name = plan.name
                existing_subscription.avatars = plan.avatars
                existing_subscription.videos = plan.videos
                existing_subscription.campaigns = plan.campaigns
                existing_subscription.plan_amount = amount
                existing_subscription.status = stripe_subscription['status']
                existing_subscription.plan_interval = interval
                existing_subscription.payment_method = default_payment_method
                existing_subscription.start_date = start_date
                existing_subscription.end_date = end_date
                existing_subscription.save()

                print("Updated existing subscription record:", existing_subscription)
            else:
                subscription_record = Subscription.objects.create(
                    user=user,
                    plan=plan,
                    stripe_price_id=price_id,
                    plan_name=plan.name,
                    plan_amount=amount,
                    stripe_customer_id=customer_id,
                    stripe_subscription_id=subscription_id,
                    status=stripe_subscription['status'],
                    payment_method = default_payment_method,
                    plan_interval=interval,
                    avatars = plan.avatars,
                    videos = plan.videos,
                    campaigns = plan.campaigns,
                    start_date = start_date,
                    end_date = end_date
                )

                print("Created new subscription record:", subscription_record)

        except (User.DoesNotExist, stripe.error.StripeError, KeyError) as e:
            print(f"Error processing checkout.session.completed: {e}")
            return HttpResponse(status=400)

    if event["type"] == "customer.subscription.updated":
        session = event['data']['object']
        customer_id = session.get("customer")
        subscription_id = session.get("id")
        stripe_subscription = stripe.Subscription.retrieve(subscription_id)
        price_id = stripe_subscription['items']['data'][0]['plan']['id']
        end_ts = stripe_subscription['items']['data'][0]['current_period_end']
        end_date = make_aware(datetime.fromtimestamp(end_ts))
        start_date = now()

        try:
            try:
                subscription = Subscription.objects.get(stripe_subscription_id=subscription_id)
            except Subscription.DoesNotExist:
                return JsonResponse({"error": "Subscription not found"}, status=404)

            try:
                plan = Plan.objects.get(price_id=price_id)
            except Plan.DoesNotExist:
                return JsonResponse({"error": "Plan not found"}, status=404)

            subscription.stripe_price_id = plan.price_id
            subscription.plan_name = plan.name
            subscription.plan_amount = plan.amount
            subscription.status = stripe_subscription['status']
            subscription.plan_interval = plan.interval
            subscription.avatars = plan.avatars
            subscription.videos = plan.videos
            subscription.campaigns = plan.campaigns
            subscription.start_date = start_date
            subscription.end_date = end_date
            subscription.save()
            print("Updated Subscription!")

        except Subscription.DoesNotExist:
            return JsonResponse({"error": "Subscription not found"}, status=404)


    return HttpResponse(status=200)

@csrf_exempt
@jwt_auth_required
def get_subscriptions_by_email(request):
    if request.method != "POST":
        return JsonResponse({"error": "Invalid request method"}, status=405)

    try:
        data = json.loads(request.body)
        email = data.get("email")

        if not email:
            return JsonResponse({"error": "Missing email"}, status=400)

        try:
            user = User.objects.get(email=email)
        except User.DoesNotExist:
            return JsonResponse({"error": "User not found"}, status=404)

        if not user.stripe_customer_id:
            return JsonResponse({"error": "Stripe customer ID not found for user"}, status=400)
        try:
            subscription_of_user = Subscription.objects.get(stripe_customer_id=user.stripe_customer_id)
        except Subscription.DoesNotExist:
            return JsonResponse({"error": f"No Subscription found for user with email {user.email}"}, status=404)

        data = model_to_dict(subscription_of_user)
        return JsonResponse({"user_plan": data}, status=200)

    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)

@csrf_exempt
@jwt_auth_required
def upgrade_subscription(request):
    try:
        data = json.loads(request.body)
        email = data.get("email")
        new_price_id = data.get("price_id")

        if not email or not new_price_id:
            return JsonResponse({"error": "Missing email or price_id"}, status=400)

        try:
            user = User.objects.get(email=email)
        except User.DoesNotExist:
            return JsonResponse({"error": "User not found"}, status=404)

        try:
            subscription = Subscription.objects.get(stripe_customer_id = user.stripe_customer_id)
        except Subscription.DoesNotExist:
            return JsonResponse({"error": "Subscription not found"}, status=404)

        subscription_id = subscription.stripe_subscription_id
        stripe_subscription = stripe.Subscription.retrieve(subscription_id)

        old_item_id = stripe_subscription["items"]["data"][0]["id"]
        try:
            plan = Plan.objects.get(price_id=new_price_id)
        except Plan.DoesNotExist:
            return JsonResponse({"error": "Plan not found"}, status=404)
        plan_name = plan.name
        plan_amount = plan.amount
        plan_interval = plan.interval
        status = 'active'
        start_date = datetime.now()
        end_date = start_date + timedelta(days=30)
        plan_id = plan.id
        stripe_subscription_id = subscription_id
        stripe_price_id = new_price_id
        avatars = plan.avatars
        videos = plan.videos
        campaigns = plan.campaigns

        updated_subscription = stripe.Subscription.modify(
            subscription_id,
            items=[{
                "id": old_item_id,
                "price": new_price_id,
            }],
            proration_behavior='none'  # or 'create_prorations' if immediate billing
        )
        subscription.plan_name = plan_name
        subscription.plan_amount = plan_amount
        subscription.plan_interval = plan_interval
        subscription.status = status
        subscription.start_date = start_date
        subscription.end_date = end_date
        subscription.plan_id = plan_id
        subscription.stripe_subscription_id = stripe_subscription_id
        subscription.stripe_price_id = stripe_price_id
        subscription.avatars = avatars
        subscription.videos = videos
        subscription.campaigns = campaigns
        subscription.save()
        return JsonResponse({"message": "Subscription updated successfully"})

    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)

@method_decorator(jwt_auth_required, name='dispatch')
class CancelSubscriptionView(APIView):
    def post(self, request, *args, **kwargs):
        data = json.loads(request.body)
        email = data.get("email")

        try:
            user = User.objects.get(email=email)
        except User.DoesNotExist:
            return JsonResponse({"error": "User not found"}, status=404)

        if not email:
            return Response({"error": "User ID is required"}, status=status.HTTP_400_BAD_REQUEST)

        try:
            subscription = Subscription.objects.get(user_id=user.id)
            if not subscription or not subscription.stripe_subscription_id:
                return Response({"error": "No active subscription found for user."}, status=status.HTTP_404_NOT_FOUND)

            canceled = stripe.Subscription.delete(subscription.stripe_subscription_id)

            subscription.status = 'canceled'
            subscription.save()
            subscription.delete()

            return Response({"message": "Subscription cancelled", "subscription": canceled})

        except stripe.error.StripeError as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)

        except Subscription.DoesNotExist:
            return Response({"error": "Subscription record not found."}, status=status.HTTP_404_NOT_FOUND)

@csrf_exempt
@jwt_auth_required
def generate_image(request):
    if request.method != 'POST':
        return JsonResponse({"error": "Only POST method allowed"}, status=405)

    data = json.loads(request.body)
    prompt = data.get('prompt', 'American girl on miami beach.')
    # style = data.get('style', 'realistic')
    # aspect_ratio = data.get('aspect_ratio', '1:1')
    email = data.get("email")

    API_TOKEN = os.getenv("REPLICATE_API_KEY")
    url = "https://api.vyro.ai/v2/image/generations"

    files = {
        "prompt": prompt,
        "aspect_ratio": "9:16"
    }

    client = replicate.Client(api_token=API_TOKEN)

    try:
        user = User.objects.get(email=email)
    except User.DoesNotExist:
        return JsonResponse({"error": "User not found"}, status=404)

    try:
        subscription = Subscription.objects.get(user_id=user.id)
        subscription_video_count = subscription.avatars
        if subscription_video_count == 0:
            return JsonResponse({"error": "Avatars limit exceeded, please upgrade subscription!"}, status=400)
    except Subscription.DoesNotExist:
        return JsonResponse({"error": "Subscription not found"}, status=404)

    output_url = client.run(
        "black-forest-labs/flux-1.1-pro",
        input=files
    )
    if isinstance(output_url, list):
        image_url = output_url[0]
    else:
        image_url = output_url

    response = requests.get(image_url)
    if response.status_code == 200:
        image_bytes = response.content
        file_name = f"{datetime.now().strftime('%Y-%m-%d_%H%M%S.%f')}.jpg"
        object_path = f"images/{user.id}/{file_name}"

        found = minio_client.bucket_exists(BUCKET_HETZNER)
        if not found:
            minio_client.make_bucket(BUCKET_HETZNER)

        minio_client.put_object(
            BUCKET_HETZNER,
            object_path,
            data=BytesIO(image_bytes),
            length=len(image_bytes),
            content_type='image/jpeg'
        )

        media = GeneratedMedia.objects.create(
            user=user,
            file_type='image',
            file=object_path,
            prompt=prompt,
            style="",
            aspect_ratio="",
        )
        subscription.avatars -= 1
        subscription.save()
        presigned_url = minio_client.presigned_get_object(BUCKET_HETZNER, object_path)

        return JsonResponse({
            "message": "Image generated and uploaded",
            "image_url": presigned_url
        })

    return JsonResponse({
        "error": "Failed to generate image",
        "details": response.text
    }, status=response.status_code)

@csrf_exempt
@jwt_auth_required
def generate_video(request):
    if request.method == 'POST':
        data = json.loads(request.body)
        prompt = data.get('prompt', 'A laptop for marketing ad')
        style = data.get('style', 'realistic')
        email = data.get("email")

        API_TOKEN = os.getenv("API_KEY_IMAGINEART")
        url = "https://api.vyro.ai/v2/video/text-to-video"

        files = {
            "prompt": (None, prompt),
            "style": (None, style),
        }

        headers = {
            "Authorization": f"Bearer {API_TOKEN}"
        }
        try:
            user = User.objects.get(email=email)
        except User.DoesNotExist:
            return JsonResponse({"error": "User not found"}, status=404)
        response = requests.post(url, headers=headers, files=files)

        if response.status_code == 200:
            video_path = f"media/generated/videos/{user.id}/output_video.mp4"  # Save inside a media directory
            os.makedirs(os.path.dirname(video_path), exist_ok=True)

            with open(video_path, "wb") as f:
                f.write(response.content)

            return JsonResponse({
                "message": "Video generated",
                "video_url": request.build_absolute_uri(f"/media/generated/videos/{user.id}/output_video.jpg")
            })

        return JsonResponse({
            "error": "Failed to generate video",
            "details": response.text
        }, status=response.status_code)
    return JsonResponse({"error": "Only POST method allowed"}, status=405)

@csrf_exempt
@jwt_auth_required
def generate_video_from_image(request):
    if request.method == 'POST':
        data = json.loads(request.body)
        prompt = data.get('prompt', '')
        email = data.get("email")
        ratio = data.get("ratio", "720:1280")
        model = data.get("model", "gen4_turbo")
        duration = data.get("duration", "5")
        image_id = data.get('selected_image_id', 11)

        try:
            user = User.objects.get(email=email)
        except User.DoesNotExist:
            return JsonResponse({"error": "User not found"}, status=404)

        try:
            subscription = Subscription.objects.get(user_id=user.id)
            subscription_video_count = subscription.videos
            if subscription_video_count == 0:
                return JsonResponse({"error": "Videos limit exceeded, please upgrade subscription!"}, status=400)
        except User.DoesNotExist:
            return JsonResponse({"error": "User not found"}, status=404)

        if not image_id:
            return JsonResponse({"error": "No image file uploaded"}, status=400)

        try:
            media = GeneratedMedia.objects.get(id=image_id)
        except GeneratedMedia.DoesNotExist:
            return JsonResponse({"error": "Media not found"}, status=404)

        file_path = media.file
        client = Minio(
            ENDPOINT_HETZNER,
            access_key=ACCESS_KEY_HETZNER,
            secret_key=SECRET_KEY_HETZNER,
            secure=True
        )

        try:
            if not client.bucket_exists(BUCKET_HETZNER):
                print(f"Bucket '{BUCKET_HETZNER}' does not exist.")
                exit()
        except S3Error as e:
            print(f"Error checking bucket existence: {e}")
            exit()

        try:
            expires_in = timedelta(days=1)
            url = client.presigned_get_object(BUCKET_HETZNER, file_path, expires=expires_in)
            print(f"Presigned URL: {url}")
        except S3Error as e:
            print(f"Error generating presigned URL: {e}")

        response = requests.get(url)
        if response.status_code == 200:
            base64_image = base64.b64encode(response.content).decode('utf-8')
            data_uri = f"data:image/jpeg;base64,{base64_image}"
        else:
            print(f"Failed to fetch image. Status code: {response.status_code}")

        API_TOKEN = os.getenv("RUNWAYML_API_KEY")

        url = "https://api.dev.runwayml.com/v1/image_to_video"

        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {API_TOKEN}",
            "X-Runway-Version": "2024-11-06"
        }

        payload = {
            "promptImage": data_uri,
            "seed": 4294967295,
            "model": model,
            "promptText": prompt,
            "duration": int(duration),
            "ratio": ratio
        }

        response = requests.post(url, json=payload, headers=headers)
        if response.status_code == 200:
            subscription.videos -= 1
            subscription.save()
            data = response.json()
            id = data['id']
            temp_filename = f"{datetime.now().strftime('%Y-%m-%d_%H%M%S.%f')}.mp4"
            temp_path = f"/tmp/{temp_filename}"
            with open(temp_path, "wb") as f:
                f.write(response.content)

            with open(temp_path, "rb") as f:
                media = GeneratedMedia.objects.create(
                    user=user,
                    file_type='video',
                    prompt=prompt,
                    aspect_ratio=ratio,
                    duration=duration,
                    model=model,
                    task_id = id,
                    status="PENDING",
                    image_id = image_id
                )
            return JsonResponse({"id": id}, status=200)
        return JsonResponse({"Error": "Failed to generate video!"}, status=400)

    return JsonResponse({"error": "Only POST method allowed"}, status=405)

@csrf_exempt
@jwt_auth_required
def get_video_from_id(request):
    if request.method != 'POST':
        return JsonResponse({"error": "Only POST method allowed"}, status=405)

    data = json.loads(request.body)
    email = data.get("email")
    video_id = data.get("id")

    if not email or not video_id:
        return JsonResponse({"error": "Missing email or video_id"}, status=400)

    try:
        user = User.objects.get(email=email)
    except User.DoesNotExist:
        return JsonResponse({"error": "User not found"}, status=404)

    API_TOKEN = os.getenv("RUNWAYML_API_KEY")
    url = f"https://api.dev.runwayml.com/v1/tasks/{video_id}"
    headers = {
        "Authorization": f"Bearer {API_TOKEN}",
        "X-Runway-Version": "2024-11-06"
    }

    response = requests.get(url, headers=headers)
    if response.status_code != 200:
        return JsonResponse({"Error": "Failed to get video status"}, status=400)

    data = response.json()
    task_id = data['id']

    if data['status'] == 'SUCCEEDED':
        video_url = data['output'][0]
        video_response = requests.get(video_url)
        if video_response.status_code == 200:
            client = Minio(
                ENDPOINT_HETZNER,
                access_key=ACCESS_KEY_HETZNER,
                secret_key=SECRET_KEY_HETZNER,
                secure=True
            )

            filename = f"{datetime.now().strftime('%Y-%m-%d_%H%M%S.%f')}.mp4"
            object_name = f"videos/{user.id}/{filename}"
            video_bytes = BytesIO(video_response.content)

            try:
                if not client.bucket_exists(BUCKET_HETZNER):
                    return JsonResponse({"error": f"Bucket '{BUCKET_HETZNER}' does not exist."}, status=500)
            except S3Error as e:
                return JsonResponse({"error": f"Error checking bucket: {str(e)}"}, status=500)

            try:
                client.put_object(
                    BUCKET_HETZNER,
                    object_name,
                    video_bytes,
                    length=len(video_response.content),
                    content_type="video/mp4"
                )
            except S3Error as e:
                return JsonResponse({"error": f"Error uploading to MinIO: {str(e)}"}, status=500)

            GeneratedMedia.objects.filter(user_id=user.id, task_id=task_id).update(
                status='SUCCEEDED',
                video_url=video_url,
                file=object_name
            )

        else:
            return JsonResponse({"error": "Failed to download video file"}, status=500)

    elif data['status'] == "RUNNING":
        GeneratedMedia.objects.filter(user_id=user.id, task_id=task_id).update(status='RUNNING')

    return JsonResponse(data, status=200)

@csrf_exempt
@jwt_auth_required
def get_all_images(request):
    if request.method != 'POST':
        return JsonResponse({"error": "Only POST method allowed"}, status=405)

    try:
        data = json.loads(request.body)
        email = data.get("email")
        latest = data.get("latest", False)

        if not email:
            return JsonResponse({"error": "Email is required"}, status=400)

        try:
            user = User.objects.get(email=email)
        except User.DoesNotExist:
            return JsonResponse({"error": "User not found"}, status=404)

        objects = list(minio_client.list_objects(BUCKET_HETZNER, prefix=f"images/{user.id}/", recursive=True))
        if latest:
            objects = sorted(objects, key=lambda o: o.last_modified, reverse=True)[:7]

        object_paths = [obj.object_name for obj in objects]

        images = GeneratedMedia.objects.filter(file_type='image', file__in=object_paths, user=user).order_by('-created_at')

        image_ids = [image.id for image in images]

        video_counts = (
            GeneratedMedia.objects
            .filter(file_type='video', image_id__in=image_ids)
            .values('image_id')
            .annotate(count=Count('id'))
        )

        video_map = {}
        for entry in video_counts:
            video_map[entry['image_id']] = entry['count']

        image_list = []
        for image in images:
            presigned_url = minio_client.presigned_get_object(BUCKET_HETZNER, image.file)

            image_list.append({
                "id": image.id,
                "url": presigned_url,
                "prompt": image.prompt,
                "videos_count": video_map.get(image.id, 0)
            })

        return JsonResponse({"images": image_list}, status=200)

    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)
@csrf_exempt
@jwt_auth_required
def get_all_videos(request):
    if request.method != 'POST':
        return JsonResponse({"error": "Only POST method allowed"}, status=405)

    try:
        data = json.loads(request.body)
        email = data.get("email")

        if not email:
            return JsonResponse({"error": "Email is required"}, status=400)

        try:
            user = User.objects.get(email=email)
        except User.DoesNotExist:
            return JsonResponse({"error": "User not found"}, status=404)

        # Get generated media videos
        generated_videos = GeneratedMedia.objects.filter(user=user, file_type='video').order_by('-created_at')
        generated_video_list = []
        for video in generated_videos:
            try:
                presigned_url = minio_client.presigned_get_object(BUCKET_HETZNER, video.file)
                generated_video_list.append({
                    "id": video.id,
                    "url": presigned_url,
                    "type": "generated",
                    "created_at": video.created_at.isoformat()
                })
            except Exception as e:
                continue

        # Combine all videos and sort by creation date
        all_videos = generated_video_list
        all_videos.sort(key=lambda x: x['created_at'], reverse=True)

        return JsonResponse({
            "videos": all_videos,
            "summary": {
                "generated_videos_count": len(generated_video_list),
                "total_videos_count": len(all_videos)
            }
        }, status=200)

    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)

@csrf_exempt
@jwt_auth_required
def get_all_ugc_videos(request):
    if request.method != 'POST':
        return JsonResponse({"error": "Only POST method allowed"}, status=405)

    try:
        data = json.loads(request.body)
        email = data.get("email")

        if not email:
            return JsonResponse({"error": "Email is required"}, status=400)

        try:
            user = User.objects.get(email=email)
        except User.DoesNotExist:
            return JsonResponse({"error": "User not found"}, status=404)

        # Get generated media videos
        generated_videos = GeneratedUGCMedia.objects.filter(user=user, file_type='video').order_by('-created_at')
        generated_video_list = []
        for video in generated_videos:
            try:
                presigned_url = minio_client.presigned_get_object(BUCKET_HETZNER, video.file)
                generated_video_list.append({
                    "id": video.id,
                    "url": presigned_url,
                    "type": "generated",
                    "created_at": video.created_at.isoformat()
                })
            except Exception as e:
                continue

        # Combine all videos and sort by creation date
        all_videos = generated_video_list
        all_videos.sort(key=lambda x: x['created_at'], reverse=True)

        return JsonResponse({
            "videos": all_videos,
            "summary": {
                "generated_videos_count": len(generated_video_list),
                "total_videos_count": len(all_videos)
            }
        }, status=200)

    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)

@csrf_exempt
@jwt_auth_required
def upload_files(request):
    if request.method != 'POST':
        return JsonResponse({"error": "Only POST method allowed"}, status=405)

    email = request.POST.get("email")
    file = request.FILES.get("file")

    if not email or not file:
        return JsonResponse({"error": "Missing email or file"}, status=400)

    try:
        user = User.objects.get(email=email)
    except User.DoesNotExist:
        return JsonResponse({"error": "User not found"}, status=404)

    mime_type, _ = mimetypes.guess_type(file.name)
    if not mime_type or not (mime_type.startswith("image/") or mime_type.startswith("video/")):
        return JsonResponse({"error": "Unsupported file type"}, status=400)

    file_type = 'image' if mime_type.startswith("image/") else 'video'

    client = Minio(
        ENDPOINT_HETZNER,
        access_key=ACCESS_KEY_HETZNER,
        secret_key=SECRET_KEY_HETZNER,
        secure=True
    )

    timestamped_name = f"{datetime.now().strftime('%Y-%m-%d_%H%M%S.%f')}_{file.name}"
    object_name = f"{file_type}s/{user.id}/{timestamped_name}"

    with NamedTemporaryFile(delete=False) as temp_file:
        for chunk in file.chunks():
            temp_file.write(chunk)
        temp_file_path = temp_file.name

    try:
        if not client.bucket_exists(BUCKET_HETZNER):
            return JsonResponse({"error": f"Bucket '{BUCKET_HETZNER}' does not exist."}, status=500)
    except S3Error as e:
        return JsonResponse({"error": f"Error checking bucket: {str(e)}"}, status=500)

    try:
        upload_to_minio_with_retry(client, BUCKET_HETZNER, object_name, temp_file_path)
    except Exception as e:
        os.remove(temp_file_path)
        return JsonResponse({"error": f"Error uploading file: {str(e)}"}, status=500)

    os.remove(temp_file_path)

    media = GeneratedMedia.objects.create(
        user=user,
        file_type=file_type,
        file=object_name
    )

    return JsonResponse({
        "message": "File uploaded successfully",
        "media_id": media.id
    }, status=201)

@csrf_exempt
@jwt_auth_required
def delete_image_from_gallery(request, media_id):
    if request.method != 'DELETE':
        return JsonResponse({"error": "Only DELETE method allowed"}, status=405)

    client = create_robust_minio_client()

    try:
        media = GeneratedMedia.objects.get(id=media_id)

    except GeneratedMedia.DoesNotExist:
        return JsonResponse({"error": "Image not found"}, status=404)

    if media.file_type not in ['image', 'video']:
        return JsonResponse({"error": "Media is not an image or video"}, status=400)

    # If this media is referenced by others via ForeignKey, unlink them
    related_media = GeneratedMedia.objects.filter(image_id=media_id)

    # Unlink related media, don't delete them
    if related_media.exists():
        related_media.update(image=None)

    # Try removing file from MinIO
    try:
        client.remove_object(BUCKET_HETZNER, media.file)
    except S3Error as e:
        return JsonResponse({"error": f"Error deleting file from MinIO: {str(e)}"}, status=500)

    # Delete the DB record
    media.delete()

    return JsonResponse({"message": "Image deleted successfully"}, status=200)

@csrf_exempt
@jwt_auth_required
def delete_video(request, media_id):
    media = None
    if request.method != 'DELETE':
        return JsonResponse({"error": "Only DELETE method allowed"}, status=405)
    try:
        if media_id:
            try:
                media = GeneratedMedia.objects.get(id=media_id)
            except GeneratedMedia.DoesNotExist:
                return JsonResponse({"error": "Media ID not found"}, status=404)
        try:
            minio_client.remove_object(BUCKET_HETZNER, media.file)
        except S3Error as e:
            return JsonResponse({"error": f"Error deleting file from MinIO: {str(e)}"}, status=500)

        media.delete()
        return JsonResponse({"message": "Video deleted successfully"}, status=200)

    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)

@csrf_exempt
@jwt_auth_required
def get_user_videos(request):
    data = json.loads(request.body)
    email = data.get("email")
    image_id = data.get('selected_image_id')

    try:
        user = User.objects.get(email=email)
    except User.DoesNotExist:
        return JsonResponse({"error": "User not found"}, status=404)

    if not image_id:
        return JsonResponse({"error": "image_id is required"}, status=400)

    videos = GeneratedMedia.objects.filter(
        user=user,
        file_type='video',
        image_id=image_id
    ).order_by('-created_at')

    video_list = [{
        "id": video.id,
        "url": video.video_url
    } for video in videos]

    return JsonResponse({"videos": video_list}, status=200)

@csrf_exempt
@jwt_auth_required
def get_all_avatars(request):
    if request.method != 'POST':
        return JsonResponse({"error": "Only POST method allowed"}, status=405)

    try:
        avatars = Avatars.objects.filter(user_id = None)
        avatar_list = []
        for avatar in avatars:
            try:
                presigned_url = minio_client.presigned_get_object(BUCKET_HETZNER, avatar.file)
                avatar_list.append({
                    "id": avatar.id,
                    "url": presigned_url
                })
            except Exception as e:
                continue

        return JsonResponse({"avatars": avatar_list}, status=200)

    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)


@csrf_exempt
@jwt_auth_required
def get_all_default_avatars(request):
    if request.method != 'POST':
        return JsonResponse({"error": "Only POST method allowed"}, status=405)

    try:
        default_avatars = DefaultAvatars.objects.all().order_by('-created_at')
        avatar_list = []
        for avatar in default_avatars:
            try:
                presigned_url = minio_client.presigned_get_object(BUCKET_HETZNER, avatar.file)
                avatar_list.append({
                    "id": avatar.id,
                    "url": presigned_url,
                    "created_at": avatar.created_at.isoformat()
                })
            except Exception as e:
                continue

        return JsonResponse({"default_avatars": avatar_list}, status=200)

    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)


@csrf_exempt
@jwt_auth_required
def get_all_videos_combined(request):
    if request.method != 'POST':
        return JsonResponse({"error": "Only POST method allowed"}, status=405)

    try:
        data = json.loads(request.body)
        email = data.get("email")

        if not email:
            return JsonResponse({"error": "Email is required"}, status=400)

        try:
            user = User.objects.get(email=email)
        except User.DoesNotExist:
            return JsonResponse({"error": "User not found"}, status=404)

        # Initialize MinIO client

        combined_videos = []

        # 1. Get uploaded videos
        uploaded_videos = UploadedVideos.objects.filter(user=user).order_by('-created_at')
        for video in uploaded_videos:
            try:
                presigned_url = minio_client.presigned_get_object(BUCKET_HETZNER, video.file)
                combined_videos.append({
                    "id": video.id,
                    "url": presigned_url,
                    "type": "uploaded_video",
                    "created_at": video.created_at.isoformat()
                })
            except Exception as e:
                continue

        # 2. Get UGC videos (same as get_all_videos API)
        ugc_videos = GeneratedMedia.objects.filter(user=user, file_type='video').order_by('-created_at')
        for video in ugc_videos:
            try:
                presigned_url = minio_client.presigned_get_object(BUCKET_HETZNER, video.file)
                combined_videos.append({
                    "id": video.id,
                    "url": presigned_url,
                    "type": "ugc_video",
                    "created_at": video.created_at.isoformat()
                })
            except Exception as e:
                continue

        # 3. Get default avatar videos
        default_avatars = DefaultAvatars.objects.all().order_by('-created_at')
        for avatar in default_avatars:
            try:
                presigned_url = minio_client.presigned_get_object(BUCKET_HETZNER, avatar.file)
                combined_videos.append({
                    "id": avatar.id,
                    "url": presigned_url,
                    "type": "default_avatar",
                    "created_at": avatar.created_at.isoformat()
                })
            except Exception as e:
                continue

        return JsonResponse({
            "videos": combined_videos,
            "summary": {
                "uploaded_videos_count": len([v for v in combined_videos if v["type"] == "uploaded_video"]),
                "ugc_videos_count": len([v for v in combined_videos if v["type"] == "ugc_video"]),
                "default_avatars_count": len([v for v in combined_videos if v["type"] == "default_avatar"]),
                "total_videos_count": len(combined_videos)
            }
        }, status=200)

    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)

@csrf_exempt
@jwt_auth_required
def get_all_avatars_by_id(request):
    if request.method != 'POST':
        return JsonResponse({"error": "Only POST method allowed"}, status=405)

    try:
        data = json.loads(request.body)
        email = data.get("email")

        if not email:
            return JsonResponse({"error": "Email is required"}, status=400)

        try:
            user = User.objects.get(email=email)
        except User.DoesNotExist:
            return JsonResponse({"error": "User not found"}, status=404)

        avatars = Avatars.objects.filter(user=user)
        avatar_list = []
        for avatar in avatars:
            try:
                presigned_url = minio_client.presigned_get_object(BUCKET_HETZNER, avatar.file)
                avatar_list.append({
                    "id": avatar.id,
                    "url": presigned_url
                })
            except Exception as e:
                continue

        return JsonResponse({"avatars": avatar_list}, status=200)

    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)

@csrf_exempt
@jwt_auth_required
def get_all_ugc(request):
    if request.method != 'POST':
        return JsonResponse({"error": "Only POST method allowed"}, status=405)

    try:
        data = json.loads(request.body)
        email = data.get("email")

        if not email:
            return JsonResponse({"error": "Email is required"}, status=400)

        try:
            user = User.objects.get(email=email)
        except User.DoesNotExist:
            return JsonResponse({"error": "User not found"}, status=404)

        avatars = GeneratedMedia.objects.filter(
            user=user,
            file_type="video",
            image_id__isnull=False
        )
        avatar_list = []

        for avatar in avatars:
            try:
                presigned_url = minio_client.presigned_get_object(BUCKET_HETZNER, avatar.file)
                avatar_list.append({
                    "id": avatar.id,
                    "url": presigned_url
                })
            except Exception as e:
                continue

        return JsonResponse({"avatars": avatar_list}, status=200)

    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)

@csrf_exempt
@jwt_auth_required
def upload_avatars(request):
    if request.method != 'POST':
        return JsonResponse({"error": "Only POST method allowed"}, status=405)

    email = request.POST.get("email", None)
    file = request.FILES.get("file")

    if email:
        try:
            user = User.objects.get(email=email)
        except User.DoesNotExist:
            return JsonResponse({"error": "User not found"}, status=404)
    else:
        user = None

    client = Minio(
        ENDPOINT_HETZNER,
        access_key=ACCESS_KEY_HETZNER,
        secret_key=SECRET_KEY_HETZNER,
        secure=True
    )

    timestamped_name = f"{datetime.now().strftime('%Y-%m-%d_%H%M%S.%f')}_{file.name}"
    if email is None:
        object_name = f"avatars/default/{timestamped_name}"
    else:
        object_name = f"avatars/{user.id}/{timestamped_name}"

    with NamedTemporaryFile(delete=False) as temp_file:
        for chunk in file.chunks():
            temp_file.write(chunk)
        temp_file_path = temp_file.name

    try:
        if not client.bucket_exists(BUCKET_HETZNER):
            return JsonResponse({"error": f"Bucket '{BUCKET_HETZNER}' does not exist."}, status=500)
    except S3Error as e:
        return JsonResponse({"error": f"Error checking bucket: {str(e)}"}, status=500)

    try:
        upload_to_minio_with_retry(client, BUCKET_HETZNER, object_name, temp_file_path)
    except Exception as e:
        os.remove(temp_file_path)
        return JsonResponse({"error": f"Error uploading file: {str(e)}"}, status=500)

    os.remove(temp_file_path)

    Avatars.objects.create(
        user=user,
        file=object_name
    )

    return JsonResponse({
        "message": "Avatar uploaded successfully"
    }, status=201)


@csrf_exempt
@jwt_auth_required
def get_all_demos_by_id(request):
    if request.method != 'POST':
        return JsonResponse({"error": "Only POST method allowed"}, status=405)

    try:
        data = json.loads(request.body)
        email = data.get("email")
        latest = data.get("latest")

        if not email:
            return JsonResponse({"error": "Email is required"}, status=400)

        try:
            user = User.objects.get(email=email)
        except User.DoesNotExist:
            return JsonResponse({"error": "User not found"}, status=404)

        if latest is True:
            demos = DemoVideos.objects.filter(user=user).order_by('-created_at')[:6]
        else:
            demos = DemoVideos.objects.filter(user=user).order_by('-created_at')
        demos_list = []

        for demo in demos:
            try:
                presigned_url = minio_client.presigned_get_object(BUCKET_HETZNER, demo.file)
                demos_list.append({
                    "id": demo.id,
                    "url": presigned_url
                })
            except Exception as e:
                continue

        return JsonResponse({"demos": demos_list}, status=200)

    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)

@csrf_exempt
@jwt_auth_required
def upload_demos(request):
    if request.method != 'POST':
        return JsonResponse({"error": "Only POST method allowed"}, status=405)

    email = request.POST.get("email", None)
    file = request.FILES.get("file")

    mime_type, _ = mimetypes.guess_type(file.name)
    if not mime_type or not mime_type.startswith('video'):
        return JsonResponse({"error": "Only video files are allowed"}, status=400)

    if email:
        try:
            user = User.objects.get(email=email)
        except User.DoesNotExist:
            return JsonResponse({"error": "User not found"}, status=404)
    else:
        return JsonResponse({"error": "Email not found"}, status=404)

    client = Minio(
        ENDPOINT_HETZNER,
        access_key=ACCESS_KEY_HETZNER,
        secret_key=SECRET_KEY_HETZNER,
        secure=True
    )

    timestamped_name = f"{datetime.now().strftime('%Y-%m-%d_%H%M%S.%f')}_{file.name}"
    object_name = f"demos/{user.id}/{timestamped_name}"

    with NamedTemporaryFile(delete=False) as temp_file:
        for chunk in file.chunks():
            temp_file.write(chunk)
        temp_file_path = temp_file.name

    try:
        if not client.bucket_exists(BUCKET_HETZNER):
            return JsonResponse({"error": f"Bucket '{BUCKET_HETZNER}' does not exist."}, status=500)
    except S3Error as e:
        return JsonResponse({"error": f"Error checking bucket: {str(e)}"}, status=500)

    try:
        upload_to_minio_with_retry(client, BUCKET_HETZNER, object_name, temp_file_path)
    except Exception as e:
        os.remove(temp_file_path)
        return JsonResponse({"error": f"Error uploading file: {str(e)}"}, status=500)

    os.remove(temp_file_path)

    DemoVideos.objects.create(
        user=user,
        file=object_name
    )

    return JsonResponse({
        "message": "Demo Video uploaded successfully"
    }, status=201)

@csrf_exempt
@jwt_auth_required
def get_all_uploaded_videos_by_id(request):
    if request.method != 'POST':
        return JsonResponse({"error": "Only POST method allowed"}, status=405)

    try:
        data = json.loads(request.body)
        email = data.get("email")
        latest = data.get("latest")

        if not email:
            return JsonResponse({"error": "Email is required"}, status=400)

        try:
            user = User.objects.get(email=email)
        except User.DoesNotExist:
            return JsonResponse({"error": "User not found"}, status=404)

        if latest is True:
            uploaded_videos = UploadedVideos.objects.filter(user=user).order_by('-created_at')[:6]
        else:
            uploaded_videos = UploadedVideos.objects.filter(user=user).order_by('-created_at')
        uploaded_videos_list = []

        for uploaded_video in uploaded_videos:
            try:
                presigned_url = minio_client.presigned_get_object(BUCKET_HETZNER, uploaded_video.file)
                uploaded_videos_list.append({
                    "id": uploaded_video.id,
                    "url": presigned_url
                })
            except Exception as e:
                continue

        return JsonResponse({"uploaded_videos": uploaded_videos_list}, status=200)

    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)

@csrf_exempt
@jwt_auth_required
def upload_uploaded_videos(request):
    if request.method != 'POST':
        return JsonResponse({"error": "Only POST method allowed"}, status=405)

    email = request.POST.get("email", None)
    file = request.FILES.get("file")

    mime_type, _ = mimetypes.guess_type(file.name)
    if not mime_type or not mime_type.startswith('video'):
        return JsonResponse({"error": "Only video files are allowed"}, status=400)

    if email:
        try:
            user = User.objects.get(email=email)
        except User.DoesNotExist:
            return JsonResponse({"error": "User not found"}, status=404)
    else:
        return JsonResponse({"error": "Email not found"}, status=404)

    client = Minio(
        ENDPOINT_HETZNER,
        access_key=ACCESS_KEY_HETZNER,
        secret_key=SECRET_KEY_HETZNER,
        secure=True
    )

    timestamped_name = f"{datetime.now().strftime('%Y-%m-%d_%H%M%S.%f')}_{file.name}"
    object_name = f"uploaded_videos/{user.id}/{timestamped_name}"

    with NamedTemporaryFile(delete=False) as temp_file:
        for chunk in file.chunks():
            temp_file.write(chunk)
        temp_file_path = temp_file.name

    try:
        if not client.bucket_exists(BUCKET_HETZNER):
            return JsonResponse({"error": f"Bucket '{BUCKET_HETZNER}' does not exist."}, status=500)
    except S3Error as e:
        return JsonResponse({"error": f"Error checking bucket: {str(e)}"}, status=500)

    try:
        upload_to_minio_with_retry(client, BUCKET_HETZNER, object_name, temp_file_path)
    except Exception as e:
        os.remove(temp_file_path)
        return JsonResponse({"error": f"Error uploading file: {str(e)}"}, status=500)

    os.remove(temp_file_path)

    UploadedVideos.objects.create(
        user=user,
        file=object_name
    )

    return JsonResponse({
        "message": "Uploaded Video uploaded successfully"
    }, status=201)

@csrf_exempt
@jwt_auth_required
def delete_uploaded_video(request, uploaded_video_id):
    if request.method != 'DELETE':
        return JsonResponse({"error": "Only DELETE method allowed"}, status=405)

    data = json.loads(request.body)
    email = data.get('email')

    if not email:
        return JsonResponse({"error": "Email not found"}, status=400)

    try:
        user = User.objects.get(email=email)
    except User.DoesNotExist:
        return JsonResponse({"error": "User not found"}, status=404)

    try:
        uploaded_video = UploadedVideos.objects.get(id=uploaded_video_id, user=user)
    except UploadedVideos.DoesNotExist:
        return JsonResponse({"error": "Uploaded video not found"}, status=404)

    # Delete file from MinIO
    client = Minio(
        ENDPOINT_HETZNER,
        access_key=ACCESS_KEY_HETZNER,
        secret_key=SECRET_KEY_HETZNER,
        secure=True
    )

    try:
        client.remove_object(BUCKET_HETZNER, uploaded_video.file)
    except S3Error as e:
        return JsonResponse({"error": f"Error deleting file from storage: {str(e)}"}, status=500)

    # Delete database record
    uploaded_video.delete()

    return JsonResponse({"message": "Uploaded video deleted successfully"}, status=200)


@csrf_exempt
@jwt_auth_required
def upload_tiktok_sound(request):
    if request.method != 'POST':
        return JsonResponse({"error": "Only POST method allowed"}, status=405)

    # Get the authenticated user from the request
    user = request.user

    name = request.POST.get("name")
    audio_file = request.FILES.get("audio_file")
    image_file = request.FILES.get("image_file")

    if not name or not audio_file or not image_file:
        return JsonResponse({"error": "Missing required fields: name, audio_file, or image_file"}, status=400)

    # Validate audio file type
    audio_mime_type, _ = mimetypes.guess_type(audio_file.name)
    if not audio_mime_type or not audio_mime_type.startswith("audio/"):
        return JsonResponse({"error": "Invalid audio file type. Only audio files are allowed."}, status=400)

    # Validate image file type
    image_mime_type, _ = mimetypes.guess_type(image_file.name)
    if not image_mime_type or not image_mime_type.startswith("image/"):
        return JsonResponse({"error": "Invalid image file type. Only image files are allowed."}, status=400)

    client = Minio(
        ENDPOINT_HETZNER,
        access_key=ACCESS_KEY_HETZNER,
        secret_key=SECRET_KEY_HETZNER,
        secure=True
    )

    # Upload audio file
    audio_timestamped_name = f"{datetime.now().strftime('%Y-%m-%d_%H%M%S.%f')}_{audio_file.name}"
    audio_object_name = f"sounds/{user.id}/audio/{audio_timestamped_name}"

    with NamedTemporaryFile(delete=False) as audio_temp_file:
        for chunk in audio_file.chunks():
            audio_temp_file.write(chunk)
        audio_temp_file_path = audio_temp_file.name

    try:
        if not client.bucket_exists(BUCKET_HETZNER):
            return JsonResponse({"error": f"Bucket '{BUCKET_HETZNER}' does not exist."}, status=500)
    except S3Error as e:
        os.remove(audio_temp_file_path)
        return JsonResponse({"error": f"Error checking bucket: {str(e)}"}, status=500)

    try:
        upload_to_minio_with_retry(client, BUCKET_HETZNER, audio_object_name, audio_temp_file_path, content_type=audio_mime_type)
    except Exception as e:
        os.remove(audio_temp_file_path)
        return JsonResponse({"error": f"Error uploading audio file: {str(e)}"}, status=500)

    os.remove(audio_temp_file_path)

    # Upload image file
    image_timestamped_name = f"{datetime.now().strftime('%Y-%m-%d_%H%M%S.%f')}_{image_file.name}"
    image_object_name = f"sounds/{user.id}/images/{image_timestamped_name}"

    with NamedTemporaryFile(delete=False) as image_temp_file:
        for chunk in image_file.chunks():
            image_temp_file.write(chunk)
        image_temp_file_path = image_temp_file.name

    try:
        upload_to_minio_with_retry(client, BUCKET_HETZNER, image_object_name, image_temp_file_path, content_type=image_mime_type)
    except Exception as e:
        # Clean up audio file if image upload fails
        try:
            client.remove_object(BUCKET_HETZNER, audio_object_name)
        except:
            pass
        os.remove(image_temp_file_path)
        return JsonResponse({"error": f"Error uploading image file: {str(e)}"}, status=500)

    os.remove(image_temp_file_path)

    # Create sound record in database
    try:
        sound = TikTokSound.objects.create(
            user=user,
            name=name,
            audio_file=audio_object_name,
            image=image_object_name
        )
    except Exception as e:
        # Clean up uploaded files if database creation fails
        try:
            client.remove_object(BUCKET_HETZNER, audio_object_name)
            client.remove_object(BUCKET_HETZNER, image_object_name)
        except:
            pass
        return JsonResponse({"error": f"Error creating sound record: {str(e)}"}, status=500)

    return JsonResponse({
        "message": "Sound uploaded successfully",
        "sound_id": sound.id,
        "name": sound.name,
        "audio_file": audio_object_name,
        "image": image_object_name
    }, status=201)

@csrf_exempt
@jwt_auth_required
def get_tiktok_sounds(request):
    """
    Get all TikTok sounds for the authenticated user
    Returns a list of sounds with their details
    """
    try:
        # Get user from JWT token
        user = request.user

        # Get all sounds (global/default sounds available to all users)
        sounds = TikTokSound.objects.all().order_by('-created_at')

        # Create MinIO client for presigned URLs
        client = create_robust_minio_client()

        # Prepare response data
        sounds_data = []
        for sound in sounds:
            # Generate presigned URLs for audio and image files
            audio_url = client.presigned_get_object(BUCKET_HETZNER, sound.audio_file)
            image_url = client.presigned_get_object(BUCKET_HETZNER, sound.image)

            sounds_data.append({
                "id": sound.id,
                "name": sound.name,
                "audio_file": sound.audio_file,
                "audio_url": audio_url,
                "image": sound.image,
                "image_url": image_url,
                "created_at": sound.created_at.isoformat(),
                "updated_at": sound.updated_at.isoformat()
            })

        return JsonResponse({
            "message": "TikTok sounds retrieved successfully",
            "sounds": sounds_data,
            "count": len(sounds_data)
        }, status=200)

    except Exception as e:
        return JsonResponse({
            "error": f"Error retrieving TikTok sounds: {str(e)}"
        }, status=500)

@csrf_exempt
def get_tiktok_sound_image(request, sound_id, filename):
    """
    Serve TikTok sound images without authentication for frontend compatibility
    """
    try:
        # Find the sound by matching the filename instead of relying on sound_id
        # This handles cases where the frontend uses wrong sound_id
        sounds = TikTokSound.objects.all()
        sound = None

        for s in sounds:
            stored_filename = s.image.split('/')[-1]
            if stored_filename == filename:
                sound = s
                break

        if not sound:
            return JsonResponse({"error": "Image not found"}, status=404)

        # Debug logging
        print(f"Requested filename: {filename}")
        print(f"Found Sound ID: {sound.id}, Name: {sound.name}")

        # Create MinIO client
        client = create_robust_minio_client()

        # Generate presigned URL for the image
        presigned_url = client.presigned_get_object(BUCKET_HETZNER, sound.image)

        # Redirect to the presigned URL
        from django.http import HttpResponseRedirect
        return HttpResponseRedirect(presigned_url)

    except Exception as e:
        return JsonResponse({"error": f"Error serving image: {str(e)}"}, status=500)

@csrf_exempt
def get_tiktok_sound_audio(request, sound_id, filename):
    """
    Serve TikTok sound audio files without authentication for frontend compatibility
    """
    try:
        # Find the sound by matching the filename instead of relying on sound_id
        # This handles cases where the frontend uses wrong sound_id
        sounds = TikTokSound.objects.all()
        sound = None

        for s in sounds:
            stored_filename = s.audio_file.split('/')[-1]
            if stored_filename == filename:
                sound = s
                break

        if not sound:
            return JsonResponse({"error": "Audio not found"}, status=404)

        # Debug logging
        print(f"Requested audio filename: {filename}")
        print(f"Found Sound ID: {sound.id}, Name: {sound.name}")

        # Create MinIO client
        client = create_robust_minio_client()

        # Generate presigned URL for the audio file
        presigned_url = client.presigned_get_object(BUCKET_HETZNER, sound.audio_file)

        # Redirect to the presigned URL
        from django.http import HttpResponseRedirect
        return HttpResponseRedirect(presigned_url)

    except Exception as e:
        return JsonResponse({"error": f"Error serving audio: {str(e)}"}, status=500)

@csrf_exempt
@jwt_auth_required
def upload_user_audio(request):
    """
    Upload user audio files with proper storage path and user separation
    """
    if request.method != 'POST':
        return JsonResponse({"error": "Only POST method allowed"}, status=405)

    email = request.POST.get("email")
    name = request.POST.get("name")
    audio_file = request.FILES.get("audio_file")

    if not email or not name or not audio_file:
        return JsonResponse({"error": "Missing required fields: email, name, or audio_file"}, status=400)

    try:
        user = User.objects.get(email=email)
    except User.DoesNotExist:
        return JsonResponse({"error": "User not found"}, status=404)

    # Validate audio file type
    audio_mime_type, _ = mimetypes.guess_type(audio_file.name)
    if not audio_mime_type or not audio_mime_type.startswith("audio/"):
        return JsonResponse({"error": "Invalid audio file type. Only audio files are allowed."}, status=400)

    # Get file size
    file_size = audio_file.size

    client = Minio(
        ENDPOINT_HETZNER,
        access_key=ACCESS_KEY_HETZNER,
        secret_key=SECRET_KEY_HETZNER,
        secure=True
    )

    # Create timestamped filename to avoid conflicts
    audio_timestamped_name = f"{datetime.now().strftime('%Y-%m-%d_%H%M%S.%f')}_{audio_file.name}"

    # Store the complete path in the database (this is the key difference from TikTokSounds)
    audio_object_name = f"user_audio/{user.id}/{audio_timestamped_name}"

    with NamedTemporaryFile(delete=False) as audio_temp_file:
        for chunk in audio_file.chunks():
            audio_temp_file.write(chunk)
        audio_temp_file_path = audio_temp_file.name

    # Extract audio duration
    duration = get_audio_duration(audio_temp_file_path)

    try:
        if not client.bucket_exists(BUCKET_HETZNER):
            return JsonResponse({"error": f"Bucket '{BUCKET_HETZNER}' does not exist."}, status=500)
    except S3Error as e:
        os.remove(audio_temp_file_path)
        return JsonResponse({"error": f"Error checking bucket: {str(e)}"}, status=500)

    try:
        upload_to_minio_with_retry(client, BUCKET_HETZNER, audio_object_name, audio_temp_file_path, content_type=audio_mime_type)
    except Exception as e:
        os.remove(audio_temp_file_path)
        return JsonResponse({"error": f"Error uploading audio file: {str(e)}"}, status=500)

    os.remove(audio_temp_file_path)

    # Create user audio record in database with the complete storage path
    try:
        user_audio = UserAudio.objects.create(
            user=user,
            name=name,
            audio_file=audio_object_name,  # Store the complete path
            file_size=file_size,
            duration=duration  # Add duration to the database record
        )
    except Exception as e:
        # Clean up uploaded file if database creation fails
        try:
            client.remove_object(BUCKET_HETZNER, audio_object_name)
        except:
            pass
        return JsonResponse({"error": f"Error creating user audio record: {str(e)}"}, status=500)

    return JsonResponse({
        "message": "User audio uploaded successfully",
        "audio_id": user_audio.id,
        "name": user_audio.name,
        "audio_file": audio_object_name,  # Return the complete path
        "file_size": file_size,
        "duration": duration,  # Include duration in response
        "created_at": user_audio.created_at.isoformat()
    }, status=201)

@csrf_exempt
@jwt_auth_required
def get_user_audio_files(request):
    """
    Get all user audio files for the authenticated user
    Returns a list of audio files with their details
    """
    try:
        # Get user from JWT token
        user = request.user

        # Get all audio files for the user
        audio_files = UserAudio.objects.filter(user=user).order_by('-created_at')

        # Create MinIO client for presigned URLs
        client = create_robust_minio_client()

        # Prepare response data
        audio_data = []
        for audio in audio_files:
            # Generate presigned URL for audio file
            audio_url = client.presigned_get_object(BUCKET_HETZNER, audio.audio_file)

            audio_data.append({
                "id": audio.id,
                "name": audio.name,
                "audio_file": audio.audio_file,
                "audio_url": audio_url,
                "file_size": audio.file_size,
                "duration": audio.duration,
                "created_at": audio.created_at.isoformat(),
                "updated_at": audio.updated_at.isoformat()
            })

        return JsonResponse({
            "message": "User audio files retrieved successfully",
            "audio_files": audio_data,
            "count": len(audio_data)
        }, status=200)

    except Exception as e:
        return JsonResponse({
            "error": f"Error retrieving user audio files: {str(e)}"
        }, status=500)

@csrf_exempt
@jwt_auth_required
def update_user_audio(request, audio_id):
    """
    Update user audio file name
    """
    if request.method != 'PUT':
        return JsonResponse({"error": "Only PUT method allowed"}, status=405)

    try:
        # Get user from JWT token
        user = request.user

        # Get the audio file and verify ownership
        try:
            audio = UserAudio.objects.get(id=audio_id, user=user)
        except UserAudio.DoesNotExist:
            return JsonResponse({"error": "Audio file not found"}, status=404)

        # Parse request data
        try:
            data = json.loads(request.body)
        except json.JSONDecodeError:
            return JsonResponse({"error": "Invalid JSON format"}, status=400)

        # Get the new name
        new_name = data.get("name")
        if not new_name:
            return JsonResponse({"error": "Name is required"}, status=400)

        # Update the audio file name
        audio.name = new_name
        audio.save()

        return JsonResponse({
            "message": "Audio file updated successfully",
            "audio_id": audio.id,
            "name": audio.name,
            "audio_file": audio.audio_file,
            "file_size": audio.file_size,
            "duration": audio.duration,
            "created_at": audio.created_at.isoformat(),
            "updated_at": audio.updated_at.isoformat()
        }, status=200)

    except Exception as e:
        return JsonResponse({
            "error": f"Error updating audio file: {str(e)}"
        }, status=500)

@csrf_exempt
@jwt_auth_required
def delete_user_audio(request, audio_id):
    """
    Delete user audio file
    """
    if request.method != 'DELETE':
        return JsonResponse({"error": "Only DELETE method allowed"}, status=405)

    try:
        # Get user from JWT token
        user = request.user

        # Get the audio file and verify ownership
        try:
            audio = UserAudio.objects.get(id=audio_id, user=user)
        except UserAudio.DoesNotExist:
            return JsonResponse({"error": "Audio file not found"}, status=404)

        # Store the file path before deletion for cleanup
        audio_file_path = audio.audio_file

        # Delete from database
        audio.delete()

        # Clean up the file from MinIO storage
        try:
            client = create_robust_minio_client()
            client.remove_object(BUCKET_HETZNER, audio_file_path)
        except Exception as e:
            # Log the error but don't fail the request since the database record is already deleted
            print(f"Warning: Failed to delete file from MinIO: {str(e)}")

        return JsonResponse({
            "message": "Audio file deleted successfully",
            "deleted_audio_id": audio_id
        }, status=200)

    except Exception as e:
        return JsonResponse({
            "error": f"Error deleting audio file: {str(e)}"
        }, status=500)

@csrf_exempt
def get_user_audio_file(request, user_id, filename):
    """
    Serve user audio files without authentication for frontend compatibility
    """
    try:
        # Find the audio file by matching the filename instead of relying on user_id
        # This handles cases where the frontend uses wrong user_id
        audio_files = UserAudio.objects.all()
        audio = None

        for a in audio_files:
            stored_filename = a.audio_file.split('/')[-1]
            if stored_filename == filename:
                audio = a
                break

        if not audio:
            return JsonResponse({"error": "Audio file not found"}, status=404)

        # Debug logging
        print(f"Requested audio filename: {filename}")
        print(f"Found Audio ID: {audio.id}, Name: {audio.name}")

        # Create MinIO client
        client = create_robust_minio_client()

        # Generate presigned URL for the audio file
        presigned_url = client.presigned_get_object(BUCKET_HETZNER, audio.audio_file)

        # Redirect to the presigned URL
        from django.http import HttpResponseRedirect
        return HttpResponseRedirect(presigned_url)

    except Exception as e:
        return JsonResponse({"error": f"Error serving audio file: {str(e)}"}, status=500)

@csrf_exempt
@jwt_auth_required
def check_video_status(request, task_id):
    try:
        # First try to find in regular GeneratedMedia
        media = GeneratedMedia.objects.get(task_id=task_id)
        presigned_url = None
        if media.status == "SUCCEEDED":
            client = Minio(
                ENDPOINT_HETZNER,
                access_key=ACCESS_KEY_HETZNER,
                secret_key=SECRET_KEY_HETZNER,
                secure=True
            )
            presigned_url = client.presigned_get_object(BUCKET_HETZNER, media.file)

        return JsonResponse({
            "status": media.status,
            "video_url": presigned_url
        })
    except GeneratedMedia.DoesNotExist:
        # If not found in GeneratedMedia, try GeneratedUGCMedia
        try:
            media = GeneratedUGCMedia.objects.get(task_id=task_id)
            presigned_url = None
            if media.status == "SUCCEEDED":
                client = Minio(
                    ENDPOINT_HETZNER,
                    access_key=ACCESS_KEY_HETZNER,
                    secret_key=SECRET_KEY_HETZNER,
                    secure=True
                )
                presigned_url = client.presigned_get_object(BUCKET_HETZNER, media.file)

            return JsonResponse({
                "status": media.status,
                "video_url": presigned_url
            })
        except GeneratedUGCMedia.DoesNotExist:
            return JsonResponse({"error": "Media not found"}, status=404)

@csrf_exempt
@jwt_auth_required
def check_campaign_video_status(request, task_id):
    try:
        media = Campaigns.objects.get(task_id=task_id)
        presigned_url = None
        if media.status == "SUCCEEDED":
            client = Minio(
                ENDPOINT_HETZNER,
                access_key=ACCESS_KEY_HETZNER,
                secret_key=SECRET_KEY_HETZNER,
                secure=True
            )
            presigned_url = client.presigned_get_object(BUCKET_HETZNER, media.file)

        return JsonResponse({
            "status": media.status,
            "video_url": presigned_url
        })
    except Campaigns.DoesNotExist:
        return JsonResponse({"error": "Campaign not found"}, status=404)

@shared_task(bind=True)
def process_ad_video_task(self, media_id, user_id, hook, avatar_url, demo_url, found_demo, alignment):
    try:
        BASE_DIR = os.path.dirname(os.path.abspath(__file__))
        user = User.objects.get(id=user_id)
        media = GeneratedMedia.objects.get(id=media_id)

        base_dir = os.path.join(BASE_DIR, "tmp_videos", "ugc")
        user_dir = os.path.join(base_dir, str(user.id))
        os.makedirs(user_dir, exist_ok=True)

        avatar_video_raw = os.path.join(user_dir, "avatar_raw.mp4")
        avatar_video_with_text = os.path.join(user_dir, "avatar_with_text.mp4")
        demo_video = os.path.join(user_dir, "demo.mp4")
        encoded_avatar = os.path.join(user_dir, "encoded_avatar.mp4")
        encoded_demo = os.path.join(user_dir, "encoded_demo.mp4")
        concat_list_file = os.path.join(user_dir, "concat_list.txt")
        final_video = os.path.join(user_dir, "final_output.mp4")

        download_video(avatar_url, avatar_video_raw)

        if hook and avatar_url:
            print("Alignment:", alignment)
            add_multiline_text_to_video(avatar_video_raw, avatar_video_with_text, hook, alignment)
        else:
            print("Else condition called...")
            shutil.rmtree(user_dir)
            media.status = "FAILED"
            media.save()
            return

        if found_demo and demo_url:
            download_video(demo_url, demo_video)
            encode_video(avatar_video_with_text, encoded_avatar)
            encode_video(demo_video, encoded_demo)
            create_concat_file([encoded_avatar, encoded_demo], concat_list_file)
            concatenate_videos(concat_list_file, final_video, max_size_mb=50)
            file_path = final_video
        else:
            encode_video(avatar_video_with_text, encoded_avatar)
            file_path = encoded_avatar

        client = Minio(
            ENDPOINT_HETZNER,
            access_key=ACCESS_KEY_HETZNER,
            secret_key=SECRET_KEY_HETZNER,
            secure=True
        )

        timestamped_name = f"{datetime.now().strftime('%Y-%m-%d_%H%M%S.%f')}_{os.path.basename(file_path)}"
        object_name = f"videos/{user.id}/{timestamped_name}"

        if not client.bucket_exists(BUCKET_HETZNER):
            media.status = "FAILED"
            media.save()
            return

        upload_to_minio_with_retry(client, BUCKET_HETZNER, object_name, file_path)

        media.status = "SUCCEEDED"
        media.file = object_name
        media.save()

        remove_folders_and_files(user_dir)

    except Exception as e:
        media = GeneratedMedia.objects.get(id=media_id)
        media.status = "FAILED"
        media.save()
        raise self.retry(exc=e, countdown=60, max_retries=3)


@shared_task(bind=True)
def process_ugc_video_task(self, media_id, user_id, hook, avatar_url, demo_url, found_demo, alignment, sound_id=None, user_audio_id=None, *args, **kwargs):
    try:
        print(f"🎵 UGC Video Task - Sound ID: {sound_id}, User Audio ID: {user_audio_id}")
        BASE_DIR = os.path.dirname(os.path.abspath(__file__))
        user = User.objects.get(id=user_id)
        media = GeneratedUGCMedia.objects.get(id=media_id)

        base_dir = os.path.join(BASE_DIR, "tmp_videos", "ugc")
        user_dir = os.path.join(base_dir, str(user.id))
        os.makedirs(user_dir, exist_ok=True)

        avatar_video_raw = os.path.join(user_dir, "avatar_raw.mp4")
        avatar_video_with_text = os.path.join(user_dir, "avatar_with_text.mp4")
        demo_video = os.path.join(user_dir, "demo.mp4")
        encoded_avatar = os.path.join(user_dir, "encoded_avatar.mp4")
        encoded_demo = os.path.join(user_dir, "encoded_demo.mp4")
        concat_list_file = os.path.join(user_dir, "concat_list.txt")
        final_video = os.path.join(user_dir, "final_output.mp4")

        download_video(avatar_url, avatar_video_raw)

        if hook and avatar_url:
            print("Alignment:", alignment)
            add_multiline_text_to_video(avatar_video_raw, avatar_video_with_text, hook, alignment)
        else:
            shutil.rmtree(user_dir)
            media.status = "FAILED"
            media.save()
            return

        if found_demo and demo_url:
            download_video(demo_url, demo_video)
            encode_video(avatar_video_with_text, encoded_avatar)
            encode_video(demo_video, encoded_demo)
            create_concat_file([encoded_avatar, encoded_demo], concat_list_file)
            concatenate_videos(concat_list_file, final_video, max_size_mb=50)
            file_path = final_video
        else:
            encode_video(avatar_video_with_text, encoded_avatar)
            file_path = encoded_avatar

        # Add audio to the final video if specified
        audio_path = None
        print(f"🎵 Audio Selection Logic - sound_id: {sound_id}, user_audio_id: {user_audio_id}")

        if sound_id:
            try:
                # Get TikTok sound
                sound = TikTokSound.objects.get(id=sound_id)
                # Download audio file from MinIO
                audio_temp_path = os.path.join(user_dir, "temp_audio.mp3")
                client = create_robust_minio_client()
                client.fget_object(BUCKET_HETZNER, sound.audio_file, audio_temp_path)
                audio_path = audio_temp_path
                print(f"✅ Using TikTok sound: {sound.name} (ID: {sound_id})")
            except Exception as e:
                print(f"❌ Error getting TikTok sound: {str(e)}")
        elif user_audio_id:
            try:
                # Get user audio
                user_audio = UserAudio.objects.get(id=user_audio_id, user=user)
                # Download audio file from MinIO
                audio_temp_path = os.path.join(user_dir, "temp_audio.mp3")
                client = create_robust_minio_client()
                client.fget_object(BUCKET_HETZNER, user_audio.audio_file, audio_temp_path)
                audio_path = audio_temp_path
                print(f"✅ Using user audio: {user_audio.name} (ID: {user_audio_id})")
            except Exception as e:
                print(f"❌ Error getting user audio: {str(e)}")
        else:
            print("ℹ️ No audio specified - video will be created without audio")

        # Add audio to video if audio path is available
        if audio_path and os.path.exists(audio_path):
            from .helpers.create_video import add_audio_to_video
            video_with_audio = os.path.join(user_dir, "video_with_audio.mp4")
            if add_audio_to_video(file_path, audio_path, video_with_audio):
                file_path = video_with_audio
                print("Successfully added audio to video")
            else:
                print("Failed to add audio to video, using original video")
        else:
            print("No audio specified or audio file not found, using video without audio")

        client = Minio(
            ENDPOINT_HETZNER,
            access_key=ACCESS_KEY_HETZNER,
            secret_key=SECRET_KEY_HETZNER,
            secure=True
        )

        timestamped_name = f"{datetime.now().strftime('%Y-%m-%d_%H%M%S.%f')}_{os.path.basename(file_path)}"
        object_name = f"videos/{user.id}/{timestamped_name}"

        if not client.bucket_exists(BUCKET_HETZNER):
            media.status = "FAILED"
            media.save()
            return

        upload_to_minio_with_retry(client, BUCKET_HETZNER, object_name, file_path)

        media.status = "SUCCEEDED"
        media.file = object_name
        media.save()

        remove_folders_and_files(user_dir)

    except Exception as e:
        try:
            media = GeneratedUGCMedia.objects.get(id=media_id)
            media.status = "FAILED"
            media.save()
        except:
            pass
        print(f"UGC video processing failed: {str(e)}")
        raise self.retry(exc=e, countdown=60, max_retries=3)



@csrf_exempt
@jwt_auth_required
def create_ad_video(request):
    if request.method != 'POST':
        return JsonResponse({"error": "Only POST method allowed"}, status=405)

    data = json.loads(request.body)
    email = data.get("email")
    hook = data.get("hook")
    avatar_url = data.get("avatar_url")
    demo_url = data.get("demo_url")
    alignment = data.get("alignment")
    found_demo = demo_url != ""

    if not email:
        return JsonResponse({"error": "Email not found"}, status=400)

    try:
        user = User.objects.get(email=email)
    except User.DoesNotExist:
        return JsonResponse({"error": "User not found"}, status=404)

    try:
        subscription = Subscription.objects.get(user_id=user.id)
        subscription_video_count = subscription.campaigns
        if subscription_video_count == 0:
            return JsonResponse({"error": "Videos limit exceeded, please upgrade subscription!"}, status=400)
    except User.DoesNotExist:
        return JsonResponse({"error": "User not found"}, status=404)

    if not avatar_url and not demo_url:
        return JsonResponse({"error": "Provide at least demo video or avatar video"}, status=400)
    
    # Define timeout for stuck tasks (30 minutes)
    timeout_threshold = timezone.now() - timedelta(minutes=30)
    
    # Check for stuck tasks (PENDING for more than 30 minutes) and mark them as failed
    stuck_tasks = GeneratedMedia.objects.filter(
        user=user, 
        status="PENDING",
        created_at__lt=timeout_threshold
    )
    
    for stuck_task in stuck_tasks:
        stuck_task.status = "FAILED"
        stuck_task.save()
        print(f"Marked stuck task {stuck_task.id} as FAILED for user {user.id}")
    
    # Now check for truly active pending tasks (created within the last 30 minutes)
    existing_pending_task = GeneratedMedia.objects.filter(
        user=user, 
        status="PENDING",
        created_at__gte=timeout_threshold
    ).first()
    
    if existing_pending_task:
        # Calculate how long the task has been running
        task_age = timezone.now() - existing_pending_task.created_at
        minutes_running = int(task_age.total_seconds() / 60)
        
        return JsonResponse({
            "error": f"There is already one video in generation. Task has been running for {minutes_running} minutes. Try again later!"
        }, status=429)
    
    subscription.campaigns -= 1
    subscription.save()
    media = GeneratedMedia.objects.create(
        user=user,
        file="",  # Will be set after successful processing
        file_type="video",
        prompt="",  # Regular videos don't use prompts, but field is required
        status="PENDING"
    )

    try:
        task = process_ad_video_task.delay(media.id, user.id, hook, avatar_url, demo_url, found_demo, alignment)
        media.task_id = task.id
        media.save()
        
        return JsonResponse({
            "message": "Video processing started",
            "media_id": media.id,
            "task_id": task.id
        }, status=202)
    except Exception as e:
        # If task creation fails, revert the subscription deduction and delete the media
        subscription.campaigns += 1
        subscription.save()
        media.delete()
        
        return JsonResponse({
            "error": f"Failed to start video processing: {str(e)}"
        }, status=500)

@csrf_exempt
def create_UGC_ad_video(request):
    if request.method != 'POST':
        return JsonResponse({"error": "Only POST method allowed"}, status=405)
    
    data = json.loads(request.body)
    email = data.get("email")
    hook = data.get("hook")
    avatar_url = data.get("avatar_url")
    demo_url = data.get("demo_url")
    alignment = data.get("alignment")
    temp_id = data.get("temp_id")  # Get temporary ID from frontend
    sound_id = data.get("sound_id")  # TikTok sound ID
    user_audio_id = data.get("user_audio_id")  # User audio ID
    found_demo = demo_url != ""

    if not email:
        return JsonResponse({"error": "Email not found"}, status=400)

    try:
        user = User.objects.get(email=email)
    except User.DoesNotExist:
        return JsonResponse({"error": "User not found"}, status=404)

    try:
        subscription = Subscription.objects.get(user_id=user.id)
        subscription_video_count = subscription.campaigns
        if subscription_video_count == 0:
            return JsonResponse({"error": "Videos limit exceeded, please upgrade subscription!"}, status=400)
    except User.DoesNotExist:
        return JsonResponse({"error": "User not found"}, status=404)
    
    if not avatar_url and not demo_url:
        return JsonResponse({"error": "Provide at least demo video or avatar video"}, status=400)

    # Check for existing pending tasks and handle stuck tasks
    from django.utils import timezone
    from datetime import timedelta
    
    # Define timeout for stuck tasks (30 minutes)
    timeout_threshold = timezone.now() - timedelta(minutes=30)
    
    # Check for stuck tasks (PENDING for more than 30 minutes) and mark them as failed
    stuck_tasks = GeneratedUGCMedia.objects.filter(
        user=user, 
        status="PENDING",
        created_at__lt=timeout_threshold
    )
    
    for stuck_task in stuck_tasks:
        stuck_task.status = "FAILED"
        stuck_task.save()
        print(f"Marked stuck task {stuck_task.id} as FAILED for user {user.id}")
    
    # Now check for truly active pending tasks (created within the last 30 minutes)
    existing_pending_task = GeneratedUGCMedia.objects.filter(
        user=user, 
        status="PENDING",
        created_at__gte=timeout_threshold
    ).first()
    
    if existing_pending_task:
        # Calculate how long the task has been running
        task_age = timezone.now() - existing_pending_task.created_at
        minutes_running = int(task_age.total_seconds() / 60)
        
        return JsonResponse({
            "error": f"There is already one video in generation. Task has been running for {minutes_running} minutes. Try again later!"
        }, status=429)
    
    subscription.campaigns -= 1
    subscription.save()
    media = GeneratedUGCMedia.objects.create(
        user=user,
        file="",  # Will be set after successful processing
        file_type="video",
        prompt="",  # UGC videos don't use prompts, but field is required
        hook=hook or "",  # Set the hook from request
        status="PENDING",
        temp_id=temp_id  # Store the temporary ID
    )

    try:
        # Call task with proper keyword arguments to ensure correct parameter mapping
        task = process_ugc_video_task.delay(
            media.id, 
            user.id, 
            hook, 
            avatar_url, 
            demo_url, 
            found_demo, 
            alignment,
            sound_id=sound_id,
            user_audio_id=user_audio_id
        )
        media.task_id = task.id
        media.save()
        
        return JsonResponse({
            "message": "Video processing started",
            "media_id": media.id,
            "task_id": task.id
        }, status=202)
    except Exception as e:
        # If task creation fails, revert the subscription deduction and delete the media
        subscription.campaigns += 1
        subscription.save()
        media.delete()
        
        return JsonResponse({
            "error": f"Failed to start video processing: {str(e)}"
        }, status=500)

@csrf_exempt
@jwt_auth_required
def create_new_product(request):
    if request.method != 'POST':
        return JsonResponse({"error": "Only POST method allowed"}, status=405)

    data = json.loads(request.body)
    email = data.get('email')
    if not email:
        return JsonResponse({"error": "Email not found"}, status=400)
    try:
        user = User.objects.get(email=email)
    except User.DoesNotExist:
        return JsonResponse({"error": "User not found"}, status=404)
    print("name", request.body)
    name = data.get('name')
    description = data.get('description')
    if name and description:
        product = Products.objects.filter(name=name)
        if product.exists():
            return JsonResponse({"error": "Product with this name already exists!"}, status=400)
        product = Products.objects.create(user=user, name=name, description=description, created_at=datetime.now())
        return JsonResponse({"id": product.id, "name": product.name, "description": product.description}, status=201)
    else:
        return JsonResponse({"error": "Name or description not provided for product"}, status=400)

@csrf_exempt
@jwt_auth_required
def get_all_user_products(request):
    if request.method != 'POST':
        return JsonResponse({"error": "Only POST method allowed"}, status=405)

    data = json.loads(request.body)
    email = data.get('email')
    if not email:
        return JsonResponse({"error": "Email not found"}, status=400)
    try:
        user = User.objects.get(email=email)
    except User.DoesNotExist:
        return JsonResponse({"error": "User not found"}, status=404)
    
    products = Products.objects.filter(user=user)
    product_list = [{"id": p.id, "name": p.name, "description": p.description} for p in products]
    return JsonResponse({"products": product_list}, status=200)


@csrf_exempt
@jwt_auth_required
def delete_product(request, product_id):
    if request.method != 'DELETE':
        return JsonResponse({"error": "Only POST method allowed"}, status=405)

    data = json.loads(request.body)
    email = data.get('email')
    if not email:
        return JsonResponse({"error": "Email not found"}, status=400)
    try:
        user = User.objects.get(email=email)
    except User.DoesNotExist:
        return JsonResponse({"error": "User not found"}, status=404)

    try:
        product = Products.objects.get(id=product_id, user=user)
        product.delete()
        return JsonResponse({"message": "Product deleted successfully"}, status=200)
    except Products.DoesNotExist:
        return JsonResponse({"error": "Product not found"}, status=404)


@csrf_exempt
@jwt_auth_required
def create_product_hooks(request):
    if request.method != 'POST':
        return JsonResponse({"error": "Only POST method allowed"}, status=405)

    data = json.loads(request.body)
    email = data.get('email')
    product_id = data.get('product_id')
    text = data.get('text')
    if not email:
        return JsonResponse({"error": "Email not found"}, status=400)
    try:
        user = User.objects.get(email=email)
    except User.DoesNotExist:
        return JsonResponse({"error": "User not found"}, status=404)
    
    if not product_id or not text:
        return JsonResponse({"error": "Product id or text not found"}, status=404)
    
    try:
        product = Products.objects.get(id=product_id, user=user)
        hook_ = ProductHooks.objects.filter(Products=product, text=text)
        if hook_.exists():
            return JsonResponse({"error": "Hook with same text and product already created!"}, status=400)
    except Products.DoesNotExist:
        return JsonResponse({"error": "Product not found"}, status=404)
    
    hook = ProductHooks.objects.create(Products=product, text=text, created_at=datetime.now())
    return JsonResponse({"id": hook.id, "text": hook.text}, status=201)


@csrf_exempt
@jwt_auth_required
def delete_product_hooks(request, hook_id):
    if request.method != 'DELETE':
        return JsonResponse({"error": "Only DELETE method allowed"}, status=405)

    data = json.loads(request.body)
    email = data.get('email')
    if not email:
        return JsonResponse({"error": "Email not found"}, status=400)
    try:
        user = User.objects.get(email=email)
    except User.DoesNotExist:
        return JsonResponse({"error": "User not found"}, status=404)

    try:
        hook = ProductHooks.objects.get(id=hook_id, Products__user=user)
        hook.delete()
        return JsonResponse({"message": "Hook deleted successfully"}, status=200)
    except ProductHooks.DoesNotExist:
        return JsonResponse({"error": "Hook not found"}, status=404)


@csrf_exempt
@jwt_auth_required
def get_all_product_hooks(request):
    if request.method != 'POST':
        return JsonResponse({"error": "Only POST method allowed"}, status=405)

    data = json.loads(request.body)
    email = data.get('email')
    product_id = data.get('product_id')
    if not email:
        return JsonResponse({"error": "Email not found"}, status=400)
    try:
        user = User.objects.get(email=email)
    except User.DoesNotExist:
        return JsonResponse({"error": "User not found"}, status=404)

    try:
        product = Products.objects.get(id=product_id, user=user)
    except Products.DoesNotExist:
        return JsonResponse({"error": "Product not found"}, status=404)

    hooks = ProductHooks.objects.filter(Products=product).order_by('-created_at')
    hook_list = [{"id": h.id, "text": h.text} for h in hooks]
    return JsonResponse({"hooks": hook_list}, status=200)

@csrf_exempt
@jwt_auth_required
def edit_hook(request):
    if request.method != 'POST':
        return JsonResponse({"error": "Only POST method allowed"}, status=405)
    data = json.loads(request.body)
    email = data.get('email')
    hook_id = data.get('hook_id')
    text = data.get('text')
    if not email:
        return JsonResponse({"error": "Email not found"}, status=400)
    try:
        user = User.objects.get(email=email)
    except User.DoesNotExist:
        return JsonResponse({"error": "User not found"}, status=404)
    
    if not hook_id or not text: 
        return JsonResponse({"error": "Hook id and text required."}, status=400)
    
    try:
        hook = ProductHooks.objects.get(id=hook_id)
        hook.text = text
        hook.save()
        return JsonResponse({"message": "Hook updated successfully"}, status=200)
    except ProductHooks.DoesNotExist:
        return JsonResponse({"error": "Hook not found"}, status=404)

@csrf_exempt
@jwt_auth_required
def edit_product(request):
    if request.method != 'POST':
        return JsonResponse({"error": "Only POST method allowed"}, status=405)
    data = json.loads(request.body)
    email = data.get('email')
    product_id = data.get('product_id')
    name = data.get('name')
    description = data.get('description')
    if not email:
        return JsonResponse({"error": "Email not found"}, status=400)
    try:
        user = User.objects.get(email=email)
    except User.DoesNotExist:
        return JsonResponse({"error": "User not found"}, status=404)
    
    if not product_id or not description: 
        return JsonResponse({"error": "Product id and text required."}, status=400)
    
    try:
        product = Products.objects.get(id=product_id)
        product.name = name
        product.description = description
        product.save()
        return JsonResponse({"message": "Product updated successfully"}, status=200)
    except ProductHooks.DoesNotExist:
        return JsonResponse({"error": "Product not found"}, status=404)

@csrf_exempt
@jwt_auth_required
def generate_hooks(request):
    if request.method != 'POST':
        return JsonResponse({"error": "Only POST method allowed"}, status=405)
    data = json.loads(request.body)
    email = data.get('email')
    product_id = data.get('product_id')
    product = Products.objects.filter(id=product_id)
    
    if not email:
        return JsonResponse({"error": "Email not found"}, status=400)
    try:
        user = User.objects.get(email=email)
    except User.DoesNotExist:
        return JsonResponse({"error": "User not found"}, status=404)
    
    try:
        product = Products.objects.get(id=product_id)
    except Products.DoesNotExist:
        return JsonResponse({"error": "Product not found"}, status=404)

    openai.api_key = os.getenv("OPENAI_API_KEY")
    prompt = (
        f"Generate 5 short, emotionally engaging viral hooks for a short-form video. "
        f"The topic is: '{product.name}'.\n"
        "Each hook should:\n"
        "- Be under 15 words\n"
        "- Capture attention in the first 3 seconds\n"
        "- Be written for TikTok/YouTube Shorts/Instagram Reels\n"
        "- Include curiosity, urgency, or shock factor where possible\n"
        "\nReturn only the hooks as a numbered list."
    )

    try:
        response = openai.ChatCompletion.create(
            model="gpt-3.5-turbo",
            messages=[
                {"role": "user", "content": prompt}
            ],
            temperature=0.8,
            max_tokens=200,
        )

        hooks_text = response['choices'][0]['message']['content']
        hooks = hooks_text.split("\n")

    except Exception as e:
        print("Error generating hooks:", e)
        return []

    
    cleaned_list = [item.split('. ', 1)[1].strip('"') for item in hooks]
    saved_hooks = []
    for hook_text in cleaned_list:
        hook_entry = ProductHooks.objects.create(Products=product, text=hook_text)
        saved_hooks.append(hook_entry.text)

    return JsonResponse({
        "message": "Hooks generated and saved successfully.",
        "hooks": saved_hooks
    })

@csrf_exempt
@jwt_auth_required
def get_all_campaigns(request):
    if request.method != "POST":
        return JsonResponse({"error": "Only POST method allowed"}, status=405)
    
    data = json.loads(request.body)
    email = data.get('email')
    
    if not email:
        return JsonResponse({"error": "Email not found"}, status=400)
    try:
        user = User.objects.get(email=email)
    except User.DoesNotExist:
        return JsonResponse({"error": "User not found"}, status=404)
    
    campaigns_qs = Campaigns.objects.filter(user=user).select_related('selected_tiktok_account').order_by('-created_at')
    
    campaigns_list = []
    for campaign in campaigns_qs:
        campaign_data = {
            'id': campaign.id,
            'task_id': campaign.task_id,
            'name': campaign.name,
            'caption': campaign.description,
            'status': campaign.status,
            'next_video_interval': campaign.next_video_interval,
            'created_at': campaign.created_at,
            'product_id': campaign.product_id,
            'user_id': campaign.user_id,
            'selected_tiktok_account': None,
            'api_type':campaign.api_type
        }
        
        # Add selected TikTok account information
        if campaign.selected_tiktok_account:
            campaign_data['selected_tiktok_account'] = {
                'id': campaign.selected_tiktok_account.id,
                'username': campaign.selected_tiktok_account.username,
                'avatar_url': campaign.selected_tiktok_account.avatar_url,
                'account': campaign.selected_tiktok_account.account
            }
        
        # Add hooks information for the campaign
        hooks_list = []
        
        # Prioritize campaign-specific hooks if they exist
        if campaign.hooks:
            for i, hook_text in enumerate(campaign.hooks):
                hooks_list.append({
                    'id': f"campaign_{campaign.id}_{i}",  # Use campaign-based ID for custom hooks
                    'text': hook_text,
                    'created_at': campaign.created_at.isoformat(),  # Use campaign creation date
                    'source': 'campaign'
                })
        # Fallback to product hooks if no campaign-specific hooks
        elif campaign.product:
            hooks = ProductHooks.objects.filter(Products=campaign.product).order_by('-created_at')
            for hook in hooks:
                hooks_list.append({
                    'id': hook.id,
                    'text': hook.text,
                    'created_at': hook.created_at.isoformat(),
                    'source': 'product'
                })
        campaign_data['hooks'] = hooks_list
        
        campaigns_list.append(campaign_data)
    
    return JsonResponse({'campaigns': campaigns_list})

@csrf_exempt
@jwt_auth_required
def create_campaign(request):
    if request.method != "POST":
        return JsonResponse({"error": "Only POST method allowed"}, status=405)
    
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    email = data.get('email')
    product_id = data.get('productId')
    
    # Accept both single IDs (for backward compatibility) and arrays
    demo_id = data.get('demoId')
    video_id = data.get('videoId')
    uploaded_video_id = data.get('uploadedVideoId')
    
    # Accept arrays of video IDs
    ugc_video_ids = data.get('ugcVideoIds', [])
    demo_video_ids = data.get('demoVideoIds', [])
    uploaded_video_ids = data.get('uploadedVideoIds', [])
    default_avatar_ids = data.get('defaultAvatarIds', [])
    api_type = data.get('api_type')
    if not email:
        return JsonResponse({"error": "Email not provided"}, status=400)
    
    try:
        user = User.objects.get(email=email)
    except User.DoesNotExist:
        return JsonResponse({"error": "User not found"}, status=404)
    
    try:
        product = Products.objects.get(id=product_id) if product_id else None
    except Products.DoesNotExist:
        return JsonResponse({"error": "Product not found"}, status=404)

    # For backward compatibility, still check individual video IDs
    try:
        demo = DemoVideos.objects.get(id=demo_id) if demo_id else None
    except DemoVideos.DoesNotExist:
        return JsonResponse({"error": "Demo not found"}, status=404)

    try:
        video = GeneratedMedia.objects.get(id=video_id) if video_id else None
    except GeneratedMedia.DoesNotExist:
        return JsonResponse({"error": "Video not found"}, status=404)

    try:
        uploaded_video = UploadedVideos.objects.get(id=uploaded_video_id) if uploaded_video_id else None
    except UploadedVideos.DoesNotExist:
        return JsonResponse({"error": "Uploaded video not found"}, status=404)

    # Validate video arrays
    ugc_videos = []
    if ugc_video_ids:
        ugc_videos = GeneratedMedia.objects.filter(id__in=ugc_video_ids, user=user)
        if len(ugc_videos) != len(ugc_video_ids):
            return JsonResponse({"error": "Some UGC videos not found"}, status=404)

    demo_videos = []
    if demo_video_ids:
        demo_videos = DemoVideos.objects.filter(id__in=demo_video_ids, user=user)
        if len(demo_videos) != len(demo_video_ids):
            return JsonResponse({"error": "Some demo videos not found"}, status=404)

    uploaded_videos = []
    if uploaded_video_ids:
        uploaded_videos = UploadedVideos.objects.filter(id__in=uploaded_video_ids, user=user)
        if len(uploaded_videos) != len(uploaded_video_ids):
            return JsonResponse({"error": "Some uploaded videos not found"}, status=404)

    default_avatars = []
    if default_avatar_ids:
        default_avatars = DefaultAvatars.objects.filter(id__in=default_avatar_ids)
        if len(default_avatars) != len(default_avatar_ids):
            return JsonResponse({"error": "Some default avatars not found"}, status=404)

    # Check for existing pending tasks and handle stuck tasks
    from django.utils import timezone
    from datetime import timedelta
    
    # Define timeout for stuck tasks (30 minutes)
    timeout_threshold = timezone.now() - timedelta(minutes=30)
    
    # Check for stuck tasks (PENDING for more than 30 minutes) and mark them as failed
    stuck_tasks = Campaigns.objects.filter(
        user=user, 
        status="PENDING",
        created_at__lt=timeout_threshold
    )
    
    for stuck_task in stuck_tasks:
        stuck_task.status = "FAILED"
        stuck_task.save()
        print(f"Marked stuck campaign task {stuck_task.id} as FAILED for user {user.id}")
    
    # Now check for truly active pending tasks (created within the last 30 minutes)
    existing_pending_task = Campaigns.objects.filter(
        user=user, 
        status="PENDING",
        created_at__gte=timeout_threshold
    ).first()
    
    if existing_pending_task:
        # Calculate how long the task has been running
        task_age = timezone.now() - existing_pending_task.created_at
        minutes_running = int(task_age.total_seconds() / 60)
        
        return JsonResponse({
            "error": f"There is already one campaign video in generation. Task has been running for {minutes_running} minutes. Try again later!"
        }, status=429)
    
    # Get selected TikTok account from request data
    selected_tiktok_account_id = data.get('selected_tiktok_account_id')
    selected_tiktok_account = None
    
    if selected_tiktok_account_id:
        try:
            selected_tiktok_account = UserTikTokAccounts.objects.get(
                id=selected_tiktok_account_id, 
                user=user
            )
        except UserTikTokAccounts.DoesNotExist:
            # If selected account doesn't exist, use user's default selected account
            selected_tiktok_account = user.selected_account
    
    # If no selected account, use user's default selected account
    if not selected_tiktok_account:
        selected_tiktok_account = user.selected_account
    
    # Set next posting time to 2 minutes from now in Asia/Karachi timezone
    
    
    # Get the Asia/Karachi timezone
    karachi_tz = pytz.timezone('Asia/Karachi')
    
    # Get current time in Karachi timezone
    current_time_karachi = timezone.now().astimezone(karachi_tz)
    
    # Add 2 minutes to current time
    next_post_time = current_time_karachi + timedelta(minutes=60)

    # Dynamically calculate the video generation time: 2 minutes before the next_post_time
    video_generation_time = next_post_time - timedelta(minutes=2)

    next_interval = [next_post_time.strftime("%H:%M")]
    
    campaign = Campaigns.objects.create(
        product=product,
        user=user,
        demo=demo,
        video=video,
        uploaded_video=uploaded_video,
        account = "No Account",
        next_video_interval = next_interval,
        name=data.get("name", "Untitled Campaign"),
        description=data.get("description", ""),
        status="PENDING",
        selected_tiktok_account=selected_tiktok_account,
        needs_fresh_video=True,  # New campaigns need fresh video generation
        api_type = api_type
    )
    
    # Add video arrays to the campaign
    if ugc_videos:
        campaign.ugc_videos.set(ugc_videos)
    if demo_videos:
        campaign.demo_videos.set(demo_videos)
    if uploaded_videos:
        campaign.uploaded_videos.set(uploaded_videos)
    if default_avatars:
        campaign.default_avatars.set(default_avatars)

    # Prepare task parameters - only pass valid IDs
    task_video_id = video_id if video_id else None
    task_demo_id = demo.id if demo else None
    task_uploaded_video_id = uploaded_video.id if uploaded_video else None
    
    try:
        from .tasks import process_campaign_video_task
        # task = process_campaign_video_task.delay(
        #     campaign.id, 
        #     task_video_id, 
        #     task_demo_id,
        #     task_uploaded_video_id
        # )

        video_generation_time_utc = video_generation_time.astimezone(pytz.UTC)
        # Adjust task to be scheduled based on the video generation time
        task = process_campaign_video_task.apply_async(
            args=[campaign.id, task_video_id, task_demo_id, task_uploaded_video_id],
            eta=video_generation_time_utc  # Delay for 2 minutes before the next post time
        )

        print(task,"task")
        campaign.task_id = task.id
        campaign.save()
        
    except Exception as e:
        # If task creation fails, delete the campaign and return error
        campaign.delete()
        return JsonResponse({
            "error": f"Failed to start video processing: {str(e)}"
        }, status=500)

    return JsonResponse({
        "message": "Video processing started",
        "campaign_id": campaign.id,
        "task_id": task.id,
        "caption": campaign.description
    }, status=202)

@csrf_exempt
@jwt_auth_required
def update_campaign(request, campaign_id):
    if request.method != "PATCH":
        return JsonResponse({"error": "Only PATCH method allowed"}, status=405)

    try:
        campaign = Campaigns.objects.get(id=campaign_id)
    except Campaigns.DoesNotExist:
        return JsonResponse({"error": "Campaign not found"}, status=404)

    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    # Optional relationships
    if 'productId' in data:
        try:
            campaign.product = Products.objects.get(id=data['productId'])
        except Products.DoesNotExist:
            return JsonResponse({"error": "Product not found"}, status=404)

    if 'demoId' in data:
        try:
            campaign.demo = DemoVideos.objects.get(id=data['demoId'])
        except DemoVideos.DoesNotExist:
            return JsonResponse({"error": "Demo not found"}, status=404)

    if 'videoId' in data:
        try:
            campaign.video = GeneratedMedia.objects.get(id=data['videoId'])
        except GeneratedMedia.DoesNotExist:
            return JsonResponse({"error": "Video not found"}, status=404)

    if 'uploadedVideoId' in data:
        try:
            campaign.uploaded_video = UploadedVideos.objects.get(id=data['uploadedVideoId'])
        except UploadedVideos.DoesNotExist:
            return JsonResponse({"error": "Uploaded video not found"}, status=404)

    # Handle video arrays updates
    if 'ugcVideoIds' in data:
        ugc_video_ids = data['ugcVideoIds']
        if ugc_video_ids:
            ugc_videos = GeneratedMedia.objects.filter(id__in=ugc_video_ids, user=campaign.user)
            if len(ugc_videos) != len(ugc_video_ids):
                return JsonResponse({"error": "Some UGC videos not found"}, status=404)
            campaign.ugc_videos.set(ugc_videos)
        else:
            campaign.ugc_videos.clear()

    if 'demoVideoIds' in data:
        demo_video_ids = data['demoVideoIds']
        if demo_video_ids:
            demo_videos = DemoVideos.objects.filter(id__in=demo_video_ids, user=campaign.user)
            if len(demo_videos) != len(demo_video_ids):
                return JsonResponse({"error": "Some demo videos not found"}, status=404)
            campaign.demo_videos.set(demo_videos)
        else:
            campaign.demo_videos.clear()

    if 'uploadedVideoIds' in data:
        uploaded_video_ids = data['uploadedVideoIds']
        if uploaded_video_ids:
            uploaded_videos = UploadedVideos.objects.filter(id__in=uploaded_video_ids, user=campaign.user)
            if len(uploaded_videos) != len(uploaded_video_ids):
                return JsonResponse({"error": "Some uploaded videos not found"}, status=404)
            campaign.uploaded_videos.set(uploaded_videos)
        else:
            campaign.uploaded_videos.clear()

    if 'defaultAvatarIds' in data:
        default_avatar_ids = data['defaultAvatarIds']
        if default_avatar_ids:
            default_avatars = DefaultAvatars.objects.filter(id__in=default_avatar_ids)
            if len(default_avatars) != len(default_avatar_ids):
                return JsonResponse({"error": "Some default avatars not found"}, status=404)
            campaign.default_avatars.set(default_avatars)
        else:
            campaign.default_avatars.clear()

    # Handle sound arrays updates
    if 'tiktokSoundIds' in data:
        tiktok_sound_ids = data['tiktokSoundIds']
        if tiktok_sound_ids:
            tiktok_sounds = TikTokSound.objects.filter(id__in=tiktok_sound_ids)
            if len(tiktok_sounds) != len(tiktok_sound_ids):
                return JsonResponse({"error": "Some TikTok sounds not found"}, status=404)
            campaign.tiktok_sounds.set(tiktok_sounds)
        else:
            campaign.tiktok_sounds.clear()

    if 'userAudioIds' in data:
        user_audio_ids = data['userAudioIds']
        if user_audio_ids:
            user_audios = UserAudio.objects.filter(id__in=user_audio_ids, user=campaign.user)
            if len(user_audios) != len(user_audio_ids):
                return JsonResponse({"error": "Some user audios not found"}, status=404)
            campaign.user_audios.set(user_audios)
        else:
            campaign.user_audios.clear()

    if 'name' in data:
        campaign.name = data['name']
    
    if 'description' in data:
        campaign.description = data['description']

    if 'account' in data:
        campaign.account = data['account']

    if 'api_type' in data:
        campaign.api_type = data['api_type']

    if 'selected_tiktok_account_id' in data:
        selected_tiktok_account_id = data['selected_tiktok_account_id']
        if selected_tiktok_account_id:
            try:
                selected_tiktok_account = UserTikTokAccounts.objects.get(
                    id=selected_tiktok_account_id, 
                    user=campaign.user
                )
                campaign.selected_tiktok_account = selected_tiktok_account
            except UserTikTokAccounts.DoesNotExist:
                return JsonResponse({"error": "Selected TikTok account not found"}, status=404)
        else:
            # If no account selected, use user's default selected account
            campaign.selected_tiktok_account = campaign.user.selected_account

    if 'status' in data:
        if data['status'] == "RUNNING" or data['status'] == "PAUSED":
            campaign.status = data['status']
        else:
            return JsonResponse({"error": "Invalid status value"}, status=400)

    if 'next_video_interval' in data:
        intervals = data['next_video_interval']
        if isinstance(intervals, list) and all(isinstance(i, str) and ':' in i for i in intervals):
            # Clean up old scheduled tasks for this campaign before creating new ones
            cleanup_campaign_tasks(campaign.id)
            
            campaign.next_video_interval = intervals
            # Reset campaign status to RUNNING after schedule update
            campaign.status = 'RUNNING'
            # Mark that campaign needs fresh video generation for the new schedule
            campaign.needs_fresh_video = True
            # Reset last_posted_at to allow posting at new scheduled times
            campaign.last_posted_at = None
            campaign.save()

            # NOTE: Individual campaign scheduling is disabled to prevent double posting
            # The bulk posting system (post_video_task) handles all campaign posting
            # and includes proper video generation logic
            # Clean up any existing individual tasks for this campaign to prevent conflicts
            cleanup_campaign_tasks(campaign.id)
            print(f"Campaign {campaign.id} scheduled for bulk posting at intervals: {intervals}")
        else:
            return JsonResponse({"error": "Invalid format for next_video_interval. Must be a list of time strings like ['13:00', '02:00']."}, status=400)

    campaign.save()
    # Exclude ManyToMany fields that can't be JSON serialized
    campaign_data = model_to_dict(campaign, exclude=['ugc_videos', 'demo_videos', 'uploaded_videos', 'default_avatars', 'tiktok_sounds', 'user_audios'])
    
    # Add video arrays information (serializable IDs only)
    campaign_data['ugc_video_ids'] = list(campaign.ugc_videos.values_list('id', flat=True))
    campaign_data['demo_video_ids'] = list(campaign.demo_videos.values_list('id', flat=True))
    campaign_data['uploaded_video_ids'] = list(campaign.uploaded_videos.values_list('id', flat=True))
    campaign_data['default_avatar_ids'] = list(campaign.default_avatars.values_list('id', flat=True))
    
    # Add sound arrays information (serializable IDs only)
    campaign_data['tiktok_sound_ids'] = list(campaign.tiktok_sounds.values_list('id', flat=True))
    campaign_data['user_audio_ids'] = list(campaign.user_audios.values_list('id', flat=True))
    
    # Change description to caption in response
    if 'description' in campaign_data:
        campaign_data['caption'] = campaign_data.pop('description')
    return JsonResponse(campaign_data, safe=False, status=200)

@csrf_exempt
@jwt_auth_required
def get_campaign_by_id(request, campaign_id):
    if request.method != "GET":
        return JsonResponse({"error": "Only GET method allowed"}, status=405)

    try:
        # Get pagination parameters
        page = int(request.GET.get('page', 1))
        page_size = int(request.GET.get('page_size', 8))
        
        # Validate pagination parameters
        if page < 1:
            page = 1
        if page_size < 1 or page_size > 50:  # Set reasonable limits
            page_size = 8
            
        presigned_url = ""
        campaign = Campaigns.objects.get(id=campaign_id)
        # Exclude ManyToMany fields that can't be JSON serialized
        campaign_data = model_to_dict(campaign, exclude=['ugc_videos', 'demo_videos', 'uploaded_videos', 'default_avatars', 'tiktok_sounds', 'user_audios'])
        # Change description to caption in response
        if 'description' in campaign_data:
            campaign_data['caption'] = campaign_data.pop('description')
        
        # Add hooks information for the campaign
        hooks_list = []
        
        # Prioritize campaign-specific hooks if they exist
        if campaign.hooks:
            for i, hook_text in enumerate(campaign.hooks):
                hooks_list.append({
                    'id': f"campaign_{campaign.id}_{i}",  # Use campaign-based ID for custom hooks
                    'text': hook_text,
                    'created_at': campaign.created_at.isoformat(),  # Use campaign creation date
                    'source': 'campaign'
                })
        # Fallback to product hooks if no campaign-specific hooks
        elif campaign.product:
            hooks = ProductHooks.objects.filter(Products=campaign.product).order_by('-created_at')
            for hook in hooks:
                hooks_list.append({
                    'id': hook.id,
                    'text': hook.text,
                    'created_at': hook.created_at.isoformat(),
                    'source': 'product'
                })
        campaign_data['hooks'] = hooks_list
        
        # Add generated videos information with pagination
        generated_videos_list = []
        total_videos = 0
        
        if campaign.generated_video_ids:
            client = Minio(
                ENDPOINT_HETZNER,
                access_key=ACCESS_KEY_HETZNER,
                secret_key=SECRET_KEY_HETZNER,
                secure=True
            )
            
            # Calculate pagination
            total_videos = len(campaign.generated_video_ids)
            start_index = (page - 1) * page_size
            end_index = start_index + page_size
            
            # Get paginated video IDs
            paginated_video_ids = campaign.generated_video_ids[start_index:end_index]
            
            for video_id in paginated_video_ids:
                try:
                    generated_video = GeneratedMedia.objects.get(id=video_id)
                    video_url = ""
                    if generated_video.status == "SUCCEEDED":
                        video_url = client.presigned_get_object(BUCKET_HETZNER, generated_video.file)
                    
                    generated_videos_list.append({
                        'id': generated_video.id,
                        'status': generated_video.status,
                        'url': video_url,
                        'file': generated_video.file,
                        'created_at': generated_video.created_at.isoformat(),
                        'duration': generated_video.duration
                    })
                except GeneratedMedia.DoesNotExist:
                    # Video might have been deleted, skip it
                    continue
        
        campaign_data['generated_videos'] = generated_videos_list
        
        # Add pagination metadata
        total_pages = (total_videos + page_size - 1) // page_size  # Ceiling division
        campaign_data['pagination'] = {
            'current_page': page,
            'page_size': page_size,
            'total_videos': total_videos,
            'total_pages': total_pages,
            'has_next': page < total_pages,
            'has_previous': page > 1
        }
        
        # Add video arrays information (serializable IDs only)
        campaign_data['ugc_video_ids'] = list(campaign.ugc_videos.values_list('id', flat=True))
        campaign_data['demo_video_ids'] = list(campaign.demo_videos.values_list('id', flat=True))
        campaign_data['uploaded_video_ids'] = list(campaign.uploaded_videos.values_list('id', flat=True))
        campaign_data['default_avatar_ids'] = list(campaign.default_avatars.values_list('id', flat=True))
        
        # Add sound arrays information with full details
        tiktok_sounds_list = []
        user_audios_list = []
        
        # Get TikTok sounds with full details
        for sound in campaign.tiktok_sounds.all():
            try:
                audio_url = client.presigned_get_object(BUCKET_HETZNER, sound.audio_file)
                image_url = client.presigned_get_object(BUCKET_HETZNER, sound.image)
                tiktok_sounds_list.append({
                    'id': sound.id,
                    'name': sound.name,
                    'audio_file': sound.audio_file,
                    'audio_url': audio_url,
                    'image': sound.image,
                    'image_url': image_url,
                    'created_at': sound.created_at.isoformat(),
                    'updated_at': sound.updated_at.isoformat()
                })
            except Exception as e:
                print(f"Error getting TikTok sound {sound.id}: {str(e)}")
                continue
        
        # Get user audios with full details
        for audio in campaign.user_audios.all():
            try:
                audio_url = client.presigned_get_object(BUCKET_HETZNER, audio.audio_file)
                user_audios_list.append({
                    'id': audio.id,
                    'name': audio.name,
                    'audio_file': audio.audio_file,
                    'audio_url': audio_url,
                    'file_size': audio.file_size,
                    'duration': audio.duration,
                    'created_at': audio.created_at.isoformat(),
                    'updated_at': audio.updated_at.isoformat()
                })
            except Exception as e:
                print(f"Error getting user audio {audio.id}: {str(e)}")
                continue
        
        campaign_data['tiktok_sounds'] = tiktok_sounds_list
        campaign_data['user_audios'] = user_audios_list
        
        if campaign.status == "SUCCEEDED" or campaign.status == "RUNNING":
            client = Minio(
                ENDPOINT_HETZNER,
                access_key=ACCESS_KEY_HETZNER,
                secret_key=SECRET_KEY_HETZNER,
                secure=True
            )
            presigned_url = client.presigned_get_object(BUCKET_HETZNER, campaign.file)
        campaign_data['url']= presigned_url
        return JsonResponse(campaign_data, safe=False, status=200)
        
    except Campaigns.DoesNotExist:
        return JsonResponse({"error": "Campaign not found"}, status=404)
    except ValueError:
        return JsonResponse({"error": "Invalid pagination parameters"}, status=400)
    
@csrf_exempt
@jwt_auth_required
def delete_campaign(request, campaign_id):
    """
    Comprehensive campaign deletion that cleans up all associated resources:
    - Database records
    - Scheduled periodic tasks
    - Running Celery tasks
    - Temporary files
    - MinIO objects (optional)
    """
    if request.method != "DELETE":
        return JsonResponse({"error": "Only DELETE method allowed"}, status=405)
    
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)
    
    email = data.get('email')
    if not email:
        return JsonResponse({"error": "Email not found"}, status=400)
    
    try:
        user = User.objects.get(email=email)
    except User.DoesNotExist:
        return JsonResponse({"error": "User not found"}, status=404)
    
    try:
        # Get campaign and verify ownership
        campaign = Campaigns.objects.get(id=campaign_id, user=user)
    except Campaigns.DoesNotExist:
        return JsonResponse({"error": "Campaign not found or access denied"}, status=404)
    
    # Store campaign info for logging
    campaign_info = {
        'id': campaign.id,
        'name': campaign.name,
        'status': campaign.status,
        'task_id': campaign.task_id,
        'file': campaign.file,
        'next_video_interval': campaign.next_video_interval
    }
    
    try:
        # Step 1: Revoke any running Celery tasks for this campaign
        if campaign.task_id:
            try:
                from celery import current_app
                current_app.control.revoke(campaign.task_id, terminate=True)
                print(f"✅ Revoked Celery task {campaign.task_id} for campaign {campaign.id}")
            except Exception as e:
                print(f"⚠️ Warning: Could not revoke Celery task {campaign.task_id}: {str(e)}")
        
        # Step 2: Clean up scheduled periodic tasks
        try:
            from .scheduler import cleanup_campaign_tasks
            cleanup_campaign_tasks(campaign.id)
            print(f"✅ Cleaned up periodic tasks for campaign {campaign.id}")
        except Exception as e:
            print(f"⚠️ Warning: Could not clean up periodic tasks: {str(e)}")
        
        # Step 3: Clean up temporary files
        try:
            import os
            from .helpers.create_video import remove_folders_and_files
            
            # Clean up campaign-specific temporary directory
            BASE_DIR = os.path.dirname(os.path.abspath(__file__))
            campaign_dir = os.path.join(BASE_DIR, "tmp_videos", "campaigns", f"{user.id}_{campaign.id}")
            
            if os.path.exists(campaign_dir):
                remove_folders_and_files(campaign_dir)
                print(f"✅ Cleaned up temporary files for campaign {campaign.id}")
            else:
                print(f"ℹ️ No temporary files found for campaign {campaign.id}")
        except Exception as e:
            print(f"⚠️ Warning: Could not clean up temporary files: {str(e)}")
        
        # Step 4: Clean up MinIO objects (optional - based on user preference)
        cleanup_minio = data.get('cleanup_minio', False)  # Default to False for safety
        if cleanup_minio and campaign.file:
            try:
                from minio import Minio
                import os
                
                ENDPOINT_HETZNER = os.getenv('ENDPOINT_HETZNER')
                ACCESS_KEY_HETZNER = os.getenv('ACCESS_KEY_HETZNER')
                SECRET_KEY_HETZNER = os.getenv('SECRET_KEY_HETZNER')
                BUCKET_HETZNER = os.getenv('BUCKET_HETZNER')
                
                if all([ENDPOINT_HETZNER, ACCESS_KEY_HETZNER, SECRET_KEY_HETZNER, BUCKET_HETZNER]):
                    from .tasks import create_robust_minio_client
                    client = create_robust_minio_client()
                    
                    # Remove the main video file
                    if campaign.file and not campaign.file.startswith('http'):
                        try:
                            client.remove_object(BUCKET_HETZNER, campaign.file)
                            print(f"✅ Removed MinIO object: {campaign.file}")
                        except Exception as e:
                            print(f"⚠️ Warning: Could not remove MinIO object {campaign.file}: {str(e)}")
                    
                    # Remove any generated video files
                    if campaign.generated_video_ids:
                        for video_id in campaign.generated_video_ids:
                            try:
                                # Try to find the video file in GeneratedMedia
                                from .models import GeneratedMedia
                                generated_media = GeneratedMedia.objects.filter(id=video_id).first()
                                if generated_media and generated_media.file:
                                    client.remove_object(BUCKET_HETZNER, generated_media.file)
                                    print(f"✅ Removed generated video: {generated_media.file}")
                            except Exception as e:
                                print(f"⚠️ Warning: Could not remove generated video {video_id}: {str(e)}")
            except Exception as e:
                print(f"⚠️ Warning: Could not clean up MinIO objects: {str(e)}")
        
        # Step 5: Clean up any orphaned periodic tasks that might reference this campaign
        try:
            from django_celery_beat.models import PeriodicTask
            
            # Find and remove any periodic tasks that reference this campaign
            orphaned_tasks = PeriodicTask.objects.filter(
                name__contains=f"campaign {campaign.id}"
            )
            
            if orphaned_tasks.exists():
                orphaned_count = orphaned_tasks.count()
                orphaned_tasks.delete()
                print(f"✅ Cleaned up {orphaned_count} orphaned periodic tasks")
        except Exception as e:
            print(f"⚠️ Warning: Could not clean up orphaned tasks: {str(e)}")
        
        # Step 6: Delete the campaign from database
        campaign.delete()
        print(f"✅ Successfully deleted campaign {campaign.id} from database")
        
        # Step 7: Log the deletion for audit purposes
        print(f"🗑️ Campaign deletion completed:")
        print(f"   - Campaign ID: {campaign_info['id']}")
        print(f"   - Campaign Name: {campaign_info['name']}")
        print(f"   - User: {user.email}")
        print(f"   - Status: {campaign_info['status']}")
        print(f"   - Task ID: {campaign_info['task_id']}")
        print(f"   - MinIO Cleanup: {'Yes' if cleanup_minio else 'No'}")
        
        return JsonResponse({
            "message": "Campaign deleted successfully",
            "campaign_id": campaign_info['id'],
            "campaign_name": campaign_info['name'],
            "cleanup_details": {
                "celery_task_revoked": bool(campaign_info['task_id']),
                "periodic_tasks_cleaned": True,
                "temporary_files_cleaned": True,
                "minio_objects_cleaned": cleanup_minio,
                "orphaned_tasks_cleaned": True
            }
        }, status=200)
        
    except Exception as e:
        error_msg = f"Error deleting campaign {campaign.id}: {str(e)}"
        print(f"❌ {error_msg}")
        
        # Try to at least clean up the database record if other cleanup failed
        try:
            campaign.delete()
            print(f"✅ Campaign {campaign.id} deleted from database despite cleanup errors")
        except Exception as db_error:
            print(f"❌ Critical error: Could not delete campaign from database: {str(db_error)}")
        
        return JsonResponse({
            "error": "Campaign deletion completed with warnings",
            "campaign_id": campaign_info['id'],
            "details": error_msg
        }, status=500)

def get_tiktok_access_token(user, selected_account_id=None):
    """
    Get TikTok access token for a user and selected account, with automatic refresh if needed
    """
    from .utils import get_valid_tiktok_access_token
    
    print(f"Getting TikTok access token for user {user.id}, selected_account_id: {selected_account_id}")
    
    if selected_account_id:
        try:
            account = UserTikTokAccounts.objects.get(id=selected_account_id, user=user)
            print(f"Found specific account: {account.username} (ID: {account.id})")
            
            # Get valid access token (refresh if needed)
            success, access_token, error = get_valid_tiktok_access_token(account)
            if success:
                return access_token, account
            else:
                print(f"Failed to get valid access token for account {account.username}: {error}")
                return None, account  # Return account for error handling
        except UserTikTokAccounts.DoesNotExist:
            print(f"Selected account ID {selected_account_id} not found for user {user.id}")
            return None, None
    
    # If no specific account selected, use user's default selected account
    if user.selected_account:
        print(f"Using user's default selected account: {user.selected_account.username} (ID: {user.selected_account.id})")
        
        # Get valid access token (refresh if needed)
        success, access_token, error = get_valid_tiktok_access_token(user.selected_account)
        if success:
            return access_token, user.selected_account
        else:
            print(f"Failed to get valid access token for default account {user.selected_account.username}: {error}")
            return None, user.selected_account  # Return account for error handling
    
    # Fallback to first available account
    try:
        account = UserTikTokAccounts.objects.filter(user=user).first()
        if account:
            print(f"Using first available account: {account.username} (ID: {account.id})")
            
            # Get valid access token (refresh if needed)
            success, access_token, error = get_valid_tiktok_access_token(account)
            if success:
                return access_token, account
            else:
                print(f"Failed to get valid access token for first available account {account.username}: {error}")
                return None, account  # Return account for error handling
        else:
            print(f"No TikTok accounts found for user {user.id}")
            return None, None
    except UserTikTokAccounts.DoesNotExist:
        print(f"No TikTok accounts found for user {user.id}")
        return None, None

@csrf_exempt
def post_video(request):
    """
    Post a video to TikTok.
    
    Parameters:
    - email or user_id: User identification
    - video_id or video_url: Video to post
    - caption: Video caption
    - selected_account_id: (Optional) Specific TikTok account to use for this post
      If not provided, uses user's default selected_account
      
    IMPORTANT: This endpoint does NOT update the user's default selected account.
    To change the default account, use the update_selected_account endpoint.
    """
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)
    
    email = data.get('email')
    caption = data.get('caption')
    user_id = data.get('user_id')
    video_id = data.get('video_id', None)
    video_url = data.get('video_url', None)
    selected_account_id = data.get('selected_account_id', None)
    api_type = data.get('api_type')
    if not email:
        if user_id:
            try:
                user = User.objects.get(id=user_id)
            except User.DoesNotExist:
                return JsonResponse({"error": "User not found"}, status=404)
    else:
        try:
            user = User.objects.get(email=email)
        except User.DoesNotExist:
            return JsonResponse({"error": "User not found"}, status=404)

    if video_id:
        try:
            video = GeneratedMedia.objects.get(id=video_id)
        except GeneratedMedia.DoesNotExist:
            return JsonResponse({"error": "Video not found"}, status=404)
        video_url = video.file
    else:
        try:
            video_url_id = Campaigns.objects.get(file=video_url)
            video_id = video_url_id.video_id
        except GeneratedMedia.DoesNotExist:
            return JsonResponse({"error": "Video id not found"}, status=404)

    # Get TikTok access token using the helper function
    ACCESS_TOKEN, account = get_tiktok_access_token(user, selected_account_id)
    
    if not ACCESS_TOKEN or not account:
        if account:
            # Account exists but token refresh failed
            return JsonResponse({
                "error": "TikTok account authentication failed",
                "details": "Access token is invalid and could not be refreshed. Please reconnect your TikTok account.",
                "account_id": account.id,
                "username": account.username
            }, status=401)
        else:
            return JsonResponse({"error": "No TikTok account found or invalid account selected"}, status=404)
    
    print(f"Using TikTok account: {account.username} (ID: {account.id})")
    print("Video Url", video_url)
    print("Video ID:",video_id )
    print("Email:", email)
    print("User:", user.id)
    # Setup local path
    user_folder = os.path.join(settings.MEDIA_ROOT, str(user.id), "video")
    os.makedirs(user_folder, exist_ok=True)
    local_video_path = os.path.join(user_folder, os.path.basename(video_url))

    # Download video from Hetzner (MinIO)
    client = Minio(
        ENDPOINT_HETZNER,
        access_key=ACCESS_KEY_HETZNER,
        secret_key=SECRET_KEY_HETZNER,
        secure=True
    )

    # Handle corrupted filenames with .part.minio extension
    original_video_url = video_url
    if '.part.minio' in video_url:
        # Try to find the correct file by removing the .part.minio extension
        corrected_video_url = video_url.replace('.part.minio', '')
        print(f"Detected corrupted filename: {video_url}")
        print(f"Attempting to use corrected filename: {corrected_video_url}")
        
        # Check if the corrected file exists in MinIO
        try:
            client.stat_object(BUCKET_HETZNER, corrected_video_url)
            video_url = corrected_video_url
            print(f"✅ Found corrected file in MinIO: {corrected_video_url}")
        except Exception as e:
            print(f"❌ Corrected file not found: {corrected_video_url}")
            # Try the original filename as fallback
            try:
                client.stat_object(BUCKET_HETZNER, original_video_url)
                print(f"✅ Original file found in MinIO: {original_video_url}")
            except Exception as e2:
                return JsonResponse({"error": f"Video file not found in MinIO. Original: {original_video_url}, Corrected: {corrected_video_url}"}, status=404)

    try:
        client.fget_object(BUCKET_HETZNER, video_url, local_video_path)
        print("✅ Video downloaded successfully.")
    except Exception as e:
        return JsonResponse({"error": f"Failed to download video: {str(e)}"}, status=500)

    # Calculate video size
    video_size = os.path.getsize(local_video_path)
    chunk_size = video_size
    total_chunk_count = 1

    # TikTok publish init with automatic token refresh
    from .utils import make_tiktok_api_request_with_retry
    if api_type:
        print("api_type inside direct", api_type)
        url = "https://open.tiktokapis.com/v2/post/publish/video/init/"
        payload = {
            "post_info": {
                "title": caption if caption else "#testing",
                "privacy_level": "SELF_ONLY",
                "disable_duet": False,
                "disable_comment": True,
                "disable_stitch": False,
                "video_cover_timestamp_ms": 1000
            },
            "source_info": {
                "source": "FILE_UPLOAD",
                "video_size": video_size,
                "chunk_size": chunk_size,
                "total_chunk_count": total_chunk_count
            }
        }
    else:
        print("api_type inside draft", api_type)
        url = "https://open.tiktokapis.com/v2/post/publish/inbox/video/init/"
        payload = {
            "source_info": {
                "source": "FILE_UPLOAD",
                "video_size": video_size,
                "chunk_size": chunk_size,
                "total_chunk_count": total_chunk_count
            }
        }


    # Make TikTok API request with automatic token refresh
    success, init_response, error = make_tiktok_api_request_with_retry(
        account, 'POST', url, json_data=payload
    )
    
    upload_response = None  # Initialize upload_response
    result = None  # Initialize result variable
    
    if not success:
        print(f"❌ Failed to initialize TikTok video publish: {error}")
        result = {
            "error": "Failed to initialize TikTok video publish",
            "status_code": 500,
            "details": error
        }
        shutil.rmtree(os.path.join(settings.MEDIA_ROOT, str(user.id)), ignore_errors=True)
        return JsonResponse(result, status=500)
    
    if init_response.ok:
        print("✅ Video publish initiated.")
        print(json.dumps(init_response.json(), indent=2))
        init_result = init_response.json()
        
        # Validate TikTok API response
        if 'data' not in init_result or 'upload_url' not in init_result['data']:
            print("❌ Invalid TikTok API response - missing upload_url")
            result = {
                "error": "Invalid TikTok API response",
                "status_code": 500,
                "details": "TikTok API did not return upload URL"
            }
            shutil.rmtree(os.path.join(settings.MEDIA_ROOT, str(user.id)), ignore_errors=True)
            return JsonResponse(result, status=500)
        
        # === Get video file size ===
        video_size = os.path.getsize(local_video_path)

        # === Prepare headers ===
        headers = {
            "Content-Range": f"bytes 0-{video_size - 1}/{video_size}",
            "Content-Length": str(video_size),
            "Content-Type": "video/mp4"
        }

        # === Read binary data and upload ===
        try:
            with open(local_video_path, "rb") as f:
                print(f"Uploading {local_video_path} to TikTok ({video_size} bytes)...")
                upload_response = requests.put(init_result['data']['upload_url'], headers=headers, data=f)
        except requests.exceptions.RequestException as e:
            print(f"❌ Failed to upload to TikTok: {str(e)}")
            result = {
                "error": "Failed to upload to TikTok",
                "status_code": 500,
                "details": f"Upload error: {str(e)}"
            }
            shutil.rmtree(os.path.join(settings.MEDIA_ROOT, str(user.id)), ignore_errors=True)
            return JsonResponse(result, status=500)

        if upload_response.ok:
            print("Upload successful!")
            result = {"message": "Video uploaded successfully to TikTok"}
        else:
            print("Upload failed")
            print(f"Status Code: {upload_response.status_code}")
            print(upload_response.text or upload_response.content or upload_response.reason)
            
            # Handle TikTok API rate limits during upload
            if upload_response.status_code == 429:
                print("⚠️ TikTok API rate limit exceeded during upload")
                result = {
                    "error": "TikTok API rate limit exceeded",
                    "status_code": 429,
                    "details": "Too many requests to TikTok API. Please try again later.",
                    "rate_limited": True
                }
                # Return rate limit error immediately
                shutil.rmtree(os.path.join(settings.MEDIA_ROOT, str(user.id)), ignore_errors=True)
                return JsonResponse(result, status=429)
            elif upload_response.status_code == 401:
                print("❌ TikTok API authentication failed during upload")
                result = {
                    "error": "TikTok authentication failed",
                    "status_code": 401,
                    "details": "Access token is invalid and could not be refreshed. Please reconnect your TikTok account.",
                    "account_id": account.id,
                    "username": account.username
                }
                shutil.rmtree(os.path.join(settings.MEDIA_ROOT, str(user.id)), ignore_errors=True)
                return JsonResponse(result, status=401)
            else:
                result = {
                    "error": "Failed to upload video to TikTok",
                    "status_code": upload_response.status_code,
                    "details": upload_response.text or upload_response.reason
                }
    else:
        TikTokUploadHistory.objects.create(
            user_id=user.id,
            video_id=video_id
        )
        print("Failed to publish video.")
        print(init_response.status_code)
        print(init_response.text)
        
        # Handle TikTok API rate limits during initialization
        if init_response.status_code == 429:
            print("⚠️ TikTok API rate limit exceeded during initialization")
            result = {
                "error": "TikTok API rate limit exceeded",
                "status_code": 429,
                "details": "Too many requests to TikTok API. Please try again later.",
                "rate_limited": True
            }
            # Return rate limit error immediately
            shutil.rmtree(os.path.join(settings.MEDIA_ROOT, str(user.id)), ignore_errors=True)
            return JsonResponse(result, status=429)
        elif init_response.status_code == 401:
            print("❌ TikTok API authentication failed during initialization")
            result = {
                "error": "TikTok authentication failed",
                "status_code": 401,
                "details": "Access token is invalid and could not be refreshed. Please reconnect your TikTok account.",
                "account_id": account.id,
                "username": account.username
            }
            shutil.rmtree(os.path.join(settings.MEDIA_ROOT, str(user.id)), ignore_errors=True)
            return JsonResponse(result, status=401)
        else:
            result = {
                "error": "Failed to publish video.",
                "status_code": init_response.status_code,
                "details": init_response.text
            }

    shutil.rmtree(os.path.join(settings.MEDIA_ROOT, str(user.id)), ignore_errors=True)

    # Determine success based on upload response if publish was successful, otherwise based on init response
    success = init_response.ok and (upload_response.ok if upload_response else False)
    
    # Ensure result is always defined
    if result is None:
        result = {
            "error": "Unknown error occurred during video posting",
            "status_code": 500,
            "details": "An unexpected error occurred"
        }
    
    # Return appropriate status code based on the response
    if success:
        return JsonResponse(result, status=200)
    else:
        # Check if it's a rate limit error
        if isinstance(result, dict) and result.get('rate_limited'):
            return JsonResponse(result, status=429)
        else:
            return JsonResponse(result, status=500)


@csrf_exempt
def post_ugc_video(request):
    """
    Post a UGC video directly to TikTok.
    
    Parameters:
    - email: User identification
    - ugc_video_id: UGC video ID from GeneratedUGCMedia
    - caption: Video caption
    - selected_account_id: (Optional) Specific TikTok account to use for this post
      If not provided, uses user's default selected_account
    """
    if request.method != 'POST':
        return JsonResponse({"error": "Only POST method allowed"}, status=405)
        
    try:
        data = json.loads(request.body)
        print(f"POST UGC Video - Received data: {data}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)
    
    email = data.get('email')
    caption = data.get('caption')
    ugc_video_id = data.get('ugc_video_id')
    selected_account_id = data.get('selected_account_id', None)
    api_type = data.get('type')
    
    print(f"POST UGC Video - Parsed data:")
    print(f"  Email: {email}")
    print(f"  Caption: {caption}")
    print(f"  UGC Video ID: {ugc_video_id} (type: {type(ugc_video_id)})")
    print(f"  Selected Account ID: {selected_account_id}")
    
    if not email:
        return JsonResponse({"error": "Email is required"}, status=400)
        
    if not ugc_video_id:
        return JsonResponse({"error": "UGC video ID is required"}, status=400)
    
    try:
        user = User.objects.get(email=email)
        print(f"POST UGC Video - Found user: {user.id}")
    except User.DoesNotExist:
        return JsonResponse({"error": "User not found"}, status=404)

    # Check if ugc_video_id looks like a temporary ID (starts with 'temp-')
    # This handles cases where the frontend sends a temp_id that doesn't exist in the database
    # (e.g., if the video creation failed or was deleted)
    if isinstance(ugc_video_id, str) and ugc_video_id.startswith('temp-'):
        print(f"POST UGC Video - Looking for temp_id: {ugc_video_id}")
        # Try to find the UGC video by temp_id
        try:
            ugc_video = GeneratedUGCMedia.objects.get(temp_id=ugc_video_id, user=user)
            print(f"POST UGC Video - Found UGC video by temp_id: {ugc_video.id}")
        except GeneratedUGCMedia.DoesNotExist:
            print(f"POST UGC Video - UGC video not found with temp_id: {ugc_video_id}")
            # Try to find the latest successful UGC video as fallback
            # This prevents the user from getting a 404 error when they have valid videos
            latest_ugc = GeneratedUGCMedia.objects.filter(
                user=user, 
                status="SUCCEEDED",
                file__isnull=False
            ).exclude(file="").order_by('-created_at').first()
            
            if latest_ugc:
                print(f"POST UGC Video - Using latest successful UGC video as fallback: {latest_ugc.id}")
                ugc_video = latest_ugc
            else:
                # Get list of available UGC videos for the user
                available_videos = GeneratedUGCMedia.objects.filter(
                    user=user, 
                    status="SUCCEEDED",
                    file__isnull=False
                ).exclude(file="").values_list('id', flat=True)[:5]
                
                available_ids = list(available_videos)
                
                return JsonResponse({
                    "error": f"UGC video with temp_id '{ugc_video_id}' not found. No successful UGC videos available for posting.",
                    "suggestion": "Try using one of these available video IDs instead: " + ", ".join(map(str, available_ids)) if available_ids else "No successful UGC videos found for this user."
                }, status=404)
    else:
        # Try to find by numeric ID - convert to int if it's a string
        try:
            if isinstance(ugc_video_id, str):
                ugc_video_id = int(ugc_video_id)
            print(f"POST UGC Video - Looking for ID: {ugc_video_id}")
            ugc_video = GeneratedUGCMedia.objects.get(id=ugc_video_id, user=user)
            print(f"POST UGC Video - Found UGC video by ID: {ugc_video.id}")
        except (GeneratedUGCMedia.DoesNotExist, ValueError) as e:
            print(f"POST UGC Video - UGC video not found with ID: {ugc_video_id}, error: {str(e)}")
            # Try to find the latest successful UGC video as fallback
            latest_ugc = GeneratedUGCMedia.objects.filter(
                user=user, 
                status="SUCCEEDED",
                file__isnull=False
            ).exclude(file="").order_by('-created_at').first()
            
            if latest_ugc:
                print(f"POST UGC Video - Using latest successful UGC video as fallback: {latest_ugc.id}")
                ugc_video = latest_ugc
            else:
                # Get list of available UGC videos for the user
                available_videos = GeneratedUGCMedia.objects.filter(
                    user=user, 
                    status="SUCCEEDED",
                    file__isnull=False
                ).exclude(file="").values_list('id', flat=True)[:5]
                
                available_ids = list(available_videos)
                
                return JsonResponse({
                    "error": f"UGC video with ID '{ugc_video_id}' not found. No successful UGC videos available for posting.",
                    "suggestion": "Try using one of these available video IDs instead: " + ", ".join(map(str, available_ids)) if available_ids else "No successful UGC videos found for this user."
                }, status=404)
    
    print(f"POST UGC Video - UGC video status: {ugc_video.status}")
    if ugc_video.status != "SUCCEEDED":
        return JsonResponse({"error": f"UGC video is not ready for posting. Status: {ugc_video.status}"}, status=400)
    
    if not ugc_video.file:
        return JsonResponse({"error": "UGC video file not found"}, status=400)
    
    # If we used a fallback video, include that information in the response
    fallback_info = ""
    if ugc_video_id != str(ugc_video.id):
        fallback_info = f" (using fallback video ID: {ugc_video.id})"

    # Get TikTok access token using the helper function
    ACCESS_TOKEN, account = get_tiktok_access_token(user, selected_account_id)
    
    if not ACCESS_TOKEN or not account:
        if account:
            # Account exists but token refresh failed
            return JsonResponse({
                "error": "TikTok account authentication failed",
                "details": "Access token is invalid and could not be refreshed. Please reconnect your TikTok account.",
                "account_id": account.id,
                "username": account.username
            }, status=401)
        else:
            return JsonResponse({"error": "No TikTok account found or invalid account selected"}, status=404)
    
    print(f"Using TikTok account: {account.username} (ID: {account.id})")
    print("UGC Video File:", ugc_video.file)
    print("UGC Video ID:", ugc_video_id)
    print("Email:", email)
    print("User:", user.id)
    
    # Setup local path
    user_folder = os.path.join(settings.MEDIA_ROOT, str(user.id), "ugc_video")
    os.makedirs(user_folder, exist_ok=True)
    local_video_path = os.path.join(user_folder, os.path.basename(ugc_video.file))

    # Download video from Hetzner (MinIO)
    client = Minio(
        ENDPOINT_HETZNER,
        access_key=ACCESS_KEY_HETZNER,
        secret_key=SECRET_KEY_HETZNER,
        secure=True
    )

    # Handle corrupted filenames with .part.minio extension
    original_ugc_video_file = ugc_video.file
    video_file_to_download = ugc_video.file
    if '.part.minio' in ugc_video.file:
        # Try to find the correct file by removing the .part.minio extension
        corrected_video_file = ugc_video.file.replace('.part.minio', '')
        print(f"Detected corrupted UGC filename: {ugc_video.file}")
        print(f"Attempting to use corrected filename: {corrected_video_file}")
        
        # Check if the corrected file exists in MinIO
        try:
            client.stat_object(BUCKET_HETZNER, corrected_video_file)
            video_file_to_download = corrected_video_file
            print(f"✅ Found corrected UGC file in MinIO: {corrected_video_file}")
        except Exception as e:
            print(f"❌ Corrected UGC file not found: {corrected_video_file}")
            # Try the original filename as fallback
            try:
                client.stat_object(BUCKET_HETZNER, original_ugc_video_file)
                print(f"✅ Original UGC file found in MinIO: {original_ugc_video_file}")
            except Exception as e2:
                return JsonResponse({"error": f"UGC video file not found in MinIO. Original: {original_ugc_video_file}, Corrected: {corrected_video_file}"}, status=404)

    try:
        client.fget_object(BUCKET_HETZNER, video_file_to_download, local_video_path)
    except Exception as e:
        return JsonResponse({"error": f"Failed to download UGC video: {str(e)}"}, status=500)

    # Calculate video size
    video_size = os.path.getsize(local_video_path)
    chunk_size = video_size
    total_chunk_count = 1
  
    if api_type:  # if it's True than direct post    
        # TikTok publish init with automatic token refresh
        url = "https://open.tiktokapis.com/v2/post/publish/video/init/"
        payload = {
            "post_info": {
                "title": caption if caption else "#video",
                "privacy_level": "SELF_ONLY",
                "disable_duet": False,
                "disable_comment": True,
                "disable_stitch": False,
                "video_cover_timestamp_ms": 1000
            },
            "source_info": {
                "source": "FILE_UPLOAD",
                "video_size": video_size,
                "chunk_size": chunk_size,
                "total_chunk_count": total_chunk_count
            }
        }

    else:
        # TikTok publish init with automatic token refresh
        print("api_type inside draft", api_type)
        url = "https://open.tiktokapis.com/v2/post/publish/inbox/video/init/"
        payload = {
            "source_info": {
                "source": "FILE_UPLOAD",
                "video_size": video_size,
                "chunk_size": chunk_size,
                "total_chunk_count": total_chunk_count
            }
        }

    # Make TikTok API request with automatic token refresh
    success, init_response, error = make_tiktok_api_request_with_retry(
        account, 'POST', url, json_data=payload
    )
    
    if not success:
        print(f"❌ Failed to initialize TikTok UGC video publish: {error}")
        result = {
            "error": "Failed to initialize TikTok UGC video publish",
            "status_code": 500,
            "details": error
        }
        shutil.rmtree(os.path.join(settings.MEDIA_ROOT, str(user.id)), ignore_errors=True)
        return JsonResponse(result, status=500)
    upload_response = None
    
    if init_response.ok:
        print("✅ UGC Video publish initiated.")
        print(json.dumps(init_response.json(), indent=2))
        result = init_response.json()
        
        # Prepare headers for upload
        headers = {
            "Content-Range": f"bytes 0-{video_size - 1}/{video_size}",
            "Content-Length": str(video_size),
            "Content-Type": "video/mp4"
        }

        # Read binary data and upload
        with open(local_video_path, 'rb') as f:
            print(f"Uploading UGC video {local_video_path} to TikTok ({video_size} bytes)...")
            upload_response = requests.put(result['data']['upload_url'], headers=headers, data=f)

        if upload_response.ok:
            print("UGC Video upload successful!")
            
            # Record successful upload
            TikTokUploadHistory.objects.create(
                user=user,
                video_id=str(ugc_video_id)
            )
            
            result = {
                "message": f"UGC video uploaded successfully to TikTok{fallback_info}",
                "video_id": ugc_video.id,
                "used_fallback": ugc_video_id != str(ugc_video.id)
            }
        else:
            print("UGC Video upload failed")
            print(f"Status Code: {upload_response.status_code}")
            print(upload_response.text or upload_response.content or upload_response.reason)
            
            # Handle TikTok API rate limits during upload
            if upload_response.status_code == 429:
                print("⚠️ TikTok API rate limit exceeded during UGC video upload")
                result = {
                    "error": "TikTok API rate limit exceeded",
                    "status_code": 429,
                    "details": "Too many requests to TikTok API. Please try again later.",
                    "rate_limited": True
                }
                # Return rate limit error immediately
                shutil.rmtree(os.path.join(settings.MEDIA_ROOT, str(user.id)), ignore_errors=True)
                return JsonResponse(result, status=429)
            elif upload_response.status_code == 401:
                print("❌ TikTok API authentication failed during UGC video upload")
                result = {
                    "error": "TikTok authentication failed",
                    "status_code": 401,
                    "details": "Access token is invalid and could not be refreshed. Please reconnect your TikTok account.",
                    "account_id": account.id,
                    "username": account.username
                }
                shutil.rmtree(os.path.join(settings.MEDIA_ROOT, str(user.id)), ignore_errors=True)
                return JsonResponse(result, status=401)
            elif upload_response.status_code == 403:
                print("❌ TikTok API access forbidden during UGC video upload")
                result = {
                    "error": "Failed to upload UGC video to TikTok",
                    "status_code": 403,
                    "details": upload_response.text or upload_response.reason
                }
                shutil.rmtree(os.path.join(settings.MEDIA_ROOT, str(user.id)), ignore_errors=True)
                return JsonResponse(result, status=403)
            else:
                result = {
                    "error": "Failed to upload UGC video to TikTok",
                    "status_code": upload_response.status_code,
                    "details": upload_response.text or upload_response.reason
                }
    else:
        print("Failed to publish UGC video.")
        print(init_response.status_code)
        print(init_response.text)
        
        # Handle TikTok API rate limits during initialization
        if init_response.status_code == 429:
            print("⚠️ TikTok API rate limit exceeded during UGC video initialization")
            result = {
                "error": "TikTok API rate limit exceeded",
                "status_code": 429,
                "details": "Too many requests to TikTok API. Please try again later.",
                "rate_limited": True
            }
            # Return rate limit error immediately
            shutil.rmtree(os.path.join(settings.MEDIA_ROOT, str(user.id)), ignore_errors=True)
            return JsonResponse(result, status=429)
        elif init_response.status_code == 401:
            print("❌ TikTok API authentication failed during UGC video initialization")
            result = {
                "error": "TikTok authentication failed",
                "status_code": 401,
                "details": "Access token is invalid and could not be refreshed. Please reconnect your TikTok account.",
                "account_id": account.id,
                "username": account.username
            }
            shutil.rmtree(os.path.join(settings.MEDIA_ROOT, str(user.id)), ignore_errors=True)
            return JsonResponse(result, status=401)
        elif init_response.status_code == 403:
            print("❌ TikTok API access forbidden during UGC video initialization")
            result = {
                "error": "Failed to publish UGC video.",
                "status_code": 403,
                "details": init_response.text
            }
            shutil.rmtree(os.path.join(settings.MEDIA_ROOT, str(user.id)), ignore_errors=True)
            return JsonResponse(result, status=403)
        else:
            result = {
                "error": "Failed to publish UGC video.",
                "status_code": init_response.status_code,
                "details": init_response.text
            }

    # Cleanup local files
    shutil.rmtree(os.path.join(settings.MEDIA_ROOT, str(user.id)), ignore_errors=True)

    # Determine success
    success = init_response.ok and (upload_response.ok if upload_response else False)
    
    # Return appropriate status code based on the response
    if success:
        return JsonResponse(result, status=200)
    else:
        # Preserve the original TikTok API status code if available
        if isinstance(result, dict) and 'status_code' in result:
            tiktok_status_code = result['status_code']
            # Map TikTok API status codes to appropriate HTTP status codes
            if tiktok_status_code == 403:
                return JsonResponse(result, status=403)
            elif tiktok_status_code == 429:
                return JsonResponse(result, status=429)
            elif tiktok_status_code == 401:
                return JsonResponse(result, status=401)
            elif tiktok_status_code == 400:
                return JsonResponse(result, status=400)
            else:
                # For other TikTok status codes, return them as-is
                return JsonResponse(result, status=tiktok_status_code)
        else:
            # Fallback to 500 if no status code is available
            return JsonResponse(result, status=500)


@csrf_exempt
def add_accounts(request):
    try:
        data = json.loads(request.body)
        print("Data:", data)
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    email = data.get('email')
    if not email:
        return JsonResponse({"error": "Email not found"}, status=400)

    try:
        user = User.objects.get(email=email)
    except User.DoesNotExist:
        return JsonResponse({"error": "User not found"}, status=404)

    try:
        account_data = {
            'access_token': data.get('access_token'),
            'refresh_token': data.get('refresh_token'),
            'avatar_url': data.get('avatar_url'),
            'account': data.get('account'),
        }

        _, created = UserTikTokAccounts.objects.update_or_create(
            user=user,
            username=data.get('username'),
            defaults=account_data
        )

        return JsonResponse({"message": "Account created successfully" if created else "Account updated successfully"}, status=200)
    except Exception as e:
        return JsonResponse({"error": "Failed to add/update account", "details": str(e)}, status=500)
    
@csrf_exempt
def get_all_accounts(request):
    try:
        data = json.loads(request.body)
        print("Data: ", data)
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    email = data.get('email')
    if not email:
        return JsonResponse({"error": "Email not found"}, status=400)

    try:
        user = User.objects.get(email=email)
    except User.DoesNotExist:
        return JsonResponse({"error": "User not found"}, status=404)

    # Fetch all TikTok accounts for this user
    accounts = UserTikTokAccounts.objects.filter(user=user)
    print("Fetched accounts:", accounts.count())
    
    for acc in accounts:
        # Call your function to get a valid token
        success, access_token, error = get_valid_tiktok_access_token(acc)
        if success:
            # Update only the access_token (or any other field if needed)
            acc.access_token = access_token
            print(f"Token refreshed for account {acc.id}")

    # Serialize the accounts
    accounts_data = [
        {
            "id": acc.id,
            "username": acc.username,
            "avatar_url": acc.avatar_url,
            "access_token": acc.access_token,
            "refresh_token": acc.refresh_token,
            "account": acc.account,
        }
        for acc in accounts
    ]

    return JsonResponse({"accounts": accounts_data}, status=200)


@csrf_exempt
def update_selected_account(request):
    """
    Update the user's DEFAULT selected TikTok account.
    This should ONLY be called when the user wants to change their default account preference.
    
    DO NOT call this endpoint when:
    - Posting a single video with a specific account (use selected_account_id in post_video instead)
    - Creating a campaign with a specific account (use selected_tiktok_account_id in create_campaign)
    
    This endpoint affects:
    - Future campaigns that don't specify a selected_tiktok_account_id
    - Single posts that don't specify a selected_account_id
    """
    try:
        data = json.loads(request.body)
        email = data.get("email")
        account_id = data.get('tiktok_account_id')

        if not email or not account_id:
            return JsonResponse({"error": "Missing email or TikTok account"}, status=400)

        try:
            user = User.objects.get(email=email)
        except User.DoesNotExist:
            return JsonResponse({"error": "User not found"}, status=404)
        
        try:
            account = UserTikTokAccounts.objects.get(id=account_id, user=user)
        except User.DoesNotExist:
            return JsonResponse({"error": "TikTok Account not found"}, status=404)
        
        user.selected_account = account
        user.save()
        return JsonResponse({"message": "TikTok account changed successfully"}, status=200)

    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)



@csrf_exempt
@jwt_auth_required
def disconnect_account(request):
    """
    Completely disconnect and remove a TikTok account from everywhere in the system.
    
    This API will:
    1. Remove the account from UserTikTokAccounts
    2. Clear any references to this account in User.selected_account
    3. Clear any references to this account in Campaigns.selected_tiktok_account
    4. Remove associated TikTokRateLimit records
    5. Update any campaigns that were using this account to use user's default account
    6. Clean up any related data
    
    Payload:
    - email: User's email address
    - account_id: TikTok account ID to disconnect
    """
    if request.method != 'POST':
        return JsonResponse({"error": "Only POST method allowed"}, status=405)
    
    try:
        data = json.loads(request.body)
        email = data.get('email')
        account_id = data.get('account_id')
        
        if not email or not account_id:
            return JsonResponse({"error": "Email and account_id are required"}, status=400)
        
        # Get the user
        try:
            user = User.objects.get(email=email)
        except User.DoesNotExist:
            return JsonResponse({"error": "User not found"}, status=404)
        
        # Get the TikTok account
        try:
            tiktok_account = UserTikTokAccounts.objects.get(id=account_id, user=user)
        except UserTikTokAccounts.DoesNotExist:
            return JsonResponse({"error": "TikTok account not found or doesn't belong to this user"}, status=404)
        
        # Store account info for logging
        account_username = tiktok_account.username or "Unknown"
        account_info = f"{account_username} (ID: {account_id})"
        
        print(f"🔄 Starting account disconnection for {account_info} (User: {email})")
        
        # Start comprehensive cleanup
        cleanup_results = {
            'account_id': account_id,
            'account_username': account_username,
            'user_email': email,
            'cleanup_steps': []
        }
        
        # Step 1: Update User's selected_account if it's the account being disconnected
        if user.selected_account and user.selected_account.id == account_id:
            user.selected_account = None
            user.save()
            cleanup_results['cleanup_steps'].append("Cleared user's default selected account")
            print(f"✅ Cleared user's default selected account")
        
        # Step 2: Update Campaigns that use this account
        campaigns_using_account = Campaigns.objects.filter(selected_tiktok_account=tiktok_account)
        campaigns_count = campaigns_using_account.count()
        
        if campaigns_count > 0:
            # Update campaigns to use user's default account (if available) or None
            default_account = UserTikTokAccounts.objects.filter(user=user).exclude(id=account_id).first()
            
            for campaign in campaigns_using_account:
                campaign.selected_tiktok_account = default_account
                campaign.save()
            
            cleanup_results['cleanup_steps'].append(f"Updated {campaigns_count} campaigns to use different account")
            print(f"✅ Updated {campaigns_count} campaigns to use different account")
        
        # Step 3: Remove TikTokRateLimit records for this account
        from .models import TikTokRateLimit
        rate_limit_records = TikTokRateLimit.objects.filter(account=tiktok_account)
        rate_limit_count = rate_limit_records.count()
        
        if rate_limit_count > 0:
            rate_limit_records.delete()
            cleanup_results['cleanup_steps'].append(f"Removed {rate_limit_count} rate limit records")
            print(f"✅ Removed {rate_limit_count} rate limit records")
        
        # Step 4: Clean up any periodic tasks that might reference this account
        from django_celery_beat.models import PeriodicTask
        from .scheduler import cleanup_campaign_tasks
        
        # This is a safety measure - clean up any individual campaign tasks
        # (though they should already be disabled)
        try:
            cleanup_campaign_tasks(account_id)  # This will clean up any tasks with this account
            cleanup_results['cleanup_steps'].append("Cleaned up any related periodic tasks")
            print(f"✅ Cleaned up any related periodic tasks")
        except Exception as e:
            print(f"⚠️ Warning: Could not clean up periodic tasks: {str(e)}")
            cleanup_results['cleanup_steps'].append(f"Periodic task cleanup warning: {str(e)}")
        
        # Step 5: Finally, delete the TikTok account itself
        tiktok_account.delete()
        cleanup_results['cleanup_steps'].append("Deleted TikTok account record")
        print(f"✅ Deleted TikTok account record")
        
        # Step 6: Verify cleanup
        remaining_accounts = UserTikTokAccounts.objects.filter(user=user).count()
        cleanup_results['remaining_accounts'] = remaining_accounts
        
        print(f"🎯 Account disconnection completed for {account_info}")
        print(f"📊 User now has {remaining_accounts} remaining TikTok accounts")
        
        return JsonResponse({
            "message": f"TikTok account '{account_username}' has been completely disconnected",
            "account_id": account_id,
            "remaining_accounts": remaining_accounts
        }, status=200)
        
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)
    except Exception as e:
        print(f"❌ Error disconnecting account: {str(e)}")
        return JsonResponse({
            "error": "Failed to disconnect account",
            "details": str(e)
        }, status=500)

@csrf_exempt
@jwt_auth_required
def get_campaign_details_with_account(request, campaign_id):
    if request.method != "GET":
        return JsonResponse({"error": "Only GET method allowed"}, status=405)

    try:
        campaign = Campaigns.objects.get(id=campaign_id)
        campaign_data = model_to_dict(campaign, exclude=['ugc_videos', 'demo_videos', 'uploaded_videos', 'default_avatars', 'tiktok_sounds', 'user_audios'])
        # Change description to caption in response
        if 'description' in campaign_data:
            campaign_data['caption'] = campaign_data.pop('description')
        
        # Add selected TikTok account information
        selected_account_data = None
        if campaign.selected_tiktok_account:
            selected_account_data = {
                "id": campaign.selected_tiktok_account.id,
                "username": campaign.selected_tiktok_account.username,
                "avatar_url": campaign.selected_tiktok_account.avatar_url,
                "account": campaign.selected_tiktok_account.account
            }
        
        campaign_data['selected_tiktok_account'] = selected_account_data
        
        # Add hooks information for the campaign
        hooks_list = []
        
        # Prioritize campaign-specific hooks if they exist
        if campaign.hooks:
            for i, hook_text in enumerate(campaign.hooks):
                hooks_list.append({
                    'id': f"campaign_{campaign.id}_{i}",  # Use campaign-based ID for custom hooks
                    'text': hook_text,
                    'created_at': campaign.created_at.isoformat(),  # Use campaign creation date
                    'source': 'campaign'
                })
        # Fallback to product hooks if no campaign-specific hooks
        elif campaign.product:
            hooks = ProductHooks.objects.filter(Products=campaign.product).order_by('-created_at')
            for hook in hooks:
                hooks_list.append({
                    'id': hook.id,
                    'text': hook.text,
                    'created_at': hook.created_at.isoformat(),
                    'source': 'product'
                })
        campaign_data['hooks'] = hooks_list
        
        # Add video URL if available
        presigned_url = ""
        if campaign.status == "SUCCEEDED" or campaign.status == "RUNNING":
            client = Minio(
                ENDPOINT_HETZNER,
                access_key=ACCESS_KEY_HETZNER,
                secret_key=SECRET_KEY_HETZNER,
                secure=True
            )
            presigned_url = client.presigned_get_object(BUCKET_HETZNER, campaign.file)
        campaign_data['url'] = presigned_url
        
        # Add video arrays information (serializable IDs only)
        campaign_data['ugc_video_ids'] = list(campaign.ugc_videos.values_list('id', flat=True))
        campaign_data['demo_video_ids'] = list(campaign.demo_videos.values_list('id', flat=True))
        campaign_data['uploaded_video_ids'] = list(campaign.uploaded_videos.values_list('id', flat=True))
        campaign_data['default_avatar_ids'] = list(campaign.default_avatars.values_list('id', flat=True))
        
        # Add sound arrays information (serializable IDs only)
        campaign_data['tiktok_sound_ids'] = list(campaign.tiktok_sounds.values_list('id', flat=True))
        campaign_data['user_audio_ids'] = list(campaign.user_audios.values_list('id', flat=True))
        
        return JsonResponse(campaign_data, safe=False, status=200)
        
    except Campaigns.DoesNotExist:
        return JsonResponse({"error": "Campaign not found"}, status=404)


@csrf_exempt
@jwt_auth_required
def get_campaign_captions(request, campaign_id):
    """
    Purpose: Fetch existing captions for the campaign
    Response: { captions: string[] }
    """
    if request.method != "GET":
        return JsonResponse({"error": "Only GET method allowed"}, status=405)

    try:
        campaign = Campaigns.objects.get(id=campaign_id)
        
        # Split description into captions array (assuming descriptions are separated by newlines or similar)
        # If description is a single caption, return it as a single-item array
        captions = []
        if campaign.description:
            # Split by newlines and filter out empty strings
            captions = [caption.strip() for caption in campaign.description.split('\n') if caption.strip()]
            # If no newlines found, treat the entire description as a single caption
            if not captions and campaign.description.strip():
                captions = [campaign.description.strip()]
        
        return JsonResponse({"captions": captions}, status=200)
        
    except Campaigns.DoesNotExist:
        return JsonResponse({"error": "Campaign not found"}, status=404)


@csrf_exempt
@jwt_auth_required
def update_campaign_caption(request, campaign_id):
    """
    Save the caption and update the campaign.
    Caption is same as from the create-campaign response field which is "description"
    """
    if request.method != "PATCH":
        return JsonResponse({"error": "Only PATCH method allowed"}, status=405)

    try:
        campaign = Campaigns.objects.get(id=campaign_id)
    except Campaigns.DoesNotExist:
        return JsonResponse({"error": "Campaign not found"}, status=404)

    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    # Update caption (which maps to description field)
    if 'caption' in data:
        # Keep previous caption and add the new one
        if campaign.description:
            campaign.description = campaign.description + "\n" + data['caption']
        else:
            campaign.description = data['caption']
        campaign.save()
        
        return JsonResponse({
            "message": "Caption updated successfully",
            "caption": campaign.description
        }, status=200)
    else:
        return JsonResponse({"error": "Caption field is required"}, status=400)


@csrf_exempt
@jwt_auth_required
def delete_campaign_caption(request, campaign_id):
    """
    Delete a specific caption for the campaign by index or caption text
    """
    if request.method != "DELETE":
        return JsonResponse({"error": "Only DELETE method allowed"}, status=405)

    try:
        campaign = Campaigns.objects.get(id=campaign_id)
    except Campaigns.DoesNotExist:
        return JsonResponse({"error": "Campaign not found"}, status=404)

    try:
        data = json.loads(request.body) if request.body else {}
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    if not campaign.description:
        return JsonResponse({"error": "No captions to delete"}, status=400)

    # Split captions into array
    captions = [caption.strip() for caption in campaign.description.split('\n') if caption.strip()]
    
    if not captions:
        return JsonResponse({"error": "No captions to delete"}, status=400)

    # Check if index is provided
    if 'index' in data:
        caption_index = data['index']
        if 0 <= caption_index < len(captions):
            deleted_caption = captions.pop(caption_index)
            # Update campaign description with remaining captions
            campaign.description = '\n'.join(captions)
            campaign.save()
            
            return JsonResponse({
                "message": "Caption deleted successfully",
                "deleted_caption": deleted_caption,
                "remaining_captions": captions
            }, status=200)
        else:
            return JsonResponse({"error": "Invalid caption index"}, status=400)
    
    # Check if caption text is provided
    elif 'caption' in data:
        caption_to_delete = data['caption']
        if caption_to_delete in captions:
            captions.remove(caption_to_delete)
            # Update campaign description with remaining captions
            campaign.description = '\n'.join(captions)
            campaign.save()
            
            return JsonResponse({
                "message": "Caption deleted successfully",
                "deleted_caption": caption_to_delete,
                "remaining_captions": captions
            }, status=200)
        else:
            return JsonResponse({"error": "Caption not found"}, status=404)
    
    else:
        return JsonResponse({"error": "Either 'index' or 'caption' field is required"}, status=400)


@csrf_exempt
@jwt_auth_required
def update_demo_campaign(request, campaign_id):
    """
    Update campaign with selected demo videos for array-based processing
    """
    if request.method != "PATCH":
        return JsonResponse({"error": "Only PATCH method allowed"}, status=405)

    try:
        campaign = Campaigns.objects.get(id=campaign_id)
    except Campaigns.DoesNotExist:
        return JsonResponse({"error": "Campaign not found"}, status=404)

    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    # Get demo video arrays from request
    demo_video_ids = data.get('demoVideoIds', [])
    
    # Check for existing pending tasks and handle stuck tasks
    from django.utils import timezone
    from datetime import timedelta
    
    # Define timeout for stuck tasks (30 minutes)
    timeout_threshold = timezone.now() - timedelta(minutes=30)
    
    # Check for stuck tasks (PENDING for more than 30 minutes) and mark them as failed
    stuck_tasks = Campaigns.objects.filter(
        user=campaign.user, 
        status="PENDING",
        created_at__lt=timeout_threshold
    )
    
    if stuck_tasks.exists():
        stuck_tasks.update(status="FAILED")
        print(f"Marked {stuck_tasks.count()} stuck tasks as failed")
    
    # Check if user has any active pending tasks for campaigns
    active_pending_task = Campaigns.objects.filter(
        user=campaign.user, 
        status="PENDING",
        created_at__gte=timeout_threshold
    ).exclude(id=campaign.id).first()
    
    if active_pending_task:
        # Calculate how long the task has been running
        task_age = timezone.now() - active_pending_task.created_at
        minutes_running = int(task_age.total_seconds() / 60)
        
        return JsonResponse({
            "error": f"There is already one campaign video in generation. Task has been running for {minutes_running} minutes. Try again later!"
        }, status=429)

    # Update demo video arrays
    if demo_video_ids:
        try:
            demo_videos = DemoVideos.objects.filter(id__in=demo_video_ids, user=campaign.user)
            if len(demo_videos) != len(demo_video_ids):
                return JsonResponse({"error": "Some demo videos not found or don't belong to user"}, status=404)
            campaign.demo_videos.set(demo_videos)
        except Exception as e:
            return JsonResponse({"error": f"Error updating demo videos: {str(e)}"}, status=400)
    else:
        # Clear demo videos if empty array is provided
        campaign.demo_videos.clear()

    # Save campaign changes
    campaign.save()
    
    # Generate response with updated video arrays information
    updated_demo_ids = list(campaign.demo_videos.values_list('id', flat=True))
    
    return JsonResponse({
        "message": "Campaign demo video arrays updated successfully",
        "campaign_id": campaign.id,
        "updated_video_arrays": {
            "demo_video_ids": updated_demo_ids
        },
        "status": "updated"
    }, status=200)


@csrf_exempt
@jwt_auth_required
def update_uploaded_video_campaign(request, campaign_id):
    """
    Update campaign with selected UGC, uploaded videos, and default avatars for array-based processing
    """
    if request.method != "PATCH":
        return JsonResponse({"error": "Only PATCH method allowed"}, status=405)

    try:
        campaign = Campaigns.objects.get(id=campaign_id)
    except Campaigns.DoesNotExist:
        return JsonResponse({"error": "Campaign not found"}, status=404)

    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)

    # Get video arrays from request
    ugc_video_ids = data.get('ugcVideoIds', [])
    uploaded_video_ids = data.get('uploadedVideoIds', [])
    default_avatar_ids = data.get('defaultAvatarIds', [])
    
    # Check for existing pending tasks and handle stuck tasks
    from django.utils import timezone
    from datetime import timedelta
    
    # Define timeout for stuck tasks (30 minutes)
    timeout_threshold = timezone.now() - timedelta(minutes=30)
    
    # Check for stuck tasks (PENDING for more than 30 minutes) and mark them as failed
    stuck_tasks = Campaigns.objects.filter(
        user=campaign.user, 
        status="PENDING",
        created_at__lt=timeout_threshold
    )
    
    if stuck_tasks.exists():
        stuck_tasks.update(status="FAILED")
        print(f"Marked {stuck_tasks.count()} stuck tasks as failed")
    
    # Check if user has any active pending tasks for campaigns
    active_pending_task = Campaigns.objects.filter(
        user=campaign.user, 
        status="PENDING",
        created_at__gte=timeout_threshold
    ).exclude(id=campaign.id).first()
    
    if active_pending_task:
        # Calculate how long the task has been running
        task_age = timezone.now() - active_pending_task.created_at
        minutes_running = int(task_age.total_seconds() / 60)
        
        return JsonResponse({
            "error": f"There is already one campaign video in generation. Task has been running for {minutes_running} minutes. Try again later!"
        }, status=429)

    # Update UGC video arrays
    if ugc_video_ids:
        try:
            ugc_videos = GeneratedMedia.objects.filter(id__in=ugc_video_ids, user=campaign.user, file_type='video')
            if len(ugc_videos) != len(ugc_video_ids):
                return JsonResponse({"error": "Some UGC videos not found or don't belong to user"}, status=404)
            campaign.ugc_videos.set(ugc_videos)
        except Exception as e:
            return JsonResponse({"error": f"Error updating UGC videos: {str(e)}"}, status=400)
    else:
        # Clear UGC videos if empty array is provided
        campaign.ugc_videos.clear()

    # Update uploaded video arrays
    if uploaded_video_ids:
        try:
            uploaded_videos = UploadedVideos.objects.filter(id__in=uploaded_video_ids, user=campaign.user)
            if len(uploaded_videos) != len(uploaded_video_ids):
                return JsonResponse({"error": "Some uploaded videos not found or don't belong to user"}, status=404)
            campaign.uploaded_videos.set(uploaded_videos)
        except Exception as e:
            return JsonResponse({"error": f"Error updating uploaded videos: {str(e)}"}, status=400)
    else:
        # Clear uploaded videos if empty array is provided
        campaign.uploaded_videos.clear()

    # Update default avatar arrays
    if default_avatar_ids:
        try:
            default_avatars = DefaultAvatars.objects.filter(id__in=default_avatar_ids)
            if len(default_avatars) != len(default_avatar_ids):
                return JsonResponse({"error": "Some default avatars not found"}, status=404)
            campaign.default_avatars.set(default_avatars)
        except Exception as e:
            return JsonResponse({"error": f"Error updating default avatars: {str(e)}"}, status=400)
    else:
        # Clear default avatars if empty array is provided
        campaign.default_avatars.clear()

    # Save campaign changes
    campaign.save()
    
    # Generate response with updated video arrays information
    updated_ugc_ids = list(campaign.ugc_videos.values_list('id', flat=True))
    updated_uploaded_ids = list(campaign.uploaded_videos.values_list('id', flat=True))
    updated_default_avatar_ids = list(campaign.default_avatars.values_list('id', flat=True))
    
    return JsonResponse({
        "message": "Campaign video arrays updated successfully",
        "campaign_id": campaign.id,
        "updated_video_arrays": {
            "ugc_video_ids": updated_ugc_ids,
            "uploaded_video_ids": updated_uploaded_ids,
            "default_avatar_ids": updated_default_avatar_ids
        },
        "status": "updated"
    }, status=200)


@csrf_exempt
@jwt_auth_required
def get_campaign_hooks(request, campaign_id):
    """
    Get hooks available for the campaign - uses the same logic as get_campaign_by_id
    Response: { hooks: [{ id: int, text: string, created_at: datetime }] }
    """
    if request.method != "GET":
        return JsonResponse({"error": "Only GET method allowed"}, status=405)

    try:
        campaign = Campaigns.objects.get(id=campaign_id)
    except Campaigns.DoesNotExist:
        return JsonResponse({"error": "Campaign not found"}, status=404)

    # Use the same hooks logic as get_campaign_by_id to ensure consistency
    hooks_list = []
    
    # Prioritize campaign-specific hooks if they exist
    if campaign.hooks:
        for i, hook_text in enumerate(campaign.hooks):
            hooks_list.append({
                'id': f"campaign_{campaign.id}_{i}",  # Use campaign-based ID for custom hooks
                'text': hook_text,
                'created_at': campaign.created_at.isoformat(),  # Use campaign creation date
                'source': 'campaign'
            })
    # Fallback to product hooks if no campaign-specific hooks
    elif campaign.product:
        hooks = ProductHooks.objects.filter(Products=campaign.product).order_by('-created_at')
        for hook in hooks:
            hooks_list.append({
                'id': hook.id,
                'text': hook.text,
                'created_at': hook.created_at.isoformat(),
                'source': 'product'
            })
    
    return JsonResponse({
        "hooks": hooks_list,
        "campaign_id": campaign.id,
        "product_id": campaign.product.id if campaign.product else None,
        "product_name": campaign.product.name if campaign.product else None,
        "total_hooks": len(hooks_list)
    }, status=200)

@csrf_exempt
@jwt_auth_required
def update_campaign_hooks(request, campaign_id):
    """
    Update hooks for a specific campaign
    Request body: { hooks: [string, string, ...] }
    Response: { message: string, hooks: [string, ...], total_hooks: int }
    """
    if request.method != "PUT" and request.method != "POST":
        return JsonResponse({"error": "Only PUT/POST method allowed"}, status=405)

    try:
        campaign = Campaigns.objects.get(id=campaign_id)
    except Campaigns.DoesNotExist:
        return JsonResponse({"error": "Campaign not found"}, status=404)

    try:
        data = json.loads(request.body)
        hooks = data.get('hooks', [])
        
        # Validate hooks data
        if not isinstance(hooks, list):
            return JsonResponse({"error": "Hooks must be a list"}, status=400)
        
        # Filter out empty hooks and validate length
        filtered_hooks = []
        for hook in hooks:
            if isinstance(hook, str) and hook.strip():
                if len(hook.strip()) > 500:
                    return JsonResponse({"error": f"Hook text too long (max 500 characters): '{hook[:50]}...'"}, status=400)
                filtered_hooks.append(hook.strip())
        
        # Update campaign hooks
        campaign.hooks = filtered_hooks
        campaign.save()
        
        return JsonResponse({
            "message": "Campaign hooks updated successfully",
            "campaign_id": campaign.id,
            "hooks": campaign.hooks,
            "total_hooks": len(campaign.hooks)
        }, status=200)
        
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON data"}, status=400)
    except Exception as e:
        return JsonResponse({"error": f"Failed to update hooks: {str(e)}"}, status=500)

@csrf_exempt
@jwt_auth_required
def get_campaign_videos(request, campaign_id):
    """Get all available UGC and uploaded videos and selected videos for a specific campaign"""
    if request.method != "GET":
        return JsonResponse({"error": "Only GET method allowed"}, status=405)

    try:
        campaign = Campaigns.objects.get(id=campaign_id)
    except Campaigns.DoesNotExist:
        return JsonResponse({"error": "Campaign not found"}, status=404)
    
    user = campaign.user
    
    # Get all available UGC videos for the user (same as get-all-videos API)
    all_ugc_videos = GeneratedMedia.objects.filter(user=user, file_type='video').values(
        'id', 'file', 'created_at', 'duration'
    )
    
    # Get all available uploaded videos for the user
    all_uploaded_videos = UploadedVideos.objects.filter(user=user).values(
        'id', 'file', 'created_at'
    )
    
    # Get all available default avatars (global, available to all users)
    all_default_avatars = DefaultAvatars.objects.all().values(
        'id', 'file', 'created_at'
    )
    
    # Get selected videos in this campaign
    selected_ugc_ids = list(campaign.ugc_videos.values_list('id', flat=True))
    selected_uploaded_ids = list(campaign.uploaded_videos.values_list('id', flat=True))
    selected_default_avatar_ids = list(campaign.default_avatars.values_list('id', flat=True))
    
    # Generate presigned URLs for all videos
    client = Minio(
        ENDPOINT_HETZNER,
        access_key=ACCESS_KEY_HETZNER,
        secret_key=SECRET_KEY_HETZNER,
        secure=True
    )
    
    # Add presigned URLs to UGC videos
    ugc_videos_with_urls = []
    for video in all_ugc_videos:
        try:
            presigned_url = client.presigned_get_object(BUCKET_HETZNER, video['file'])
            ugc_videos_with_urls.append({
                'id': video['id'],
                'file': video['file'],
                'url': presigned_url,
                'created_at': video['created_at'].isoformat(),
                'duration': video['duration'],
                'selected': video['id'] in selected_ugc_ids
            })
        except Exception as e:
            print(f"Error generating URL for UGC video {video['id']}: {e}")
            ugc_videos_with_urls.append({
                'id': video['id'],
                'file': video['file'],
                'url': '',
                'created_at': video['created_at'].isoformat(),
                'duration': video['duration'],
                'selected': video['id'] in selected_ugc_ids
            })
    
    # Add presigned URLs to uploaded videos
    uploaded_videos_with_urls = []
    for video in all_uploaded_videos:
        try:
            presigned_url = client.presigned_get_object(BUCKET_HETZNER, video['file'])
            uploaded_videos_with_urls.append({
                'id': video['id'],
                'file': video['file'],
                'url': presigned_url,
                'created_at': video['created_at'].isoformat(),
                'selected': video['id'] in selected_uploaded_ids
            })
        except Exception as e:
            print(f"Error generating URL for uploaded video {video['id']}: {e}")
            uploaded_videos_with_urls.append({
                'id': video['id'],
                'file': video['file'],
                'url': '',
                'created_at': video['created_at'].isoformat(),
                'selected': video['id'] in selected_uploaded_ids
            })
    
    # Add presigned URLs to default avatars
    default_avatars_with_urls = []
    for avatar in all_default_avatars:
        try:
            presigned_url = client.presigned_get_object(BUCKET_HETZNER, avatar['file'])
            default_avatars_with_urls.append({
                'id': avatar['id'],
                'file': avatar['file'],
                'url': presigned_url,
                'created_at': avatar['created_at'].isoformat(),
                'selected': avatar['id'] in selected_default_avatar_ids
            })
        except Exception as e:
            print(f"Error generating URL for default avatar {avatar['id']}: {e}")
            default_avatars_with_urls.append({
                'id': avatar['id'],
                'file': avatar['file'],
                'url': '',
                'created_at': avatar['created_at'].isoformat(),
                'selected': avatar['id'] in selected_default_avatar_ids
            })
    

    
    response_data = {
        'campaign_id': campaign.id,
        'campaign_name': campaign.name,
        'ugc_videos': {
            'total_count': len(ugc_videos_with_urls),
            'selected_count': len(selected_ugc_ids),
            'videos': ugc_videos_with_urls
        },
        'uploaded_videos': {
            'total_count': len(uploaded_videos_with_urls),
            'selected_count': len(selected_uploaded_ids),
            'videos': uploaded_videos_with_urls
        },
        'default_avatars': {
            'total_count': len(default_avatars_with_urls),
            'selected_count': len(selected_default_avatar_ids),
            'avatars': default_avatars_with_urls
        },
        'selected_video_ids': {
            'ugc_video_ids': selected_ugc_ids,
            'uploaded_video_ids': selected_uploaded_ids,
            'default_avatar_ids': selected_default_avatar_ids
        }
    }
    
    return JsonResponse(response_data, status=200)




@csrf_exempt
@jwt_auth_required
def get_campaign_demo_videos(request, campaign_id):
    """Get all available demo videos and selected demo videos for a specific campaign"""
    if request.method != "GET":
        return JsonResponse({"error": "Only GET method allowed"}, status=405)

    try:
        campaign = Campaigns.objects.get(id=campaign_id)
    except Campaigns.DoesNotExist:
        return JsonResponse({"error": "Campaign not found"}, status=404)
    
    user = campaign.user
    
    # Get all available demo videos for the user
    all_demo_videos = DemoVideos.objects.filter(user=user).values(
        'id', 'file', 'created_at'
    )
    
    # Get selected demo videos in this campaign
    selected_demo_ids = list(campaign.demo_videos.values_list('id', flat=True))
    
    # Generate presigned URLs for all demo videos
    client = Minio(
        ENDPOINT_HETZNER,
        access_key=ACCESS_KEY_HETZNER,
        secret_key=SECRET_KEY_HETZNER,
        secure=True
    )
    
    # Add presigned URLs to demo videos
    demo_videos_with_urls = []
    for video in all_demo_videos:
        try:
            presigned_url = client.presigned_get_object(BUCKET_HETZNER, video['file'])
            demo_videos_with_urls.append({
                'id': video['id'],
                'file': video['file'],
                'url': presigned_url,
                'created_at': video['created_at'].isoformat(),
                'selected': video['id'] in selected_demo_ids
            })
        except Exception as e:
            print(f"Error generating URL for demo video {video['id']}: {e}")
            demo_videos_with_urls.append({
                'id': video['id'],
                'file': video['file'],
                'url': '',
                'created_at': video['created_at'].isoformat(),
                'selected': video['id'] in selected_demo_ids
            })
    
    response_data = {
        'campaign_id': campaign.id,
        'campaign_name': campaign.name,
        'demo_videos': {
            'total_count': len(demo_videos_with_urls),
            'selected_count': len(selected_demo_ids),
            'videos': demo_videos_with_urls
        },
        'selected_video_ids': {
            'demo_video_ids': selected_demo_ids
        }
    }
    
    return JsonResponse(response_data, safe=False, status=200)

@csrf_exempt
@jwt_auth_required
def get_campaign_sounds(request, campaign_id):
    """Get all available TikTok sounds and user audios and selected sounds for a specific campaign"""
    if request.method != "GET":
        return JsonResponse({"error": "Only GET method allowed"}, status=405)

    try:
        campaign = Campaigns.objects.get(id=campaign_id)
    except Campaigns.DoesNotExist:
        return JsonResponse({"error": "Campaign not found"}, status=404)
    
    user = campaign.user
    
    # Get all available TikTok sounds (available to all users)
    all_tiktok_sounds = TikTokSound.objects.all().values(
        'id', 'name', 'audio_file', 'image', 'created_at', 'updated_at'
    )
    
    # Get all available user audios for the user
    all_user_audios = UserAudio.objects.filter(user=user).values(
        'id', 'name', 'audio_file', 'file_size', 'duration', 'created_at', 'updated_at'
    )
    
    # Get selected sounds in this campaign
    selected_tiktok_sound_ids = list(campaign.tiktok_sounds.values_list('id', flat=True))
    selected_user_audio_ids = list(campaign.user_audios.values_list('id', flat=True))
    
    # Generate presigned URLs for all sounds
    client = Minio(
        ENDPOINT_HETZNER,
        access_key=ACCESS_KEY_HETZNER,
        secret_key=SECRET_KEY_HETZNER,
        secure=True
    )
    
    # Add presigned URLs to TikTok sounds
    tiktok_sounds_with_urls = []
    for sound in all_tiktok_sounds:
        try:
            audio_url = client.presigned_get_object(BUCKET_HETZNER, sound['audio_file'])
            image_url = client.presigned_get_object(BUCKET_HETZNER, sound['image'])
            tiktok_sounds_with_urls.append({
                'id': sound['id'],
                'name': sound['name'],
                'audio_file': sound['audio_file'],
                'audio_url': audio_url,
                'image': sound['image'],
                'image_url': image_url,
                'created_at': sound['created_at'].isoformat(),
                'updated_at': sound['updated_at'].isoformat(),
                'selected': sound['id'] in selected_tiktok_sound_ids
            })
        except Exception as e:
            print(f"Error generating URL for TikTok sound {sound['id']}: {e}")
            tiktok_sounds_with_urls.append({
                'id': sound['id'],
                'name': sound['name'],
                'audio_file': sound['audio_file'],
                'audio_url': '',
                'image': sound['image'],
                'image_url': '',
                'created_at': sound['created_at'].isoformat(),
                'updated_at': sound['updated_at'].isoformat(),
                'selected': sound['id'] in selected_tiktok_sound_ids
            })
    
    # Add presigned URLs to user audios
    user_audios_with_urls = []
    for audio in all_user_audios:
        try:
            audio_url = client.presigned_get_object(BUCKET_HETZNER, audio['audio_file'])
            user_audios_with_urls.append({
                'id': audio['id'],
                'name': audio['name'],
                'audio_file': audio['audio_file'],
                'audio_url': audio_url,
                'file_size': audio['file_size'],
                'duration': audio['duration'],
                'created_at': audio['created_at'].isoformat(),
                'updated_at': audio['updated_at'].isoformat(),
                'selected': audio['id'] in selected_user_audio_ids
            })
        except Exception as e:
            print(f"Error generating URL for user audio {audio['id']}: {e}")
            user_audios_with_urls.append({
                'id': audio['id'],
                'name': audio['name'],
                'audio_file': audio['audio_file'],
                'audio_url': '',
                'file_size': audio['file_size'],
                'duration': audio['duration'],
                'created_at': audio['created_at'].isoformat(),
                'updated_at': audio['updated_at'].isoformat(),
                'selected': audio['id'] in selected_user_audio_ids
            })
    
    response_data = {
        'campaign_id': campaign.id,
        'campaign_name': campaign.name,
        'tiktok_sounds': {
            'total_count': len(tiktok_sounds_with_urls),
            'selected_count': len(selected_tiktok_sound_ids),
            'sounds': tiktok_sounds_with_urls
        },
        'user_audios': {
            'total_count': len(user_audios_with_urls),
            'selected_count': len(selected_user_audio_ids),
            'audios': user_audios_with_urls
        },
        'selected_sound_ids': {
            'tiktok_sound_ids': selected_tiktok_sound_ids,
            'user_audio_ids': selected_user_audio_ids
        }
    }
    
    return JsonResponse(response_data, safe=False, status=200)

@csrf_exempt
@jwt_auth_required
def update_campaign_sounds(request, campaign_id):
    """Update the selected TikTok sounds and user audios for a specific campaign"""
    if request.method != "POST":
        return JsonResponse({"error": "Only POST method allowed"}, status=405)

    try:
        campaign = Campaigns.objects.get(id=campaign_id)
    except Campaigns.DoesNotExist:
        return JsonResponse({"error": "Campaign not found"}, status=404)
    
    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON format"}, status=400)
    
    # Get the sound IDs from the request
    tiktok_sound_ids = data.get('tiktok_sound_ids', [])
    user_audio_ids = data.get('user_audio_ids', [])
    
    # Validate that the sounds belong to the campaign's user
    user = campaign.user
    
    # Clear existing selections
    campaign.tiktok_sounds.clear()
    campaign.user_audios.clear()
    
    # Add selected TikTok sounds (available to all users)
    if tiktok_sound_ids:
        valid_tiktok_sounds = TikTokSound.objects.filter(
            id__in=tiktok_sound_ids
        )
        campaign.tiktok_sounds.add(*valid_tiktok_sounds)
    
    # Add selected user audios
    if user_audio_ids:
        valid_user_audios = UserAudio.objects.filter(
            id__in=user_audio_ids,
            user=user
        )
        campaign.user_audios.add(*valid_user_audios)
    
    campaign.save()
    
    return JsonResponse({
        "message": "Campaign sounds updated successfully",
        "campaign_id": campaign.id,
        "updated_tiktok_sound_ids": list(campaign.tiktok_sounds.values_list('id', flat=True)),
        "updated_user_audio_ids": list(campaign.user_audios.values_list('id', flat=True))
    }, status=200)

@csrf_exempt
@jwt_auth_required
def upload_default_avatars(request):
    if request.method != 'POST':
        return JsonResponse({"error": "Only POST method allowed"}, status=405)

    file = request.FILES.get("file")

    if not file:
        return JsonResponse({"error": "No file provided"}, status=400)

    # Validate file type
    mime_type, _ = mimetypes.guess_type(file.name)
    if not mime_type or not (mime_type.startswith("image/") or mime_type.startswith("video/")):
        return JsonResponse({"error": "Unsupported file type. Only image and video files are allowed."}, status=400)

    client = Minio(
        ENDPOINT_HETZNER,
        access_key=ACCESS_KEY_HETZNER,
        secret_key=SECRET_KEY_HETZNER,
        secure=True
    )

    timestamped_name = f"{datetime.now().strftime('%Y-%m-%d_%H%M%S.%f')}_{file.name}"
    object_name = f"default_avatars/{timestamped_name}"

    with NamedTemporaryFile(delete=False) as temp_file:
        for chunk in file.chunks():
            temp_file.write(chunk)
        temp_file_path = temp_file.name

    try:
        if not client.bucket_exists(BUCKET_HETZNER):
            return JsonResponse({"error": f"Bucket '{BUCKET_HETZNER}' does not exist."}, status=500)
    except S3Error as e:
        return JsonResponse({"error": f"Error checking bucket: {str(e)}"}, status=500)

    try:
        upload_to_minio_with_retry(client, BUCKET_HETZNER, object_name, temp_file_path)
    except Exception as e:
        os.remove(temp_file_path)
        return JsonResponse({"error": f"Error uploading file: {str(e)}"}, status=500)

    os.remove(temp_file_path)

    default_avatar = DefaultAvatars.objects.create(
        file=object_name
    )

    return JsonResponse({
        "message": "Default avatar uploaded successfully",
        "avatar_id": default_avatar.id
    }, status=201)

@csrf_exempt
@jwt_auth_required
def refresh_tiktok_token(request):
    """
    Manually refresh TikTok access token for a specific account
    """
    try:
        data = json.loads(request.body)
        email = data.get('email')
        account_id = data.get('account_id')
        
        if not email:
            return JsonResponse({"error": "Email is required"}, status=400)
        
        if not account_id:
            return JsonResponse({"error": "Account ID is required"}, status=400)
        
        try:
            user = User.objects.get(email=email)
        except User.DoesNotExist:
            return JsonResponse({"error": "User not found"}, status=404)
        
        try:
            account = UserTikTokAccounts.objects.get(id=account_id, user=user)
        except UserTikTokAccounts.DoesNotExist:
            return JsonResponse({"error": "TikTok account not found"}, status=404)
        
        # Attempt to refresh the token
        from .utils import refresh_tiktok_access_token
        success, new_access_token, new_refresh_token, error = refresh_tiktok_access_token(account)
        
        if success:
            return JsonResponse({
                "message": "TikTok token refreshed successfully",
                "account_id": account.id,
                "username": account.username,
                "expires_at": account.expires_at.isoformat() if account.expires_at else None
            }, status=200)
        else:
            return JsonResponse({
                "error": "Failed to refresh TikTok token",
                "details": error,
                "account_id": account.id,
                "username": account.username
            }, status=400)
            
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)
    except Exception as e:
        return JsonResponse({"error": f"Unexpected error: {str(e)}"}, status=500)

@csrf_exempt
def send_magic_link(request):
    data = json.loads(request.body)
    email = data.get("email")

    if not email:
        return JsonResponse({"error": "Email is required"}, status=400)

    payload = {"email": email, "iat": 0}
    token = jwt.encode(payload, settings.SECRET_KEY, algorithm="HS256")

    encrypted_token = deterministic_encrypt(token)

    magic_link = f"{FRONTEND_URL}magic-login?token={encrypted_token}&email={email}"

    # Send email
    message = f"""
    <h3>Login to Your Account</h3>
    <p>Click below link to log in securely:</p>
    <a href="{magic_link}">{magic_link}</a>
    """
    msg = MIMEText(message, "html")
    msg["Subject"] = "Your Magic Login Link"
    msg["From"] = MAIL
    msg["To"] = email

    try:
        with smtplib.SMTP("smtp.gmail.com", MAIL_PORT) as server:
            server.starttls()
            server.login(MAIL, MAIL_PASSWORD)
            server.send_message(msg)

        return JsonResponse({"message": "Magic link sent successfully!"})
    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)

@csrf_exempt
def verify_magic_link_token(request):
    if request.method != "POST":
        return JsonResponse({"error": "Only POST allowed"}, status=405)

    try:
        data = json.loads(request.body)
        email = data.get("email")
        enc_token = data.get("token")

        if not email or not enc_token:
            return JsonResponse({"error": "Email and token are required"}, status=400)

        try:
            token = deterministic_decrypt(enc_token)
            decoded = jwt.decode(token, settings.SECRET_KEY, algorithms=["HS256"])
        except ValueError:
            return JsonResponse({"error": "Invalid or tampered token"}, status=400)
        except (ExpiredSignatureError, InvalidTokenError):
            return JsonResponse({"error": "Invalid JWT"}, status=400)

        if decoded.get("email") != email:
            return JsonResponse({"error": "Token/email mismatch"}, status=400)

        # Extract user name from email
        first_name, last_name = extract_name_from_email(email)

        user, created = User.objects.get_or_create(
            email=email,
            defaults={"first_name": first_name, "last_name": last_name},
        )

        # Issue normal app tokens (1-hour expiry)
        refresh = RefreshToken.for_user(user)
        payload = {
            "user_id": user.id,
            "email": user.email,
            "exp": datetime.utcnow() + timedelta(days=1),
            "iat": datetime.utcnow(),
        }
        access_token = jwt.encode(payload, settings.SECRET_KEY, algorithm="HS256")
        user.token = access_token
        user.save()

        return JsonResponse({
            "success": True,
            "message": "User authenticated via magic link",
            "email": user.email,
            "token": access_token,
            "refresh": str(refresh),
        }, status=200)

    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)
    
def extract_name_from_email(email):
    local_part = email.split('@')[0]

    cleaned = re.sub(r'[._-]+', ' ', local_part)

    cleaned = re.sub(r'\d+', '', cleaned)

    parts = cleaned.strip().split()

    parts = [p.capitalize() for p in parts if p]

    first_name = parts[0] if parts else ''
    last_name = parts[1] if len(parts) > 1 else ''

    return first_name, last_name

def deterministic_encrypt(token: str) -> str:
    """Generate a deterministic HMAC signature for the token."""
    signature = hmac.new(
        settings.SECRET_KEY.encode(),
        token.encode(),
        hashlib.sha256
    ).hexdigest()
    combined = f"{token}:{signature}"
    return base64.urlsafe_b64encode(combined.encode()).decode()

def deterministic_decrypt(encoded: str) -> str:
    """Decode and verify deterministic HMAC token"""
    decoded = base64.urlsafe_b64decode(encoded.encode()).decode()
    token, signature = decoded.split(":")
    valid_sig = hmac.new(
        settings.SECRET_KEY.encode(),
        token.encode(),
        hashlib.sha256
    ).hexdigest()

    if not hmac.compare_digest(valid_sig, signature):
        raise ValueError("Invalid token signature")
    return token
