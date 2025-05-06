# scrolling_ai_app/asgi.py
import os
import django
from channels.routing import ProtocolTypeRouter, URLRouter
from channels.auth import AuthMiddlewareStack
from scrolling_ai_app.routing import websocket_urlpatterns  # Adjust 'app' if your app is named differently

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "scrolling_ai_app.settings")
django.setup()

application = ProtocolTypeRouter({
    "http": django.core.asgi.get_asgi_application(),
    "websocket": AuthMiddlewareStack(
        URLRouter(websocket_urlpatterns)
    ),
})
