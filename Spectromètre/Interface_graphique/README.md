# Spectromètre PHS3910 : interface d'acquisition, de calibration et de traitement

Interface Tkinter du spectromètre 4f (réseau blazé 600 traits/mm, f1 = f2 = 40 mm, ordre 1, caméra Raspberry Pi HQ IMX477 sur Raspberry Pi 4). Elle regroupe trois étapes dans une seule fenêtre :

1. **Acquisition** : réglages de la caméra, aperçu, voyant de saturation, trois mesures (noir, sans filtre, avec filtre) enregistrées en JPEG (aperçu) et en DNG (calcul).
2. **Calibration** : position des raies de lasers connus, ajustement de λ(x) avec incertitude, validation croisée, test de dérive.
3. **Analyse** : spectres, transmission T(λ) d'un filtre, longueurs d'onde de coupure et largeur avec incertitudes (Monte Carlo), export CSV et JSON.

Cette interface ne fait que l'affichage. Tout le calcul est dans le dossier `spectro/`, utilisable sans fenêtre.

## Contenu du dossier

    interface_spectrometre_v6.py   interface (version actuelle)
    interface_spectrometre_v5.py   version précédente de l'équipe (conservée)
    interface_spectrometre_INITIALE.py   version de départ (conservée)
    lasers.csv                     lasers connus : nom, spectre de référence, λ, u(λ)
    spectres_lasers/               spectres .txt du spectromètre de référence
    spectro/                       calcul
        config.py                  toutes les constantes (on modifie ici, nulle part ailleurs)
        lecture.py                 lecture des DNG (rawpy) et des JPEG/PNG, profils par canal
        saturation.py              indicateurs de saturation et de signal faible
        raie.py                    position d'une raie (gaussienne + fond) et son incertitude
        spectre_ref.py             λ d'un laser à partir de son spectre de référence
        modele.py                  modèles λ(x) : physique, polynôme de degré 1, polynôme de degré 2
        derive.py                  test de dérive (même laser mesuré deux fois)
        calibration.py             ajustement, validation croisée, sauvegarde JSON
        traitement.py              transmission, coupures, Monte Carlo
    tests/                         tests automatiques et générateur d'images synthétiques
    requirements.txt               numpy, scipy, pillow, rawpy

## Installation (Raspberry Pi)

    sudo apt install python3-tk python3-pil.imagetk python3-numpy python3-scipy
    pip install rawpy --break-system-packages

`rawpy` lit les DNG. S'il est absent, le calcul se fait à partir des JPEG (moins précis) et la barre d'état le signale. Sur un PC (importation d'images seulement) : `pip install -r requirements.txt`.

## Lancement

    cd Spectromètre/Interface_graphique
    python3 interface_spectrometre_v6.py

Les images capturées sont écrites dans `~/spectrometre_mesures/<date_heure>/`. Sans caméra (PC), les boutons « Acquérir » ne fonctionnent pas : utiliser « Importer ».

## Utilisation pas à pas

### Onglet 01 : Acquisition

1. Régler l'exposition (µs), le gain, la balance des blancs (fixe, 1 et 1 par défaut) et le nombre d'images. Les réglages avancés (replié par défaut) donnent le délai avant capture, le mode capteur (auto, 4056 x 3040 ou 2028 x 1520 en binning 2x2), la réduction de bruit, les miroirs, et netteté, contraste, luminosité, saturation (ces quatre derniers n'agissent que sur le JPEG).
2. **Démarrer** ouvre l'aperçu natif de la caméra dans une fenêtre séparée (**Arrêter** le ferme). **Essai (1 image)** prend une image et affiche le voyant et le profil I(x) par canal R, V, B.
3. Lire le voyant de saturation :
   - vert : signal correct ;
   - orange : maximum au-dessus de 85 % de la pleine échelle, risque de saturation ;
   - rouge : saturé (plus de 5 % des pixels d'une colonne au-dessus de 90 %), réduire l'exposition ;
   - bleu : signal faible (maximum sous 30 %), augmenter l'exposition.
4. **Verrouiller** fige les réglages. Les trois mesures doivent avoir les mêmes réglages. **Déverrouiller** les libère (refaire alors les trois mesures).
5. Acquérir les trois cartes, ou importer des images (DNG, JPEG, PNG, TIFF) :
   - **NOIR** : lumière bloquée. Un noir correct reste sous 10 % ; au-dessus, l'interface signale du signal parasite.
   - **SANS FILTRE** : la lampe seule (référence).
   - **AVEC FILTRE** : la lampe à travers le filtre à caractériser.

### Onglet 02 : Calibration

1. **+ Ajouter un laser** (jusqu'à douze). Choisir la source dans la liste (`lasers.csv`) : λ et u(λ) se remplissent. On peut les corriger à la main. Un laser inconnu sans u(λ) reçoit 1 nm.
2. **Capturer** ou **Importer** les images du laser (N images, N = « Nombre d'images »). Le voyant de saturation de chaque laser est affiché.
3. **Lancer la calibration** :
   - la position de chaque raie est mesurée (ajustement gaussienne + fond), avec son incertitude (statistique sur N images et systématique) ;
   - trois modèles sont ajustés (physique, polynôme de degré 1, polynôme de degré 2) par moindres carrés pondérés ;
   - le modèle retenu est le plus simple dont l'erreur de prédiction en validation croisée (un laser retiré à la fois) est à 10 % du meilleur ;
   - la courbe λ(x), les résidus, l'équation et l'incertitude annoncée sont affichés. Les lasers saturés sont ignorés.
4. **Test de dérive** : ajouter de nouveau le même laser (même nom, même λ) après les autres. Un écart de position supérieur à 0,5 px et à 2 incertitudes est signalé.
5. **Sauvegarder la calibration** écrit un JSON lisible par `traitement_M4.py`. **Charger une calibration** le relit. **Exporter les données laser** écrit les entrées (λ, u(λ), fichiers, réglages) en JSON.

Une calibration n'est valable que pour le mode capteur utilisé : le pas de pixel effectif vaut la largeur du capteur (6,287 mm) divisée par le nombre de colonnes de l'image. L'interface refuse une image de largeur différente.

### Onglet 03 : Analyse

1. Vérifier que les cartes NOIR, SANS FILTRE et AVEC FILTRE sont remplies et qu'une calibration est chargée ou calculée. Sans calibration, l'analyse donne les positions en pixels et indique que la calibration est requise.
2. Choisir **Type** (Inconnu, Passe-bande, Passe-long, Passe-court), **Seuil** (% du plateau, 50 par défaut) et **ROI y** (lignes utilisées ; vide ou 0 : bande centrale de 25 à 75 % de la hauteur).
3. **Calculer la transmission** affiche :
   - les spectres I(λ) sans filtre (trait plein) et avec filtre (pointillés) par canal ;
   - T(λ) avec bande d'incertitude (± 1σ), niveau de coupure et coupures (barre horizontale : ± 2σ) ;
   - les coupures et la largeur avec incertitudes, le type détecté, et les avertissements (extrapolation hors de la plage des lasers, canal inutilisable, etc.) ;
   - le résumé des paramètres d'acquisition (réglages de chaque mesure), de calibration (modèle, nombre de lasers, incertitude, plage) et de traitement (lecture, zone utile, noir, type, seuil, lissage, tirages Monte Carlo, dérive supposée).
4. **Exporter les résultats** écrit un CSV (spectre de transmission) et un JSON du même nom (coupures, niveau, plateau, fond, réglages et fichiers utilisés).

## Méthode

**Calibration.** Convention du réseau : sin(α) + sin(β) = mλ/Λ, avec Λ = 1666,67 nm (600 traits/mm) et m = 1. La position sur le capteur est x = x0 + F·tan(β(λ) − β(550 nm)). Les paramètres libres (x0, F, et le sens de dispersion déduit des données) sont ajustés par moindres carrés avec variance effective (incertitude sur x et sur λ). Les polynômes servent de comparaison au modèle physique.

**Lecture des images.** Le DNG est lu en linéaire (BGGR, niveau de noir 256, niveau de blanc 4095), puis chaque bloc 2x2 donne un pixel R, V, B (demi-résolution). Un JPEG ou PNG est ramené au linéaire par l'inverse de la courbe gamma sRGB (moins précis, 8 bits).

**Transmission.** Par canal, T = (I_filtre − I_noir) / (I_référence − I_noir). Les canaux où la référence est trop faible (sous 2 %) sont écartés ; les autres sont combinés par moyenne pondérée par l'inverse de la variance.

**Coupures.** Après lissage (9 colonnes), la coupure est le croisement du niveau Seuil % (50 par défaut) du plateau. Passe-bande : deux coupures et une largeur. Passe-long ou passe-court : une coupure.

**Incertitudes.** Monte Carlo (300 tirages) : bruit sur T, covariance des paramètres de calibration (tirages conjoints, ce qui donne l'incertitude sur la largeur), et déplacement du spectre entre l'image sans filtre et l'image avec filtre (1 px).

## Mode tolérant

L'interface propose un mode tolérant (case à cocher dans l'onglet Calibration, `MODE_TOLERANT` dans `spectro/config.py`, actif par défaut). Il sert quand les images sont hors des conditions prévues (raies saturées, larges ou au bord du capteur, flancs de filtre étalés, lampe faible). Sur des images conformes, le résultat est identique au mode strict (vérifié sur tous les tests). Le mode tolérant n'intervient que lorsqu'une image sort des conditions :

1. **Raie large ou au bord du capteur** : position par centroïde plutôt que par ajustement gaussien. L'incertitude de position ajoute 25 % de la largeur à mi-hauteur (`FRAC_FWHM_RAIE_LARGE`, hypothèse calée sur la dispersion observée entre images) ou la dispersion entre images si elle est plus grande.
2. **Raie saturée** : conservée, avec une incertitude supplémentaire égale à la largeur des colonnes saturées divisée par 2√3 (loi uniforme).
3. **Référence faible** : le seuil d'intensité minimale est ramené à l'échelle du maximum de la référence.
4. **Flancs étalés** : le croisement du seuil est validé sur une fenêtre élargie (`FLANC_FACTEURS`). La largeur de transition de 10 à 90 % est reportée en nm : elle mesure la résolution spectrale réelle du montage.

L'incertitude annoncée est alors plus grande, par construction. Elle est propagée par le Monte Carlo existant (les coupures sont des croisements de T, la calibration n'intervient que pour convertir x en λ).

## Hypothèses à confirmer (`spectro/config.py`)

| Constante | Valeur | Origine |
|---|---|---|
| `ALPHA_DEG` | 38,2 ° | déduit des 55 ° de séparation de la simulation (écart β − α à 550 nm) ; effet faible |
| `SIG_SYS_PX` | 0,5 px | incertitude systématique sur la position d'une raie (estimée) |
| `SIG_REF_NM` | 0,3 nm | incertitude du spectromètre de référence (estimée) |
| `SIG_DERIVE_PX` | 1,0 px | déplacement du spectre entre sans filtre et avec filtre (estimé) |
| `FRAC_FWHM_RAIE_LARGE` | 0,25 | part de la largeur d'une raie large comptée en incertitude de position (mode tolérant, estimé) |

Ces valeurs sont des estimations à justifier ou à remplacer par des mesures.

## Tests

Les tests utilisent des images synthétiques et un faux `rpicam-still` (dossier `tests/fakebin/`). Depuis ce dossier :

    python3 tests/test_lecture_calibration.py   lecture, calibration, sauvegarde et rechargement
    python3 tests/test_traitement.py            transmission, coupures, incertitudes
    python3 tests/test_cas_limites.py           cas limites (saturation, un seul laser, dérive, etc.)
    python3 tests/test_gui.py                   interface complète (demande un écran ou xvfb)

`tests/generer_images_test.py` (demande `pidng`) génère des images DNG et JPEG « parfaites » dans `images_test/` (ignoré par git), puis `tests/test_images_test.py` les passe dans l'interface.

## Limites connues

- L'acquisition DNG et les options ajoutées à `rpicam-still` (`--denoise`, `--mode`, `--hflip`, etc.) sont testées avec un faux `rpicam-still`, pas encore sur le Raspberry Pi réel.
- Le calcul est validé sur images synthétiques (sept lasers retrouvés à 0,05 nm, coupures de test retrouvées dans leur incertitude). Les mesures réelles du 30 novembre (lasers 405 et 532 nm saturés ou larges, lampe faible) sont traitées en mode tolérant, avec une incertitude de ± 10 à 20 nm sur les coupures.
- Les quatre hypothèses du tableau ci-dessus sont à confirmer.
- L'affichage des boutons (Label au lieu de `tk.Button`, pour que les couleurs soient respectées sous macOS) peut varier selon la plateforme.
