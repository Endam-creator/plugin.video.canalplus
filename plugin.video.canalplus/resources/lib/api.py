"""Client CANAL+ (direct uniquement).

Flux relevé sur canalplus.com (nov. 2026) :
  1. pass-api createToken  : passId (cookie, longue durée) -> passToken (+ nouveau passId)
  2. ltv InitLiveTV        : passToken -> LiveToken, RMUToken, liste des chaînes
  3. routemeup WSXUrl      : RMUToken -> URL du manifeste DASH
  4. ltv GetLicence        : challenge Widevine enveloppé en JSON
"""
import json
import re
import os
import time
import uuid
import secrets

import requests
import xbmcvfs

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/130.0 Safari/537.36")

PASS_URL = "https://pass-api-v2.canal-plus.com/provider/services/cpfra-fr/public/createToken"
PORTAIL_ID = "vbdTj7eb6aM."
LTV = "https://ltv.services.canalplustech.pro/api/V4/zones/cpfra/devices/{dev}/apps/1/"
INIT_URL = LTV.format(dev=3) + "jobs/InitLiveTV"
LICENSE_URL = LTV.format(dev=31) + "providers/Widevine/jobs/GetLicence"

INIT_TTL = 240  # le site recache InitLiveTV ~5 min


class ApiError(Exception):
    pass


class CanalApi:
    def __init__(self, addon):
        self.addon = addon
        profile = xbmcvfs.translatePath(addon.getAddonInfo("profile"))
        xbmcvfs.mkdirs(profile)
        self.state_file = os.path.join(profile, "state.json")
        self.state = self._read_state()
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": UA, "Origin": "https://www.canalplus.com",
                               "Referer": "https://www.canalplus.com/"})

    # --- état persistant ------------------------------------------------
    def _read_state(self):
        try:
            with open(self.state_file) as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def _write_state(self):
        with open(self.state_file, "w") as f:
            json.dump(self.state, f)

    def _device_keys(self):
        if "user_key" not in self.state:
            self.state["user_key"] = str(uuid.uuid4())
            self.state["device_key"] = f"{int(time.time() * 1000)}-{secrets.token_hex(6)}"
            self._write_state()
        return self.state["user_key"], self.state["device_key"]

    # --- 1. passToken ---------------------------------------------------
    def _pass_token(self):
        # import facile par SSH : ~/canalplus.json = {"pass_id": "...", "device_id": "..."}
        cfg = os.path.expanduser("~/canalplus.json")
        if os.path.exists(cfg):
            with open(cfg) as f:
                c = json.load(f)
            self.addon.setSetting("pass_id", c.get("pass_id", ""))
            self.addon.setSetting("device_id", c.get("device_id", ""))
            for k in ("pass_id", "setting_pass_id", "init", "pt"):  # nouveau compte : on repart de zéro
                self.state.pop(k, None)
            os.remove(cfg)
        setting_pass_id = self.addon.getSetting("pass_id").strip()
        # si l'utilisateur a recollé un nouveau passId, il prime sur celui mémorisé
        if setting_pass_id and setting_pass_id != self.state.get("setting_pass_id"):
            self.state.update(pass_id=setting_pass_id, setting_pass_id=setting_pass_id)
        pass_id = self.state.get("pass_id")
        device_id = self.addon.getSetting("device_id").strip()
        if not pass_id or not device_id:
            raise ApiError("Aucun compte : Paramètres > Connexion > Importer mon fichier canalplus.json")

        r = self.s.post(PASS_URL, timeout=15, data={
            "portailId": PORTAIL_ID, "media": "web", "vect": "INTERNET",
            "passIdType": "pass", "passId": pass_id, "deviceId": device_id,
        })
        resp = r.json().get("response", {})
        if resp.get("errorCode") != 0 or not resp.get("passToken"):
            raise ApiError(f"Connexion refusée ({resp.get('errorCode')}) : recopie le passId")
        if resp.get("passId"):  # le passId tourne à chaque appel
            self.state["pass_id"] = resp["passId"]
            self._write_state()
        return resp["passToken"]

    # --- 2. InitLiveTV --------------------------------------------------
    def _init_live(self, force=False):
        cached = self.state.get("init")
        if cached and not force and cached["at"] + INIT_TTL > time.time():
            return cached["data"]
        user_key, device_key = self._device_keys()
        body = {"ServiceRequest": {"InData": {
            "UseRmuTokenPlaceHolder": True,
            "PassData": {"Id": 0, "Token": self._pass_token()},
            "UserKeyId": user_key, "DeviceKeyId": device_key,
            "PDSData": {"GroupTypes": "1"},
            "DeviceSpecificities": {"BpkCompatibility": True},
            "StreamKeyId": True,
        }}}
        sr = self.s.post(INIT_URL, json=body, timeout=15).json().get("ServiceResponse", {})
        out = sr.get("OutData")
        if not out:
            raise ApiError(f"InitLiveTV en erreur (statut {sr.get('Status')})")
        data = {
            "live_token": out["LiveToken"],
            "rmu_token": out["RMUToken"],
            "channels": [
                {"epg": c["EpgId"], "title": c["Name"], "wsx": c["WSXUrl"],
                 "logo": c.get("LogoUrl", "").replace("{resolutionXY}", "640x480"),
                 "zap": int(c.get("NumZap") or 9999)}
                for g in out["PDS"]["ChannelsGroups"]["ChannelsGroup"]
                for c in g["Channels"]
                if c.get("StreamType") == "DASH" and c.get("AccessRights", {}).get("NoAccess") != "true"
            ],
        }
        data["channels"].sort(key=lambda c: c["zap"])
        self.state["init"] = {"at": time.time(), "data": data}
        self._write_state()
        return data

    # --- Replay (VOD) ---------------------------------------------------
    HAPI = "https://secure-gen-hapi.canal-plus.com"
    VOD_DRM_PREF = ["DRM_MKPC_WIDEVINE_DASH"]
    VOD_QUALITY_PREF = ["HD", "UHD", "SD"]  # Widevine L3 sur Pi : HD en priorité

    def _cached_pass_token(self):
        pt = self.state.get("pt")
        if pt and pt["at"] + 600 > time.time():
            return pt["token"]
        token = self._pass_token()
        self.state["pt"] = {"at": time.time(), "token": token}
        self._write_state()
        return token

    VOD_UA = "Mozilla/5.0"  # même raison que pour le catalogue

    def _vod(self, method, url, **kw):
        kw.setdefault("timeout", 15)
        kw["headers"] = {**kw.get("headers", {}), "User-Agent": self.VOD_UA}
        r = requests.request(method, url, **kw)
        if "Unexpected Request" in r.text[:200]:
            raise ApiError("CANAL+ a bloqué la requête (anti-bot)")
        return r

    def hapi_headers(self):
        _, device_key = self._device_keys()
        return {
            "Accept": "application/json", "XX-DOMAIN": "cpfra", "XX-OZ": "cpfra", "XX-OL": "fr",
            "XX-SERVICE": "mycanal", "XX-OPERATOR": "pc", "XX-API-VERSION": "3.0",
            "XX-DISTMODES": "catchup,live,svod,tvod,posttvod,replay", "XX-Profile-Id": "0",
            "XX-DEVICE": f"pc {device_key}",
            "Authorization": f'PASS Token="{self._cached_pass_token()}"',
        }

    def vod_stream(self, content_id):
        h = self.hapi_headers()
        r = self._vod("GET", f"{self.HAPI}/conso/playset/unit/{content_id}", headers=h)
        if r.status_code == 401:  # jeton expiré : on en refait un
            self.state.pop("pt", None)
            h = self.hapi_headers()
            r = self._vod("GET", f"{self.HAPI}/conso/playset/unit/{content_id}", headers=h)
        available = r.json().get("available") or []
        choice = None
        # Format du site (MKPC) uniquement : le "Widevine standard" de Canal+ est du
        # Smooth Streaming PlayReady qui fait planter le module Widevine du Pi.
        for drm in self.VOD_DRM_PREF:
            for q in self.VOD_QUALITY_PREF:
                choice = next((a for a in available if a.get("drmType") == drm and a.get("quality") == q), None)
                if choice:
                    break
            if choice:
                break
        if not choice:
            raise ApiError("Programme non disponible dans ton offre (ou sans Widevine)")
        view = self._vod("PUT", f"{self.HAPI}/conso/view?include=medias", headers={**h, "Content-Type": "application/json"},
                         json={**choice, "contentType": choice.get("distMode", "catchup")}).json()
        medias = view.get("medias") or []
        if not medias:
            raise ApiError("Lecture refusée par CANAL+")
        media = medias[0]
        video = next((f for f in media.get("files", []) if f.get("type") == "video"), None)
        if not video:
            raise ApiError("Pas de flux vidéo pour ce programme")
        if video.get("routemeup"):
            rm = self._vod("GET", video["routemeup"]).json()
            manifest = (rm.get("primary") or {}).get("src")
        else:
            manifest = video.get("distribURL")
        lic_path = media.get("@licence") or view.get("@licence")
        sep = "&" if "?" in lic_path else "?"
        mkpl = "true" if "MKPC" in choice.get("drmType", "") else "false"
        license_url = f"{self.HAPI}{lic_path}{sep}drmConfig=mkpl::{mkpl}%7Cpersistent::false"
        import xbmc
        xbmc.log(f"[plugin.video.canalplus] replay {content_id} : {choice.get('drmType')} {choice.get('quality')} (mkpl={mkpl})", xbmc.LOGINFO)
        # Le format "Widevine standard" renvoie du Smooth Streaming (.ism) et non du DASH
        mime = "application/dash+xml"
        if re.search(r"\.ism(/|$|\?)", manifest, re.I):
            mime = "application/vnd.ms-sstr+xml"
            if not re.search(r"\.ism/manifest", manifest, re.I):
                base, _, query = manifest.partition("?")
                manifest = base.rstrip("/") + "/Manifest" + (f"?{query}" if query else "")
        xbmc.log(f"[plugin.video.canalplus] manifeste {mime} : {manifest.split('?')[0][-80:]}", xbmc.LOGINFO)
        return {"manifest": manifest, "mime": mime, "license_url": license_url,
                "license_headers": {**h, "Content-Type": "text/plain", "User-Agent": self.VOD_UA}}

    # --- API publique ---------------------------------------------------
    def channels(self):
        return self._init_live()["channels"]

    def stream(self, epg_id):
        data = self._init_live()
        ch = next((c for c in data["channels"] if c["epg"] == str(epg_id)), None)
        if not ch:
            raise ApiError("Chaîne introuvable dans ton offre")
        rm = self.s.get(ch["wsx"].replace("{RMUToken}", requests.utils.quote(data["rmu_token"], safe="")),
                        timeout=15).json()
        manifest = (rm.get("primary") or rm.get("nodvr") or {}).get("src")
        if not manifest:
            raise ApiError("Pas d'URL de flux pour cette chaîne")
        user_key, device_key = self._device_keys()
        # {CHA-B64} est remplacé par inputstream.adaptive par le challenge Widevine en base64
        license_body = json.dumps({"ServiceRequest": {"InData": {
            "EpgId": int(epg_id), "LiveToken": data["live_token"],
            "UserKeyId": user_key, "DeviceKeyId": device_key,
            "ChallengeInfo": "{CHA-B64}", "Mode": "MKPL", "PersistentLicense": "false",
        }}}, separators=(",", ":"))
        return {"manifest": manifest, "license_url": LICENSE_URL, "license_body": license_body}
