from django.core.management.base import BaseCommand
from scrolling_ai_app.models import Plan

class Command(BaseCommand):
    help = 'Load pricing plan data directly into the database'

    def handle(self, *args, **kwargs):
        # Hardcoded data from your CSV file
        pricing_plans_data = [
            {
                'price_id': 'price_1RJ7gqJDGk7W7qfEx2Lzt6b7',  # You need to update this to the correct Ultra pro price ID
                'name': 'Ultra',
                'currency': 'usd',
                'interval': 'month',
                'description': 'Ultra subscription plan - $95/month',
                'amount': 95.0,  # Updated to match dashboard
                'avatars': 10,
                'campaigns': 10,
                'videos': 10
            },
            {
                'price_id': 'price_1RIrdQJDGk7W7qfEkfOmUqxr',  # You need to update this to the correct Pro Plan price ID
                'name': 'Pro',
                'currency': 'usd',
                'interval': 'month',
                'description': 'Pro subscription plan - $49/month',
                'amount': 49.0,  # Updated to match dashboard
                'avatars': 10,
                'campaigns': 10,
                'videos': 10
            },
            {
                'price_id': 'price_1RIrdPJDGk7W7qfEamXSLEeU',  # You need to update this to the correct Basic Plan price ID
                'name': 'Basic',
                'currency': 'usd',
                'interval': 'month',
                'description': 'Basic subscription plan - $19/month',
                'amount': 19.0,  # Updated to match dashboard
                'avatars': 10,
                'campaigns': 10,
                'videos': 10
            }
        ]
        
        # Iterate over the data and create PricingPlan objects
        for plan_data in pricing_plans_data:
            Plan.objects.create(
                price_id=plan_data['price_id'],
                name=plan_data['name'],
                currency=plan_data['currency'],
                interval=plan_data['interval'],
                description=plan_data['description'],
                amount=plan_data['amount'],
                avatars=plan_data['avatars'],
                campaigns=plan_data['campaigns'],
                videos=plan_data['videos']
            )
        
        self.stdout.write(self.style.SUCCESS('Successfully loaded pricing plans'))
