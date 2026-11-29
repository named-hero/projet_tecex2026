"""Genere des images de test "parfaites" (DNG BGGR 12 bits comme la camera HQ, et JPEG 8 bits) dans images_test/.
Montage simule : reseau 600 traits/mm, f2 = 40 mm, mode capteur 2028 colonnes, lambda decroit quand x augmente (SENS = -1).
Images de 304 lignes seulement (la hauteur n'intervient pas dans le calcul : bande centrale)."""
import json, os, shutil, sys
from pathlib import Path
RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE)); sys.path.insert(0, str(RACINE / "tests"))
import numpy as np
from PIL import Image
from spectro import calibration, spectre_ref
import synth

W, H = 2028, 304
SORTIE = RACINE / "images_test"
rng = np.random.default_rng(2026)
modele, pv = synth.vrai_modele(W, sens=-1)
x0v, Fv = pv
y = np.arange(H)
ENVELOPPE = np.clip(1.0 - ((np.abs(y - H / 2) / (H / 2) - 0.7) / 0.3).clip(0, None), 0, 1)   # fente : plat au centre, bords adoucis


def ecrire(dossier, nom, profil_x, jpeg_gain=1.0):
    """profil_x (W, 3) lineaire -> DNG et JPEG (memes valeurs, ENVELOPPE verticale et bruit de lecture)."""
    for fmt in ("DNG", "JPEG"):
        (SORTIE / fmt / dossier).mkdir(parents=True, exist_ok=True)
    lin = profil_x[None, :, :] * ENVELOPPE[:, None, None]                                   # (H, W, 3)
    # DNG : motif BGGR, niveau de noir 256, 12 bits
    img = np.zeros((H, W), np.uint16)
    for (dy, dx), c in (((0, 0), 2), ((0, 1), 1), ((1, 0), 1), ((1, 1), 0)):
        v = lin[dy::2, dx::2, c] + 0.002 * rng.standard_normal((H // 2, W // 2))
        img[dy::2, dx::2] = np.clip(np.round(synth.BLACK + np.clip(v, 0, 1.2) * (synth.WHITE - synth.BLACK)), 0, synth.WHITE).astype(np.uint16)
    synth.ecrire_dng(img, str(SORTIE / "DNG" / dossier / f"{nom}.dng"))
    jp = synth.encoder_srgb(lin + 0.002 * rng.standard_normal(lin.shape))
    Image.fromarray(jp).save(SORTIE / "JPEG" / dossier / f"{nom}.jpg", quality=95)


def serie(dossier, n, fabrique):
    for k in range(1, n + 1):
        ecrire(dossier, f"{k:02d}", fabrique())


if SORTIE.exists(): shutil.rmtree(SORTIE)
catalogue = spectre_ref.lire_lasers()
# longueur d'onde reelle de chaque laser (celle de lasers.csv : mesuree sur le spectre de reference)
LASERS = ["CPS532 Thorlabs", "532 pile", "555 pile", "571 pile", "593 pile", "650 pointeur", "650 ligne"]
verite = {"lasers": {}, "filtres": {}}
for nom in LASERS:
    lam = catalogue[nom]["lam0"]
    dossier = "1_lasers/" + nom.replace(" ", "_")
    serie(dossier, 5, lambda: synth.profil_raie(modele, pv, lam, W, hauteur_pic=0.55, sigma_px=6.0, decalage_px=0.3 * rng.standard_normal())[0])
    verite["lasers"][nom] = dict(lambda_nm=round(lam, 2), colonne_vraie=round(synth.profil_raie(modele, pv, lam, W)[1], 2))
# test de derive : meme laser repris, stable puis decale de 3 px
lam = catalogue["532 pile"]["lam0"]
serie("1_lasers/532_pile_REPRIS_stable", 3, lambda: synth.profil_raie(modele, pv, lam, W, hauteur_pic=0.55, decalage_px=0.3 * rng.standard_normal())[0])
serie("1_lasers/532_pile_REPRIS_decale_3px", 3, lambda: synth.profil_raie(modele, pv, lam, W, hauteur_pic=0.55, decalage_px=3.0 + 0.3 * rng.standard_normal())[0])

# lampe et filtres : memes reglages pour noir, reference et filtre
serie("2_mesure/noir", 3, lambda: np.zeros((W, 3)))
serie("2_mesure/reference_sans_filtre", 3, lambda: synth.profil_lampe(modele, pv, W))
f1 = synth.filtre_bande(480.0, 590.0, tmax=0.90)
serie("2_mesure/filtre_passe_bande_480_590", 3, lambda: synth.profil_lampe(modele, pv, W, filtre=f1))
from scipy.special import erf
f2 = lambda lam: 0.88 * 0.5 * (1 + erf((lam - 550.0) / (np.sqrt(2) * 4.0)))
serie("2_mesure/filtre_passe_long_550", 3, lambda: synth.profil_lampe(modele, pv, W, filtre=f2))
verite["filtres"] = {"filtre_passe_bande_480_590": {"coupure_inferieure_nm": 480.0, "coupure_superieure_nm": 590.0, "largeur_nm": 110.0, "transmission_max": 0.90},
                     "filtre_passe_long_550": {"coupure_nm": 550.0, "transmission_max": 0.88}}

# voyant de saturation
serie("3_voyant/lampe_saturee", 1, lambda: synth.profil_lampe(modele, pv, W, gain=2.4))
serie("3_voyant/lampe_limite_orange", 1, lambda: synth.profil_lampe(modele, pv, W, gain=1.08))
serie("3_voyant/lampe_trop_faible", 1, lambda: synth.profil_lampe(modele, pv, W, gain=0.25))
serie("3_voyant/laser_sature", 1, lambda: synth.profil_raie(modele, pv, catalogue["593 pile"]["lam0"], W, hauteur_pic=1.6)[0])

# calibration de reference deduite de ces images (pour tester « Charger une calibration »)
pts = []
for nom in LASERS:
    fs = sorted((SORTIE / "DNG" / "1_lasers" / nom.replace(" ", "_")).glob("*.dng"))
    pts.append(calibration.point_laser([str(f) for f in fs], catalogue[nom]["lam0"], catalogue[nom]["u"], nom=nom))
res = calibration.calibrer(pts)
res["calib"].sauver(SORTIE / "calibration_test.json")
verite["calibration_attendue"] = dict(modele=res["calib"].nom, incertitude=res["calib"].incertitude_texte(), plage=res["calib"].plage_texte())
json.dump(verite, open(SORTIE / "verite.json", "w", encoding="utf-8"), indent=1, ensure_ascii=False)
print(json.dumps(verite, indent=1, ensure_ascii=False)[:1500])
print("fichiers :", sum(1 for _ in SORTIE.rglob("*") if _.is_file()), " taille (Mo) :", round(sum(f.stat().st_size for f in SORTIE.rglob("*") if f.is_file()) / 1e6, 1))
