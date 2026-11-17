# Piki Ora Django REST API

ISCG7420 Assignment 2 backend. React companion repository:
https://github.com/karsonYe0129/ISCG7420-2026-S2-Assignment2-React

Live API: https://piki-ora-a2-api.onrender.com/api/health/

## Local development

Python 3.12 recommended.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo
python manage.py createsuperuser
python manage.py runserver
```

SQLite is the default local database. Environment variables must be exported;
Django does not automatically load .env. For PostgreSQL, export DATABASE_URL.
Use the supplied .env.example as a template; never publish real credentials.
Staff use the React login page. Built-in Django Admin is not installed or routed.

## Tests and deployment

```bash
python manage.py collectstatic --noinput
python manage.py makemigrations --check --dry-run
python manage.py test clinic
```

There are 31 API tests. The simultaneous-booking test requires PostgreSQL and is
skipped on SQLite. Core rules include patient ownership, staff permissions,
slot overlap checks, cancellation and atomic rescheduling. See API.md.

Render build: bash build.sh
Render start: gunicorn config.wsgi:application --bind 0.0.0.0:$PORT
Configure DEBUG=false, SECRET_KEY, DATABASE_URL, CORS_ALLOWED_ORIGINS and
PYTHON_VERSION=3.12.10. Render hostname is added to ALLOWED_HOSTS automatically.

## Provenance and assistance

Models and migrations were adapted from Assignment 1:
https://github.com/karsonYe0129/ISCG7420-2026-S2-Assignment1
OpenAI Codex provided substantial implementation, testing and deployment assistance.
This is a public code-only snapshot. The deployed service remains connected to the
original integrated project repository. No reports, user databases or private
credentials are included here.
