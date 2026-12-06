"""Analyse du manifeste DASH : quelle résolution le Pi peut-il vraiment déchiffrer ?

Canal+ protège les qualités vidéo avec des clés (KID) différentes, et la licence
envoyée à un appareil Widevine L3 (Raspberry Pi) ne contient que la clé des
qualités basses. Si inputstream.adaptive monte vers une qualité dont la clé
manque, l'image se fige ("kNoKey") alors que le son continue.

On garde donc le groupe de qualités qui partage la clé de la plus basse
(toujours fournie) et on plafonne la résolution juste au-dessus de ce groupe.
"""
import re
import xml.etree.ElementTree as ET

import requests

# Plafonds acceptés par inputstream.adaptive (chooser_resolution_max)
CAPS = [(480, "480p"), (640, "640p"), (720, "720p"), (1080, "1080p")]


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _kid(el):
    for cp in el:
        if _local(cp.tag) != "ContentProtection":
            continue
        for k, v in cp.attrib.items():
            if _local(k) == "default_KID" and v:
                return v.replace("-", "").lower()
    return None


def video_reps(xml_text):
    """[(hauteur, kid)] pour chaque représentation vidéo."""
    root = ET.fromstring(xml_text)
    out = []
    for aset in root.iter():
        if _local(aset.tag) != "AdaptationSet":
            continue
        kind = (aset.get("contentType") or aset.get("mimeType") or "").lower()
        reps = [r for r in aset if _local(r.tag) == "Representation"]
        if "video" not in kind and not any("video" in (r.get("mimeType") or "") for r in reps):
            continue
        aset_kid = _kid(aset)
        for r in reps:
            h = int(r.get("height") or aset.get("height") or 0)
            if h:
                out.append((h, _kid(r) or aset_kid))
    return out


def safe_cap(reps):
    """Plafond (ex. "640p") évitant les qualités à clé différente, ou None si inutile."""
    if not reps or len({k for _, k in reps}) <= 1:
        return None
    lowest_h, lowest_kid = min(reps)
    group_max = max(h for h, k in reps if k == lowest_kid)
    others_min = min((h for h, k in reps if k != lowest_kid and h > group_max), default=None)
    if others_min is None:
        return None
    for limit, name in CAPS:
        if group_max <= limit < others_min:
            return name
    # Aucun palier ne tombe entre les deux : on prend le plus haut sous la qualité interdite
    fitting = [name for limit, name in CAPS if limit < others_min]
    return fitting[-1] if fitting else "480p"


def licensed_cap(manifest_url, headers=None):
    try:
        r = requests.get(manifest_url, headers=headers or {"User-Agent": "Mozilla/5.0"}, timeout=10)
        return safe_cap(video_reps(r.text))
    except (requests.RequestException, ET.ParseError, ValueError):
        return None


def cap_height(name):
    return int(re.match(r"\d+", name).group()) if name else 10 ** 6
