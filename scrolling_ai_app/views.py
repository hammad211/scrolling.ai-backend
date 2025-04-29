from django.shortcuts import render
from django.http import HttpResponse
import logging

logger = logging.getLogger(__name__)

def home_view(request):
    logger.info("This is an info message")
    
    if request.user.is_authenticated:
        print("------------ USER INFO ------------")
        print("Username:", request.user.username)
        print("Email:", request.user.email)
        print("First name:", request.user.first_name)
        print("Last name:", request.user.last_name)
        print("User ID:", request.user.id)
        print("Is Staff:", request.user.is_staff)
        print("Is Superuser:", request.user.is_superuser)
        print("Is Active:", request.user.is_active)
        print("Date Joined:", request.user.date_joined)
        print("Last Login:", request.user.last_login)
        
        # All user attributes
        print("\n__dict__ of user:", request.user.__dict__)
        
        # Auth backend session data
        print("\nSession data:", request.session.items())

        # If using socialaccount (like Google Sign In)
        if hasattr(request.user, 'socialaccount_set'):
            social_accounts = request.user.socialaccount_set.all()
            for account in social_accounts:
                print("Provider:", account.provider)
                print("UID:", account.uid)
                print("Extra Data:", account.extra_data)

        print("------------------------------------")
        username = request.user.username
        email = request.user.email
    else:
        username = None
        email = None
    
    return render(request, "home.html", {
        "username": username,
        "email": email
    })
