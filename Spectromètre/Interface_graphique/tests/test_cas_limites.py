import sys, os, tempfile, time, copy
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from spectro import lecture, calibration, config as C
import synth
rng = np.random.default_rng(5)
tmp = tempfile.mkdtemp()
W, H = 2028, 1520
modele, pv = synth.vrai_modele(W, sens=-1)
def pt(nom, lam, u=0.3, n=3, gain=1.0, dx=0.0):
    fs = []
    for k in range(n):
        prof, _ = synth.profil_raie(modele, pv, lam, W, hauteur_pic=0.5 * gain, decalage_px=dx + 0.3 * rng.standard_normal())
        f = os.path.join(tmp, f"{nom}_{lam}_{k}.dng"); synth.ecrire_dng(synth._bayer(prof, H, W, rng), f); fs.append(f)
    return calibration.point_laser(fs, lam, u, nom=nom)
L = [("a", 540.47), ("b", 556.16), ("c", 574.27), ("d", 600.27), ("e", 650.14)]
P = [pt(n, l) for n, l in L]

print("--- 1 laser")
r = calibration.calibrer(P[:1]); print(" ", r["calib"].equation_texte(), "|", r["calib"].incertitude_texte())
print("--- 2 lasers")
r = calibration.calibrer(P[:2]); print(" ", r["calib"].plage_texte(), "|", r["calib"].incertitude_texte(), "|", r["avertissements"])
print("--- 3 lasers")
r = calibration.calibrer(P[:3]); print(" ", r["comparaison"]["choisi"], "|", r["avertissements"])
print("--- derive : le laser b repris 3 px plus loin")
rep = pt("b", 556.16, dx=3.0)
r = calibration.calibrer(P + [rep]); print(" ", [d["message"] for d in r["derives"]]); assert r["derives"][0]["derive"]
print("--- derive : meme position")
r = calibration.calibrer(P + [pt("b", 556.16)]); print(" ", [d["message"] for d in r["derives"]]); assert not r["derives"][0]["derive"]
print("--- laser sature ignore")
sat = pt("sat", 620.0, gain=2.5)
print(" ", sat["avertissements"], sat["sature"])
r = calibration.calibrer(P + [sat]); print(" ", len(r["calib"].points), "lasers utilises;", [a for a in r["avertissements"] if "sat" in a])
assert len(r["calib"].points) == (6 if C.MODE_TOLERANT else 5)
print("--- laser eteint (pas de raie)")
f = os.path.join(tmp, "noir.dng"); synth.ecrire_dng(synth._bayer(np.zeros((W, 3)), H, W, rng), f)
try: calibration.point_laser([f], 600.0, 0.3, nom="eteint"); raise SystemExit("devrait echouer")
except ValueError as e: print("  erreur attendue :", e)
print("--- u(lambda) vide")
p2 = calibration.point_laser([os.path.join(tmp, "a_540.47_0.dng")], 540.47, None, nom="a"); print(" ", p2["avertissements"])
print("--- ROI explicite (lignes 300 a 900) et ROI hors image")
p3 = lecture.profil_image(os.path.join(tmp, "a_540.47_0.dng"), (300, 900)); print("  n_lignes", p3["n_lignes"])
try: lecture.profil_image(os.path.join(tmp, "a_540.47_0.dng"), (300, 302)); raise SystemExit("devrait echouer")
except ValueError as e: print("  erreur attendue :", e)
print("--- plein format 4056 x 3040 : temps de lecture")
W2, H2 = 4056, 3040
m2, pv2 = synth.vrai_modele(W2, sens=-1)
prof, _ = synth.profil_raie(m2, pv2, 600.0, W2, sigma_px=12.0)
f = os.path.join(tmp, "plein.dng"); synth.ecrire_dng(synth._bayer(prof, H2, W2, rng), f, mode=3)
t = time.time(); pr = lecture.profil_image(f); print(f"  {time.time() - t:.2f} s, largeur {pr['largeur_px']}, colonnes {len(pr['x'])}, pic {pr['pic'].round(2)}")
q = calibration.point_laser([f], 600.0, 0.3, nom="plein"); print("  x0", round(q["x0"], 2))
print("OK")
