# Stripe Subscription API with Django

This project provides an API for managing user subscriptions using Stripe and Django REST Framework.

## Features

- Register or retrieve a user by email
- List available subscription plans (fetched from Stripe)
- Create a checkout session to initiate a subscription
- Handle Stripe webhook for subscription completion
- Retrieve a user's subscription by email
- Handle Stripe webhook for subscription upgrade
- Upgrade a user's subscription
- Cancel user's current subscription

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
```

## Configure stripe webhooks on stripe dashboard
add your server's webhook endpoint with permissions on stripe
Add following events in the webhooks: 
- checkout.session.completed
- customer.created
- customer.subscription.updated