# 📸 Scrolling.ai – UGC Content Creator & TikTok Scheduler

Scrolling.ai is a powerful AI-driven UGC (User Generated Content) platform designed to help creators and marketers generate video ads, AI avatars, viral hooks, and campaign content at scale. It supports TikTok scheduling, product promotion, and end-to-end campaign management.

## Features

- Register or retrieve a user by email
- List available subscription plans (fetched from Stripe)
- Create a checkout session to initiate a subscription
- Handle Stripe webhook for subscription completion
- Retrieve a user's subscription by email
- Handle Stripe webhook for subscription upgrade
- Upgrade a user's subscription
- Cancel user's current subscription
- Generate Image
- Generate Video with text
- Fetch video from id
- Fetch all images
- Fetch all videos
- Fetch all demo videos
- Upload files
- Delete images
- Fetch all user videos
- Fetch all avatars
- Fetch all avatars by id
- Upload avatars
- Fetch all demo videos by id
- Upload demo videos
- Create ad video
- Check ad video generation status
- Use default avatars
- Import own avatars
- Use avatars to generate videos
- Create campaigns
- Delete campaigns
- Connect Tiktok Account
- Scheduled posts of videos on tiktok
- Generate hooks+demo videos


## Tech Stack

- Python 3.10.17
- Django
- Django REST Framework
- Stripe
- PostgreSQL
- SimpleJWT for authentication

## Setup Instructions

```bash
git clone git@github.com:vdgroupllc/scrolling.ai-backend.git
sudo apt update
sudo apt install -y python3.10 python3.10-venv python3.10-dev
python3 --version
python3 -m venv venv
source venv/bin/activate
pip3 install -r requirements.txt
python3 manage.py makemigrations scrolling_ai_app
python3 manage.py migrate
python3 manage.py load_pricing_plans
python3 manage.py runserver
celery -A scrolling_ai worker -l info
python manage.py create_periodic_tasks
celery -A scrolling_ai beat --loglevel=info
```
## Setup env 

```bash

DB_NAME=
DB_USER=
DB_PASSWORD=
DB_HOST=
DB_PORT=

STRIPE_PUBLIC_KEY=
STRIPE_SECRET_KEY= 
STRIPE_WEBHOOK_SECRET=

SOCIAL_AUTH_GOOGLE_OAUTH2_KEY=
SOCIAL_AUTH_GOOGLE_OAUTH2_SECRET=

API_KEY_IMAGINEART=
RUNWAYML_API_KEY= 
ENDPOINT_HETZNER= 
ACCESS_KEY_HETZNER=
SECRET_KEY_HETZNER=
BUCKET_HETZNER=
OPENAI_API_KEY=
REPLICATE_API_KEY= 
```

## Configure stripe webhooks on stripe dashboard
add your server's webhook endpoint with permissions on stripe
Add following events in the webhooks: 
- checkout.session.completed
- customer.created
- customer.subscription.updated

# Production Url 
https://scrolling.ai