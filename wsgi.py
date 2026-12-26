import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "saisie_temps.settings")
application = get_wsgi_application()

from core.planificateur import demarrer  # noqa: E402  (Django doit être initialisé d'abord)

demarrer()
