#!/usr/bin/env bash
set -o errexit
python -m pip install -r requirements.txt
python manage.py collectstatic --noinput
python manage.py migrate --noinput
if [ "${SEED_DEMO:-false}" = "true" ]; then
  python manage.py seed_demo
fi
if [ -n "${CLINIC_STAFF_USERNAME:-}" ] && [ -n "${CLINIC_STAFF_PASSWORD:-}" ]; then
  python manage.py bootstrap_staff
fi
