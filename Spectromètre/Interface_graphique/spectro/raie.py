"""raie.py : trouve le centre d'une raie dans un profil 1D (x, y).

Outil generique : il ne sait pas si x est en pixels (camera) ou en nm (spectre de reference).
La MEME methode sert des deux cotes, ce qui est necessaire pour que x0 et lambda0 soient comparables.

Methode : ajustement d'une gaussienne + fond constant dans une fenetre autour du pic.
Le centroide (au-dessus de la mi-hauteur) est calcule aussi ; l'ecart entre les deux methodes donne
une incertitude de methode.
"""
import numpy as np
from scipy.optimize import curve_fit


def _gauss(x, A, c, s, b):
    return A * np.exp(-0.5 * ((x - c) / s) ** 2) + b


def _echec(message):
    return dict(ok=False, message=message, centre=np.nan, u_fit=np.nan, u_methode=np.nan, sigma=np.nan, fwhm=np.nan,
                amplitude=np.nan, fond=np.nan, centroide=np.nan, au_bord=False, fenetre=None)


def trouver_raie(x, y, demi_fenetre_fwhm=3.0, snr_min=5.0):
    """Retourne un dictionnaire : ok, message, centre, u_fit, u_methode, sigma, fwhm, amplitude, fond, centroide, au_bord, fenetre."""
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    ordre = np.argsort(x)
    x, y = x[ordre], y[ordre]
    n = len(x)
    if n < 10:
        return _echec("trop peu de points")
    dx = abs(float(np.median(np.diff(x))))

    ys = np.convolve(y, np.ones(5) / 5, mode="same")           # lissage pour localiser le pic
    fond0 = float(np.median(np.sort(y)[:max(5, n // 5)]))      # fond : mediane des 20 % de valeurs les plus basses
    i0 = int(np.argmax(ys))
    h = float(ys[i0] - fond0)
    if h <= 0:
        return _echec("aucun pic")

    demi = fond0 + h / 2
    g = i0
    while g > 0 and ys[g] > demi:
        g -= 1
    d = i0
    while d < n - 1 and ys[d] > demi:
        d += 1
    fwhm0 = max(float(x[d] - x[g]), 3 * dx)
    demi_fen = max(demi_fenetre_fwhm * fwhm0, 8 * dx)
    masque = np.abs(x - x[i0]) <= demi_fen
    xs, yw = x[masque], y[masque]
    au_bord = bool(x[i0] - demi_fen < x[0] or x[i0] + demi_fen > x[-1])
    if len(xs) < 6:
        return _echec("fenêtre trop étroite")

    p0 = [h, x[i0], fwhm0 / 2.355, fond0]
    bornes = ([0, x[i0] - fwhm0, 0.2 * dx, -np.inf], [np.inf, x[i0] + fwhm0, demi_fen, np.inf])
    try:
        popt, pcov = curve_fit(_gauss, xs, yw, p0=p0, bounds=bornes, maxfev=5000)
    except (RuntimeError, ValueError) as e:
        return _echec(f"ajustement impossible ({e})")
    A, c, s, b = popt
    u_fit = float(np.sqrt(pcov[1, 1])) if np.isfinite(pcov[1, 1]) else np.nan
    residu = yw - _gauss(xs, *popt)
    bruit = float(np.std(residu)) or 1e-12
    snr = A / bruit

    haut = yw - b
    pts = haut > A / 2
    centroide = float(np.sum(xs[pts] * haut[pts]) / np.sum(haut[pts])) if pts.sum() >= 2 else np.nan

    ok = bool(np.isfinite(u_fit) and snr >= snr_min)
    message = "ok" if ok else ("raie trop faible (rapport signal/bruit < %.0f)" % snr_min)
    return dict(ok=ok, message=message, centre=float(c), u_fit=u_fit, u_methode=abs(float(c) - centroide),
                sigma=float(abs(s)), fwhm=float(2.355 * abs(s)), amplitude=float(A), fond=float(b),
                centroide=centroide, au_bord=au_bord, fenetre=(float(xs[0]), float(xs[-1])), params=tuple(map(float, popt)))


def courbe_ajustee(res, x):
    """Courbe gaussienne ajustee, pour la tracer (None si l'ajustement a echoue)."""
    if not res.get("ok") and "params" not in res:
        return None
    return _gauss(np.asarray(x, float), *res["params"])
