from datetime import date
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile

from core import services
from core.models import ROLES, AttributionProjet, Client, Projet, TypeProjet

MDP = "Test-Auradata-2026"


@pytest.fixture(autouse=True)
def date_fixe(monkeypatch):
    monkeypatch.setattr(services, "aujourdhui", lambda: date(2026, 3, 16))


@pytest.fixture
def creer(db):
    def _creer(nom="lea", role=ROLES.CONSULTANT, **champs):
        champs = {"cp_n1": Decimal(5), "cp_n": Decimal(10), "rtt": Decimal(3)} | champs
        return services.creer_utilisateur(
            None, role, name=nom.capitalize(), email=f"{nom}@example.com", mot_de_passe=MDP, **champs
        )

    return _creer


@pytest.fixture
def lea(creer):
    return creer("lea")


@pytest.fixture
def karim(creer):
    return creer("karim")


@pytest.fixture
def admin(creer):
    return creer("admin", ROLES.ADMIN)


@pytest.fixture
def rh(creer):
    return creer("rh", ROLES.RH)


@pytest.fixture
def projet(lea):
    projet = Projet.objects.create(nom="Ventes", client=Client.objects.create(nom="Banque"))
    AttributionProjet.objects.create(user=lea, projet=projet)
    return projet


@pytest.fixture
def formation(db):
    return Projet.objects.create(nom="Formation", type_projet=TypeProjet.FORMATION, ouvert_a_tous=True)


@pytest.fixture
def pdf():
    return lambda nom="fiche.pdf", contenu=b"%PDF-1.4 fictif": SimpleUploadedFile(nom, contenu, "application/pdf")


@pytest.fixture
def connecter(client):
    def _connecter(user):
        client.post("/logout/")
        reponse = client.post("/login/", {"email": user.email, "password": MDP})
        assert reponse.status_code == 302
        return client

    return _connecter
