import os
import sys

# Add the project root directory to sys.path so Passenger can import config
sys.path.insert(0, os.path.dirname(__file__))

# Set default Django settings module
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

# Expose 'application' WSGI callable
from django.core.wsgi import get_wsgi_application

application = get_wsgi_application()
