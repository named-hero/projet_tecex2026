"""traitement.py : transmission d'un filtre et longueurs d'onde de coupure. Calcul pur (numpy), sans interface.

Port de traitement_M4.py : meme methode (rapport par canal, moyenne ponderee des canaux valides, croisement a mi-hauteur
du plateau, Monte Carlo pour l'incertitude), mais a partir des profils de lecture.py et d'une CalibrationSpectro quelconque.

Entrees : profils (dictionnaires de lecture.charger_profil) de l'image SANS filtre (reference) et AVEC filtre.
"""
import numpy as np

from . import config as C


# ---------------------------------------------------------------- transmission
def transmission(ref, fil):
    """T = I(avec filtre) / I(sans filtre), canal par canal, puis moyenne ponderee (poids 1/sigma^2) des canaux valides.
    Un canal est valide dans une colonne si ni la reference ni l'image avec filtre ne sont saturees et si la reference
    depasse max(SEUIL_BAS, 5 sigma). Colonne sans canal valide : NaN."""
    i0, s0, i1, s1 = ref["I"], ref["sigma"], fil["I"], fil["sigma"]
    seuil_bas = C.SEUIL_BAS
    if C.MODE_TOLERANT and i0.max() < C.CIBLE_MIN:
        # reference faible (pic sous 30 % de la pleine echelle) : le seuil absolu exclurait la moitie du spectre ;
        # il est ramene a l'echelle du signal (inchange si la reference est correcte). Le plancher 5 sigma reste applique.
        seuil_bas = max(C.SEUIL_BAS * float(i0.max()) / C.CIBLE_MIN, 1e-4)
    seuil = np.maximum(seuil_bas, 5 * s0)
    ok = (~ref["sat"]) & (~fil["sat"]) & (i0 > seuil)
    d = np.where(ok, i0, 1.0)
    tc = np.where(ok, i1 / d, 0.0)
    stc = np.where(ok, np.sqrt(s1 ** 2 + (tc * s0) ** 2) / d, 1.0)
    w = np.where(ok, 1.0 / stc ** 2, 0.0)
    sw = w.sum(axis=1)
    bon = sw > 0
    T = np.full(len(sw), np.nan)
    sT = np.full(len(sw), np.nan)
    T[bon] = (w * tc).sum(axis=1)[bon] / sw[bon]
    sT[bon] = 1.0 / np.sqrt(sw[bon])
    return T, sT, ok


def _lisser(T, n):
    """Moyenne glissante qui ignore les NaN (NaN si moins de la moitie de la fenetre est valide)."""
    m = np.isfinite(T).astype(float)
    v = np.where(m > 0, T, 0.0)
    k = np.ones(n)
    num, den = np.convolve(v, k, "same"), np.convolve(m, k, "same")
    return np.where(den >= n / 2, num / np.where(den > 0, den, 1.0), np.nan)


def _fenetre(x):
    """Largeur de lissage en nombre de colonnes du profil (C.LISSAGE est exprime en pixels du capteur)."""
    pas = float(np.median(np.diff(x))) if len(x) > 1 else 1.0
    return max(3, int(round(C.LISSAGE / max(pas, 1e-9))))


def _croisements_f(T, n, fraction=0.5, facteurs=(3,), tolerant=False):
    """Points ou la transmission lissee traverse le niveau (fond + fraction * (plateau - fond)).
    Retourne niveau, plateau (95e centile), fond (5e centile) et la liste (indice fractionnaire, sens, facteur de fenetre).
    Un croisement est garde si T change d'au moins la moitie de l'amplitude sur +-f*n colonnes pour au moins un facteur f
    de la liste (mode strict : f = 3 seulement ; mode tolerant : f plus grands pour les flancs etales).
    L'amplitude minimale est 0,1 (mode strict) ; en mode tolerant elle est ramenee a 10 fois le bruit de T (au plus 0,1),
    car une lampe faible donne un plateau de transmission faible."""
    Ts = _lisser(T, n)
    fin = np.isfinite(Ts)
    if fin.sum() < 10:
        return np.nan, np.nan, np.nan, []
    hi, lo = np.percentile(Ts[fin], 95), np.percentile(Ts[fin], 5)
    amp, niv = hi - lo, lo + fraction * (hi - lo)
    amp_min = 0.1
    if tolerant:
        dif = (T - Ts)[np.isfinite(T) & fin]
        s_hf = 1.4826 * float(np.median(np.abs(dif - np.median(dif)))) if len(dif) > 10 else 0.0
        amp_min = min(0.1, max(0.005, 10 * s_hf))
    if amp < amp_min:
        return niv, hi, lo, []
    d = Ts - niv
    cond = np.isfinite(d[:-1]) & np.isfinite(d[1:]) & (d[:-1] * d[1:] <= 0) & (Ts[:-1] != Ts[1:])
    res = []
    for i in np.where(cond)[0]:
        fpass = None
        for f in facteurs:
            K = f * n
            a, b = Ts[max(0, i - K)], Ts[min(len(Ts) - 1, i + 1 + K)]
            if np.isfinite(a) and np.isfinite(b) and abs(b - a) >= 0.5 * amp:
                fpass = f
                break
        if fpass is None:
            continue
        xc = i + (niv - Ts[i]) / (Ts[i + 1] - Ts[i])
        sens = int(np.sign(Ts[i + 1] - Ts[i]))
        if res and abs(xc - res[-1][0]) < 2 * max(fpass, res[-1][2]) * n and sens == res[-1][1]:
            res[-1] = ((res[-1][0] + xc) / 2, sens, max(fpass, res[-1][2]))      # fusionne les croisements voisins (bruit)
        else:
            res.append((xc, sens, fpass))
    return niv, hi, lo, res


def _croisements(T, n, fraction=0.5, facteur=3):
    """Version d'origine (mode strict) : liste de (indice fractionnaire, sens)."""
    niv, hi, lo, res = _croisements_f(T, n, fraction, (facteur,), False)
    return niv, hi, lo, [(xc, sens) for xc, sens, _ in res]


def _x_de_indice(x, idx):
    return float(np.interp(idx, np.arange(len(x)), x))


# ---------------------------------------------------------------- coupures
def _largeur_flanc(T, n, x, calib, ic, sens, lo, hi):
    """Largeur de la transition 10 % a 90 % de l'amplitude autour d'un croisement : (pixels, nm). Mesure de la resolution
    spectrale effective : un filtre a couches minces a un flanc de quelques nm ; un flanc plus large vient du montage."""
    Ts = _lisser(T, n)
    amp = hi - lo
    if not np.isfinite(amp) or amp <= 0:
        return float("nan"), float("nan")
    i = int(round(ic))
    def chercher(niveau, direction):
        j = i
        while 0 <= j < len(Ts) and abs(j - i) < 60 * n:
            if np.isfinite(Ts[j]) and ((Ts[j] - niveau) * direction * sens >= 0):
                return j
            j += direction
        return None
    # sens = +1 : T monte avec l'indice, donc 10 % est avant (indices plus petits), 90 % apres
    j10 = chercher(lo + 0.1 * amp, -1) if sens > 0 else chercher(lo + 0.1 * amp, +1)
    j90 = chercher(lo + 0.9 * amp, +1) if sens > 0 else chercher(lo + 0.9 * amp, -1)
    if j10 is None or j90 is None:
        return float("nan"), float("nan")
    xa, xb = _x_de_indice(x, j10), _x_de_indice(x, j90)
    return float(abs(xb - xa)), float(abs(calib.lam_de_x(xb) - calib.lam_de_x(xa)))


def coupures(T, sT, x, calib, fraction=0.5, n_mc=C.N_MC, rng=None):
    """Longueurs d'onde de coupure et incertitudes. Monte Carlo : bruit de T, parametres de calibration (covariance),
    deplacement du spectre entre les deux images (SIG_DERIVE_PX). Les tirages sont gardes pour calculer la largeur
    (les erreurs de calibration et de derive sont communes aux deux bords, donc correlees)."""
    rng = np.random.default_rng(2026) if rng is None else rng
    n = _fenetre(x)
    facs = ((3,) + tuple(C.FLANC_FACTEURS)) if C.MODE_TOLERANT else (3,)
    niv, hi, lo, cr = _croisements_f(T, n, fraction, facs, C.MODE_TOLERANT)
    sortie = []
    for ic, sens, facteur in cr:
        xp = _x_de_indice(x, ic)
        lam = float(calib.lam_de_x(xp))
        pente = float(calib.lam_de_x(xp + 1) - calib.lam_de_x(xp - 1))
        c = dict(x_px=xp, indice=ic, lambda_nm=lam, type="montante" if sens * pente > 0 else "descendante",
                 facteur_fenetre=facteur, flancs_etales=bool(facteur != 3))
        c["flanc_10_90_px"], c["flanc_10_90_nm"] = _largeur_flanc(T, n, x, calib, ic, sens, lo, hi)
        sortie.append(c)
    if not sortie:
        return sortie, niv, hi, lo, np.empty((0, 0))
    fin = np.isfinite(T)
    tir = np.full((n_mc, len(sortie)), np.nan)
    for k in range(n_mc):
        Tj = T.copy()
        Tj[fin] = T[fin] + sT[fin] * rng.standard_normal(fin.sum())
        cj = calib.tirer(rng)
        derive = C.SIG_DERIVE_PX * rng.standard_normal()
        _, _, _, crj = _croisements_f(Tj, n, fraction, facs, C.MODE_TOLERANT)
        for j, c in enumerate(sortie):
            proches = [(abs(i - c["indice"]), i) for i, s, _f in crj if abs(i - c["indice"]) < 30 * n]
            if proches:
                tir[k, j] = float(cj.lam_de_x(_x_de_indice(x, min(proches)[1]) + derive))
    for j, c in enumerate(sortie):
        t = tir[np.isfinite(tir[:, j]), j]
        c["sigma_nm"] = float(t.std(ddof=1)) if len(t) > 10 else float("nan")
        c["ic95_nm"] = (float(np.percentile(t, 2.5)), float(np.percentile(t, 97.5))) if len(t) > 10 else (float("nan"),) * 2
    return sortie, niv, hi, lo, tir


# ---------------------------------------------------------------- analyse complete
def _classer(cp, tir, type_filtre):
    """Choisit les bords inferieur et superieur selon le type de filtre. Retourne dict(inf, sup, largeur, type_detecte)."""
    mont = [(j, c) for j, c in enumerate(cp) if c["type"] == "montante"]
    desc = [(j, c) for j, c in enumerate(cp) if c["type"] == "descendante"]
    inf = sup = None
    t = (type_filtre or "Inconnu").lower()
    if t.startswith("passe-bande") or t == "inconnu":
        if mont and desc:
            # premier bord montant, puis dernier bord descendant situe apres lui
            inf = min(mont, key=lambda a: a[1]["lambda_nm"])
            apres = [d for d in desc if d[1]["lambda_nm"] > inf[1]["lambda_nm"]]
            sup = max(apres, key=lambda a: a[1]["lambda_nm"]) if apres else None
        elif mont and t == "inconnu":
            inf = min(mont, key=lambda a: a[1]["lambda_nm"])
        elif desc and t == "inconnu":
            sup = max(desc, key=lambda a: a[1]["lambda_nm"])
        elif t.startswith("passe-bande"):
            inf = min(mont, key=lambda a: a[1]["lambda_nm"]) if mont else None
            sup = max(desc, key=lambda a: a[1]["lambda_nm"]) if desc else None
    elif t.startswith("passe-long"):
        inf = min(mont, key=lambda a: a[1]["lambda_nm"]) if mont else None
    elif t.startswith("passe-court"):
        sup = max(desc, key=lambda a: a[1]["lambda_nm"]) if desc else None
    detecte = ("passe-bande" if inf and sup else "passe-long" if inf else "passe-court" if sup else "aucun")
    largeur = None
    if inf and sup:
        d = tir[:, sup[0]] - tir[:, inf[0]]
        d = d[np.isfinite(d)]
        w = sup[1]["lambda_nm"] - inf[1]["lambda_nm"]
        largeur = dict(valeur_nm=w, sigma_nm=float(d.std(ddof=1)) if len(d) > 10 else float("nan"))
    return dict(inf=inf[1] if inf else None, sup=sup[1] if sup else None, largeur=largeur, type_detecte=detecte)


def analyser(ref, fil, calib, type_filtre="Inconnu", seuil_pct=50.0, n_mc=C.N_MC):
    """ref, fil : profils (lecture.charger_profil) sans et avec filtre. calib : CalibrationSpectro.
    seuil_pct : niveau de coupure en % de l'amplitude entre le fond et le plateau (50 = mi-hauteur)."""
    if len(ref["I"]) != len(fil["I"]):
        raise ValueError("les images sans filtre et avec filtre n'ont pas la même taille")
    x = ref["x"]
    T, sT, ok = transmission(ref, fil)
    lam = calib.lam_de_x(x)
    cp, niv, hi, lo, tir = coupures(T, sT, x, calib, fraction=seuil_pct / 100.0, n_mc=n_mc)
    a, b = calib.plage_lasers()
    for c in cp:
        c["extrapolation"] = bool(np.isfinite(a) and not (a <= c["lambda_nm"] <= b))
    bords = _classer(cp, tir, type_filtre)
    avert = []
    inutilisables = int((~np.isfinite(T)).sum())
    if inutilisables > 0.05 * len(T):
        avert.append(f"{inutilisables} colonnes sur {len(T)} sans canal utilisable (saturation ou signal trop faible).")
    if not cp:
        avert.append("Aucune coupure détectée (amplitude de transmission trop faible ou colonnes inutilisables).")
    if any(c.get("flancs_etales") for c in cp):
        w = [c["flanc_10_90_nm"] for c in cp if np.isfinite(c.get("flanc_10_90_nm", np.nan))]
        avert.append("Flancs étalés (transition de 10 à 90 % sur " + (f"{np.mean(w):.0f} nm" if w else "n/d")
                     + ") : coupures détectées avec une fenêtre de validation élargie (mode tolérant). La résolution spectrale du "
                       "montage limite la précision des coupures.")
    if C.MODE_TOLERANT and ref["I"].max() < C.CIBLE_MIN:
        avert.append(f"Référence faible (maximum {ref['I'].max():.3f} de la pleine échelle) : seuil d'intensité ramené à l'échelle du signal.")
    if any(c["extrapolation"] for c in cp):
        avert.append("Une coupure est hors de la plage des lasers : la calibration y est extrapolée.")
    if calib.nom == "physique" and calib.cov is None:
        avert.append("Calibration nominale (aucun laser) : les longueurs d'onde ne sont pas fiables.")
    return dict(x=x, lam_nm=lam, T=T, sigma_T=sT, ref=ref, fil=fil, valide=ok, niveau=niv, plateau=hi, fond=lo, coupures=cp,
                bords=bords, calib=calib, colonnes_inutilisables=inutilisables, avertissements=avert, seuil_pct=seuil_pct)


def _fmt(c):
    if c is None:
        return "n/d"
    s = c["sigma_nm"]
    return f"{c['lambda_nm']:.1f} ± {s:.1f} nm" if np.isfinite(s) else f"{c['lambda_nm']:.1f} nm"


def textes(res):
    """Chaines pour les trois lignes de l'interface et le resume."""
    b = res["bords"]
    w = b["largeur"]
    largeur = "n/d" if w is None else (f"{w['valeur_nm']:.1f} ± {w['sigma_nm']:.1f} nm" if np.isfinite(w["sigma_nm"]) else f"{w['valeur_nm']:.1f} nm")
    resume = (f"Type détecté : {b['type_detecte']} | plateau {res['plateau']:.2f}, fond {res['fond']:.2f}, "
              f"niveau de coupure {res['niveau']:.2f} ({res['seuil_pct']:.0f} %)")
    return dict(inf=_fmt(b["inf"]), sup=_fmt(b["sup"]), largeur=largeur, resume=resume)


def exporter_csv(res, chemin):
    """Spectre de transmission, une ligne par colonne du capteur."""
    ref, fil = res["ref"], res["fil"]
    ent = ["x_px", "lambda_nm", "T", "sigma_T", "I0_R", "I0_G", "I0_B", "I1_R", "I1_G", "I1_B"]
    M = np.column_stack([res["x"], res["lam_nm"], res["T"], res["sigma_T"], ref["I"], fil["I"]])
    np.savetxt(chemin, M, delimiter=",", header=",".join(ent), comments="", fmt="%.6g")
