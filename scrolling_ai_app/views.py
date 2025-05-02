# users/views.py

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.forms.models import model_to_dict
from .models import User, Subscription, Plan
from .serializers import UserCreateSerializer
from rest_framework_simplejwt.tokens import RefreshToken
from django.conf import settings
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from django.http import JsonResponse
from django.http import HttpResponse
import stripe
from datetime import datetime
from django.utils.timezone import make_aware, now
import json
from django.views.decorators.csrf import csrf_exempt

stripe.api_key = settings.STRIPE_SECRET_KEY

class CreateUserView(APIView):
    def post(self, request):
        email = request.data.get("email")
        if not email:
            return Response({"error": "Email is required."}, status=status.HTTP_400_BAD_REQUEST)

        user = User.objects.filter(email=email).first()

        if user:
            refresh = RefreshToken.for_user(user)
            serializer = UserCreateSerializer(user)

            return Response({
                'user': serializer.data,
                'refresh': str(refresh),
                'access': str(refresh.access_token),
            }, status=status.HTTP_200_OK)

        serializer = UserCreateSerializer(data=request.data)
        if serializer.is_valid():
            user = serializer.save()
            refresh = RefreshToken.for_user(user)

            return Response({
                'user': serializer.data,
                'refresh': str(refresh),
                'access': str(refresh.access_token),
            }, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

# @api_view(['GET'])
# @permission_classes([IsAuthenticated])
def get_all_plans(request):
    try:
        prices = stripe.Price.list(limit=3)

        plans = []
        for price in prices['data']:
            product = stripe.Product.retrieve(price['product'])
            plans.append({
                "id": price.id,
                "currency": price.currency,
                "interval": price.recurring['interval'] if 'recurring' in price else None,
                "amount": price.unit_amount / 100,
                "product_name": product.name,
                "product_description": product.description,
            })

        return JsonResponse({"plans": plans})
    
    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)
    
@csrf_exempt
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
            success_url="http://localhost:3000/dashboard",
            cancel_url="http://localhost:3000/cancel",
        )

        return JsonResponse({"sessionUrl": session.url})


@csrf_exempt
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

        updated_subscription = stripe.Subscription.modify(
            subscription_id,
            items=[{
                "id": old_item_id,
                "price": new_price_id,
            }],
            proration_behavior='none'  # or 'create_prorations' if immediate billing
        )

        return JsonResponse({"message": "Subscription updated successfully"})

    except Exception as e:
        return JsonResponse({"error": str(e)}, status=500)
    
@csrf_exempt
class CancelSubscriptionView(APIView):
    def post(self, request):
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
