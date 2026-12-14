# -*- coding: utf-8 -*-
"""NEXORIA — normalisation typographique automatique (v3.27).

Ne touche jamais aux mots : seulement aux espaces, aux élisions cassées et aux caractères invisibles.
Appelée avant la mise en page, sur le texte reçu ; le texte d'origine reste celui de l'élève.
"""
import re
import unicodedata

_INVISIBLES = re.compile("[​‌‍⁠﻿­]")
_ELISION_CASSEE = re.compile(r"(?<![\wÀ-ÿ])([LDJNSTCMldjnstcm])\s+(?=['’])(?=[AEIOUYÀÂÉÈÊËÎÏÔÖÙÛÜŒHaeiouyàâéèêëîïôöùûüœh])")
_APOSTROPHE_ESPACEE = re.compile(r"(?<=[A-Za-zÀ-ÿ])\s+['’](?=[A-Za-zÀ-ÿ])")
_ESPACE_MULTIPLE = re.compile(r"[ \t]{2,}")
_ESPACE_AVANT_PONCTUATION = re.compile(r"[ \t]+([,.;:!?])")


def normaliser(texte: str) -> str:
    """Retourne le texte avec des espaces réguliers, sans caractères invisibles, sans élisions cassées."""
    t = unicodedata.normalize("NFC", texte or "")
    t = _INVISIBLES.sub("", t)
    t = t.replace("\r\n", "\n").replace("\r", "\n")
    t = _ESPACE_MULTIPLE.sub(" ", t)
    # « L 'Amérique » -> « L'Amérique » ; « l’ indépendance » -> « l’indépendance »
    t = _ELISION_CASSEE.sub(lambda m: m.group(1) + "’", t)
    t = re.sub(r"(?<=[A-Za-zÀ-ÿ]) ['’] ?(?=[A-Za-zÀ-ÿ])", "’", t)
    t = _APOSTROPHE_ESPACEE.sub("", t)
    # « l’ indépendance » -> « l’indépendance » (espace après l’apostrophe d’élision)
    t = re.sub(r"(?<=[A-Za-zÀ-ÿ])['’]\s+(?=[A-Za-zÀ-ÿ])", "’", t)
    # Pas d'espace avant la ponctuation simple (l'espace insécable est posé par le moteur)
    t = _ESPACE_AVANT_PONCTUATION.sub(r"\1", t)
    # Apostrophe typographique entre lettres : « l'Amérique » -> « l’Amérique »
    t = re.sub(r"(?<=[A-Za-zÀ-ÿ])'(?=[A-Za-zÀ-ÿ])", "’", t)
    t = "\n".join(l.rstrip() for l in t.split("\n"))
    return t
