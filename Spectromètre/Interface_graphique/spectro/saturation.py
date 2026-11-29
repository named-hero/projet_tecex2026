"""saturation.py : indicateurs de saturation d'un profil (resultat de lecture.profil_image), sans ajustement.

Trois nombres : le maximum du profil par canal (en % de la pleine echelle lineaire), le nombre de pixels au maximum du
format, et le maximum d'un pixel isole. Les seuils sont dans config.py.
"""
import numpy as np

from . import config as C

NOMS_CANAUX = ("R", "G", "B")


def indicateurs(p):
    pic = np.asarray(p["pic"], float)
    return dict(pic_profil=pic, canal=int(np.argmax(pic)), n_sat=np.asarray(p["n_sat"]), max_pixel=np.asarray(p["max_pixel"]),
                colonnes_saturees=int(np.asarray(p["sat"]).any(axis=1).sum()))


def statut(ind):
    """(couleur, texte) selon le canal le plus brillant."""
    c = ind["canal"]
    pic = float(ind["pic_profil"][c])
    nsat = int(ind["n_sat"].sum())
    if nsat > 0:
        return "rouge", f"SATURÉ : {nsat} pixels au maximum. Réduire l'exposition."
    if pic > C.SEUIL_SAT:
        return "rouge", "SATURÉ : le pic du profil dépasse le seuil. Réduire l'exposition."
    if pic > C.CIBLE_MAX_BON:
        return "orange", "Limite : trop proche de la saturation. Réduire un peu l'exposition."
    if pic < C.CIBLE_MIN:
        return "bleu", "Signal faible : augmenter l'exposition."
    return "vert", "OK : dans la plage cible."


def resume_texte(ind):
    c = ind["canal"]
    return (f"Canal le plus brillant : {NOMS_CANAUX[c]}   pic {100 * ind['pic_profil'][c]:.0f} % (cible 30 à 85 %)\n"
            f"Pixels au maximum : R {ind['n_sat'][0]}   G {ind['n_sat'][1]}   B {ind['n_sat'][2]}   "
            f"| max pixel : {100 * ind['max_pixel'].max():.0f} %")
