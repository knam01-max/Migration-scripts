#!/usr/bin/env python3
"""
migrate.py — Script de migration du dataset médical CSV → MongoDB
DataSoluTech — Mission Data Engineering

Usage:
    python scripts/migrate.py

Variables d'environnement:
    MONGO_URI         URI de connexion MongoDB
    DB_NAME           Nom de la base de données (défaut: medical_db)
    COLLECTION_NAME   Nom de la collection (défaut: patients)
    CSV_PATH          Chemin vers le fichier CSV
    BATCH_SIZE        Taille des lots d'insertion (défaut: 1000)
"""

import csv
import os
import sys
import logging
from datetime import datetime
from pymongo import MongoClient, ASCENDING
from pymongo.errors import ConnectionFailure, BulkWriteError

# ─── Configuration du logging ───────────────────────────────────────────────
os.makedirs("/app/logs", exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("/app/logs/migration.log"),
    ],
)
logger = logging.getLogger(__name__)

# ─── Variables d'environnement ───────────────────────────────────────────────
MONGO_URI       = os.getenv("MONGO_URI", "mongodb://admin:password@mongodb:27017/medical_db?authSource=admin")
DB_NAME         = os.getenv("DB_NAME", "medical_db")
COLLECTION_NAME = os.getenv("COLLECTION_NAME", "patients")
CSV_PATH        = os.getenv("CSV_PATH", "/app/data/healthcare_dataset.csv")
BATCH_SIZE      = int(os.getenv("BATCH_SIZE", "1000"))


# ─── Fonctions de nettoyage ──────────────────────────────────────────────────

def clean_name(name: str) -> str:
    """Normalise la casse d'un nom en Title Case."""
    return name.strip().title() if name else ""


def parse_date(date_str: str):
    """Convertit une chaîne de date en objet datetime. Retourne None si invalide."""
    if not date_str or not date_str.strip():
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(date_str.strip(), fmt)
        except ValueError:
            continue
    logger.warning(f"Format de date non reconnu : '{date_str}'")
    return None


def parse_row(row: dict) -> dict:
    """
    Transforme et nettoie une ligne CSV en document MongoDB.

    Conversions appliquées :
      - Name / Doctor : normalisation Title Case
      - Age / Room Number : cast en entier (int)
      - Billing Amount : cast en flottant (float)
      - Date of Admission / Discharge Date : cast en datetime
      - Ajout du champ created_at (horodatage de migration)
    """
    return {
        "name":               clean_name(row.get("Name", "")),
        "age":                int(row["Age"]) if row.get("Age", "").strip() else None,
        "gender":             row.get("Gender", "").strip(),
        "blood_type":         row.get("Blood Type", "").strip(),
        "medical_condition":  row.get("Medical Condition", "").strip(),
        "date_of_admission":  parse_date(row.get("Date of Admission")),
        "doctor":             clean_name(row.get("Doctor", "")),
        "hospital":           row.get("Hospital", "").strip(),
        "insurance_provider": row.get("Insurance Provider", "").strip(),
        "billing_amount":     float(row["Billing Amount"]) if row.get("Billing Amount", "").strip() else None,
        "room_number":        int(row["Room Number"]) if row.get("Room Number", "").strip() else None,
        "admission_type":     row.get("Admission Type", "").strip(),
        "discharge_date":     parse_date(row.get("Discharge Date")),
        "medication":         row.get("Medication", "").strip(),
        "test_results":       row.get("Test Results", "").strip(),
        "created_at":         datetime.utcnow(),
    }


# ─── Index ───────────────────────────────────────────────────────────────────

def create_indexes(collection) -> None:
    """Crée les index MongoDB pour optimiser les requêtes métier."""
    logger.info("Création des index...")
    collection.create_index([("medical_condition", ASCENDING)], name="idx_medical_condition")
    collection.create_index([("hospital", ASCENDING)],           name="idx_hospital")
    collection.create_index([("date_of_admission", ASCENDING)],  name="idx_admission_date")
    collection.create_index([("insurance_provider", ASCENDING)], name="idx_insurance")
    collection.create_index(
        [("name", ASCENDING), ("date_of_admission", ASCENDING)],
        name="idx_name_date"
    )
    logger.info("Index créés avec succès.")


# ─── Vérifications pré-migration ─────────────────────────────────────────────

def run_pre_migration_checks(csv_path: str) -> dict:
    """
    Analyse le fichier CSV et retourne un rapport d'intégrité :
      - Nombre total de lignes
      - Valeurs manquantes par colonne
      - Doublons détectés
      - Âges invalides
    """
    logger.info("=== Vérifications pré-migration ===")

    stats = {
        "total_rows":     0,
        "missing_values": {},
        "duplicates":     0,
        "invalid_ages":   [],
    }

    required_fields = [
        "Name", "Age", "Gender", "Blood Type", "Medical Condition",
        "Date of Admission", "Doctor", "Hospital", "Billing Amount",
    ]

    seen_rows = set()

    with open(csv_path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            stats["total_rows"] += 1

            # Valeurs manquantes
            for field in required_fields:
                if not row.get(field, "").strip():
                    stats["missing_values"][field] = stats["missing_values"].get(field, 0) + 1

            # Doublons (clé composite : nom + date admission + hôpital)
            key = (row.get("Name", ""), row.get("Date of Admission", ""), row.get("Hospital", ""))
            if key in seen_rows:
                stats["duplicates"] += 1
            seen_rows.add(key)

            # Validation de l'âge
            try:
                age = int(row.get("Age", 0))
                if age < 0 or age > 150:
                    stats["invalid_ages"].append(age)
            except (ValueError, TypeError):
                stats["invalid_ages"].append(row.get("Age"))

    logger.info(f"Lignes totales        : {stats['total_rows']}")
    logger.info(f"Doublons détectés     : {stats['duplicates']}")
    logger.info(f"Valeurs manquantes    : {stats['missing_values'] or 'Aucune'}")
    if stats["invalid_ages"]:
        logger.warning(f"Âges invalides        : {len(stats['invalid_ages'])}")

    return stats


# ─── Insertion par lots ───────────────────────────────────────────────────────

def _insert_batch(collection, batch: list) -> int:
    """Insère un lot de documents. Retourne le nombre de documents insérés."""
    try:
        result = collection.insert_many(batch, ordered=False)
        return len(result.inserted_ids)
    except BulkWriteError as e:
        logger.error(f"Erreur d'insertion (lot) : {e.details}")
        return e.details.get("nInserted", 0)


def migrate(csv_path: str, client: MongoClient) -> dict:
    """
    Effectue la migration complète du CSV vers MongoDB par lots (batch).

    Étapes :
      1. Suppression de la collection existante (si présente)
      2. Création des index
      3. Lecture + transformation ligne par ligne
      4. Insertion par lots de BATCH_SIZE documents
    """
    db         = client[DB_NAME]
    collection = db[COLLECTION_NAME]

    # Nettoyage préalable
    existing = collection.count_documents({})
    if existing > 0:
        logger.info(f"Collection existante ({existing} documents) — réinitialisation avant migration.")
        collection.drop()
        collection = db[COLLECTION_NAME]

    create_indexes(collection)

    results = {"inserted": 0, "errors": 0, "batches": 0}
    batch   = []

    with open(csv_path, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            try:
                doc = parse_row(row)
                batch.append(doc)

                if len(batch) >= BATCH_SIZE:
                    inserted = _insert_batch(collection, batch)
                    results["inserted"] += inserted
                    results["batches"]  += 1
                    logger.info(f"Lot {results['batches']:>3} inséré — {inserted} documents")
                    batch = []

            except Exception as e:
                logger.error(f"Erreur de parsing : {row.get('Name', '?')} — {e}")
                results["errors"] += 1

    # Dernier lot résiduel
    if batch:
        inserted = _insert_batch(collection, batch)
        results["inserted"] += inserted
        results["batches"]  += 1
        logger.info(f"Lot {results['batches']:>3} inséré — {inserted} documents (dernier lot)")

    return results


# ─── Vérifications post-migration ────────────────────────────────────────────

def run_post_migration_checks(collection, pre_stats: dict) -> dict:
    """Vérifie l'intégrité des données après migration et les compare au CSV source."""
    logger.info("=== Vérifications post-migration ===")

    count        = collection.count_documents({})
    missing_name = collection.count_documents({"name": {"$in": [None, ""]}})
    missing_age  = collection.count_documents({"age": None})

    logger.info(f"Documents dans MongoDB : {count}")
    logger.info(f"Lignes dans le CSV     : {pre_stats['total_rows']}")

    if count == pre_stats["total_rows"]:
        logger.info("✓ Correspondance parfaite CSV ↔ MongoDB.")
    else:
        diff = pre_stats["total_rows"] - count
        logger.warning(f"Écart détecté : {diff} lignes (potentiels doublons ignorés ou erreurs de parsing)")

    logger.info(f"Documents sans nom : {missing_name}")
    logger.info(f"Documents sans âge : {missing_age}")

    sample = collection.find_one({}, {"_id": 0, "name": 1, "age": 1, "medical_condition": 1, "date_of_admission": 1})
    logger.info(f"Exemple de document : {sample}")

    return {
        "mongo_count":  count,
        "missing_name": missing_name,
        "missing_age":  missing_age,
    }


# ─── Point d'entrée ──────────────────────────────────────────────────────────

def main():
    logger.info("╔══════════════════════════════════════════════╗")
    logger.info("║   Migration CSV → MongoDB  |  DataSoluTech   ║")
    logger.info("╚══════════════════════════════════════════════╝")

    if not os.path.exists(CSV_PATH):
        logger.error(f"Fichier CSV introuvable : {CSV_PATH}")
        sys.exit(1)

    # 1. Analyse pré-migration
    pre_stats = run_pre_migration_checks(CSV_PATH)

    # 2. Connexion MongoDB
    safe_uri = MONGO_URI.replace("password", "***")
    logger.info(f"Connexion à MongoDB : {safe_uri}")
    try:
        client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=10000)
        client.admin.command("ping")
        logger.info("✓ Connexion MongoDB établie.")
    except ConnectionFailure as e:
        logger.error(f"Impossible de se connecter à MongoDB : {e}")
        sys.exit(1)

    # 3. Migration
    logger.info("=== Début de la migration ===")
    results = migrate(CSV_PATH, client)
    logger.info(
        f"Migration terminée — {results['inserted']} documents insérés "
        f"en {results['batches']} lots, {results['errors']} erreurs."
    )

    # 4. Vérifications post-migration
    db = client[DB_NAME]
    run_post_migration_checks(db[COLLECTION_NAME], pre_stats)

    client.close()

    logger.info("╔══════════════════════════════════════════════╗")
    logger.info("║              Migration réussie !             ║")
    logger.info("╚══════════════════════════════════════════════╝")


if __name__ == "__main__":
    main()
