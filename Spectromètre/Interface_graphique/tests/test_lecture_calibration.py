import sys, os, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from spectro import lecture, calibration, config as C
from spectro.saturation import indicateurs, statut
import synth

rng = np.random.default_rng(3)
W, H = 2028, 1520
modele, p_vrai = synth.vrai_modele(W)
tmp = tempfile.mkdtemp()

print("--- lecture DNG : un laser")
prof, xc = synth.profil_raie(modele, p_vrai, 540.47, W)
dng = os.path.join(tmp, "l1.dng")
synth.ecrire_dng(synth._bayer(prof, H, W, rng), dng)
pr = lecture.profil_image(dng)
print("type", pr["type"], "largeur", pr["largeur_px"], "n_lignes", pr["n_lignes"], "pic", pr["pic"].round(3), "x[:3]", pr["x"][:3])
assert pr["type"] == "dng" and pr["largeur_px"] == W
assert abs(pr["pic"][1] - 0.6) < 0.03, pr["pic"]            # le vert porte le laser
print("statut", statut(indicateurs(pr)))

print("--- point_laser sur DNG, vraie position", round(xc, 2))
pt = calibration.point_laser([dng], 540.47, 0.3, nom="vert")
print("x0 mesure", round(pt["x0"], 2), "u", round(pt["u_x0"], 2))
assert abs(pt["x0"] - xc) < 1.0

print("--- calibration 5 lasers, N=5 images chacun (DNG)")
lasers = [("L1", 532.1, 0.4), ("L2", 540.47, 0.3), ("L3", 556.16, 0.3), ("L4", 574.27, 0.3), ("L5", 600.27, 0.3), ("L6", 650.14, 0.3)]
pts = []
for nom, lam, u in lasers:
    fichiers = []
    for k in range(5):
        prof, xv = synth.profil_raie(modele, p_vrai, lam, W, decalage_px=0.3 * rng.standard_normal())   # jitter mecanique
        f = os.path.join(tmp, f"{nom}_{k}.dng")
        synth.ecrire_dng(synth._bayer(prof, H, W, rng), f)
        fichiers.append(f)
    q = calibration.point_laser(fichiers, lam, u, nom=nom)
    print(f"  {nom} lam {lam} x0 {q['x0']:.2f} vrai {xv:.2f}  u {q['u_x0']:.2f}")
    assert abs(q["x0"] - xv) < 1.2
    pts.append(q)
res = calibration.calibrer(pts)
cal = res["calib"]
print(calibration.tableau_modeles(res["comparaison"]))
print(cal.equation_texte()); print(cal.plage_texte()); print(cal.incertitude_texte())
# lambda predite vs vraie
xt = np.array([300.0, 1000.0, 1700.0])
print("lam predite", cal.lam_de_x(xt).round(2), "vraie", modele.lam_de_x(xt, p_vrai).round(2))
assert np.all(np.abs(cal.lam_de_x(xt) - modele.lam_de_x(xt, p_vrai)) < 1.0)
f = os.path.join(tmp, "cal.json"); cal.sauver(f)
c2 = calibration.CalibrationSpectro.charger(f)
assert np.allclose(c2.lam_de_x(xt), cal.lam_de_x(xt)), (c2.lam_de_x(xt), cal.lam_de_x(xt))
print("sauvegarde/rechargement ok :", c2.nom)
print("OK")
