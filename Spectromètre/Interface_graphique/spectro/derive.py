"""derive.py : test de derive. Le meme laser, repris a la fin de la seance, est-il toujours au meme pixel ?

C'est la seule verification que rien n'a bouge (fente, reseau, camera) entre le premier et le dernier laser.
Si quelque chose a bouge, toute la calibration est biaisee et l'incertitude en 1/sqrt(N) ne le montre pas.

On compare avec les incertitudes de TYPE A seulement (la part systematique est la meme pour les deux prises).
Il y a "derive" si l'ecart est significatif (plus de SEUIL_Z incertitudes) ET plus grand que SEUIL_DERIVE_PX.
"""
import numpy as np

from .config import SEUIL_Z, SEUIL_DERIVE_PX


def controler(premier, autre):
    """premier, autre : lignes du tableau (dict) du meme laser. Retourne un dictionnaire."""
    def u_a(r):
        v = r["u_A_px"]
        return v if np.isfinite(v) else r["u_x0_px"]

    ecart = float(autre["x0_px"] - premier["x0_px"])
    u = float(np.hypot(u_a(premier), u_a(autre)))
    z = abs(ecart) / u if u > 0 else np.inf
    derive = bool(z > SEUIL_Z and abs(ecart) > SEUIL_DERIVE_PX)
    if derive:
        msg = (f"DÉRIVE : {premier['laser']} a bougé de {ecart:+.2f} px ({z:.1f} incertitudes). "
               f"Le montage a probablement bougé : recommencer la calibration.")
    elif z > SEUIL_Z:
        msg = f"{premier['laser']} : écart de {ecart:+.2f} px, significatif mais inférieur à {SEUIL_DERIVE_PX} px, sans conséquence."
    else:
        msg = f"{premier['laser']} : stable (écart {ecart:+.2f} px, {z:.1f} incertitudes)."
    return dict(laser=premier["laser"], ecart_px=ecart, z=float(z), derive=derive, message=msg)
