import jwt
from django.http import JsonResponse
from django.conf import settings
from scrolling_ai_app.models import User

def authenticate_request(request):
    auth_header = request.headers.get('Authorization', '')
    if not auth_header.startswith('Bearer '):
        return None, 'Authorization header missing or malformed'

    token = auth_header.split(' ')[1]
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=['HS256'])
    except jwt.ExpiredSignatureError:
        return None, 'Token has expired'
    except jwt.InvalidTokenError:
        return None, 'Invalid token'

    try:
        user = User.objects.get(id=payload['user_id'])
    except User.DoesNotExist:
        return None, 'User not found'

    return user, None

def jwt_auth_required(view_func):
    def wrapper(request, *args, **kwargs):
        user, error = authenticate_request(request)
        if error:
            return JsonResponse({'error': error}, status=401)
        request.user = user
        return view_func(request, *args, **kwargs)
    return wrapper
