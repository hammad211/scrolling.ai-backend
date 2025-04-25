
import logging
from django.http import HttpResponse

logger = logging.getLogger('scrolling_ai_app')

def home_view(request):
    logger.info("This is an info message")
    try:
        1 / 0 
    except Exception as e:
        logger.error(f"An error occurred: {e}")
    return HttpResponse("Check the logs!")
