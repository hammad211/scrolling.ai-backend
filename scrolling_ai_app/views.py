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

        try:
            stripe_subscription = stripe.Subscription.retrieve(subscription_id)
            interval = stripe_subscription['items']['data'][0]['plan']['interval']
            price_id = stripe_subscription['items']['data'][0]['plan']['id']
            amount = stripe_subscription['items']['data'][0]['price']['unit_amount'] / 100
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
                existing_subscription.plan_amount = amount
                existing_subscription.status = stripe_subscription['status']
                existing_subscription.plan_interval = interval
                existing_subscription.save()

                print("Updated existing subscription record:", existing_subscription)
            else:
                # Create a new subscription if no matching subscription is found
                subscription_record = Subscription.objects.create(
                    user=user,
                    plan=plan,
                    stripe_price_id=price_id,
                    plan_name=plan.name,
                    plan_amount=amount,
                    stripe_customer_id=customer_id,
                    stripe_subscription_id=subscription_id,
                    status=stripe_subscription['status'],
                    plan_interval=interval,
                )

                print("Created new subscription record:", subscription_record)

        except (User.DoesNotExist, stripe.error.StripeError, KeyError) as e:
            print(f"Error processing checkout.session.completed: {e}")
            return HttpResponse(status=400)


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