import hashlib
import re
from datetime import date

import pytest
from django.contrib.auth.hashers import PBKDF2PasswordHasher
from django.test import Client as Navigateur

from core import services
from core.models import CP, CRA, ROLES, Absence, FeuillePresence, HeureSaisie, LienMotDePasse, NoteFrais, Role, User
from tests.conftest import MDP

PAGES = ["dashboard/", "feuille-de-temps/", "feuille-presence/", "demande-absence/", "fiches-paie/", "notes-frais/", "compte/"]
PAGES_RH = [
    "validation_absence/", "validation-feuilles/", "weekly_presence/", "gestion-paie/", "gestion-frais/", "exports/",
    "exports/temps.csv", "exports/absences.csv", "exports/frais.csv", "admin-page/", "admin-page/?onglet=projets",
    "admin-page/?onglet=clients", "admin-page/?onglet=attributions", "admin-page/?onglet=soldes",
]


# --------------------------------------------------------------------------- accès


@pytest.mark.parametrize("page", PAGES + PAGES_RH)
def test_connexion_obligatoire(client, db, page):
    reponse = client.get(f"/{page}")
    assert reponse.status_code == 302 and reponse.url.startswith("/login/")


@pytest.mark.parametrize("page", PAGES_RH)
def test_gestion_interdite_au_salarie(connecter, lea, page):
    navigateur = connecter(lea)
    assert navigateur.get(f"/{page}").status_code == 403
    assert navigateur.post(f"/{page}", {"action": "approuver"}).status_code in (403, 405)


def test_toutes_les_pages_s_affichent(connecter, admin, lea, projet, pdf):
    services.demander_absence(lea, CP, date(2026, 4, 13), date(2026, 4, 14))
    services.creer_note(lea, date(2026, 3, 2), "REPAS", 12, "", pdf())
    services.publier_fiche(admin, services.deposer_fiche(admin, lea, 2026, 3, pdf()).pk)
    cra = services.obtenir_grille(lea, 2026, 3).cra
    for user, pages in ((lea, PAGES), (admin, PAGES + PAGES_RH + [f"user/{lea.pk}/profile/", f"validation-feuilles/{cra.pk}/"])):
        navigateur = connecter(user)
        for page in pages:
            assert navigateur.get(f"/{page}").status_code == 200, page


def test_un_salarie_ne_voit_pas_les_donnees_d_un_autre(connecter, admin, lea, karim, pdf):
    fiche = services.deposer_fiche(admin, lea, 2026, 2, pdf())
    note = services.creer_note(lea, date(2026, 3, 2), "REPAS", 12, "", pdf())
    absence = services.demander_absence(lea, "Maladie J", date(2026, 3, 19), date(2026, 3, 19), fichier=pdf())
    navigateur = connecter(lea)
    assert navigateur.get(f"/fiches-paie/{fiche.pk}/").status_code == 404  # pas encore publiée
    services.publier_fiche(admin, fiche.pk)
    chemins = [f"/fiches-paie/{fiche.pk}/", f"/notes-frais/{note.pk}/recu/", f"/demande-absence/{absence.pk}/justificatif/"]
    for chemin in chemins:
        reponse = navigateur.get(chemin)
        assert reponse.status_code == 200 and reponse.content.startswith(b"%PDF")
        assert "no-store" in reponse["Cache-Control"]
    navigateur = connecter(karim)
    for chemin in chemins:
        assert navigateur.get(chemin).status_code == 404
    navigateur.post(f"/notes-frais/{note.pk}/supprimer/")
    navigateur.post(f"/demande-absence/{absence.pk}/annuler/")
    assert NoteFrais.objects.exists() and Absence.objects.get().en_attente
    # Ancienne faille : le paramètre cr_user donnait accès aux données de n'importe qui.
    assert navigateur.get(f"/dashboard/?cr_user={lea.pk}").context["salarie"] == karim
    assert "Karim" in navigateur.get(f"/compte-rendu/pdf/?cr_user={lea.pk}")["Content-Disposition"]


def test_jeton_csrf_exige(lea):
    navigateur = Navigateur(enforce_csrf_checks=True)
    assert navigateur.post("/login/", {"email": lea.email, "password": MDP}).status_code == 403


# --------------------------------------------------------------------------- comptes


def test_compte_desactive_et_session_fermee(connecter, admin, lea):
    navigateur = connecter(lea)
    User.objects.filter(pk=lea.pk).update(is_active=0)
    assert navigateur.get("/dashboard/").status_code == 302
    assert navigateur.post("/login/", {"email": lea.email, "password": MDP}).status_code == 401


def test_blocage_apres_cinq_echecs(client, lea):
    for _ in range(5):
        assert client.post("/login/", {"email": lea.email, "password": "faux"}).status_code == 401
    assert client.post("/login/", {"email": lea.email, "password": MDP}).status_code == 401


@pytest.mark.parametrize("ancien", [hashlib.sha256(MDP.encode()).hexdigest(), PBKDF2PasswordHasher().encode(MDP, "sel")])
def test_anciens_mots_de_passe_convertis_en_bcrypt(client, lea, ancien):
    User.objects.filter(pk=lea.pk).update(password_hashed=ancien)
    assert client.post("/login/", {"email": "LEA@example.com", "password": MDP}).status_code == 302
    lea.refresh_from_db()
    assert lea.password_hashed.startswith("bcrypt_sha256$")


def test_ancien_compte_jamais_active(client, lea):
    User.objects.filter(pk=lea.pk).update(password_hashed="TEMP")
    assert client.post("/login/", {"email": lea.email, "password": "TEMP"}).status_code == 401


def test_redirection_apres_connexion_limitee_au_site(client, lea):
    donnees = {"email": lea.email, "password": MDP}
    assert client.post("/login/", donnees | {"next": "https://pirate.example/"}).url == "/dashboard/"
    client.post("/logout/")
    assert client.post("/login/", donnees | {"next": "/fiches-paie/"}).url == "/fiches-paie/"


def test_creation_puis_activation(connecter, client, admin, mailoutbox):
    navigateur = connecter(admin)
    navigateur.post("/admin-page/?onglet=utilisateurs", {
        "name": "Nora Petit", "email": "Nora@example.com", "role": "consultant", "type_contrat": "FREELANCE",
        "cp_n1": "2,5", "rtt": "1", "date_reprise": "2026-03-01",
    })
    nora = User.objects.get(email="nora@example.com")
    assert (nora.role, services.compteurs(nora)[CP].solde) == ("consultant", 2.5)
    lien = re.search(r"/set-password/\S+", mailoutbox[0].body).group()
    client.post("/logout/")
    jeton = lien.split("token=")[1]
    assert not LienMotDePasse.objects.filter(empreinte=jeton).exists()  # jamais en clair
    page = client.post(lien, {"token": jeton, "password": "court", "confirm": "court"})
    assert "12" in page.content.decode()
    nouveau = "Une-phrase-secrete-9"
    assert client.post(lien, {"token": jeton, "password": nouveau, "confirm": nouveau}).url == "/login/"
    assert "expiré" in client.get(lien).content.decode()
    assert client.post("/login/", {"email": nora.email, "password": nouveau}).status_code == 302


def test_mot_de_passe_oublie_ne_revele_rien(client, lea, mailoutbox):
    connu = client.post("/mot-de-passe-oublie/", {"email": lea.email}).content
    inconnu = client.post("/mot-de-passe-oublie/", {"email": "x@example.com"}).content
    assert connu == inconnu and len(mailoutbox) == 1


def test_un_rh_ne_peut_pas_devenir_administrateur(connecter, admin, rh, lea):
    navigateur = connecter(rh)
    fiche = {"name": "X", "email": "x@example.com", "type_contrat": "CDI", "role": "admin", "is_active": "on"}
    navigateur.post("/admin-page/?onglet=utilisateurs", fiche)
    for cible in (rh, lea, admin):
        navigateur.post(f"/user/{cible.pk}/profile/", fiche | {"email": cible.email})
        navigateur.post(f"/user/{cible.pk}/lien/") if cible == admin else None
    assert list(Role.objects.filter(role=ROLES.ADMIN).values_list("user_id", flat=True)) == [admin.pk]
    assert User.objects.get(pk=admin.pk).name == "Admin" and not LienMotDePasse.objects.exists()


# --------------------------------------------------------------------------- parcours


def test_saisie_puis_validation(connecter, admin, lea, projet):
    navigateur = connecter(lea)
    adresse = "/feuille-de-temps/?year=2026&month=3"
    navigateur.get(adresse)
    reponse = navigateur.post(adresse, {"action": "saisir", "projet": projet.pk, "jour": "2026-03-16", "valeur": "1"})
    assert b'data-suivante="0.5"' in reponse.content
    for valeur in ("abc", "3", "NaN", ""):
        reponse = navigateur.post(adresse, {"action": "saisir", "projet": projet.pk, "jour": "2026-03-16", "valeur": valeur})
        assert reponse.status_code == 200 and b"message-error" in reponse.content
    assert HeureSaisie.objects.count() == 1
    navigateur.post(adresse, {"ligne": f"remplir-{projet.pk}"})
    navigateur.post(adresse, {"action": "soumettre"})
    cra = CRA.objects.get(user=lea)
    assert cra.statut == "SOUMIS"
    navigateur = connecter(admin)
    navigateur.post(f"/validation-feuilles/{cra.pk}/", {"action": "refuser", "motif": "À revoir"})
    cra.refresh_from_db()
    assert (cra.statut, cra.motif_refus) == ("REFUSE", "À revoir")


def test_absence_de_bout_en_bout(connecter, admin, lea):
    navigateur = connecter(lea)
    demande = {"type_absence": CP, "date_debut": "2026-04-03", "date_fin": "2026-04-07"}
    apercu = navigateur.post("/demande-absence/apercu/", demande).json()
    assert apercu == {"ok": True, "texte": "2 jours ouvrés. Il vous restera 13 j."}
    assert not navigateur.post("/demande-absence/apercu/", demande | {"date_fin": "x"}).json()["ok"]
    navigateur.post("/demande-absence/", demande)
    navigateur = connecter(admin)
    navigateur.post("/validation_absence/", {"action": "approuver", "absence": Absence.objects.get().pk})
    assert Absence.objects.get().approuvee
    navigateur.post("/validation_absence/", {
        "action": "saisir", "user": lea.pk, "type_absence": "Maladie J", "date_debut": "2026-03-10", "date_fin": "2026-03-11",
    })
    assert services.grille_du_mois(lea, 2026, 3).total_absences == 2


def test_presence(connecter, lea):
    navigateur = connecter(lea)
    adresse = "/feuille-presence/?year=2026&month=3"
    navigateur.post(adresse, {"jour-2026-03-16": "télétravail", "jour-2026-03-15": "bureau", "jour-2026-04-01": "bureau"})
    assert list(FeuillePresence.objects.values_list("date", "statut_presence")) == [(date(2026, 3, 16), "télétravail")]
    navigateur.post(adresse, {"jour-2026-03-16": ""})
    assert not FeuillePresence.objects.exists()


def test_paie_et_frais_de_bout_en_bout(connecter, admin, lea, pdf):
    navigateur = connecter(lea)
    navigateur.post("/notes-frais/", {
        "date_depense": "2026-03-02", "categorie": "REPAS", "montant": "18,90", "recu": pdf("recu.pdf"),
    })
    note = NoteFrais.objects.get()
    assert str(note.montant) == "18.90"
    navigateur = connecter(admin)
    navigateur.post("/gestion-frais/", {"action": "valider", "note": note.pk})
    navigateur.post("/gestion-paie/?year=2026&month=2", {"action": "deposer", "user": lea.pk, "fichier": pdf()})
    fiche = lea.fiches.get()
    navigateur.post("/gestion-paie/?year=2026&month=2", {"action": "publier", "fiche": fiche.pk})
    fiche.refresh_from_db()
    note.refresh_from_db()
    assert (fiche.statut, fiche.mois, note.statut) == ("PUBLIEE", 2, "VALIDEE")


def test_administration(connecter, admin, lea):
    navigateur = connecter(admin)
    navigateur.post("/admin-page/?onglet=clients", {"nom": "Santé", "siren": "123 456 789"})
    navigateur.post("/admin-page/?onglet=projets", {"nom": "BI", "client": "1", "type_projet": "FORFAIT", "tjm": "550,5"})
    projet = services.Projet.objects.get()
    navigateur.post("/admin-page/?onglet=attributions", {"user": lea.pk, "projet": projet.pk, "is_main": "on"})
    navigateur.post("/admin-page/?onglet=soldes", {"user": lea.pk, "type_absence": "RTT", "jours": "-1,5", "libelle": "Correction"})
    assert projet.facturable and lea.attributions.get().is_main
    assert services.compteurs(lea)["RTT"].solde == 1.5
    navigateur.post(f"/admin-page/?onglet=projets&modifier={projet.pk}", {"nom": "BI 2", "type_projet": "FORMATION"})
    projet.refresh_from_db()
    assert (projet.nom, projet.actif, projet.facturable) == ("BI 2", False, False)


def test_etat_du_service(client, db):
    assert client.get("/sante/").json() == {"statut": "ok"}
    assert client.get("/inconnue/").status_code == 404
