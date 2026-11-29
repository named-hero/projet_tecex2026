"""synth.py : images synthetiques pour les tests (DNG brut au format Raspberry Pi HQ, et JPEG 8 bits)."""
import os
import numpy as np
from scipy.special import erf

from spectro import config as C
from spectro.modele import ModelePhysique

BLACK, WHITE = 256, 4095


def vrai_modele(largeur, x0=None, facteur_F=1.03, sens=+1):
    m = ModelePhysique(largeur, 2, sens=sens)
    m.F_nominal *= facteur_F
    return m, [largeur * 0.5 if x0 is None else x0, m.F_nominal]


def _bayer(lin_rgb_profile, H, W, rng, bruit=0.002, pattern="BGGR"):
    """lin_rgb_profile (W, 3) linéaire [0,1] -> image brute uint16 (H, W) motif BGGR, niveau de noir 256, 12 bits."""
    img = np.zeros((H, W), np.uint16)
    dyx = {"B": (0, 0), "G1": (0, 1), "G2": (1, 0), "R": (1, 1)}   # BGGR
    col = {"B": 2, "G1": 1, "G2": 1, "R": 0}
    for k, (dy, dx) in dyx.items():
        prof = lin_rgb_profile[dx::2, col[k]]
        h2 = H // 2
        v = prof[None, :] + bruit * rng.standard_normal((h2, len(prof)))
        raw = BLACK + np.clip(v, 0, 1.2) * (WHITE - BLACK)
        img[dy::2, dx::2] = np.clip(np.round(raw), 0, WHITE).astype(np.uint16)
    return img


def ecrire_dng(img, chemin, mode=2):
    from pidng.core import CAM2DNG
    from pidng.camdefs import RaspberryPiHqCamera
    from pidng.defs import CFAPattern
    from pidng.dng import Tag
    cam = RaspberryPiHqCamera(mode, CFAPattern.BGGR)
    cam.tags.set(Tag.ImageLength, img.shape[0]); cam.tags.set(Tag.TileLength, img.shape[0])   # hauteur du tableau
    d = CAM2DNG(cam)
    d.options(path=os.path.dirname(os.path.abspath(chemin)), compress=False)
    d.convert(img, filename=os.path.splitext(os.path.basename(chemin))[0])


def profil_raie(modele, p, lam_nm, W, hauteur_pic=0.6, sigma_px=6.0, couleur=(0.0, 1.0, 0.1), decalage_px=0.0):
    x = np.arange(W) + 0.0       # convention : le pixel d'indice i est en x = i
    xc = float(np.interp(lam_nm, modele.lam_de_x(x, p), x)) if modele.lam_de_x(np.array([0.0, W]), p)[0] < modele.lam_de_x(np.array([0.0, W]), p)[1] \
        else float(np.interp(lam_nm, modele.lam_de_x(x, p)[::-1], x[::-1]))
    xc += decalage_px
    g = hauteur_pic * np.exp(-0.5 * ((x - xc) / sigma_px) ** 2)
    return g[:, None] * np.array(couleur)[None, :], xc


def profil_lampe(modele, p, W, filtre=None, gain=1.0):
    x = np.arange(W) + 0.0
    lam = modele.lam_de_x(x, p)
    lampe = np.clip(0.35 + 0.65 * (lam - 400) / 300, 0.1, None)
    rep = np.stack([np.exp(-0.5 * ((lam - c) / s) ** 2) for c, s in ((600, 40), (545, 38), (460, 30))], axis=1)
    prof = gain * lampe[:, None] * (rep + 0.03)
    k = np.exp(-0.5 * (np.arange(-30, 31) / 8.0) ** 2); k /= k.sum()
    prof = np.stack([np.convolve(prof[:, c], k, "same") for c in range(3)], axis=1)
    if filtre is not None:
        prof = prof * filtre(lam)[:, None]
    return prof


def filtre_bande(b0=480.0, b1=590.0, tmax=0.9, s=3.0):
    return lambda lam: tmax * 0.5 * (erf((lam - b0) / (np.sqrt(2) * s)) - erf((lam - b1) / (np.sqrt(2) * s)))


def encoder_srgb(lin):
    a = np.clip(lin, 0, 1)
    return np.round(255 * np.where(a <= 0.0031308, 12.92 * a, 1.055 * a ** (1 / 2.4) - 0.055)).astype(np.uint8)
