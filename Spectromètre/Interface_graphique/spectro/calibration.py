"""calibration.py : de N images de lasers a une calibration lambda(x).

  point_laser()   N images d'un laser -> position x0 et incertitude (type A : s / racine(N), plus un plancher systematique)
  calibrer()      liste de points -> meilleur modele (physique, droite ou parabole), controle de derive
  CalibrationSpectro   la calibration : lambda(x), pente, incertitude, tirage Monte Carlo, texte, sauvegarde et rechargement

Les longueurs d'onde viennent de l'utilisateur (ou de lasers.csv via spectre_ref.py). Ce fichier ne sait rien de l'interface.
"""
import json
from pathlib import Path

import numpy as np

from . import config as C
from . import derive, lecture, modele
from .raie import trouver_raie, trouver_raie_large


# ---------------------------------------------------------------- position d'un laser
def point_laser(sources, lam_nm, u_lam_nm=None, nom="", noir=None, roi_y=None):
    """sources : N chemins (DNG de preference) d'un meme laser. Retourne un dictionnaire (un point de calibration).
    Mode tolerant (config.MODE_TOLERANT) : une raie saturee, large ou au bord du capteur est conservee (position par
    centroide) avec une incertitude elargie ; une raie conforme est traitee exactement comme en mode strict."""
    avert = []
    if u_lam_nm is None or not u_lam_nm > 0:
        u_lam_nm = C.U_LAM_DEFAUT_NM
        avert.append(f"u(λ) absente : {C.U_LAM_DEFAUT_NM:g} nm par défaut (une étiquette de laser est peu fiable).")
    x0s, ufits, fwhms, sature, utiles, largeur = [], [], [], False, None, None
    motifs, sat_larg = [], 0.0
    for k, s in enumerate(sources, 1):
        p = lecture.profil_image(s, roi_y, noir)
        if largeur is not None and p["largeur_px"] != largeur:
            raise ValueError("les images d'un même laser n'ont pas la même largeur")
        largeur = p["largeur_px"]
        sat_img = bool(p["n_sat"].sum() > 0 or p["pic"].max() > C.SEUIL_SAT)
        if sat_img:
            sature = True
            if C.MODE_TOLERANT:
                dx = float(np.median(np.diff(p["x"])))
                sat_larg = max(sat_larg, float(p["sat"].any(axis=1).sum()) * dx)     # largeur cumulee des colonnes saturees (px)
        I, utiles = lecture.combiner_canaux(p["I"])
        r = trouver_raie(p["x"], I)
        propre = bool(r["ok"] and not r["au_bord"])
        if propre and C.MODE_TOLERANT and r["fwhm"] > C.FWHM_LARGE_FRAC * largeur:
            propre = False                                                           # raie large : centroide plutot que gaussienne
        if propre:
            x0s.append(r["centre"]); ufits.append(r["u_fit"]); fwhms.append(r["fwhm"])
        elif C.MODE_TOLERANT:
            rt = trouver_raie_large(p["x"], I)
            if rt["ok"]:
                motif = "au bord du capteur" if (r["au_bord"] or rt["au_bord"]) else "large"
                x0s.append(rt["centre"]); ufits.append(0.0); fwhms.append(rt["fwhm"]); motifs.append(motif)
                avert.append(f"image {k} : raie {motif}, position par centroïde (incertitude élargie).")
            else:
                avert.append(f"image {k} ignorée : {rt['message']}")
        else:
            avert.append(f"image {k} ignorée : " + ("raie au bord du capteur" if r["ok"] else r["message"]))
    if not x0s:
        raise ValueError(f"{nom or 'laser'} : raie introuvable (laser allumé ? dans le champ ? signal assez fort ?)")
    if sature:
        avert.append("raie saturée : la position est biaisée, réduire l'exposition et recommencer."
                     + (" Conservée en mode tolérant, avec une incertitude élargie." if C.MODE_TOLERANT else ""))
    xs = np.array(x0s)
    n = len(xs)
    s_x = float(xs.std(ddof=1)) if n >= 2 else float("nan")
    u_A = s_x / np.sqrt(n) if n >= 2 else float(np.mean(ufits))
    u_x0 = float(np.hypot(u_A, C.SIG_SYS_PX))
    u_forme = u_sat = 0.0
    if C.MODE_TOLERANT:
        if motifs:                       # raie large : 25 % de la largeur, ou la dispersion observee entre images si elle est plus grande
            u_forme = max(C.FRAC_FWHM_RAIE_LARGE * float(np.mean(fwhms)), s_x if n >= 2 else 0.0)
        if sature:
            u_sat = sat_larg / (2 * np.sqrt(3))     # le sommet ecrete est connu a la largeur de la zone saturee pres (loi uniforme)
        u_x0 = float(np.hypot(u_x0, np.hypot(u_forme, u_sat)))
    return dict(nom=nom, lam=float(lam_nm), ulam=float(u_lam_nm), x0=float(xs.mean()), u_x0=u_x0,
                u_A=float(u_A), s=s_x, n=n, n_demandees=len(sources), x0_images=xs.tolist(), largeur_px=int(largeur),
                sature=bool(sature), fwhm_px=float(np.mean(fwhms)), canaux=[int(c) for c in utiles], avertissements=avert,
                elargie=bool(motifs or (C.MODE_TOLERANT and sature)), u_forme=float(u_forme), u_sat=float(u_sat))


# ---------------------------------------------------------------- calibration
class CalibrationSpectro:
    """lambda(x) pour un modele donne. x en pixels du capteur, lambda en nm."""

    def __init__(self, mod, p, cov, largeur_px, points=None, rms_nm=None, rms_loo_nm=None):
        self.modele, self.p, self.cov = mod, np.asarray(p, float), cov
        self.largeur_px, self.points = int(largeur_px), points or []
        self.rms_nm, self.rms_loo_nm = rms_nm, rms_loo_nm
        self.nom = mod.nom

    # --- construction
    @classmethod
    def nominale(cls, largeur_px):
        m = modele.ModelePhysique(largeur_px, 1)
        m.libres, m.n_params = [], 0
        return cls(m, [], None, largeur_px)

    # --- calculs
    def lam_de_x(self, x):
        return self.modele.lam_de_x(np.asarray(x, float), self.p)

    def pente(self, x):
        """dlambda/dx en nm par pixel."""
        x = np.asarray(x, float)
        return self.lam_de_x(x + 0.5) - self.lam_de_x(x - 0.5)

    def incertitude(self, x):
        """Incertitude de lambda(x) due aux parametres ajustes (nm)."""
        x = np.atleast_1d(np.asarray(x, float))
        if self.cov is None or len(self.p) == 0:
            return np.full(len(x), np.nan)
        lam = self.lam_de_x(x)
        grad = np.zeros((len(x), len(self.p)))
        for j in range(len(self.p)):
            q = np.array(self.p); h = 1e-6 * max(1.0, abs(q[j])); q[j] += h
            grad[:, j] = (self.modele.lam_de_x(x, q) - lam) / h
        return np.sqrt(np.maximum(np.einsum("ij,jk,ik->i", grad, self.cov, grad), 0.0))

    def tirer(self, rng):
        """Calibration tiree selon la covariance des parametres (pour le Monte Carlo)."""
        if self.cov is None or len(self.p) == 0:
            return self
        q = rng.multivariate_normal(self.p, self.cov, check_valid="ignore")
        return CalibrationSpectro(self.modele, q, None, self.largeur_px)

    def plage_capteur(self):
        l = self.lam_de_x([0, self.largeur_px])
        return float(min(l)), float(max(l))

    def plage_lasers(self):
        lam = [p["lam"] for p in self.points]
        return (min(lam), max(lam)) if lam else (np.nan, np.nan)

    def incertitude_annoncee(self):
        """Erreur de prediction typique (nm) : validation croisee si possible, sinon le plus grand entre l'ecart quadratique
        aux lasers et l'incertitude propagee des parametres (un ajustement a 1 ou 2 lasers a des residus nuls sans rien prouver)."""
        if self.rms_loo_nm is not None:
            return self.rms_loo_nm
        u = self.incertitude([p["x"] for p in self.points]) if self.points else np.array([np.nan])
        u = float(np.nanmean(u)) if np.isfinite(u).any() else 0.0
        return max(self.rms_nm or 0.0, u)

    # --- textes pour l'interface
    def equation_texte(self):
        if self.nom == "physique":
            x0, F = self.modele._complet(self.p)
            disp = abs(float(self.pente(self.largeur_px / 2))) ** -1
            return (f"x = x0 + F tan[β(λ) − β(550 nm)],  sin α + sin β = λ/Λ  |  x0 = {x0:.1f} px, F = {F:.0f} px, "
                    f"α = {self.modele.alpha_deg:.1f}°, dispersion = {disp:.1f} px/nm")
        c = ", ".join(f"c{k} = {v:.4g}" for k, v in enumerate(self.p))
        return f"λ = Σ ck v^k, v = (x − {self.modele.x_ref:.0f}) / 1000  |  {c}"

    def incertitude_texte(self):
        u = self.incertitude_annoncee()
        if u is None or not np.isfinite(u):
            return "Incertitude : n/d"
        return f"Incertitude : ± {u:.2f} nm" + (" (validation croisée)" if self.rms_loo_nm is not None else " (propagée, sans validation croisée)")

    def plage_texte(self):
        a, b = self.plage_lasers()
        s0, s1 = self.plage_capteur()
        res = f"{self.rms_nm:.2f} nm" if self.rms_nm is not None else "n/d"
        return (f"Plage des lasers : {a:.0f} à {b:.0f} nm | Capteur : {s0:.0f} à {s1:.0f} nm | Résidus (rms) : {res} | Modèle : {self.nom}")

    # --- fichier
    def sauver(self, chemin):
        d = dict(format="spectro_calibration_v1", modele=self.nom, largeur_px=self.largeur_px, parametres=self.p.tolist(),
                 cov=None if self.cov is None else np.asarray(self.cov).tolist(), rms_nm=self.rms_nm, rms_loo_nm=self.rms_loo_nm,
                 points=self.points, pas_m=C.PAS_M, ordre=C.ORDRE, lam_c_nm=C.LAM_C_NM)
        if self.nom == "physique":
            x0, F = self.modele._complet(self.p)
            # memes cles que Calibration.sauver de traitement_M4.py (lisible par ce script)
            d.update(x0=float(x0), F=float(F), alpha_deg=self.modele.alpha_deg, libres=list(self.modele.libres))
        else:
            d.update(degre=self.modele.degre, x_ref=self.modele.x_ref)
        Path(chemin).write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")

    @classmethod
    def charger(cls, chemin):
        d = json.loads(Path(chemin).read_text(encoding="utf-8"))
        cov = None if d.get("cov") is None else np.array(d["cov"], float)
        pts = d.get("points") or []
        if d.get("modele", "physique") == "physique" and "x0" in d:
            libres = d.get("libres", ["x0", "F"])
            m = modele.ModelePhysique(d["largeur_px"] or 4056, 2, alpha_deg=d["alpha_deg"], sens=1 if d["F"] > 0 else -1)
            m.libres, m.n_params = list(libres), len(libres)
            m.F_nominal = float(d["F"]); m.x0_fixe = float(d["x0"])
            p = [d["x0"], d["F"]][:len(libres)]
            pts = [dict(nom="", x=a[0], lam=a[1], ulam=a[2]) if isinstance(a, list) else a for a in pts]
            return cls(m, p, cov, d["largeur_px"] or 4056, pts, d.get("rms_nm"), d.get("rms_loo_nm"))
        m = modele.ModelePolynome(d["degre"], d["x_ref"])
        return cls(m, d["parametres"], cov, d["largeur_px"], pts, d.get("rms_nm"), d.get("rms_loo_nm"))


def _adapter_derive(p):
    return dict(laser=p["nom"], x0_px=p["x0"], u_A_px=p["u_A"], u_x0_px=p["u_x0"])


def calibrer(points):
    """points : liste de dictionnaires de point_laser(). La premiere acquisition de chaque (nom, longueur d'onde) sert a la
    regression ; les suivantes (meme nom, meme longueur d'onde) servent au test de derive.
    Retourne dict(calib, comparaison, derives, avertissements, utilises)."""
    groupes = {}
    for p in points:
        groupes.setdefault((p["nom"], round(p["lam"], 2)), []).append(p)
    utilises, derives, avert = [], [], []
    for g in groupes.values():
        premier = g[0]
        for p in g:
            avert += [f"{p['nom'] or 'laser'} : {a}" for a in p["avertissements"]]
        if premier["sature"] and not C.MODE_TOLERANT:
            avert.append(f"{premier['nom'] or 'laser'} : ignoré (saturation).")
            continue
        if premier["sature"]:
            avert.append(f"{premier['nom'] or 'laser'} : saturé, conservé avec une incertitude de position élargie ({premier['u_x0']:.0f} px).")
        utilises.append(premier)
        for autre in g[1:]:
            if not autre["sature"] or C.MODE_TOLERANT:
                derives.append(derive.controler(_adapter_derive(premier), _adapter_derive(autre)))
    if not utilises:
        raise ValueError("aucun laser utilisable (tous saturés ou introuvables)")
    if len({p["largeur_px"] for p in utilises}) > 1:
        raise ValueError("les lasers n'ont pas tous des images de même largeur")
    x = np.array([p["x0"] for p in utilises]); ux = np.array([p["u_x0"] for p in utilises])
    lam = np.array([p["lam"] for p in utilises]); ulam = np.array([p["ulam"] for p in utilises])
    largeur = utilises[0]["largeur_px"]
    comp = modele.comparer(x, ux, lam, ulam, largeur)
    choisi = next(c for c in comp["candidats"] if c["nom"] == comp["choisi"])
    res = choisi["resultat"]
    pts = [dict(nom=p["nom"], x=p["x0"], ux=p["u_x0"], lam=p["lam"], ulam=p["ulam"], n=p["n"]) for p in utilises]
    calib = CalibrationSpectro(res.modele, res.p, res.cov, largeur, pts, float(np.sqrt(np.mean(res.residus_nm ** 2))),
                               choisi["rms_loo"] if np.isfinite(choisi["rms_loo"]) else None)
    if len(utilises) == 1:
        avert.append("Un seul laser : la dispersion est celle du montage nominal (non mesurée). Prendre au moins 3 lasers.")
    avert += comp["avertissements"] + [d["message"] for d in derives if d["derive"]]
    return dict(calib=calib, comparaison=comp, derives=derives, avertissements=avert, utilises=utilises)


def tableau_modeles(comp):
    """Texte des modeles compares (pour affichage ou export)."""
    L = [f"{'modèle':12s} {'param.':>6s} {'ddl':>4s} {'χ² réd.':>10s} {'erreur VC (nm)':>16s}"]
    for c in comp["candidats"]:
        loo = f"{c['rms_loo']:.3f}" if np.isfinite(c["rms_loo"]) else "impossible"
        chi = f"{c['chi2_red']:.2f}" if np.isfinite(c["chi2_red"]) else "-"
        L.append(f"{c['nom']:12s} {c['n_params']:6d} {c['dof']:4d} {chi:>10s} {loo:>16s}")
    L.append(f"Modèle retenu : {comp['choisi']} ({comp['raison']})")
    return "\n".join(L)
