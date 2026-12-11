# -*- coding: utf-8 -*-
"""
NEXORIA — profils d'établissements (adapté de « engine/profiles.py » du Moteur Purifié v6).

Mémorise, par établissement, le pack, la police, le modèle de sommaire et le mot de couverture
utilisés la dernière fois, pour pré-remplir le panneau. Base SQLite locale (idempotente).
Aucune clé ni donnée d'élève n'est stockée ici : seulement les réglages de mise en page.
"""
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

BASE_DIR = Path(__file__).resolve().parent
PROFILS_DB = BASE_DIR / "data" / "profils.sqlite"


@contextmanager
def _db(chemin=None):
    chemin = Path(chemin or PROFILS_DB)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(chemin)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db(chemin=None):
    with _db(chemin) as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS etablissements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nom TEXT UNIQUE NOT NULL,
                pack_defaut TEXT DEFAULT 'excellence',
                police_defaut TEXT DEFAULT 'defaut',
                modele_sommaire TEXT DEFAULT 'classique',
                doc_word_defaut TEXT DEFAULT 'DEVOIR',
                nb_generations INTEGER DEFAULT 0,
                derniere_utilisation TEXT
            );
        """)


def enregistrer(nom: str, pack: str, police: str, modele: str, doc_word: str, chemin=None):
    """Crée ou met à jour le profil d'un établissement après une génération réussie."""
    if not nom:
        return
    init_db(chemin)
    with _db(chemin) as db:
        db.execute("""
            INSERT INTO etablissements (nom, pack_defaut, police_defaut, modele_sommaire, doc_word_defaut,
                                        nb_generations, derniere_utilisation)
            VALUES (?, ?, ?, ?, ?, 1, ?)
            ON CONFLICT(nom) DO UPDATE SET
                pack_defaut = excluded.pack_defaut,
                police_defaut = excluded.police_defaut,
                modele_sommaire = excluded.modele_sommaire,
                doc_word_defaut = excluded.doc_word_defaut,
                nb_generations = nb_generations + 1,
                derniere_utilisation = excluded.derniere_utilisation
        """, (nom, pack, police, modele, doc_word, datetime.now(timezone.utc).isoformat()))


def lire(nom: str, chemin=None) -> Optional[dict]:
    """Retourne les réglages mémorisés d'un établissement, ou None."""
    init_db(chemin)
    with _db(chemin) as db:
        row = db.execute("SELECT * FROM etablissements WHERE nom = ?", (nom,)).fetchone()
        if not row:
            return None
        return {
            "pack": row["pack_defaut"],
            "police": row["police_defaut"],
            "modele": row["modele_sommaire"],
            "doc_word": row["doc_word_defaut"],
            "nb_generations": row["nb_generations"],
            "derniere_utilisation": row["derniere_utilisation"],
        }
