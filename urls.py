from django.urls import include, path

urlpatterns = [path("", include("core.urls"))]

handler400 = "core.views.erreurs.requete_invalide"
handler403 = "core.views.erreurs.acces_refuse"
handler404 = "core.views.erreurs.introuvable"
handler500 = "core.views.erreurs.erreur_serveur"
