# -*- coding: utf-8 -*-
"""
NEXORIA — génération par lot (batch)
====================================
Lit une liste JSON de devoirs et produit les PDF + un rapport CSV.

Usage :
  python batch_generate.py commandes.json ./sortie/

Format commandes.json :
[
  {
    "pack": "excellence",
    "sommaire": "classique",
    "police": "defaut",
    "meta": { "etablissement": "...", "eleve": "...", ... },
    "corps_texte": "INTRODUCTION\\n\\n..."
  },
  ...
]
"""
from __future__ import annotations

import csv
import json
import os
import sys
import traceback
from datetime import datetime

# Garantir les imports locaux
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import core
import nexoria_mise_en_forme as mef


def safe_name(*parts: str) -> str:
    raw = "_".join(p for p in parts if p)
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in raw)[:80] or "devoir"


def run_batch(json_path: str, out_dir: str) -> None:
    os.makedirs(out_dir, exist_ok=True)
    with open(json_path, encoding="utf-8") as f:
        jobs = json.load(f)
    if not isinstance(jobs, list):
        raise SystemExit("Le fichier JSON doit contenir une liste de commandes.")

    report_path = os.path.join(out_dir, f"rapport_batch_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv")
    rows = []
    ok = fail = 0

    for i, job in enumerate(jobs, 1):
        pack = job.get("pack", "standard")
        meta = job.get("meta") or {}
        corps = job.get("corps_texte") or ""
        sommaire = job.get("sommaire", "classique")
        police = job.get("police", "defaut")
        eleve = meta.get("eleve") or "groupe"
        theme = (meta.get("theme") or "devoir")[:40]

        # Pré-audit typo (info)
        _, journal = mef.normaliser(corps)
        issues_before = mef.audit_typo(corps)

        try:
            pdf = core.build_pdf(pack, meta, corps, sommaire=sommaire, police=police)
            code = core.last_code() or ""
            fname = f"{i:04d}_{pack}_{safe_name(eleve)}_{safe_name(theme)}.pdf"
            path = os.path.join(out_dir, fname)
            with open(path, "wb") as out:
                out.write(pdf)
            ok += 1
            status = "OK"
            err = ""
            print(f"[{i}/{len(jobs)}] OK  {fname}  code={code}  typo={journal}")
        except Exception as e:
            fail += 1
            status = "FAIL"
            err = str(e)[:200]
            path = ""
            code = ""
            print(f"[{i}/{len(jobs)}] FAIL {eleve}: {err}")
            traceback.print_exc()

        rows.append({
            "index": i,
            "status": status,
            "pack": pack,
            "eleve": eleve,
            "theme": theme,
            "code": code,
            "file": path,
            "typo_journal": " | ".join(journal),
            "issues_before": " | ".join(issues_before),
            "error": err,
        })

    with open(report_path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else ["index"])
        w.writeheader()
        w.writerows(rows)

    print(f"\nTerminé : {ok} OK, {fail} échecs sur {len(jobs)}")
    print(f"Rapport : {report_path}")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python batch_generate.py commandes.json ./sortie/")
        sys.exit(1)
    run_batch(sys.argv[1], sys.argv[2])
