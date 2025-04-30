# myapp/urls.py

from django.urls import path
from . import views
from .views import CreateUserView

urlpatterns = [
    #path('', views.home_view, name='home'),
    #path('create-checkout-session/', views.create_checkout_session, name='create_checkout_session'),
    #path('dashboard/', views.dashboard, name='dashboard'),
    path("get-all-plans/", views.get_all_plans, name="get-all-plans"),
    path('register/', CreateUserView.as_view(), name='user-register'),
]
