#!/usr/bin/env bash
# Build step for a hosted deploy: install, create the database, load stations.
set -o errexit
pip install -r requirements.txt
python manage.py migrate --no-input
python manage.py load_fuel_data
