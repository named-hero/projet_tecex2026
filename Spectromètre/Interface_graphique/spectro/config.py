"""config.py : constantes scientifiques. On modifie ICI, nulle part ailleurs.

Conventions optiques (celles de traitement_M4.py et de la simulation de l'equipe) :
    sin(alpha) + sin(beta) = m * lambda / Lambda
    x(lambda) = x0 + F * tan( beta(lambda) - beta(lambda_c) )      [pixels du capteur]
"""
from pathlib import Path

DOSSIER = Path(__file__).resolve().parent.parent            # dossier de l'interface
DOSSIER_SPECTRES = DOSSIER / "spectres_lasers"              # fichiers .txt du spectrometre de reference
FICHIER_LASERS = DOSSIER / "lasers.csv"                     # lasers connus (nom, spectre de reference)

# ---------------- Optique ----------------
ORDRE = 1
PAS_M = 1e-3 / 600          # m, pas du reseau (600 traits/mm)
LAM_C_NM = 550.0            # nm, origine du modele (x0 = colonne de cette longueur d'onde)
# Angle d'incidence alpha. HYPOTHESE : les 55 deg annonces sont la "separation physique" de simulation_spectrometre_4f
# (|beta - alpha| a 550 nm). Avec sin(a) + sin(b) = 0,33 et a - b = 55 deg : a = 38,2 deg (b = -16,8 deg).
# L'effet d'une erreur de quelques degres est petit (x0 et F l'absorbent presque entierement).
ALPHA_DEG = 38.2
F2_M = 40e-3                # m, focale de la lentille 2
LARGEUR_CAPTEUR_M = 6.287e-3  # m, largeur du capteur (IMX477) : pas de pixel effectif = largeur / nombre de colonnes
SENS_DEFAUT = -1            # utilise seulement avec un seul laser ; avec 2 lasers ou plus le sens est deduit des donnees

# ---------------- Zone utile ----------------
ROI_LIGNES = (0.25, 0.75)   # bande centrale de lignes utilisee par defaut (fraction de la hauteur)

# ---------------- Saturation (intensite LINEAIRE, 0 a 1 de la pleine echelle apres retrait du niveau de noir) ----------------
SEUIL_SAT = 0.90            # au-dessus : colonne consideree saturee (meme seuil que traitement_M4.py)
SEUIL_PIXEL_SAT = 0.999     # un pixel a ce niveau est "au maximum du format"
FRACTION_COLONNE_SAT = 0.05  # une colonne est saturee si plus de 5 % de ses pixels depassent SEUIL_SAT
CIBLE_MAX_BON = 0.85        # au-dessus : voyant orange
CIBLE_MIN = 0.30            # en dessous : signal faible
SEUIL_BAS = 0.02            # intensite minimale de la reference pour qu'un canal soit utilisable en transmission

# ---------------- Incertitudes ----------------
SIG_SYS_PX = 0.5            # px, incertitude systematique sur la position d'une raie (HYPOTHESE)
SIG_REF_NM = 0.3            # nm, incertitude du spectrometre de reference (HYPOTHESE)
U_LAM_DEFAUT_NM = 1.0       # nm, utilisee si l'utilisateur laisse u(lambda) vide (une etiquette de laser est peu fiable)
SIG_DERIVE_PX = 1.0         # px, deplacement du spectre entre l'image sans filtre et l'image avec filtre (HYPOTHESE)
SEUIL_DERIVE_PX = 0.5       # px, ecart du meme laser au-dela duquel on parle de derive
SEUIL_Z = 2.0               # ecart significatif : plus de 2 incertitudes
SEUIL_NOIR_MAX = 0.10       # un noir dont le profil depasse 10 % contient probablement du signal

# ---------------- Traitement ----------------
LISSAGE = 9                 # colonnes de la moyenne glissante avant la recherche des coupures
N_MC = 300                  # tirages Monte Carlo pour l'incertitude sur les coupures

# ---------------- Mode tolerant (images imparfaites) ----------------
# Principe : le calcul d'origine est tente d'abord ; le mode tolerant n'intervient que si l'image est hors des conditions
# prevues (raie saturee, large ou au bord du capteur ; reference faible ; flancs de filtre etales). Sur des images
# conformes, les resultats sont donc identiques a ceux du mode strict.
MODE_TOLERANT = True
FWHM_LARGE_FRAC = 0.03       # raie plus large que 3 % de la largeur de l'image : position par centroide, incertitude elargie
FRAC_FWHM_RAIE_LARGE = 0.25  # incertitude de position d'une raie large = 25 % de sa largeur a mi-hauteur
                             # (HYPOTHESE calee sur la dispersion observee entre captures le 30 novembre : 16 a 25 %)
FLANC_FACTEURS = (6, 12, 24, 48)   # fenetres de validation d'un croisement essayees ensuite (multiples de la fenetre de lissage)
