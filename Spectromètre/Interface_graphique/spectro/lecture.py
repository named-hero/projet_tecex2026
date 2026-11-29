"""lecture.py : fichier image -> profil d'intensite lineaire par canal R, G, B.

Deux types de fichiers :
  - DNG (donnees brutes du capteur, 12 bits, LINEAIRES) : c'est la source de traitement. Le niveau de noir du capteur est
    retire et la valeur est ramenee a la pleine echelle (0 a 1). Pas de demosaicage : chaque couleur est lue sur ses
    propres pixels (blocs 2 x 2), et ramenee a la meme grille de colonnes par interpolation lineaire.
  - JPEG / PNG 8 bits (importes) : la courbe gamma sRGB est inversee pour revenir au lineaire (meme chaine que traitement_M4.py).

Le profil est la moyenne des lignes de la bande utile, colonne par colonne. Les positions x sont en PIXELS DU CAPTEUR
(pour un DNG, un bloc 2 x 2 occupe les colonnes 2j et 2j+1, donc x = 2j + 0,5).
"""
from pathlib import Path

import numpy as np

from . import config as C


def _construire_lut():
    c = np.arange(256) / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4).astype(np.float32)


LUT = _construire_lut()   # code 8 bits sRGB -> intensite lineaire


def rawpy_disponible():
    try:
        import rawpy  # noqa: F401
        return True
    except ImportError:
        return False


def est_dng(source):
    return str(source).lower().endswith(".dng")


def _bande(hauteur, roi_y):
    """Lignes (debut, fin) de la zone utile. roi_y None : bande centrale par defaut."""
    if roi_y is None:
        return int(C.ROI_LIGNES[0] * hauteur), int(C.ROI_LIGNES[1] * hauteur)
    y0 = max(0, int(roi_y[0] or 0))
    y1 = hauteur if not roi_y[1] else min(hauteur, int(roi_y[1]))
    if y1 - y0 < 4:
        raise ValueError("zone utile (ROI y) trop étroite")
    return y0, y1


def _resultat(x, I, S, sat, n_lignes, n_sat, max_pixel, largeur, hauteur, type_, source):
    return dict(x=x, I=I, sigma=S, sat=sat, n_lignes=n_lignes, n_sat=n_sat, max_pixel=max_pixel,
                pic=I.max(axis=0), largeur_px=largeur, hauteur_px=hauteur, type=type_, source=str(source))


# ---------------------------------------------------------------- DNG
def _lire_dng(chemin):
    try:
        import rawpy                              # pip install rawpy
    except ImportError as e:
        raise RuntimeError("rawpy absent : pip install rawpy (lecture des fichiers DNG)") from e
    with rawpy.imread(str(chemin)) as r:
        brut = r.raw_image_visible.copy()         # copie : le tampon appartient a rawpy
        motif = np.array(r.raw_pattern)
        noir = np.array(r.black_level_per_channel, float)
        blanc = float(r.white_level)
        haut, gauche = r.sizes.top_margin, r.sizes.left_margin
    vis = np.array([[motif[(dy + haut) % 2, (dx + gauche) % 2] for dx in range(2)] for dy in range(2)])
    return brut, vis, noir, blanc


def _profil_dng(chemin, roi_y):
    brut, motif, noir, blanc = _lire_dng(chemin)
    H, W = brut.shape
    ya, yb = _bande(H, roi_y)
    canaux = {0: [], 1: [], 2: []}
    for dy in range(2):
        for dx in range(2):
            c = int(motif[dy, dx])                                  # 0 R, 1 G, 2 B, 3 G2
            c3 = {0: 0, 1: 1, 3: 1, 2: 2}[c]
            p = brut[dy::2, dx::2][ya // 2: yb // 2].astype(np.float32)
            p = (p - noir[c]) / (blanc - noir[c])                   # lineaire, 0 a 1 de la pleine echelle
            canaux[c3].append((p, dx, 1.0 / (blanc - noir[c])))
    W2 = W // 2
    x = 2 * np.arange(W2) + 0.5
    I, S = np.empty((W2, 3)), np.empty((W2, 3))
    sat = np.zeros((W2, 3), bool)
    n_sat, max_pixel = np.zeros(3, int), np.zeros(3)
    n_total = 0
    for c in range(3):
        Z = np.concatenate([p for p, _, _ in canaux[c]], axis=0)    # (lignes, colonnes de bloc)
        decalage = float(np.mean([dx for _, dx, _ in canaux[c]]))
        n = Z.shape[0]
        n_total = max(n_total, n)
        i = Z.mean(axis=0)
        s = Z.std(axis=0, ddof=1) / np.sqrt(n)
        s = np.maximum(s, canaux[c][0][2] / np.sqrt(12) / np.sqrt(n))   # plancher : quantification
        xc = 2 * np.arange(W2) + decalage                            # position reelle des pixels de cette couleur
        I[:, c], S[:, c] = np.interp(x, xc, i), np.interp(x, xc, s)
        sat[:, c] = (Z >= C.SEUIL_SAT).mean(axis=0) > C.FRACTION_COLONNE_SAT
        n_sat[c] = int((Z >= C.SEUIL_PIXEL_SAT).sum())
        max_pixel[c] = float(Z.max())
    return _resultat(x, I, S, sat, n_total, n_sat, max_pixel, W, H, "dng", chemin)


# ---------------------------------------------------------------- JPEG / PNG (8 bits)
def _profil_rgb8(source, roi_y):
    if isinstance(source, (str, Path)):
        from PIL import Image
        a = np.asarray(Image.open(source).convert("RGB"))
    else:
        a = np.asarray(source)[:, :, :3]
    if a.dtype != np.uint8:
        raise ValueError("image 8 bits attendue")
    H, W, _ = a.shape
    ya, yb = _bande(H, roi_y)
    n = yb - ya
    s1, s2 = np.zeros((W, 3)), np.zeros((W, 3))
    sat_n = np.zeros((W, 3))
    n_sat, max_pixel = np.zeros(3, int), np.zeros(3)
    for k in range(ya, yb, 256):
        z = LUT[a[k:min(k + 256, yb)]]
        s1 += z.sum(axis=0, dtype=np.float64)
        s2 += np.einsum("ijk,ijk->jk", z, z, dtype=np.float64)
        sat_n += (z >= C.SEUIL_SAT).sum(axis=0)
        n_sat += (z >= C.SEUIL_PIXEL_SAT).sum(axis=(0, 1))
        max_pixel = np.maximum(max_pixel, z.max(axis=(0, 1)))
    I = s1 / n
    S = np.sqrt(np.maximum(s2 / n - I ** 2, 0) * n / (n - 1)) / np.sqrt(n)
    S = np.maximum(S, 1 / 255 / np.sqrt(12) / np.sqrt(n))             # plancher : quantification a 8 bits
    return _resultat(np.arange(W, dtype=float), I, S, sat_n / n > C.FRACTION_COLONNE_SAT, n, n_sat, max_pixel, W, H,
                     "rgb8", source if isinstance(source, (str, Path)) else "tableau")


# ---------------------------------------------------------------- interface commune
def profil_image(source, roi_y=None, noir=None):
    """source : chemin .dng, .jpg, .png ou tableau uint8 (H, W, 3). roi_y : (y0, y1) lignes du capteur ou None (bande centrale).
    noir : profil d'un noir (resultat de cette fonction) soustrait s'il est fourni."""
    p = _profil_dng(source, roi_y) if est_dng(source) else _profil_rgb8(source, roi_y)
    if noir is not None:
        if len(noir["I"]) != len(p["I"]):
            raise ValueError("le noir n'a pas la même taille que l'image")
        p["I"] = p["I"] - noir["I"]
        p["sigma"] = np.sqrt(p["sigma"] ** 2 + noir["sigma"] ** 2)
        p["pic"] = p["I"].max(axis=0)
    return p


def combiner(profils):
    """Moyenne de N profils de la meme scene. L'incertitude est la plus grande entre celle attendue pour des images
    independantes (racine de la somme des carres / N) et la dispersion observee entre images / racine de N."""
    if len(profils) == 1:
        return profils[0]
    N = len(profils)
    I = np.mean([p["I"] for p in profils], axis=0)
    s_ind = np.sqrt(np.sum([p["sigma"] ** 2 for p in profils], axis=0)) / N
    s_ent = np.std([p["I"] for p in profils], axis=0, ddof=1) / np.sqrt(N)
    out = dict(profils[0])
    out.update(I=I, sigma=np.maximum(s_ind, s_ent), sat=np.any([p["sat"] for p in profils], axis=0),
               n_sat=np.max([p["n_sat"] for p in profils], axis=0), max_pixel=np.max([p["max_pixel"] for p in profils], axis=0),
               pic=I.max(axis=0), n_images=N)
    return out


def charger_profil(sources, roi_y=None, noir=None):
    """Une ou plusieurs images de la meme scene -> un profil moyenne. Verifie que toutes ont la meme taille."""
    if isinstance(sources, (str, Path)) or isinstance(sources, np.ndarray):
        sources = [sources]
    profils = [profil_image(s, roi_y, noir) for s in sources]
    if len({p["largeur_px"] for p in profils}) > 1:
        raise ValueError("les images n'ont pas toutes la même largeur")
    return combiner(profils)


def apercu(source, taille=(480, 180)):
    """Image PIL de previsualisation (pour un DNG : blocs 2 x 2 -> R, G, B, avec gamma d'affichage)."""
    from PIL import Image
    if not est_dng(source):
        with Image.open(source) as im:
            im = im.convert("RGB")
            im.thumbnail(taille)
            return im.copy()
    brut, motif, noir, blanc = _lire_dng(source)
    H, W = brut.shape
    H2, W2 = H // 2, W // 2
    rgb = np.zeros((H2, W2, 3), np.float32)
    cnt = np.zeros(3)
    for dy in range(2):
        for dx in range(2):
            c = int(motif[dy, dx])
            c3 = {0: 0, 1: 1, 3: 1, 2: 2}[c]
            p = (brut[dy::2, dx::2][:H2, :W2].astype(np.float32) - noir[c]) / (blanc - noir[c])
            rgb[:, :, c3] += np.clip(p, 0, 1)
            cnt[c3] += 1
    rgb /= cnt
    img = Image.fromarray((255 * rgb ** (1 / 2.2)).astype(np.uint8))
    img.thumbnail(taille)
    return img


def combiner_canaux(I, seuil_relatif=0.2):
    """I (colonnes, 3) -> (somme des canaux qui portent du signal, indices de ces canaux).
    On garde les canaux dont le pic atteint au moins 20 % du pic du plus brillant (meilleur rapport signal/bruit)."""
    pic = I.max(axis=0)
    utiles = np.where(pic >= seuil_relatif * max(pic.max(), 1e-12))[0]
    return I[:, utiles].sum(axis=1), utiles
