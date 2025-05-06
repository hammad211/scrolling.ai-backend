from django.core.management.base import BaseCommand
from scrolling_ai_app.tasks import check_runway_tasks

class Command(BaseCommand):
    help = 'Checks RunwayML tasks and updates their statuses'

    def handle(self, *args, **kwargs):
        check_runway_tasks()
        self.stdout.write(self.style.SUCCESS("Runway task check complete."))
