from datetime import date
from decimal import Decimal

import pytest

from core import documents, services
from core.models import (
    CP, CRA, RTT, Absence, AttributionProjet, FichePaie, HeureSaisie, MouvementConge, NoteFrais, Projet, TypeContrat,
)
from core.services import DEMI, UN, RegleMetier

D = Decimal


# --------------------------------------------------------------------------- calendrier et soldes


def test_jours_feries_et_week_ends():
    assert services.nom_ferie(date(2026, 4, 6))  # lundi de Pâques
    assert not services.est_ouvre(date(2026, 5, 1))
    assert not services.est_ouvre(date(2026, 3, 14))
    assert services.est_ouvre(date(2026, 3, 16))


def test_acquisition_annuelle_de_25_jours():
    assert sum(services.acquisition_cp(m) for m in range(1, 13)) == 25


def test_acquisition_sans_double_credit(creer):
    user = creer("nora", cp_n1=0, cp_n=0, date_reprise=date(2026, 1, 1))
    assert services.compteurs(user)[CP].solde == D("4.16")  # janvier et février
    assert services.crediter_acquisitions() == 0
    assert services.crediter_acquisitions(date(2026, 4, 2)) == 1


def test_acquisition_au_prorata_de_l_entree(creer):
    user = creer("nora", cp_n1=0, cp_n=0, date_reprise=date(2026, 1, 1), date_entree=date(2026, 2, 15))
    assert services.compteurs(user)[CP].solde == D("1.04")  # 14 jours sur 28


def test_freelance_sans_acquisition_et_rtt_jamais_automatiques(creer):
    user = creer("nina", type_contrat=TypeContrat.FREELANCE, cp_n1=0, cp_n=0, rtt=0, date_reprise=date(2026, 1, 1))
    assert not user.mouvements.exists()
    autre = creer("paul", rtt=0, date_reprise=date(2025, 6, 1))
    assert services.compteurs(autre)[RTT].solde == 0


def test_n1_consomme_avant_n(admin, lea):
    absence = services.demander_absence(lea, CP, date(2026, 4, 13), date(2026, 4, 21))  # 7 jours ouvrés
    services.approuver_absence(admin, absence.pk)
    compteur = services.compteurs(lea)[CP]
    assert (compteur.n1, compteur.n, compteur.solde) == (0, 8, 8)


def test_ajustement_de_solde(admin, lea):
    services.ajuster_solde(admin, lea, RTT, D("1.5"), "RTT de mars")
    assert services.compteurs(lea)[RTT].solde == D("4.5")
    with pytest.raises(RegleMetier, match="motif"):
        services.ajuster_solde(admin, lea, RTT, D(1), " ")


# --------------------------------------------------------------------------- absences


def test_decompte_hors_week_end_ferie_et_demi_journees(lea):
    assert services.controler_absence(lea, CP, date(2026, 4, 3), date(2026, 4, 7)) == 2  # Pâques
    assert services.controler_absence(lea, CP, date(2026, 4, 9), date(2026, 4, 10), True, True) == 1
    with pytest.raises(RegleMetier, match="Aucun jour ouvré"):
        services.controler_absence(lea, CP, date(2026, 3, 14), date(2026, 3, 15))


def test_solde_insuffisant_demandes_en_attente_comprises(lea):
    services.demander_absence(lea, RTT, date(2026, 4, 13), date(2026, 4, 14))
    with pytest.raises(RegleMetier, match="insuffisant"):
        services.demander_absence(lea, RTT, date(2026, 4, 15), date(2026, 4, 16))
    services.demander_absence(lea, "Congé sans solde", date(2026, 4, 15), date(2026, 4, 30))


def test_chevauchement(lea):
    services.demander_absence(lea, CP, date(2026, 4, 13), date(2026, 4, 13), fin_midi=True)
    services.demander_absence(lea, RTT, date(2026, 4, 13), date(2026, 4, 13), debut_apres_midi=True)
    with pytest.raises(RegleMetier, match="Chevauchement"):
        services.demander_absence(lea, CP, date(2026, 4, 10), date(2026, 4, 13))


def test_approbation_verrouille_la_feuille(admin, lea, projet):
    services.saisir(lea, projet.pk, date(2026, 3, 17), UN)
    services.saisir(lea, projet.pk, date(2026, 3, 18), UN)
    absence = services.demander_absence(lea, CP, date(2026, 3, 17), date(2026, 3, 18), fin_midi=True)
    _, retirees = services.approuver_absence(admin, absence.pk)
    assert retirees == 2
    grille = services.grille_du_mois(lea, 2026, 3)
    assert (grille.jours[16].absence, grille.jours[16].saisi) == (1, 0)
    assert (grille.jours[17].absence, grille.jours[17].saisi) == (DEMI, DEMI)
    with pytest.raises(RegleMetier, match="dépasserait"):
        services.saisir(lea, projet.pk, date(2026, 3, 17), DEMI)
    with pytest.raises(RegleMetier, match="déjà été traitée"):
        services.approuver_absence(admin, absence.pk)
    assert MouvementConge.objects.filter(user=lea, nature="PRISE").count() == 1


def test_annulation_rend_les_jours(admin, lea, karim):
    absence = services.demander_absence(lea, CP, date(2026, 4, 13), date(2026, 4, 14))
    with pytest.raises(RegleMetier):
        services.annuler_absence(karim, absence.pk, par_rh=False)
    services.approuver_absence(admin, absence.pk)
    with pytest.raises(RegleMetier, match="approuvée"):
        services.annuler_absence(lea, absence.pk, par_rh=False)
    services.annuler_absence(admin, absence.pk, par_rh=True)
    assert services.compteurs(lea)[CP].solde == 15
    assert services.grille_du_mois(lea, 2026, 4).total_absences == 0


def test_refus_avec_motif_sans_debit(admin, lea):
    absence = services.demander_absence(lea, CP, date(2026, 4, 13), date(2026, 4, 14))
    with pytest.raises(RegleMetier, match="motif"):
        services.rejeter_absence(admin, absence.pk, "")
    services.rejeter_absence(admin, absence.pk, "Clôture du projet")
    assert services.compteurs(lea)[CP].disponible == 15


def test_personne_ne_valide_son_propre_dossier(admin, rh):
    absence = services.demander_absence(rh, CP, date(2026, 4, 13), date(2026, 4, 13))
    with pytest.raises(RegleMetier, match="propre dossier"):
        services.approuver_absence(rh, absence.pk)
    services.approuver_absence(admin, absence.pk)


def test_absence_ancienne_sans_decompte(admin, lea):
    ancienne = Absence.objects.create(
        user=lea, type_absence=CP, date_debut=date(2026, 4, 3), date_fin=date(2026, 4, 7), statut="En attente"
    )
    services.approuver_absence(admin, ancienne.pk)
    assert services.compteurs(lea)[CP].solde == 13


def test_ancien_teletravail_n_est_pas_une_absence(lea):
    Absence.objects.create(
        user=lea, type_absence="Télétravail", date_debut=date(2026, 3, 2), date_fin=date(2026, 3, 6), statut="Approuvée"
    )
    assert services.grille_du_mois(lea, 2026, 3).total_absences == 0


# --------------------------------------------------------------------------- feuille de temps


def test_saisie_par_demi_journee_et_plafond(lea, projet, formation):
    jour = date(2026, 3, 16)
    services.saisir(lea, projet.pk, jour, DEMI)
    services.saisir(lea, formation.pk, jour, DEMI)
    with pytest.raises(RegleMetier, match="dépasserait"):
        services.saisir(lea, projet.pk, jour, UN)
    with pytest.raises(RegleMetier, match="demi-journée"):
        services.saisir(lea, projet.pk, jour, D("0.25"))
    with pytest.raises(RegleMetier, match="Week-ends"):
        services.saisir(lea, projet.pk, date(2026, 3, 15), UN)
    grille = services.grille_du_mois(lea, 2026, 3)
    assert (grille.total_facturable, grille.total_interne) == (DEMI, DEMI)
    assert HeureSaisie.objects.get(projet=projet).heures == 4


def test_projet_non_attribue_ou_hors_dates(lea, projet):
    autre = Projet.objects.create(nom="Autre")
    with pytest.raises(RegleMetier, match="affecté"):
        services.saisir(lea, autre.pk, date(2026, 3, 16), UN)
    AttributionProjet.objects.update(date_fin=date(2026, 3, 10))
    with pytest.raises(RegleMetier, match="affecté"):
        services.saisir(lea, projet.pk, date(2026, 3, 16), UN)
    services.remplir_ligne(lea, 2026, 3, projet.pk)
    assert services.grille_du_mois(lea, 2026, 3).total == 7  # du 2 au 10 mars


def test_preremplissage_du_projet_principal(admin, lea, projet):
    AttributionProjet.objects.update(is_main=True)
    absence = services.demander_absence(lea, CP, date(2026, 3, 19), date(2026, 3, 20))
    services.approuver_absence(admin, absence.pk)
    grille = services.obtenir_grille(lea, 2026, 3)
    assert (grille.total, grille.total_facturable, grille.incomplets) == (22, 20, [])
    services.vider_ligne(lea, 2026, 3, projet.pk)
    assert services.obtenir_grille(lea, 2026, 3).total_facturable == 0  # pas de second préremplissage


def test_cycle_soumission_refus_validation(admin, lea, projet):
    with pytest.raises(RegleMetier, match="à compléter"):
        services.soumettre_feuille(lea, 2026, 3)
    services.remplir_ligne(lea, 2026, 3, projet.pk)
    cra = services.soumettre_feuille(lea, 2026, 3)
    for action in (
        lambda: services.saisir(lea, projet.pk, date(2026, 3, 16), DEMI),
        lambda: services.vider_ligne(lea, 2026, 3, projet.pk),
        lambda: services.soumettre_feuille(lea, 2026, 3),
        lambda: services.demander_absence(lea, CP, date(2026, 3, 20), date(2026, 3, 20)),
    ):
        with pytest.raises(RegleMetier):
            action()
    with pytest.raises(RegleMetier, match="motif"):
        services.refuser_feuille(admin, cra.pk, "")
    services.refuser_feuille(admin, cra.pk, "Il manque la formation")
    services.saisir(lea, projet.pk, date(2026, 3, 16), DEMI)
    services.saisir(lea, projet.pk, date(2026, 3, 16), UN)
    services.valider_feuille(admin, services.soumettre_feuille(lea, 2026, 3).pk)
    assert CRA.objects.get().statut == "VALIDE"


def test_soumission_bloquee_par_une_demande_en_attente(lea, projet):
    services.remplir_ligne(lea, 2026, 3, projet.pk)
    services.demander_absence(lea, CP, date(2026, 3, 20), date(2026, 3, 20))
    with pytest.raises(RegleMetier, match="en attente"):
        services.soumettre_feuille(lea, 2026, 3)


def test_mois_trop_lointain(lea):
    services.obtenir_grille(lea, 2026, 4)
    with pytest.raises(RegleMetier, match="pas encore ouvert"):
        services.obtenir_grille(lea, 2026, 5)


def test_doublons_de_l_ancienne_base_additionnes(lea, projet):
    for _ in range(2):
        HeureSaisie.objects.create(user=lea, projet=projet, date_jour=date(2026, 3, 16), heures=4)
    assert services.grille_du_mois(lea, 2026, 3).jours[15].saisi == 1
    services.saisir(lea, projet.pk, date(2026, 3, 16), DEMI)
    assert HeureSaisie.objects.get().heures == 4


# --------------------------------------------------------------------------- paie et notes de frais


def test_fiche_invisible_jusqu_a_la_publication(
    admin, lea, pdf, mailoutbox, django_capture_on_commit_callbacks
):
    fiche = services.deposer_fiche(admin, lea, 2026, 2, pdf())
    assert fiche.statut == "EN_ATTENTE" and not mailoutbox
    with django_capture_on_commit_callbacks(execute=True):
        services.publier_fiche(admin, fiche.pk)
    assert [m.to for m in mailoutbox] == [[lea.email]] and not mailoutbox[0].attachments
    fiche.refresh_from_db()
    assert (fiche.statut, fiche.statut_email) == ("PUBLIEE", "ENVOYE")
    with pytest.raises(RegleMetier, match="déjà publiée"):
        services.deposer_fiche(admin, lea, 2026, 2, pdf())
    with pytest.raises(RegleMetier, match="retirez-la"):
        services.supprimer_fiche(admin, fiche.pk)


def test_echec_d_email_signale(admin, lea, pdf, settings, django_capture_on_commit_callbacks):
    settings.EMAIL_BACKEND = "inexistant.Backend"
    fiche = services.deposer_fiche(admin, lea, 2026, 2, pdf())
    with django_capture_on_commit_callbacks(execute=True):
        services.publier_fiche(admin, fiche.pk)
    assert FichePaie.objects.get().statut_email == "ECHEC"


def test_faux_pdf_refuse(admin, lea, pdf):
    with pytest.raises(RegleMetier):
        services.deposer_fiche(admin, lea, 2026, 2, pdf(contenu=b"<html>"))
    with pytest.raises(RegleMetier, match="PDF"):
        services.deposer_fiche(admin, lea, 2026, 2, pdf(contenu=b"\xff\xd8\xff"))


def test_note_de_frais(admin, lea, karim, pdf):
    with pytest.raises(RegleMetier, match="reçu"):
        services.creer_note(lea, date(2026, 3, 2), "REPAS", D(12), "", None)
    with pytest.raises(RegleMetier, match="futur"):
        services.creer_note(lea, date(2026, 3, 20), "REPAS", D(12), "", pdf())
    note = services.creer_note(lea, date(2026, 3, 2), "REPAS", D("12.5"), "Déjeuner", pdf())
    with pytest.raises(RegleMetier, match="n'existe pas"):
        services.supprimer_note(karim, note.pk)
    services.decider_note(admin, note.pk, True)
    with pytest.raises(RegleMetier, match="déjà été traitée"):
        services.supprimer_note(lea, note.pk)
    assert NoteFrais.objects.get().statut == "VALIDEE"


# --------------------------------------------------------------------------- exports et documents


def test_exports(admin, lea, projet, pdf):
    absence = services.demander_absence(lea, CP, date(2026, 3, 19), date(2026, 3, 20))
    services.approuver_absence(admin, absence.pk)
    services.remplir_ligne(lea, 2026, 3, projet.pk)
    assert "Ventes" not in services.export_temps(2026, 3).decode("utf-8-sig")  # non validée
    services.valider_feuille(admin, services.soumettre_feuille(lea, 2026, 3).pk)
    assert "03/2026;;Lea;Banque;Ventes;Régie;Facturable;20,00" in services.export_temps(2026, 3).decode("utf-8-sig")
    ligne = next(x for x in services.export_absences(2026, 3).decode("utf-8-sig").splitlines() if ";Lea;" in x)
    assert ligne == "03/2026;;Lea;CDI;22,00;20,00;2,00;0,00;0,00;0,00;0,00;13,00;3,00;16/03/2026;Validée"
    note = services.creer_note(lea, date(2026, 3, 2), "REPAS", D("12.5"), "=1+1", pdf())
    services.decider_note(admin, note.pk, True)
    assert ";'=1+1;12,50;" in services.export_frais(2026, 3).decode("utf-8-sig")


def test_compte_rendu_client_sans_motif_d_absence(admin, lea, projet):
    absence = services.demander_absence(lea, "Maladie J", date(2026, 3, 19), date(2026, 3, 19))
    services.approuver_absence(admin, absence.pk)
    services.remplir_ligne(lea, 2026, 3, projet.pk)
    client = services.compte_rendu(lea, 2026, 3, projet.pk)
    assert client.total == 21 and client.lignes[18]["detail"] == "Absence"
    interne = services.compte_rendu(lea, 2026, 3)
    assert "Maladie" in interne.lignes[18]["detail"]
    for generer, _, _ in documents.FORMATS.values():
        assert len(generer(client)) > 1000 and len(generer(interne)) > 1000
