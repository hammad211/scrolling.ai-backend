from django.shortcuts import render
from django.http import HttpResponse
import logging

logger = logging.getLogger(__name__)

def home_view(request):
    logger.info("This is an info message")
    
    if request.user.is_authenticated:
        username = request.user.username
        email = request.user.email
    else:
        username = None
        email = None
    
    return render(request, "home.html", {
        "username": username,
        "email": email
    })
