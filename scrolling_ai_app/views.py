# users/views.py

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from .models import User
from .serializers import UserCreateSerializer
from rest_framework_simplejwt.tokens import RefreshToken
from django.conf import settings
from django.http import JsonResponse
import stripe
import uuid
stripe.api_key = settings.STRIPE_SECRET_KEY

class CreateUserView(APIView):
    def post(self, request):
        serializer = UserCreateSerializer(data=request.data)
        if serializer.is_valid():
            user = serializer.save()

            # Generate JWT token
            refresh = RefreshToken.for_user(user)

            return Response({
                'user': serializer.data,
                'refresh': str(refresh),
                'access': str(refresh.access_token),
            }, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


def get_all_plans(request):
    try:
        # Fetch all active prices (plans)
        prices = stripe.Price.list(limit=3)

        plans = []
        for price in prices['data']:
            # Optionally expand related product info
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