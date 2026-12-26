import os

os.environ["DEBUG"] = "1"
os.environ["PLANIFICATEUR_ACTIF"] = "0"
from saisie_temps.settings import *  # noqa: E402, F403

EMAILS_EN_ARRIERE_PLAN = False
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
