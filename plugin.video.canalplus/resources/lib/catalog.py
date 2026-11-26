"""Navigation dans le catalogue CANAL+ (API hodor, pages publiques).

Les pages du catalogue sont lues avec un jeton anonyme : les droits de
l'abonnement ne sont vérifiés qu'au moment de la lecture (API hapi).
"""
import time

import requests

AUTH_URL = "https://hodor.canalplus.pro/api/v2/mycanal/authenticate.json/webapp/6.0?crmSegments=2684"
# Identité simple : un faux "Chrome" complet est bloqué par l'anti-bot ("Unexpected Request")
UA = "Mozilla/5.0"
SKIP_MENUS = {"Découvrir", "TV", "Espace adulte", "Météo", "Programme TV"}


class Catalog:
    def __init__(self, state, save):
        self.state, self.save = state, save
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": UA})

    def _auth(self):
        a = self.state.get("hodor")
        if a and a["data"].get("menus") and a["at"] + 3600 > time.time():
            return a["data"]
        j = self.s.get(AUTH_URL, timeout=15).json()
        menus, seen = [], set()
        # menu principal, puis liens du pied de page en secours
        candidates = list(j.get("arborescence") or [])
        for block in j.get("footer") or []:
            candidates += block.get("children") or []
        for m in candidates:
            oc = m.get("onClick") or {}
            title = m.get("displayName") or m.get("label") or oc.get("displayName")
            if not oc.get("URLPage") or not title or title in SKIP_MENUS or title in seen:
                continue
            if oc.get("displayTemplate") not in (None, "landing", "contentGrid", "gabaritList", "showcase"):
                continue
            seen.add(title)
            menus.append({"title": title, "url": oc["URLPage"]})
        data = {"menus": menus, "search": self._search_template(j)}
        if menus:  # ne jamais garder en cache une liste vide
            self.state["hodor"] = {"at": time.time(), "data": data}
            self.save()
        return data

    def _search_template(self, auth):
        """URL de recherche : menu utilisateur "Recherche" -> page -> pageParameters.URLSearch."""
        try:
            entry = next(m for m in auth.get("userMenu", []) if m.get("onClick", {}).get("displayTemplate") == "search")
            params = self.get(entry["onClick"]["URLPage"]).get("pageParameters", {})
            tpl = params.get("URLSearch") or params.get("onTrigger", {}).get("URLPage")
            return tpl.replace("{cmsToken}", auth["token"]) if tpl else None
        except (StopIteration, KeyError, ValueError, requests.RequestException):
            return None

    def menus(self):
        return self._auth()["menus"]

    def search(self, query):
        tpl = self._auth().get("search")
        if not tpl:  # ancien cache sans modèle de recherche : on le régénère
            self.state.pop("hodor", None)
            tpl = self._auth().get("search")
        if not tpl:
            return []
        from urllib.parse import quote
        return self.page(tpl.replace("{searchkey}", quote(query, safe="")))

    def get(self, url):
        return self.s.get(url, timeout=15).json()

    # --- conversion des éléments hodor en entrées Kodi ---------------------
    @staticmethod
    def image(url):
        return (url or "").replace("{resolutionXY}", "640x360").replace("{imageQualityPercentage}", "80")

    def item(self, c):
        """Retourne {"kind": "folder"|"play", "title", "image", "url"|"content_id", "plot"}."""
        oc = c.get("onClick") or {}
        tpl = oc.get("displayTemplate", "")
        title = c.get("title") or oc.get("displayName") or "?"
        if c.get("subtitle"):
            title = f"{title} – {c['subtitle']}"
        base = {"title": title, "image": self.image(c.get("URLImage")), "plot": c.get("summary", "")}
        if tpl in ("detailPage", "player", "quickTime") and c.get("contentID"):
            return {**base, "kind": "play", "content_id": c["contentID"]}
        if oc.get("URLPage"):
            return {**base, "kind": "folder", "url": oc["URLPage"]}
        if c.get("contentID"):
            return {**base, "kind": "play", "content_id": c["contentID"]}
        return None

    def page(self, url):
        """Liste les entrées d'une page hodor, quelle que soit sa forme."""
        j = self.get(url)
        out = []
        if j.get("strates"):
            for i, s in enumerate(j["strates"]):
                if s.get("contents") and s.get("title"):
                    out.append({"kind": "strate", "title": s["title"], "url": url, "index": i})
                elif s.get("contents"):
                    out += [x for x in map(self.item, s["contents"]) if x]
            return out
        detail = j.get("detail") or {}
        if detail.get("seasons"):  # série : liste des saisons
            seasons = detail["seasons"]
            if len(seasons) == 1 and seasons[0].get("onClick", {}).get("URLPage"):
                return self.page(seasons[0]["onClick"]["URLPage"])
            for s in seasons:
                out.append({"kind": "folder", "title": f"Saison {s.get('seasonNumber', '?')}",
                            "url": s["onClick"]["URLPage"], "image": "", "plot": ""})
            return out
        if j.get("episodes"):  # saison : liste des épisodes
            for e in j["episodes"].get("contents", []):
                n = e.get("episodeNumber")
                out.append({"kind": "play", "content_id": e["contentID"],
                            "title": f"{n}. {e.get('title', '')}" if n else e.get("title", ""),
                            "image": self.image(e.get("URLImage")), "plot": e.get("summary", "")})
            nxt = j["episodes"].get("paging", {})
            if nxt.get("hasNextPage") and nxt.get("URLPage"):
                out.append({"kind": "folder", "title": "Suite…", "url": nxt["URLPage"], "image": "", "plot": ""})
            return out
        info = detail.get("informations") or {}
        if info.get("contentID"):  # film / programme unitaire
            return [{"kind": "play", "content_id": info["contentID"], "title": info.get("title", ""),
                     "image": self.image(info.get("URLImage")), "plot": info.get("summary", "")}]
        if j.get("contents"):  # grille ou page suivante d'une rangée
            out = [x for x in map(self.item, j["contents"]) if x]
            nxt = j.get("paging", {})
            if nxt.get("hasNextPage") and nxt.get("URLPage"):
                out.append({"kind": "folder", "title": "Suite…", "url": nxt["URLPage"], "image": "", "plot": ""})
        return out

    def strate(self, url, index):
        s = self.get(url)["strates"][int(index)]
        out = [x for x in map(self.item, s.get("contents", [])) if x]
        nxt = s.get("paging", {})
        if nxt.get("hasNextPage") and nxt.get("URLPage"):
            out.append({"kind": "folder", "title": "Suite…", "url": nxt["URLPage"], "image": "", "plot": ""})
        return out
