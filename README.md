# CANAL+ (perso) – extension Kodi non officielle

Extension Kodi pour regarder **son propre abonnement CANAL+** : chaînes en direct, replay et recherche.

> ⚠️ **Projet personnel, non officiel**, sans lien avec le Groupe CANAL+.
> Il n'inclut aucun identifiant et ne contourne aucune protection : la lecture passe par le
> module Widevine officiel, avec votre propre compte. Il peut cesser de fonctionner si CANAL+ modifie son site.

## Fonctions
- **Direct** : les chaînes de votre offre
- **Replay** : rubriques Cinéma, Séries, Sport, Jeunesse, Documentaires…
- **Recherche** de programmes
- Qualité vidéo réglable (Automatique recommandé sur Raspberry Pi)

## Prérequis
- **Kodi 21 en 64 bits** (LibreELEC 12 conseillé sur Raspberry Pi 4/5). Sur OSMC 32 bits, Widevine plante.
- **InputStream Adaptive** (activé) et **InputStream Helper**, depuis le dépôt officiel Kodi.

## Installation
1. Télécharger le zip depuis l'onglet [Releases](../../releases).
2. Kodi › Extensions › *Installer depuis un fichier zip*.
3. Créer son fichier `canalplus.json` et l'importer : voir [README.txt](README.txt).

**Votre `canalplus.json` donne accès à votre compte : ne le partagez jamais, ne le committez jamais.**

## Licence
GPL-3.0
