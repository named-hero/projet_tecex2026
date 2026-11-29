"""Parcours complet de l'interface avec les images de images_test/ (importees comme le ferait l'utilisateur)."""
import json, os, sys, tempfile
from pathlib import Path
PROJET = Path(__file__).resolve().parent.parent
os.environ["HOME"] = tempfile.mkdtemp()
sys.path.insert(0, str(PROJET))
import tkinter.messagebox as mb, tkinter.filedialog as fd
BOITES = []
for n in ("showinfo", "showwarning", "showerror"):
    setattr(mb, n, (lambda nom: lambda t, m, **kw: BOITES.append((nom, t, m)))(n))
import interface_spectrometre_v6 as ui
import tkinter as tk
import numpy as np
root = ui.root
def pump(n=4):
    for _ in range(n): root.update(); root.update_idletasks()
IMG = PROJET / "images_test"
def fichiers(fmt, dossier):
    ext = "*.dng" if fmt == "DNG" else "*.jpg"
    return [str(p) for p in sorted((IMG / fmt / dossier).glob(ext))]
def importer_noir_ref_fil(fmt, filtre):
    for nom, dossier in (("noir", "2_mesure/noir"), ("reference", "2_mesure/reference_sans_filtre"), ("filtre", "2_mesure/" + filtre)):
        fd.askopenfilenames = lambda **k: fichiers(fmt, dossier)
        ui.acquire(nom, tk.Label(root), ui.acq_states[nom], importing=True); pump()
def resultat():
    r = ui.state["res"]; return r["bords"], ui.cut_vars
LASERS = ["CPS532 Thorlabs", "532 pile", "555 pile", "571 pile", "593 pile", "650 pointeur", "650 ligne"]

for fmt in ("DNG", "JPEG"):
    print(f"=============== {fmt}")
    ui.state.update(cal=None, res=None, notes=[]); BOITES.clear()
    for r in ui.lasers: r["files"] = []; r["model"].set(""); r["wavelength_var"].set(""); r["uncertainty"].delete(0, "end")
    dossiers = [n.replace(" ", "_") for n in LASERS] + ["532_pile_REPRIS_stable", "532_pile_REPRIS_decale_3px"]
    noms = LASERS + ["532 pile", "532 pile"]
    while len(ui.lasers) < len(dossiers): ui.add_laser()
    for r, d, nom in zip(ui.lasers, dossiers, noms):
        r["model"].set(nom); r["model"].event_generate("<<ComboboxSelected>>"); pump(1)
        fd.askopenfilenames = lambda d=d, **k: fichiers(fmt, "1_lasers/" + d)
        r["load"]()
    ui.run_calibration(); pump()
    c = ui.state["cal"]; assert c is not None, BOITES
    print(" ", c.incertitude_texte(), "|", ui.range_var.get())
    print(ui.models_var.get())
    print("  boites :", [b[2] for b in BOITES])
    assert any("DÉRIVE" in b[2] for b in BOITES), "la derive de 3 px doit etre signalee"
    BOITES.clear()
    vrai = json.load(open(IMG / "verite.json"))["lasers"]
    for nom, v in vrai.items():
        err = float(c.lam_de_x(v["colonne_vraie"]) - v["lambda_nm"]); assert abs(err) < 0.5, (nom, err)
    print("  les 7 lasers sont retrouves a moins de 0,5 nm")
    importer_noir_ref_fil(fmt, "filtre_passe_bande_480_590")
    ui.analysis_params["type"].set("Passe-bande"); ui.calculate(); pump()
    b = ui.state["res"]["bords"]
    print("  passe-bande :", ui.cut_vars["inf"].get(), "|", ui.cut_vars["sup"].get(), "|", ui.cut_vars["largeur"].get())
    assert abs(b["inf"]["lambda_nm"] - 480) < 3 and abs(b["sup"]["lambda_nm"] - 590) < 3
    importer_noir_ref_fil(fmt, "filtre_passe_long_550")
    ui.analysis_params["type"].set("Passe-long"); ui.calculate(); pump()
    print("  passe-long  :", ui.cut_vars["inf"].get(), "|", ui.cut_vars["sup"].get())
    assert abs(ui.state["res"]["bords"]["inf"]["lambda_nm"] - 550) < 3
    ui.analysis_params["type"].set("Inconnu"); ui.calculate(); pump()
    print("  inconnu     :", ui.state["res"]["bords"]["type_detecte"])
    print("  boites :", BOITES); BOITES.clear()

print("=============== voyant")
for dossier, attendu in (("lampe_saturee", "rouge"), ("lampe_limite_orange", "orange"), ("lampe_trop_faible", "bleu"), ("laser_sature", "rouge")):
    fd.askopenfilenames = lambda dossier=dossier, **k: fichiers("DNG", "3_voyant/" + dossier)
    ui.acquire("reference", tk.Label(root), ui.acq_states["reference"], importing=True); pump()
    col = [k for k, v in ui.VOYANT.items() if v == ui.sat_lbl.cget("fg")]
    print(f"  {dossier:22s} -> {col} | {ui.sat_var.get().splitlines()[0]}")
    assert col == [attendu], (dossier, col)
print("=============== calibration_test.json")
fd.askopenfilename = lambda **k: str(IMG / "calibration_test.json")
ui.load_calibration(); pump(); print(" ", ui.cal_state.get())
importer_noir_ref_fil("DNG", "filtre_passe_bande_480_590"); ui.analysis_params["type"].set("Passe-bande"); ui.calculate(); pump()
print(" ", ui.cut_vars["inf"].get(), "|", ui.cut_vars["sup"].get())
print("OK"); root.destroy()
