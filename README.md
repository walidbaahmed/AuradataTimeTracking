# GT Auradata

Feuilles de temps, congés, fiches de paie et notes de frais. Application Django, base PostgreSQL (ou SQLite en local).

## Essayer sur son ordinateur

Il faut Python 3.11 ou plus récent.

```bash
python -m venv .venv
source .venv/bin/activate        # Windows : .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # Windows : copy .env.example .env
python manage.py migrate
python manage.py donnees_demo
python manage.py runserver
```

Ouvrez http://localhost:8000. `donnees_demo` crée des comptes fictifs et affiche leur mot de passe.

## Mettre en ligne pour un essai (GitHub et Render)

1. Créez un dépôt **privé** sur GitHub et déposez-y le contenu de ce dossier. N'y mettez jamais de fichier `.env`.
2. Sur Render, choisissez **New > Blueprint** et sélectionnez le dépôt. Le fichier `render.yaml` crée l'application et une base vide.
3. Render demande quelques valeurs : `ADMIN_EMAIL` et `ADMIN_MOT_DE_PASSE` (12 caractères au moins) pour votre premier compte, puis les réglages de la messagerie. Ceux-ci peuvent attendre, mais aucun e-mail ne partira.
4. À la fin du déploiement, ouvrez l'adresse fournie et connectez-vous.

Cet essai utilise une base séparée : vos données Supabase ne sont pas touchées. Vérifiez les limites de l'offre gratuite de Render avant d'y mettre de vraies données : mise en veille, durée de vie de la base, envoi d'e-mails par SMTP.

Dans l'application, commencez par **Administration** : clients, projets, utilisateurs avec leurs soldes de départ, puis attributions.

## Reprendre la base Supabase existante

À faire quand l'essai vous convient.

1. Faites une sauvegarde de la base Supabase et arrêtez l'ancienne application.
2. Dans Supabase, ouvrez **SQL Editor** et exécutez `sql/1_mise_a_niveau_supabase.sql`. Il ne supprime aucune donnée, et en cas d'erreur il ne change rien.
3. Dans Render, remplacez `DATABASE_URL` par l'adresse de connexion PostgreSQL de Supabase (bouton **Connect**, mode **Session pooler**). Redéployez.
4. Connectez-vous avec vos comptes habituels : les anciens mots de passe fonctionnent et sont convertis en bcrypt.
5. Dans **Administration**, contrôlez les soldes, puis classez chaque projet : tous sont d'abord en « Régie », donc facturables.
6. Exécutez `sql/2_fermer_l_acces_public.sql` pour fermer l'accès aux données par les clés publiques de Supabase.

## Règles appliquées

- **Temps** : saisie par journée ou demi-journée, sans dépasser une journée. L'employé envoie la feuille complète, l'administrateur la valide ou la refuse avec un motif.
- **Absences** : week-ends et jours fériés français ne sont pas décomptés. Une absence approuvée est retirée du solde et verrouille les jours dans la feuille de temps.
- **CP** : 25 jours par an, crédités à la fin de chaque mois (2,08 jours ; 2,12 en mai). Les jours N-1 sont utilisés en premier et ne sont jamais supprimés automatiquement. Les freelances n'en acquièrent pas.
- **RTT** : aucun calcul automatique. L'administrateur ajoute les jours dans **Administration > Soldes CP et RTT**.
- **Fiches de paie** : le PDF déposé reste invisible jusqu'à « Valider et Publier ». Le salarié reçoit alors un e-mail avec un lien, sans pièce jointe.
- **Rôles** : employé, RH et administrateur. Le RH accède à toute la gestion, sauf aux comptes administrateurs. Personne ne valide son propre dossier s'il existe un autre gestionnaire.
- Les PDF, justificatifs et reçus sont enregistrés dans la base : ils sont sauvegardés avec elle.

Les réglages sont à la fin de `saisie_temps/settings.py`.

## Développement

| Emplacement | Contenu |
| --- | --- |
| `core/models.py` | tables |
| `core/services.py` | toutes les règles métier |
| `core/views/` | pages : comptes, espace du salarié, gestion |
| `core/templates/`, `core/static/` | écrans, styles et scripts |
| `sql/` | mise à niveau de la base Supabase |

```bash
pip install -r requirements-dev.txt
python -m pytest
```

Pour lancer les tests sur PostgreSQL, définissez `DATABASE_URL` vers une base de test avant la commande.
