CANAL+ (perso) – extension Kodi non officielle
==============================================

Chaque personne utilise SON abonnement CANAL+. Aucun identifiant n'est inclus.

Prérequis
---------
- Kodi 21 en 64 bits (LibreELEC 12 recommandé sur Raspberry Pi 4/5).
  Sur OSMC (32 bits), le module Widevine plante : déconseillé.
- Extensions installées depuis le dépôt officiel Kodi :
  InputStream Adaptive (activé) et InputStream Helper.

1. Créer son fichier canalplus.json (sur un ordinateur, une seule fois)
----------------------------------------------------------------------
a. Dans Chrome, se connecter à https://www.canalplus.com avec SON compte.
b. Ouvrir la console : Cmd+Option+J (Mac) ou Ctrl+Maj+J (Windows).
   Si Chrome bloque le collage, taper  allow pasting  puis Entrée.
c. Coller cette ligne puis Entrée :

copy(JSON.stringify(Object.fromEntries(document.cookie.split('; ').map(c=>c.split('=')).filter(([k])=>k==='passId'||k==='deviceId').map(([k,...v])=>[k==='passId'?'pass_id':'device_id',decodeURIComponent(v.join('='))]))))

d. Le contenu est dans le presse-papiers. Le coller dans un fichier texte
   nommé  canalplus.json  (ex. sur une clé USB).
   Il doit ressembler à : {"pass_id":"…","device_id":"…"}

ATTENTION : ce fichier donne accès à votre compte CANAL+. Ne le partagez pas.

2. Installer et connecter
-------------------------
a. Kodi > Extensions > Installer depuis un fichier zip > choisir le zip.
b. Brancher la clé USB contenant canalplus.json.
c. Paramètres de l'extension > Connexion > « Importer mon fichier canalplus.json ».
   Un message confirme le nombre de chaînes disponibles.
d. Ouvrir CANAL+ (perso) : Direct, Rechercher, Replay.
   Au premier lancement, accepter l'installation de Widevine.

Changer de compte : Paramètres > Connexion > « Se déconnecter », puis importer
le canalplus.json de l'autre compte.

Limites
-------
- Le catalogue affiche aussi les programmes hors de votre offre.
- Qualité : « Automatique » recommandé sur Raspberry Pi.
- Extension non officielle : elle peut cesser de fonctionner si CANAL+ change son site.
