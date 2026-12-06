import base64
import json
import sys
from urllib.parse import parse_qsl, urlencode, quote

import xbmcaddon
import xbmcgui
import xbmcplugin

from resources.lib.api import CanalApi, ApiError, UA
from resources.lib.catalog import Catalog

ADDON = xbmcaddon.Addon()
HANDLE = int(sys.argv[1])
BASE = sys.argv[0]
DRM = "com.widevine.alpha"


def url(**kw):
    return f"{BASE}?{urlencode(kw)}"


def catalog(api):
    return Catalog(api.state, api._write_state)


def folder(label, link, image=""):
    li = xbmcgui.ListItem(label)
    if image:
        li.setArt({"thumb": image, "poster": image, "fanart": image})
    xbmcplugin.addDirectoryItem(HANDLE, link, li, True)


def home():
    folder("Direct", url(action="live"))
    folder("Rechercher un programme", url(action="search"))
    try:
        menus = catalog(CanalApi(ADDON)).menus()
        if not menus:
            xbmcgui.Dialog().notification("CANAL+", "Replay : aucune rubrique reçue", xbmcgui.NOTIFICATION_WARNING, 6000)
        for m in menus:
            folder(f"Replay · {m['title']}", url(action="page", u=m["url"]))
    except Exception as e:  # on garde le Direct même si le replay échoue
        import xbmc
        xbmc.log(f"[plugin.video.canalplus] replay menus: {e!r}", xbmc.LOGERROR)
        xbmcgui.Dialog().notification("CANAL+", f"Replay : {type(e).__name__}: {e}"[:120], xbmcgui.NOTIFICATION_ERROR, 8000)
    xbmcplugin.endOfDirectory(HANDLE, cacheToDisc=False)


def live():
    xbmcplugin.setContent(HANDLE, "videos")
    for ch in CanalApi(ADDON).channels():
        li = xbmcgui.ListItem(ch["title"])
        li.setArt({"thumb": ch["logo"], "icon": ch["logo"]})
        li.setProperty("IsPlayable", "true")
        xbmcplugin.addDirectoryItem(HANDLE, url(action="play", epg=ch["epg"]), li, False)
    xbmcplugin.endOfDirectory(HANDLE, cacheToDisc=False)


def listing(entries):
    xbmcplugin.setContent(HANDLE, "videos")
    for e in entries:
        if e["kind"] == "strate":
            folder(e["title"], url(action="strate", u=e["url"], i=e["index"]))
        elif e["kind"] == "folder":
            folder(e["title"], url(action="page", u=e["url"]), e.get("image", ""))
        else:
            li = xbmcgui.ListItem(e["title"])
            if e.get("image"):
                li.setArt({"thumb": e["image"], "fanart": e["image"]})
            li.getVideoInfoTag().setPlot(e.get("plot", ""))
            li.setProperty("IsPlayable", "true")
            xbmcplugin.addDirectoryItem(HANDLE, url(action="vod", id=e["content_id"]), li, False)
    xbmcplugin.endOfDirectory(HANDLE)


def ensure_widevine():
    try:
        import inputstreamhelper
        return inputstreamhelper.Helper("mpd", drm=DRM).check_inputstream()
    except ImportError:
        return True  # InputStream Helper absent : on suppose Widevine déjà installé


def base_item(manifest, mime="application/dash+xml"):
    from resources.lib.mpd import licensed_cap, cap_height
    li = xbmcgui.ListItem(path=manifest)
    li.setMimeType(mime)
    li.setContentLookup(False)
    li.setProperty("inputstream", "inputstream.adaptive")
    li.setProperty("inputstream.adaptive.manifest_headers", f"User-Agent={quote(UA)}")
    li.setProperty("inputstream.adaptive.license_type", DRM)
    # Qualité : 0 = automatique, 1 = 720p max, 2 = 1080p fixe, 3 = demander, 4 = 480p max
    mode = ADDON.getSetting("video_quality") or "0"
    user_cap = {"1": "720p", "2": "1080p", "4": "480p"}.get(mode)
    if mode == "2":
        li.setProperty("inputstream.adaptive.stream_selection_type", "fixed-res")
    elif mode == "3":
        li.setProperty("inputstream.adaptive.stream_selection_type", "ask-quality")
    # Plafond imposé par les clés réellement reçues (sinon l'image se fige, "kNoKey")
    key_cap = licensed_cap(manifest) if "dash" in mime else None
    caps = [c for c in (user_cap, key_cap) if c]
    if key_cap and mode == "0":
        # Plafond déjà bas (~540p, flux léger) : on reste sur la meilleure qualité déchiffrable
        # au lieu de laisser le débit estimé redescendre jusqu'à 234p et ne jamais remonter.
        li.setProperty("inputstream.adaptive.stream_selection_type", "fixed-res")
    if caps:
        cap = min(caps, key=cap_height)
        li.setProperty("inputstream.adaptive.chooser_resolution_max", cap)
        li.setProperty("inputstream.adaptive.chooser_resolution_secure_max", cap)
        import xbmc
        xbmc.log(f"[plugin.video.canalplus] plafond qualité {cap} (réglage={user_cap}, clés={key_cap})", xbmc.LOGINFO)
    return li


def play_live(epg):
    if not ensure_widevine():
        return xbmcplugin.setResolvedUrl(HANDLE, False, xbmcgui.ListItem())
    st = CanalApi(ADDON).stream(epg)
    li = base_item(st["manifest"])
    # Format classique : url|headers|body|réponse (b{SSM} = challenge en base64)
    legacy_body = st["license_body"].replace("{CHA-B64}", "b{SSM}")
    li.setProperty("inputstream.adaptive.license_key", "|".join([
        st["license_url"],
        f"Content-Type=application%2Fjson&User-Agent={quote(UA)}",
        quote(legacy_body, safe=""),
        "JBLicenseInfo",
    ]))
    li.setProperty("inputstream.adaptive.drm", json.dumps({DRM: {"license": {
        "server_url": st["license_url"],
        "req_headers": f"Content-Type=application%2Fjson&User-Agent={quote(UA)}",
        "req_data": base64.b64encode(st["license_body"].encode()).decode(),
        "unwrapper": "json,base64",
        "unwrapper_params": {"path_data": "ServiceResponse/OutData/LicenseInfo"},
    }}}))
    xbmcplugin.setResolvedUrl(HANDLE, True, li)


def play_vod(content_id):
    if not ensure_widevine():
        return xbmcplugin.setResolvedUrl(HANDLE, False, xbmcgui.ListItem())
    st = CanalApi(ADDON).vod_stream(content_id)
    li = base_item(st["manifest"], st.get("mime", "application/dash+xml"))
    li.setProperty("inputstream.adaptive.manifest_headers", "User-Agent=Mozilla%2F5.0")
    headers = "&".join(f"{k}={quote(v, safe='')}" for k, v in st["license_headers"].items())
    # Le challenge part en base64 brut ; la licence revient dans licenseresponse…license[0].data
    li.setProperty("inputstream.adaptive.license_key", "|".join([st["license_url"], headers, "b{SSM}", "JBdata"]))
    xbmcplugin.setResolvedUrl(HANDLE, True, li)


def import_credentials():
    import xbmcvfs
    path = xbmcgui.Dialog().browse(1, "Choisir le fichier canalplus.json", "files", ".json")
    if not path:
        return
    f = xbmcvfs.File(path)
    try:
        data = json.loads(f.read())
    except ValueError:
        return xbmcgui.Dialog().ok("CANAL+", "Ce fichier n'est pas un canalplus.json valide.")
    finally:
        f.close()
    if not data.get("pass_id") or not data.get("device_id"):
        return xbmcgui.Dialog().ok("CANAL+", "Le fichier ne contient pas pass_id et device_id.\n"
                                             "Vérifie que tu étais connecté à canalplus.com en le créant.")
    reset_account()
    ADDON.setSetting("pass_id", data["pass_id"])
    ADDON.setSetting("device_id", data["device_id"])
    try:
        n = len(CanalApi(ADDON).channels())
        xbmcgui.Dialog().ok("CANAL+", f"Compte connecté : {n} chaînes disponibles.")
    except ApiError as e:
        xbmcgui.Dialog().ok("CANAL+", f"Fichier importé, mais la connexion a échoué :\n{e}")


def reset_account():
    """Efface la session mémorisée (passId tournant, jetons, cache)."""
    api = CanalApi(ADDON)
    for k in ("pass_id", "setting_pass_id", "init", "pt"):
        api.state.pop(k, None)
    api._write_state()


def logout():
    if not xbmcgui.Dialog().yesno("CANAL+", "Effacer ton compte CANAL+ de ce Kodi ?"):
        return
    reset_account()
    ADDON.setSetting("pass_id", "")
    ADDON.setSetting("device_id", "")
    xbmcgui.Dialog().notification("CANAL+", "Compte effacé", xbmcgui.NOTIFICATION_INFO, 3000)


def router(p):
    action = p.get("action")
    try:
        if action == "import":
            return import_credentials()
        if action == "logout":
            return logout()
        if action == "live":
            live()
        elif action == "play":
            play_live(p["epg"])
        elif action == "vod":
            play_vod(p["id"])
        elif action == "page":
            listing(catalog(CanalApi(ADDON)).page(p["u"]))
        elif action == "search":
            query = p.get("q") or xbmcgui.Dialog().input("Rechercher sur CANAL+")
            if not query:
                return xbmcplugin.endOfDirectory(HANDLE, succeeded=False)
            results = catalog(CanalApi(ADDON)).search(query)
            if not results:
                xbmcgui.Dialog().notification("CANAL+", f"Aucun résultat pour « {query} »", xbmcgui.NOTIFICATION_INFO, 4000)
            listing(results)
        elif action == "strate":
            listing(catalog(CanalApi(ADDON)).strate(p["u"], p["i"]))
        else:
            home()
    except ApiError as e:
        xbmcgui.Dialog().notification("CANAL+", str(e), xbmcgui.NOTIFICATION_ERROR, 6000)
        if action in ("play", "vod"):
            xbmcplugin.setResolvedUrl(HANDLE, False, xbmcgui.ListItem())


if __name__ == "__main__":
    router(dict(parse_qsl(sys.argv[2][1:])))
