"""Modules scientifiques du spectrometre PHS3910 (calibration et traitement), sans interface graphique.

lecture.py        fichier image (DNG brut ou JPEG/PNG) -> profil d'intensite lineaire par canal
saturation.py     indicateurs de saturation et voyant
raie.py           centre d'une raie (ajustement gaussien)
spectre_ref.py    longueur d'onde d'un laser a partir de son spectre de reference
modele.py         ajustement de lambda(x), choix du meilleur modele
derive.py         test de derive (meme laser repris)
calibration.py    de N images de lasers a une calibration lambda(x), sauvegarde et rechargement
traitement.py     transmission du filtre et longueurs d'onde de coupure
"""
