# -*- coding: utf-8 -*-
"""NEXORIA — barrière de livraison (v3.25).

Avant que le service remette un PDF, ce module relit le document produit et décide :
  - BLOQUANT : le PDF n'est PAS remis (sauf si un humain coche « Forcer »). Ce sont des défauts
    visibles ou des contenus perdus : polices non intégrées, page vide ou quasi vide, titre
    collé ou orphelin, tableau aplati, passage manquant, lettrine sans apostrophe, caractères
    parasites, mot doublé, identité du devoir absente ou matière incohérente, contrôle en panne.
  - AVERTISSEMENT : le PDF est remis, mais l'information est signalée (orthographe, tirets).

Le module ne modifie jamais le PDF. En cas d'exception, le résultat est BLOQUANT (fermé par
défaut) : un contrôle qui ne peut pas tourner ne doit pas laisser passer un document.
"""
import io
import re
import unicodedata

from pypdf import PdfReader

import nexoria_qa

# Contrôles de nexoria_qa qui bloquent la livraison
QA_BLOQUANTS = {
    "contenu_manquant": "passage du texte introuvable dans le PDF",
    "casse_premiere_lettre": "première lettre d'un paragraphe perdue",
    "tableau_aplati": "tableau aplati en lignes de texte",
    "titre_colle": "titre collé à un paragraphe",
    "pages_sommaire_decalees": "numéros de pages du sommaire décalés",
}

# Pieds et en-têtes communs : ignorés pour mesurer le contenu réel d'une page
_PIED = re.compile(r"(Page\s+\d+\s+sur\s+\d+|NEXORIA|Fin du document)", re.I)

# Matières reconnues dans l'en-tête : une autre matière qui apparaît en capitales = incohérence
MATIERES = ["GÉOGRAPHIE", "PHILOSOPHIE", "HISTOIRE", "MATHÉMATIQUES", "PHYSIQUE", "CHIMIE",
            "BIOLOGIE", "FRANÇAIS", "ANGLAIS", "ÉCONOMIE", "DROIT", "SOCIOLOGIE", "LITTÉRATURE"]

# Lettres qui perdent leur apostrophe quand elles sont suivies d'une voyelle ou d'un h muet
# Le mot suivant doit être un vrai mot (une voyelle puis des minuscules) : évite les capitales espacées de la couverture
_ELISION = re.compile(r"(?<![\wÀ-ÿ'’.])([LDJNSTCMldjnstcm]) (?=[AEIOUYÀÂÉÈÊËÎÏÔÖÙÛÜŒHaeiouyàâéèêëîïôöùûüœh][a-zà-ÿ]{2,})")
_MOT_DOUBLE = re.compile(r"\b([A-Za-zÀ-ÿ]{3,}) \1\b", re.I)
_PARASITE = re.compile("[�\x00-\x08\x0b\x0e-\x1f\x7f]|Ã[©¨ ´§«»]|Â[ ©«»]")
_TIRET_COUPE = re.compile(r"[A-Za-zÀ-ÿ]-\n[a-zà-ÿ]")


def _norm(s):
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _polices_non_integrees(reader):
    """Liste les polices de chaque page qui n'ont pas de fichier de police embarqué."""
    mal = set()
    for page in reader.pages:
        res = page.get("/Resources")
        fonts = res.get_object().get("/Font") if res else None
        if not fonts:
            continue
        for ref in fonts.get_object().values():
            f = ref.get_object()
            if f.get("/Subtype") == "/Type0":
                desc = f["/DescendantFonts"][0].get_object().get("/FontDescriptor")
            else:
                desc = f.get("/FontDescriptor")
            if desc is None or not any(k in desc.get_object() for k in ("/FontFile", "/FontFile2", "/FontFile3")):
                mal.add(str(f.get("/BaseFont", "?")).lstrip("/"))
    return sorted(mal)


def _pages_quasi_vides(pages_txt):
    """Pages (hors couverture) dont le contenu réel tient en moins de 40 caractères."""
    vides = []
    for i, txt in enumerate(pages_txt, 1):
        if i == 1:
            continue
        corps = " ".join(l for l in txt.splitlines() if not _PIED.search(l))
        if len(re.sub(r"\s", "", corps)) < 40:
            vides.append(i)
    return vides


def _matiere_incoherente(pages_txt, matiere):
    if not matiere:
        return None
    m = matiere.upper()
    # seule la couverture et l'en-tête de la première page comptent : une matière citée dans le texte n'est pas une erreur
    tete = "\n".join(pages_txt[:1]).upper()
    autres = [x for x in MATIERES if x != m and re.search(r"(?m)^\s*" + re.escape(x) + r"\s*$", tete)]
    return autres or None


def evaluer(pdf_bytes, corps_texte, meta=None, pack=None):
    """Retourne {'ok': bool, 'bloquant': [...], 'avertissement': [...], 'pages': n}."""
    bloquant, avert = [], []
    try:
        reader = PdfReader(io.BytesIO(pdf_bytes))
        pages_txt = [(p.extract_text() or "") for p in reader.pages]
        full = "\n".join(pages_txt)
        meta = meta or {}

        # 1. polices embarquées
        mal = _polices_non_integrees(reader)
        if mal:
            bloquant.append("polices non intégrées : " + ", ".join(mal))

        # 2. contrôle qualité existant (contenu, titres, tableaux, sommaire, casse)
        rapport = nexoria_qa.check(pdf_bytes, corps_texte)
        for code in rapport["issues"]:
            if code in QA_BLOQUANTS:
                bloquant.append(QA_BLOQUANTS[code])
            elif code == "sommaire_absent":
                avert.append("sommaire absent : vérifier la longueur du document")
            elif code == "orthographe_a_verifier":
                avert.append("orthographe : " + " ; ".join(rapport["details"][-1:]))

        # 3. pages vides ou presque vides (dont une « Fin du document » seule)
        vides = _pages_quasi_vides(pages_txt)
        if vides:
            bloquant.append("page(s) vide(s) ou presque vide(s) : " + ", ".join(map(str, vides)))

        # 4. caractères parasites
        if _PARASITE.search(full):
            bloquant.append("caractères parasites dans le PDF")

        # 5. apostrophe perdue (« L Amérique » pour « L’Amérique »)
        elisions = _ELISION.findall(full)
        if elisions:
            bloquant.append("apostrophe perdue dans %d endroit(s) (ex. « %s »)" % (len(elisions), elisions[0]))

        # 6. mot doublé
        doubles = _MOT_DOUBLE.findall(full)
        if doubles:
            bloquant.append("mot doublé : « %s »" % doubles[0])

        # 7. identité du devoir présente dans le PDF
        pdf_n = _norm(full)
        for champ in ("eleve", "titulaire", "matiere", "annee", "theme"):
            v = meta.get(champ)
            if v and len(_norm(v)) >= 3 and _norm(v) not in pdf_n:
                bloquant.append("%s absent du PDF : %s" % (champ, v))
        membres = meta.get("membres") or []
        for nom in membres:
            if len(_norm(nom)) >= 3 and _norm(nom) not in pdf_n:
                bloquant.append("membre absent du PDF : %s" % nom)

        # 8. matière incohérente (autre matière affichée en capitales)
        autres = _matiere_incoherente(pages_txt, meta.get("matiere"))
        if autres:
            bloquant.append("matière incohérente : %s affiché alors que la matière est %s"
                            % (", ".join(autres), meta.get("matiere")))

        # Avertissements : tirets de fin de ligne (peuvent être légitimes)
        # (la césure française coupe des mots en fin de ligne : ce n'est pas une anomalie)

        return {"ok": not bloquant, "bloquant": bloquant, "avertissement": avert, "pages": len(pages_txt)}
    except Exception as e:  # fermé par défaut : un contrôle en panne bloque la remise
        return {"ok": False, "bloquant": ["contrôle indisponible (%s)" % str(e)[:80]],
                "avertissement": [], "pages": 0}
