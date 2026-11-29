"""Test de l'interface complete sous xvfb avec un faux rpicam-still (DNG + JPEG synthetiques)."""
import json, os, sys, tempfile
from pathlib import Path
PROJET = str(Path(__file__).resolve().parent.parent)
tmp = tempfile.mkdtemp()
os.environ.update(FAKE_PROJET=PROJET, FAKE_SCENE=os.path.join(tmp, "scene.json"), FAKE_LOG=os.path.join(tmp, "args.log"),
                  PATH=PROJET + "/tests/fakebin:" + os.environ["PATH"], HOME=tmp)
def scene(**k): json.dump(k, open(os.environ["FAKE_SCENE"], "w"))
sys.path.insert(0, PROJET)
import tkinter.messagebox as mb, tkinter.filedialog as fd
BOITES = []
for n in ("showinfo", "showwarning", "showerror"):
    setattr(mb, n, (lambda nom: lambda t, m, **kw: BOITES.append((nom, t, m)))(n))
import interface_spectrometre_v6 as ui
import numpy as np
root = ui.root

def pump(n=5):
    for _ in range(n): root.update(); root.update_idletasks()

def set_params(**kw):
    for k, v in kw.items(): ui.params[k].set(str(v))

assert ui.SPECTRO_ERREUR is None, ui.SPECTRO_ERREUR
pump()
print("--- reglages avances")
assert not ui.adv_wrap.winfo_ismapped()
ui.toggle_advanced(); pump(); assert ui.adv_wrap.winfo_ismapped(); ui.toggle_advanced(); pump()
d = ui.read_settings(); print({k: d[k] for k in ("timeout_ms", "mode", "denoise", "hflip", "sharpness")})
set_params(brightness=3)
try: ui.read_settings(); raise SystemExit("luminosite 3 devrait etre refusee")
except ValueError as e: print("refuse :", e)
set_params(brightness=0)

print("--- essai : voyant")
scene(type="lampe"); set_params(exposure_us=10000, gain=1, frames=1)
ui.test_capture(); pump()
print(" ", ui.sat_var.get().replace("\n", " | ")); assert ui.profile_state["p"] is not None
vert_ok = ui.sat_lbl.cget("fg") == ui.VOYANT["vert"] or ui.sat_lbl.cget("fg") == ui.VOYANT["orange"]
set_params(exposure_us=30000)
ui.test_capture(); pump()
print(" ", ui.sat_var.get().split("\n")[0]); assert ui.sat_lbl.cget("fg") == ui.VOYANT["rouge"]
log = open(os.environ["FAKE_LOG"]).read().splitlines()[-1]; print("  derniere commande :", log)
assert "--denoise off" in log and "--shutter 30000" in log and "-t 1000" in log

print("--- verrouillage et les trois mesures")
set_params(exposure_us=10000, gain=1, frames=3, mode="2028 x 1520 (bin 2x2)", hflip="Non")
ui.lock_settings(); pump()
log_before = len(open(os.environ["FAKE_LOG"]).read().splitlines())
widgets = {n: __import__("tkinter").Label(root) for n in ("noir", "reference", "filtre")}
for nom, sc in (("noir", dict(type="noir")), ("reference", dict(type="lampe")), ("filtre", dict(type="filtre"))):
    scene(**sc); ui.acquire(nom, widgets[nom], ui.acq_states[nom]); pump()
    print(" ", nom, "->", ui.acq_states[nom].get().replace("\n", " | "))
log = open(os.environ["FAKE_LOG"]).read().splitlines()[log_before:]
assert len(log) == 9 and all("--mode 2028:1520:12" in l for l in log), log[:2]
assert not BOITES, BOITES

print("--- calibration : 5 lasers x 5 images + un laser repete (derive)")
ui.ui_noop = None
set_params(frames=5, exposure_us=10000)
cat = ui.catalog(); print("  catalogue :", list(cat))
ui.unlock_settings()
choix = ["532 pile", "555 pile", "571 pile", "593 pile", "650 pointeur", "532 pile"]
while len(ui.lasers) < len(choix): ui.add_laser()
for r, nom in zip(ui.lasers, choix):
    r["model"].set(nom); r["model"].event_generate("<<ComboboxSelected>>"); pump(2)
    scene(type="laser", lam=cat[nom]["lam0"]); r["capture"](); pump(2)
    print(f"  {nom:13s} lam {r['wavelength_var'].get()} u {r['uncertainty'].get()} | {r['satlbl'].cget('text')}")
ui.run_calibration(); pump()
c = ui.state["cal"]; assert c is not None, BOITES
print(" ", c.equation_texte()); print(" ", ui.range_var.get()); print(ui.models_var.get())
print("  positions :", [r["position"].get() for r in ui.lasers[:3]])
print("  boites :", [(b[0], b[2][:120]) for b in BOITES]); BOITES.clear()
xt = np.array([200., 1000., 1800.])
from spectro.modele import ModelePhysique
import synth
m, pv = synth.vrai_modele(2028, sens=-1)
err = c.lam_de_x(xt) - m.lam_de_x(xt, pv); print("  erreur lambda (nm) :", err.round(2))
assert np.all(np.abs(err) < 1.0)
assert abs(float(c.lam_de_x(1013.5)) - float(m.lam_de_x(1013.5, pv))) < 0.5

print("--- sauvegarde / chargement")
fd.asksaveasfilename = lambda **k: os.path.join(tmp, "cal.json")
ui.save_calibration(); assert os.path.exists(os.path.join(tmp, "cal.json"))
ui.state["cal"] = None
fd.askopenfilename = lambda **k: os.path.join(tmp, "cal.json")
ui.load_calibration(); pump(); assert ui.state["cal"] is not None; print(" ", ui.cal_state.get())

print("--- analyse")
ui.analysis_params["type"].set("Passe-bande")
ui.calculate(); pump()
print(" ", ui.cut_vars["inf"].get(), "|", ui.cut_vars["sup"].get(), "|", ui.cut_vars["largeur"].get())
print(" ", ui.summary.get().replace("\n", "\n  "))
print("  boites :", BOITES)
r = ui.state["res"]; b = r["bords"]
assert abs(b["inf"]["lambda_nm"] - 480) < 3 and abs(b["sup"]["lambda_nm"] - 590) < 3

print("--- export")
fd.asksaveasfilename = lambda **k: os.path.join(tmp, "res.csv")
ui.export_results(); assert os.path.exists(os.path.join(tmp, "res.csv")) and os.path.exists(os.path.join(tmp, "res.json"))
print("  json :", list(json.load(open(os.path.join(tmp, "res.json"))))[:6])

print("--- analyse sans calibration")
ui.state["cal"] = None; ui.calculate(); pump()
print(" ", ui.cut_vars["inf"].get(), "|", ui.cut_vars["largeur"].get())

# capture d'ecran pour verification visuelle
try:
    from PIL import ImageGrab
    for i, nom in enumerate(("01_acquisition", "02_calibration", "03_analyse")):
        ui.notebook.select(i); pump(8)
        if i == 1: ui.state["cal"] = c; ui.draw_calibration(); pump()
        if i == 2: ui.state["cal"] = c; ui.calculate(); pump()
        ImageGrab.grab(xdisplay=os.environ.get("DISPLAY")).save(f"/tmp/ecran_{nom}.png")
except Exception as e: print("capture ecran impossible :", e)
print("OK")
root.destroy()
