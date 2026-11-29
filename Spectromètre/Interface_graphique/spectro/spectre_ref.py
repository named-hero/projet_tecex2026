"""spectre_ref.py : longueur d'onde lambda0 d'un laser a partir de son spectre de reference.

Lit DIRECTEMENT les fichiers .txt du spectrometre (en-tete, ligne ">>>>>Begin Spectral Data<<<<<", puis deux colonnes
lambda (nm) et intensite). Un CSV a deux colonnes (longueur d'onde, intensite) est aussi accepte.
Aucune conversion a faire.

lasers.csv : colonnes nom, fichier_spectre, lambda_nm, u_lambda_nm, commentaire.
  - si fichier_spectre est rempli : lambda0 est mesure sur le spectre (ajustement gaussien),
  - sinon : on prend lambda_nm et u_lambda_nm tels quels.
"""
import csv
import re
from pathlib import Path

import numpy as np

from .config import DOSSIER_SPECTRES, FICHIER_LASERS, SIG_REF_NM
from .raie import trouver_raie

_MARQUEUR = ">>>>>Begin Spectral Data<<<<<"
_NOMBRE = re.compile(r"[-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?")


def lire_spectre(chemin):
    """Retourne (lambda_nm, intensite) en tableaux numpy."""
    chemin = Path(chemin)
    if not chemin.exists():
        chemin = DOSSIER_SPECTRES / chemin
    lignes = chemin.read_text(encoding="latin-1").splitlines()
    if any(_MARQUEUR in ligne for ligne in lignes):
        debut = next(i for i, ligne in enumerate(lignes) if _MARQUEUR in ligne) + 1
        lignes = lignes[debut:]
        exiger_debut_numerique = False
    else:
        exiger_debut_numerique = True
    lam, inten = [], []
    for ligne in lignes:
        if exiger_debut_numerique and not re.match(r"\s*[-+]?\d", ligne):
            continue
        nombres = _NOMBRE.findall(ligne)
        if len(nombres) >= 2:
            lam.append(float(nombres[0]))
            inten.append(float(nombres[1]))
    if len(lam) < 10:
        raise ValueError(f"spectre illisible : {chemin}")
    return np.array(lam), np.array(inten)


def lambda0(chemin):
    """Centre de la raie du spectre, avec son incertitude : fit, methode et incertitude du spectrometre en quadrature."""
    lam, inten = lire_spectre(chemin)
    r = trouver_raie(lam, inten)
    if not r["ok"]:
        raise ValueError(f"raie introuvable dans {chemin} : {r['message']}")
    u = float(np.sqrt(r["u_fit"] ** 2 + r["u_methode"] ** 2 + SIG_REF_NM ** 2))
    return dict(lam0=r["centre"], u=u, fwhm=r["fwhm"], centroide=r["centroide"], source=str(chemin))


def lire_lasers(fichier=FICHIER_LASERS):
    """Retourne un dictionnaire nom -> dict(lam0, u, source), dans l'ordre du fichier lasers.csv."""
    lasers = {}
    with open(fichier, newline="", encoding="utf-8-sig") as f:
        for ligne in csv.DictReader(f):
            nom = ligne["nom"].strip()
            if not nom:
                continue
            spectre = (ligne.get("fichier_spectre") or "").strip()
            if spectre:
                lasers[nom] = lambda0(spectre)
            else:
                lasers[nom] = dict(lam0=float(ligne["lambda_nm"]), u=float(ligne["u_lambda_nm"]), fwhm=np.nan,
                                   centroide=np.nan, source="valeur de lasers.csv")
    return lasers
