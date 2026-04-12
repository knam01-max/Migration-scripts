# 🏥 Medical Data Migration — CSV → MongoDB

> **DataSoluTech** — Mission Data Engineering
> Migration d'un dataset de données médicales vers MongoDB, conteneurisée avec Docker.

---

## 📋 Table des matières

1. [Contexte](#contexte)
2. [Prérequis](#prérequis)
3. [Structure du projet](#structure-du-projet)
4. [Schéma de la base de données](#schéma-de-la-base-de-données)
5. [Système d'authentification & rôles utilisateurs](#système-dauthentification--rôles-utilisateurs)
6. [Lancer la migration](#lancer-la-migration)
7. [Lancer les tests d'intégrité](#lancer-les-tests-dintégrité)
8. [Ce qui se passe pendant la migration](#ce-qui-se-passe-pendant-la-migration)
9. [Index MongoDB](#index-mongodb)
10. [Commandes utiles](#commandes-utiles)

---

## Contexte

Le client de DataSoluTech fait face à des **problèmes de scalabilité** avec sa base de données relationnelle pour gérer ses données médicales patients. La solution proposée est une migration vers **MongoDB**, base de données NoSQL orientée documents, particulièrement adaptée à :

- La **scalabilité horizontale** (sharding natif)
- La **flexibilité du schéma** (documents JSON/BSON)
- Les **performances en lecture** sur de grands volumes

Le dataset source contient **55 500 enregistrements** de patients au format CSV.

---

## Prérequis

| Outil | Version minimale | Vérification |
|---|---|---|
| Docker | 24.x | `docker --version` |
| Docker Compose | 2.x | `docker compose version` |
| Git | 2.x | `git --version` |

> Python n'est **pas** nécessaire sur la machine hôte — tout s'exécute dans les conteneurs Docker.

---

## Structure du projet

```
medical-mongodb-migration/
│
├── docker-compose.yml          # Orchestration des conteneurs et volumes
├── Dockerfile                  # Image Python pour les scripts de migration
├── requirements.txt            # Dépendances Python
├── README.md                   # Documentation (ce fichier)
│
├── scripts/
│   ├── migrate.py              # Script principal de migration CSV → MongoDB
│   └── test_integrity.py       # Tests automatisés d'intégrité (pre & post migration)
│
├── mongo-init/
│   └── init.js                 # Initialisation MongoDB : rôles & utilisateurs
│
├── data/
│   └── healthcare_dataset.csv  # Dataset source (55 500 patients)
│
└── logs/
    └── migration.log           # Logs générés lors de la migration
```

---

## Schéma de la base de données

### Base de données : `medical_db`
### Collection : `patients`

Chaque ligne du CSV devient un **document BSON** dans la collection `patients`.

```
medical_db
└── patients  (collection)
    └── Document (exemple)
        {
          "_id":               ObjectId("..."),        ← généré automatiquement par MongoDB
          "name":              "Bobby Jackson",         ← String  | normalisé Title Case
          "age":               30,                      ← Int32
          "gender":            "Male",                  ← String
          "blood_type":        "B-",                    ← String
          "medical_condition": "Cancer",                ← String  | indexé
          "date_of_admission": ISODate("2024-01-31"),  ← Date    | indexé
          "doctor":            "Matthew Smith",         ← String  | normalisé Title Case
          "hospital":          "Sons and Miller",       ← String  | indexé
          "insurance_provider":"Blue Cross",            ← String  | indexé
          "billing_amount":    18856.28,                ← Double
          "room_number":       328,                     ← Int32
          "admission_type":    "Urgent",                ← String  (Urgent | Emergency | Elective)
          "discharge_date":    ISODate("2024-02-02"),  ← Date
          "medication":        "Paracetamol",           ← String
          "test_results":      "Normal",                ← String  (Normal | Abnormal | Inconclusive)
          "created_at":        ISODate("2025-..."),    ← Date    | horodatage de migration
        }
```

### Correspondance CSV → MongoDB

| Colonne CSV | Champ MongoDB | Type | Transformation |
|---|---|---|---|
| Name | name | String | Title Case |
| Age | age | Int32 | cast int |
| Gender | gender | String | strip |
| Blood Type | blood_type | String | strip |
| Medical Condition | medical_condition | String | strip |
| Date of Admission | date_of_admission | Date | parse datetime |
| Doctor | doctor | String | Title Case |
| Hospital | hospital | String | strip |
| Insurance Provider | insurance_provider | String | strip |
| Billing Amount | billing_amount | Double | cast float |
| Room Number | room_number | Int32 | cast int |
| Admission Type | admission_type | String | strip |
| Discharge Date | discharge_date | Date | parse datetime |
| Medication | medication | String | strip |
| Test Results | test_results | String | strip |
| *(absent dans CSV)* | created_at | Date | datetime.utcnow() |

---

## Système d'authentification & rôles utilisateurs

MongoDB est configuré avec **authentification obligatoire** (`--auth`). Trois niveaux d'accès sont définis :

### Utilisateur administrateur (root)

| Champ | Valeur |
|---|---|
| Utilisateur | `admin` |
| Mot de passe | `password` |
| Rôle | `root` (accès total à toutes les BDD) |
| Configurable via | Variables d'environnement Docker |

### Utilisateur Data Analyst (lecture seule)

| Champ | Valeur |
|---|---|
| Utilisateur | `analyst` |
| Mot de passe | `analyst_password` |
| Rôle | `readOnlyPatients` (custom) |
| Périmètre | Lecture seule sur `medical_db.patients` |
| Usage | Requêtes BI, dashboards, analyses |

### Utilisateur Data Engineer (lecture/écriture)

| Champ | Valeur |
|---|---|
| Utilisateur | `engineer` |
| Mot de passe | `engineer_password` |
| Rôle | `readWrite` |
| Périmètre | Lecture et écriture sur `medical_db` |
| Usage | Migrations, corrections, enrichissements |

> ⚠️ En production, remplacez ces mots de passe par des secrets gérés via Docker Secrets ou AWS Secrets Manager.

---

## Lancer la migration

### 1. Cloner le dépôt

```bash
git clone https://github.com/<votre-compte>/medical-mongodb-migration.git
cd medical-mongodb-migration
```

### 2. Placer le dataset

Copiez votre fichier CSV dans le dossier `data/` :

```bash
cp /chemin/vers/healthcare_dataset.csv data/
```

### 3. Lancer la migration complète

```bash
docker compose up --build
```

Cette commande :
1. Télécharge et démarre l'image **MongoDB 7.0**
2. Exécute `init.js` (création des rôles et utilisateurs)
3. Attend que MongoDB soit prêt (healthcheck)
4. Construit l'image Python et lance `migrate.py`
5. Affiche les logs de migration en temps réel

### 4. Vérifier le résultat

```bash
# Connexion au shell MongoDB
docker exec -it medical_mongodb mongosh -u admin -p password --authenticationDatabase admin

# Dans le shell MongoDB :
use medical_db
db.patients.countDocuments()     # doit retourner ~55 500
db.patients.findOne()            # affiche un exemple de document
```

---

## Lancer les tests d'intégrité

Les tests peuvent être lancés **après** la migration (MongoDB doit être actif) :

```bash
docker compose --profile tests up tests
```

Cela exécute la suite de tests `test_integrity.py` qui valide :

- ✅ Les fonctions de nettoyage (unit tests)
- ✅ Le parsing des lignes CSV (unit tests)
- ✅ L'intégrité du fichier CSV source (colonnes, doublons, volume)
- ✅ L'intégrité des données dans MongoDB (volume, types, cohérence des dates, index)

---

## Ce qui se passe pendant la migration

```
┌─────────────────────────────────────────────────────────────┐
│                    migrate.py — Pipeline                     │
├─────────────────────────────────────────────────────────────┤
│                                                             │
│  1. VÉRIFICATIONS PRÉ-MIGRATION (run_pre_migration_checks)  │
│     ├── Compte les lignes totales du CSV                    │
│     ├── Détecte les valeurs manquantes par colonne          │
│     ├── Détecte les doublons (clé : nom + date + hôpital)  │
│     └── Repère les âges invalides (< 0 ou > 150)           │
│                                                             │
│  2. CONNEXION MONGODB                                       │
│     └── Ping de santé + timeout 10s                        │
│                                                             │
│  3. RÉINITIALISATION (si collection existante)             │
│     └── Drop de la collection pour repartir propre         │
│                                                             │
│  4. CRÉATION DES INDEX (create_indexes)                    │
│     └── 5 index créés avant l'insertion (plus rapide)      │
│                                                             │
│  5. MIGRATION PAR LOTS (BATCH_SIZE = 1000)                 │
│     ├── Lecture ligne par ligne du CSV                      │
│     ├── Nettoyage & transformation (parse_row)             │
│     │    ├── Normalisation des noms (Title Case)           │
│     │    ├── Cast des types (int, float, datetime)         │
│     │    └── Ajout de created_at                           │
│     └── Insertion par lots de 1000 documents (insert_many) │
│                                                             │
│  6. VÉRIFICATIONS POST-MIGRATION                           │
│     ├── Compte les documents insérés vs lignes CSV          │
│     ├── Vérifie l'absence de noms/âges null                │
│     └── Affiche un document exemple                        │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

---

## Index MongoDB

5 index sont créés automatiquement pour optimiser les requêtes métier :

| Nom de l'index | Champ(s) | Justification |
|---|---|---|
| `idx_medical_condition` | medical_condition | Filtrage par pathologie |
| `idx_hospital` | hospital | Agrégations par établissement |
| `idx_admission_date` | date_of_admission | Filtrage temporel |
| `idx_insurance` | insurance_provider | Analyse par assureur |
| `idx_name_date` | name + date_of_admission | Recherche patient précis |

---

## Architecture Docker

Le projet orchestre **3 services** via Docker Compose :

```
┌─────────────────────────────────────────────────────────────┐
│                      docker-compose.yml                      │
│                                                             │
│  ┌─────────────┐    ┌──────────────┐    ┌───────────────┐  │
│  │   mongodb   │◄───│  migration   │    │     tests     │  │
│  │  mongo:7.0  │    │  Python 3.11 │    │  (--profile   │  │
│  │  port 27017 │    │  migrate.py  │    │    tests)     │  │
│  └──────┬──────┘    └──────────────┘    └───────────────┘  │
│         │                                                   │
│  Volumes attachés :                                         │
│  ├── mongodb_data:/data/db       (volume nommé)            │
│  └── ./data:/app/data:ro         (bind-mount, lecture seule)│
└─────────────────────────────────────────────────────────────┘
```

| Service | Rôle | Démarre automatiquement |
|---|---|---|
| `mongodb` | Base de données MongoDB 7.0 avec auth | Oui |
| `migration` | Exécute `migrate.py`, s'arrête après | Oui (après que mongodb soit healthy) |
| `tests` | Exécute pytest, profil séparé | Non — `--profile tests` uniquement |

Le service `migration` ne démarre que lorsque le **healthcheck** de `mongodb` passe au vert (ping toutes les 10s, 5 tentatives max). Cela garantit que MongoDB est prêt à accepter des connexions avant de lancer le script.

---

## Volume persistant MongoDB

### Pourquoi un volume ?

Par défaut, toutes les données créées à l'intérieur d'un conteneur disparaissent quand il est arrêté ou supprimé. Pour que les données MongoDB survivent aux redémarrages, on utilise un **volume nommé** géré par Docker.

### Le volume `mongodb_data`

```yaml
volumes:
  mongodb_data:
    driver: local
```

Ce volume est monté à `/data/db` dans le conteneur MongoDB, qui est l'emplacement où MongoDB stocke tous ses fichiers de données. Concrètement :

- `docker compose up` → les 55 500 documents sont écrits dans `mongodb_data`
- `docker compose down` → le conteneur s'arrête, mais `mongodb_data` **reste intact**
- `docker compose up` (relance) → MongoDB retrouve immédiatement ses données, pas besoin de remigrer

### Le bind-mount `./data:/app/data:ro`

Le dossier local `./data/` (contenant le CSV source) est monté en **lecture seule** (`:ro`) dans le conteneur de migration. Cela permet au script Python d'accéder au fichier sans qu'il soit copié dans l'image Docker — et sans risque de modification accidentelle.

### Supprimer les données

```bash
# Supprime les conteneurs MAIS conserve le volume (données préservées)
docker compose down

# Supprime tout, y compris le volume (données effacées)
docker compose down -v
```

---

## Commandes utiles

```bash
# Voir les logs de migration
docker logs medical_migration

# Arrêter tous les conteneurs
docker compose down

# Tout supprimer (conteneurs + volume MongoDB = données effacées)
docker compose down -v

# Relancer uniquement la migration (sans reconstruire l'image)
docker compose up migration

# Se connecter à MongoDB en tant qu'analyst (lecture seule)
docker exec -it medical_mongodb mongosh \
  -u analyst -p analyst_password \
  --authenticationDatabase medical_db

# Exemples de requêtes MongoDB
db.patients.find({ medical_condition: "Cancer" }).limit(5)
db.patients.countDocuments({ admission_type: "Emergency" })
db.patients.aggregate([
  { $group: { _id: "$medical_condition", total: { $sum: 1 } } },
  { $sort: { total: -1 } }
])
```

---

*Développé par Kenza — DataSoluTech Data Engineering Internship*
