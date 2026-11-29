"""modele.py : ajustement de lambda(x) et choix du meilleur modele. Calcul pur (numpy + scipy).

Trois modeles candidats, meme interface :
  - "physique"   : lambda(x) deduit de l'equation du reseau, parametres x0 et F, angle alpha fixe (config.ALPHA_DEG).
                   Meme modele que traitement_M4.py : x = x0 + F * tan(beta(lambda) - beta(lambda_c)).
  - "polynome 1" : droite lambda = c0 + c1 * v, avec v = (x - x_ref) / 1000.
  - "polynome 2" : parabole.

Ajustement par moindres carres ponderes. Chaque point a une incertitude sur x ET sur lambda ; on les combine en une
incertitude equivalente sur lambda : sig_eff^2 = u_lambda^2 + (dlambda/dx * u_x)^2 (iteree 3 fois).

Choix du modele : validation croisee "leave-one-out" (on retire chaque laser a tour de role, on ajuste avec les autres,
on predit celui qui manque). Le modele retenu est le plus simple dont l'erreur de prediction est dans les 10 % du meilleur.
"""
import numpy as np
from scipy.optimize import least_squares

from .config import ORDRE, PAS_M, LAM_C_NM, ALPHA_DEG, F2_M, LARGEUR_CAPTEUR_M, SENS_DEFAUT

LAMBDA_NM = PAS_M * 1e9   # pas du reseau en nm


def _beta_rad(lam_nm, alpha_rad):
    return np.arcsin(ORDRE * np.asarray(lam_nm, float) / LAMBDA_NM - np.sin(alpha_rad))


class ModelePhysique:
    nom = "physique"

    def __init__(self, largeur_px, n_points=2, alpha_deg=ALPHA_DEG, sens=SENS_DEFAUT):
        self.largeur_px = largeur_px
        self.alpha_deg = alpha_deg
        self.alpha = np.deg2rad(alpha_deg)
        self.F_nominal = sens * F2_M / (LARGEUR_CAPTEUR_M / largeur_px)
        self.x0_fixe = largeur_px / 2                              # utilise seulement si x0 n'est pas ajuste (calibration nominale)
        self.libres = ["x0"] if n_points < 2 else ["x0", "F"]     # avec un seul laser on ne peut ajuster que x0
        self.n_params = len(self.libres)
        self.beta_c = float(_beta_rad(LAM_C_NM, self.alpha))

    def _complet(self, p):
        d = {"F": self.F_nominal, "x0": self.x0_fixe}
        d.update(dict(zip(self.libres, p)))
        return d["x0"], d["F"]

    def p_initial(self, x, lam):
        F = self.F_nominal
        x0 = float(np.mean(np.asarray(x) - F * np.tan(_beta_rad(lam, self.alpha) - self.beta_c)))
        return [x0, F][:self.n_params]

    def lam_de_x(self, x, p):
        x0, F = self._complet(p)
        beta = self.beta_c + np.arctan((np.asarray(x, float) - x0) / F)
        return LAMBDA_NM / ORDRE * (np.sin(self.alpha) + np.sin(beta))


class ModelePolynome:
    def __init__(self, degre, x_ref):
        self.degre = degre
        self.x_ref = float(x_ref)
        self.n_params = degre + 1
        self.nom = f"polynome {degre}"

    def p_initial(self, x, lam):
        return list(np.polyfit((np.asarray(x) - self.x_ref) / 1000.0, lam, self.degre)[::-1])

    def lam_de_x(self, x, p):
        v = (np.asarray(x, float) - self.x_ref) / 1000.0
        return sum(c * v ** k for k, c in enumerate(p))


class Resultat:
    """Resultat d'un ajustement : parametres, covariance, residus, et prediction avec incertitude."""

    def __init__(self, modele, p, cov, chi2, dof, residus_nm, sig_eff):
        self.modele, self.p, self.cov = modele, np.asarray(p, float), cov
        self.chi2, self.dof = chi2, dof
        self.chi2_red = chi2 / dof if dof > 0 else np.nan
        self.residus_nm = residus_nm
        self.sig_eff = sig_eff

    def pente(self, x):
        """dlambda/dx en nm par pixel."""
        x = np.atleast_1d(np.asarray(x, float))
        return self.modele.lam_de_x(x + 0.5, self.p) - self.modele.lam_de_x(x - 0.5, self.p)

    def predire(self, x):
        """(lambda en nm, incertitude due aux parametres en nm) a la position x."""
        x = np.atleast_1d(np.asarray(x, float))
        lam = self.modele.lam_de_x(x, self.p)
        grad = np.zeros((len(x), len(self.p)))
        for j in range(len(self.p)):
            dp = np.array(self.p)
            h = 1e-6 * max(1.0, abs(dp[j]))
            dp[j] += h
            grad[:, j] = (self.modele.lam_de_x(x, dp) - lam) / h
        u = np.sqrt(np.maximum(np.einsum("ij,jk,ik->i", grad, self.cov, grad), 0.0))
        return lam, u


def ajuster(modele, x, ux, lam, ulam, n_iter=3):
    """Moindres carres ponderes de lambda(x). x, ux en pixels ; lam, ulam en nm."""
    x, ux, lam, ulam = (np.asarray(a, float) for a in (x, ux, lam, ulam))
    if len(x) < modele.n_params:
        raise ValueError("pas assez de points pour ce modèle")
    p = np.asarray(modele.p_initial(x, lam), float)
    sig = ulam.copy()
    sol = None
    for _ in range(n_iter):
        pente = np.abs(modele.lam_de_x(x + 0.5, p) - modele.lam_de_x(x - 0.5, p))
        sig = np.sqrt(ulam ** 2 + (pente * ux) ** 2)
        sol = least_squares(lambda q: (modele.lam_de_x(x, q) - lam) / sig, p, x_scale="jac")
        p = sol.x
    J = sol.jac
    cov = np.linalg.pinv(J.T @ J)
    chi2 = float(np.sum(sol.fun ** 2))
    dof = len(x) - len(p)
    if dof > 0:
        cov = cov * max(1.0, chi2 / dof)    # incertitudes agrandies si le modele ne colle pas aux points
    return Resultat(modele, p, cov, chi2, dof, modele.lam_de_x(x, p) - lam, sig)


def _fabriques(largeur_px, x_ref, sens):
    return [("physique", lambda xs: ModelePhysique(largeur_px, len(xs), sens=sens)),
            ("polynome 1", lambda xs: ModelePolynome(1, x_ref)),
            ("polynome 2", lambda xs: ModelePolynome(2, x_ref))]


def leave_one_out(fabrique, x, ux, lam, ulam):
    """Erreurs de prediction (nm) en retirant chaque point a tour de role. Retourne (erreurs, incertitudes)."""
    n = len(x)
    erreurs, sigmas = [], []
    for i in range(n):
        reste = np.arange(n) != i
        m = fabrique(x[reste])
        res = ajuster(m, x[reste], ux[reste], lam[reste], ulam[reste])
        lam_p, u_p = res.predire(x[i])
        pente = abs(res.pente(x[i])[0])
        erreurs.append(float(lam_p[0] - lam[i]))
        sigmas.append(float(np.sqrt(u_p[0] ** 2 + ulam[i] ** 2 + (pente * ux[i]) ** 2)))
    return np.array(erreurs), np.array(sigmas)


def comparer(x, ux, lam, ulam, largeur_px):
    """Ajuste les trois modeles et choisit le meilleur. Retourne un dictionnaire :
       candidats : liste de dict(nom, n_params, dof, chi2_red, rms_loo, z_max, resultat)
       choisi : nom du modele retenu ; raison : phrase ; avertissements : liste."""
    x, ux, lam, ulam = (np.asarray(a, float) for a in (x, ux, lam, ulam))
    n = len(x)
    cands, avert = [], []
    # sens de dispersion deduit des donnees (x croit avec lambda : F > 0) ; avec un seul laser, valeur par defaut
    sens = int(np.sign(np.polyfit(lam, x, 1)[0])) or SENS_DEFAUT if n >= 2 else SENS_DEFAUT
    for nom, fab in _fabriques(largeur_px, np.mean(x), sens):
        m = fab(x)
        if n < m.n_params:
            continue
        res = ajuster(m, x, ux, lam, ulam)
        rms = zmax = np.nan
        if n - 1 >= m.n_params:
            err, sg = leave_one_out(fab, x, ux, lam, ulam)
            rms = float(np.sqrt(np.mean(err ** 2)))
            zmax = float(np.max(np.abs(err) / sg))
        cands.append(dict(nom=nom, n_params=m.n_params, dof=res.dof, chi2_red=res.chi2_red, rms_loo=rms, z_max=zmax,
                          resultat=res))
    if not cands:
        raise ValueError("aucun modèle ajustable")

    avec_loo = [c for c in cands if np.isfinite(c["rms_loo"])]
    if avec_loo:
        meilleur = min(c["rms_loo"] for c in avec_loo)
        choisi = next(c for c in avec_loo if c["rms_loo"] <= 1.1 * meilleur)   # ordre : physique, poly 1, poly 2
        raison = (f"erreur de prédiction (validation croisée) la plus faible à 10 % près, modèle le plus simple retenu : "
                  f"{choisi['rms_loo']:.2f} nm")
    else:
        choisi = cands[0]
        raison = "trop peu de lasers pour une validation croisée (il en faut au moins 3) : modèle physique par défaut"
        avert.append("Aucune validation possible : prendre au moins 3 lasers, idéalement 5 ou plus.")
    if np.isfinite(choisi["chi2_red"]) and choisi["chi2_red"] > 3:
        avert.append(f"χ² réduit élevé ({choisi['chi2_red']:.1f}) : incertitudes sous-estimées ou une raie mal mesurée.")
    return dict(candidats=cands, choisi=choisi["nom"], raison=raison, avertissements=avert)
