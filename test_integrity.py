#!/usr/bin/env python3
"""
test_integrity.py — Tests automatisés d'intégrité des données
DataSoluTech — Mission Data Engineering

Exécution :
    python -m pytest scripts/test_integrity.py -v

Variables d'environnement requises :
    MONGO_URI, DB_NAME, COLLECTION_NAME, CSV_PATH
"""

import csv
import os
import sys
import unittest
from datetime import datetime

# Ajout du dossier scripts au path pour importer migrate.py
sys.path.insert(0, os.path.dirname(__file__))

from migrate import parse_row, clean_name, parse_date, run_pre_migration_checks
from pymongo import MongoClient

# ─── Configuration ────────────────────────────────────────────────────────────
MONGO_URI       = os.getenv("MONGO_URI", "mongodb://admin:password@mongodb:27017/medical_db?authSource=admin")
DB_NAME         = os.getenv("DB_NAME", "medical_db")
COLLECTION_NAME = os.getenv("COLLECTION_NAME", "patients")
CSV_PATH        = os.getenv("CSV_PATH", "/app/data/healthcare_dataset.csv")


# ═════════════════════════════════════════════════════════════════════════════
#  GROUPE 1 — Tests unitaires des fonctions de nettoyage
# ═════════════════════════════════════════════════════════════════════════════

class TestCleaningFunctions(unittest.TestCase):
    """Valide les fonctions de nettoyage et de transformation."""

    def test_clean_name_normalizes_case(self):
        """Les noms en casse mixte doivent être normalisés en Title Case."""
        self.assertEqual(clean_name("bOBBY jACKSON"), "Bobby Jackson")

    def test_clean_name_strips_whitespace(self):
        """Les espaces en début/fin doivent être supprimés."""
        self.assertEqual(clean_name("  Alice  "), "Alice")

    def test_clean_name_empty_string(self):
        """Une chaîne vide doit retourner une chaîne vide."""
        self.assertEqual(clean_name(""), "")

    def test_parse_date_iso_format(self):
        """Le format YYYY-MM-DD doit être correctement parsé."""
        result = parse_date("2024-01-31")
        self.assertIsInstance(result, datetime)
        self.assertEqual(result.year, 2024)
        self.assertEqual(result.month, 1)
        self.assertEqual(result.day, 31)

    def test_parse_date_invalid_returns_none(self):
        """Une date invalide doit retourner None (sans lever d'exception)."""
        result = parse_date("not-a-date")
        self.assertIsNone(result)

    def test_parse_date_empty_returns_none(self):
        """Une chaîne vide doit retourner None."""
        result = parse_date("")
        self.assertIsNone(result)


# ═════════════════════════════════════════════════════════════════════════════
#  GROUPE 2 — Tests unitaires du parsing des lignes CSV
# ═════════════════════════════════════════════════════════════════════════════

class TestRowParsing(unittest.TestCase):
    """Valide la transformation d'une ligne CSV en document MongoDB."""

    def setUp(self):
        self.sample_row = {
            "Name":               "bOBBY jACKSOn",
            "Age":                "30",
            "Gender":             "Male",
            "Blood Type":         "B-",
            "Medical Condition":  "Cancer",
            "Date of Admission":  "2024-01-31",
            "Doctor":             "matthew smith",
            "Hospital":           "Sons and Miller",
            "Insurance Provider": "Blue Cross",
            "Billing Amount":     "18856.28",
            "Room Number":        "328",
            "Admission Type":     "Urgent",
            "Discharge Date":     "2024-02-02",
            "Medication":         "Paracetamol",
            "Test Results":       "Normal",
        }

    def test_age_cast_to_int(self):
        doc = parse_row(self.sample_row)
        self.assertIsInstance(doc["age"], int)
        self.assertEqual(doc["age"], 30)

    def test_billing_amount_cast_to_float(self):
        doc = parse_row(self.sample_row)
        self.assertIsInstance(doc["billing_amount"], float)

    def test_room_number_cast_to_int(self):
        doc = parse_row(self.sample_row)
        self.assertIsInstance(doc["room_number"], int)
        self.assertEqual(doc["room_number"], 328)

    def test_dates_cast_to_datetime(self):
        doc = parse_row(self.sample_row)
        self.assertIsInstance(doc["date_of_admission"], datetime)
        self.assertIsInstance(doc["discharge_date"], datetime)

    def test_name_normalized_to_title_case(self):
        doc = parse_row(self.sample_row)
        self.assertEqual(doc["name"], "Bobby Jackson")

    def test_all_expected_keys_present(self):
        doc = parse_row(self.sample_row)
        expected_keys = [
            "name", "age", "gender", "blood_type", "medical_condition",
            "date_of_admission", "doctor", "hospital", "insurance_provider",
            "billing_amount", "room_number", "admission_type", "discharge_date",
            "medication", "test_results", "created_at",
        ]
        for key in expected_keys:
            self.assertIn(key, doc, f"Clé manquante dans le document : '{key}'")

    def test_created_at_is_datetime(self):
        doc = parse_row(self.sample_row)
        self.assertIsInstance(doc["created_at"], datetime)


# ═════════════════════════════════════════════════════════════════════════════
#  GROUPE 3 — Tests d'intégrité sur le fichier CSV source
# ═════════════════════════════════════════════════════════════════════════════

class TestPreMigrationIntegrity(unittest.TestCase):
    """Valide la qualité du fichier CSV avant migration."""

    def test_csv_file_exists(self):
        self.assertTrue(os.path.exists(CSV_PATH), f"CSV introuvable : {CSV_PATH}")

    def test_csv_is_not_empty(self):
        with open(CSV_PATH, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            rows = list(reader)
        self.assertGreater(len(rows), 0, "Le CSV est vide.")

    def test_csv_has_all_expected_columns(self):
        with open(CSV_PATH, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            fieldnames = reader.fieldnames or []
        expected = [
            "Name", "Age", "Gender", "Blood Type", "Medical Condition",
            "Date of Admission", "Doctor", "Hospital", "Insurance Provider",
            "Billing Amount", "Room Number", "Admission Type", "Discharge Date",
            "Medication", "Test Results",
        ]
        for col in expected:
            self.assertIn(col, fieldnames, f"Colonne manquante dans le CSV : '{col}'")

    def test_duplicate_rate_below_threshold(self):
        """Le taux de doublons ne doit pas dépasser 5%."""
        stats    = run_pre_migration_checks(CSV_PATH)
        dup_rate = stats["duplicates"] / stats["total_rows"] if stats["total_rows"] > 0 else 0
        self.assertLess(dup_rate, 0.05, f"Taux de doublons trop élevé : {dup_rate:.2%}")

    def test_minimum_row_count(self):
        """Le CSV doit contenir au moins 50 000 lignes."""
        stats = run_pre_migration_checks(CSV_PATH)
        self.assertGreater(stats["total_rows"], 50_000, "Moins de 50 000 lignes dans le CSV.")


# ═════════════════════════════════════════════════════════════════════════════
#  GROUPE 4 — Tests d'intégrité post-migration (nécessite MongoDB actif)
# ═════════════════════════════════════════════════════════════════════════════

class TestPostMigrationIntegrity(unittest.TestCase):
    """Valide l'intégrité des données dans MongoDB après la migration."""

    @classmethod
    def setUpClass(cls):
        try:
            cls.client     = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
            cls.client.admin.command("ping")
            cls.collection = cls.client[DB_NAME][COLLECTION_NAME]
            cls.connected  = True
        except Exception as e:
            print(f"\n[SKIP] MongoDB non disponible : {e}")
            cls.connected = False

    def setUp(self):
        if not self.connected:
            self.skipTest("MongoDB non disponible — tests post-migration ignorés.")

    def test_collection_not_empty(self):
        count = self.collection.count_documents({})
        self.assertGreater(count, 0, "La collection 'patients' est vide après migration.")

    def test_collection_has_expected_volume(self):
        """La collection doit contenir au moins 50 000 documents."""
        count = self.collection.count_documents({})
        self.assertGreater(count, 50_000, f"Seulement {count} documents — migration incomplète ?")

    def test_no_null_or_empty_names(self):
        null_names = self.collection.count_documents({"name": {"$in": [None, ""]}})
        self.assertEqual(null_names, 0, f"{null_names} document(s) sans nom.")

    def test_ages_in_valid_range(self):
        invalid_ages = self.collection.count_documents({
            "$or": [
                {"age": {"$lt": 0}},
                {"age": {"$gt": 150}},
                {"age": None},
            ]
        })
        self.assertEqual(invalid_ages, 0, f"{invalid_ages} document(s) avec âge invalide.")

    def test_billing_amounts_are_positive(self):
        negative = self.collection.count_documents({"billing_amount": {"$lt": 0}})
        self.assertEqual(negative, 0, f"{negative} montant(s) de facturation négatif(s).")

    def test_admission_types_are_valid(self):
        valid_types = ["Urgent", "Emergency", "Elective"]
        invalid     = self.collection.count_documents({"admission_type": {"$nin": valid_types}})
        self.assertEqual(invalid, 0, f"{invalid} type(s) d'admission invalide(s).")

    def test_discharge_date_after_admission(self):
        """La date de sortie doit toujours être ≥ à la date d'admission."""
        inconsistent = self.collection.count_documents({
            "$expr": {"$lt": ["$discharge_date", "$date_of_admission"]}
        })
        self.assertEqual(inconsistent, 0, f"{inconsistent} document(s) avec dates incohérentes.")

    def test_required_indexes_exist(self):
        index_info  = self.collection.index_information()
        index_names = list(index_info.keys())
        for expected_index in ["idx_medical_condition", "idx_hospital", "idx_admission_date"]:
            self.assertIn(expected_index, index_names, f"Index manquant : '{expected_index}'")

    def test_dates_are_datetime_objects(self):
        """Les dates doivent être stockées en tant qu'objets datetime (pas des strings)."""
        sample = self.collection.find_one(
            {"date_of_admission": {"$exists": True}},
            {"date_of_admission": 1, "_id": 0}
        )
        self.assertIsNotNone(sample, "Aucun document trouvé.")
        self.assertIsInstance(
            sample["date_of_admission"], datetime,
            "date_of_admission n'est pas un objet datetime."
        )

    @classmethod
    def tearDownClass(cls):
        if cls.connected:
            cls.client.close()


# ─── Point d'entrée ──────────────────────────────────────────────────────────
if __name__ == "__main__":
    unittest.main(verbosity=2)
