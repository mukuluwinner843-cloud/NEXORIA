# -*- coding: utf-8 -*-
"""
NEXORIA — contrôle d'intégrité après génération (adapté de « engine/validator.py » du Moteur Purifié v6).

Compare les mots du texte source à ceux du PDF produit. Ne modifie rien : il dit seulement si du texte
manque ou s'il est trop différent. Les corrections typographiques du moteur (apostrophes, espaces insécables,
guillemets) sont neutralisées par la normalisation, donc elles ne déclenchent pas d'alerte.
"""
import re
from collections import Counter

import pdfplumber


# Lignes de consigne du moteur (schémas demandés) : consommées, elles n'apparaissent pas dans le PDF.
CONSIGNES = re.compile(r"^(Sch[ée]ma conseill[ée]\b.*|Ce (sch[ée]ma|diagramme|graphique|tableau)\b.*|[↓→]|->)$", re.I)


def _normaliser(texte: str) -> list:
    texte = "\n".join(l for l in texte.splitlines() if not CONSIGNES.match(l.strip()))
    t = texte.lower().replace("’", "'").replace(" ", " ")
    t = re.sub(r"[^\w\s]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t.split()


def texte_du_pdf(pdf_path) -> str:
    with pdfplumber.open(str(pdf_path)) as pdf:
        txt = "\n".join((p.extract_text() or "") for p in pdf.pages)
    # Une coupure de mot par la césure (« diver-\nsité ») est un seul mot : on la recolle
    return re.sub(r"(\w)-\n(\w)", r"\1\2", txt)


def verifier(texte_source: str, pdf_path, seuil_perte: float = 0.999) -> dict:
    """Retourne {ok, mots_source, mots_pdf, manquants, perte, erreurs}.

    Comparaison par multiensemble de mots : indépendante de l'ordre de lecture (les tableaux sont lus
    colonne par colonne par l'extracteur). Un mot est « manquant » si le PDF en contient moins que la source.
    """
    mots_src = _normaliser(texte_source)
    mots_pdf = _normaliser(texte_du_pdf(pdf_path))
    manque = Counter(mots_src) - Counter(mots_pdf)
    nb_manque = sum(manque.values())
    taux_ok = 1 - nb_manque / len(mots_src) if mots_src else 1.0
    erreurs = []
    if taux_ok < seuil_perte:
        erreurs.append(f"Mots manquants : {nb_manque} sur {len(mots_src)} ({1 - taux_ok:.1%})")
    return {
        "ok": not erreurs,
        "mots_source": len(mots_src),
        "mots_pdf": len(mots_pdf),
        "manquants": [m for m, _ in manque.most_common(20)],
        "taux_conserve": round(taux_ok, 4),
        "erreurs": erreurs,
    }
