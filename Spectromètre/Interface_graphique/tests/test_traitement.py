import sys, os, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from PIL import Image
from spectro import lecture, calibration, traitement, config as C
from spectro.saturation import indicateurs, statut
import synth

rng = np.random.default_rng(11)
W, H = 2028, 1520
modele, p_vrai = synth.vrai_modele(W)
tmp = tempfile.mkdtemp()
flt = synth.filtre_bande(480.0, 590.0)

# calibration (5 lasers x 5 images, DNG)
pts = []
for nom, lam, u in [("L1", 532.1, 0.4), ("L2", 540.47, 0.3), ("L3", 556.16, 0.3), ("L4", 574.27, 0.3), ("L5", 600.27, 0.3), ("L6", 650.14, 0.3)]:
    fs = []
    for k in range(5):
        prof, _ = synth.profil_raie(modele, p_vrai, lam, W, decalage_px=0.3 * rng.standard_normal())
        f = os.path.join(tmp, f"{nom}_{k}.dng"); synth.ecrire_dng(synth._bayer(prof, H, W, rng), f); fs.append(f)
    pts.append(calibration.point_laser(fs, lam, u, nom=nom))
cal = calibration.calibrer(pts)["calib"]

def poser(prof, nom, n=3):
    fs = []
    for k in range(n):
        f = os.path.join(tmp, f"{nom}_{k}.dng"); synth.ecrire_dng(synth._bayer(prof, H, W, rng), f); fs.append(f)
    return fs

print("--- DNG : sans filtre / avec filtre (3 images chacun), noir")
ref = lecture.charger_profil(poser(synth.profil_lampe(modele, p_vrai, W), "ref"))
fil = lecture.charger_profil(poser(synth.profil_lampe(modele, p_vrai, W, filtre=flt), "fil"))
print("pics ref", ref["pic"].round(2), "statut", statut(indicateurs(ref)))
res = traitement.analyser(ref, fil, cal, "Passe-bande", 50.0, n_mc=150)
t = traitement.textes(res)
for k, v in t.items(): print(" ", k, ":", v)
print("avertissements", res["avertissements"])
b = res["bords"]
assert b["inf"] and b["sup"]
print("erreur bord inf", round(b["inf"]["lambda_nm"] - 480, 2), "sup", round(b["sup"]["lambda_nm"] - 590, 2))
assert abs(b["inf"]["lambda_nm"] - 480) < 3 and abs(b["sup"]["lambda_nm"] - 590) < 3
assert b["largeur"] and abs(b["largeur"]["valeur_nm"] - 110) < 4

print("--- passe-long (le bas du filtre seulement)")
res2 = traitement.analyser(ref, fil, cal, "Passe-long", 50.0, n_mc=50)
print(" ", traitement.textes(res2)["inf"], "|", traitement.textes(res2)["sup"])
assert res2["bords"]["inf"] and res2["bords"]["sup"] is None

print("--- saturation : canal sature")
sat = lecture.charger_profil(poser(synth.profil_lampe(modele, p_vrai, W, gain=2.2), "sat", 1))
print(" ", statut(indicateurs(sat)))
assert statut(indicateurs(sat))[0] == "rouge"

print("--- 8 bits JPEG (import)")
jp = []
for k, (prof, nom) in enumerate([(synth.profil_lampe(modele, p_vrai, W), "refj"), (synth.profil_lampe(modele, p_vrai, W, filtre=flt), "filj")]):
    lin = prof[None, :, :] + 0.004 * rng.standard_normal((300, W, 3))
    f = os.path.join(tmp, nom + ".png"); Image.fromarray(synth.encoder_srgb(lin)).save(f); jp.append(f)
r8, f8 = lecture.charger_profil(jp[0]), lecture.charger_profil(jp[1])
print("  type", r8["type"], "largeur", r8["largeur_px"])
res8 = traitement.analyser(r8, f8, cal, "Inconnu", 50.0, n_mc=50)
print(" ", traitement.textes(res8))
assert abs(res8["bords"]["inf"]["lambda_nm"] - 480) < 3

print("--- noir soustrait")
noir = lecture.charger_profil(poser(np.zeros((W, 3)), "noir", 1))
print("  pic noir", noir["pic"].round(4))
ref_n = lecture.charger_profil(poser(synth.profil_lampe(modele, p_vrai, W), "refn", 1), noir=noir)
print("  ok, pic ref", ref_n["pic"].round(2))

print("--- export csv et apercu")
traitement.exporter_csv(res, os.path.join(tmp, "T.csv"))
print(open(os.path.join(tmp, "T.csv")).read()[:160])
im = lecture.apercu(ref["source"] if False else os.path.join(tmp, "ref_0.dng"))
print("  apercu", im.size)
print("OK")
