#!/usr/bin/env python3
"""Hanania Home auto-poster (Instagram carousel + Facebook scheduled photo post).
Dijalankan GitHub Actions tiap 15 menit. Hanya pustaka standar Python. Token: env META_TOKEN."""
import json, os, sys, time, urllib.parse, urllib.request, urllib.error
from datetime import datetime, timezone, timedelta

G = "https://graph.facebook.com/v21.0"
TOKEN = os.environ["META_TOKEN"]
IG_ID = "17841447589098860"
PAGE_ID = "101500769166769"
QUEUE = os.path.join(os.path.dirname(__file__), "queue.json")
DRY = os.environ.get("DRY_RUN") == "1"
WIB = timezone(timedelta(hours=7))

def api(method, path, **params):
    params.setdefault("access_token", TOKEN)
    data = urllib.parse.urlencode(params).encode()
    url = f"{G}/{path}"
    req = urllib.request.Request(url + ("" if method == "POST" else "?" + data.decode()),
                                 data=data if method == "POST" else None, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{method} {path}: {e.read().decode()[:400]}")

def when(item):
    return datetime.fromisoformat(item["when"]).astimezone(timezone.utc)

def post_ig(item):
    kids = []
    for u in item["images"]:
        kids.append(api("POST", f"{IG_ID}/media", image_url=u, is_carousel_item="true")["id"])
    for k in kids:
        for _ in range(30):
            if api("GET", k, fields="status_code").get("status_code") == "FINISHED": break
            time.sleep(5)
    car = api("POST", f"{IG_ID}/media", media_type="CAROUSEL", children=",".join(kids), caption=item["caption"])["id"]
    for _ in range(30):
        if api("GET", car, fields="status_code").get("status_code") == "FINISHED": break
        time.sleep(5)
    return api("POST", f"{IG_ID}/media_publish", creation_id=car)["id"]

def page_token():
    for p in api("GET", "me/accounts", fields="id,access_token")["data"]:
        if p["id"] == PAGE_ID: return p["access_token"]
    raise RuntimeError("Page token tidak ditemukan")

def schedule_fb(item):
    pt = page_token()
    photos = [api("POST", f"{PAGE_ID}/photos", url=u, published="false", access_token=pt)["id"] for u in item["images"]]
    attached = {f"attached_media[{i}]": json.dumps({"media_fbid": p}) for i, p in enumerate(photos)}
    return api("POST", f"{PAGE_ID}/feed", message=item["caption"], published="false",
               scheduled_publish_time=str(int(when(item).timestamp())), access_token=pt, **attached)["id"]

def main():
    q = json.load(open(QUEUE, encoding="utf-8"))
    now = datetime.now(timezone.utc)
    changed = False
    for it in q:
        st = it.setdefault("status", {})
        w = when(it)
        # Instagram: posting saat jam tayang tiba (dalam 6 jam terakhir; lebih lama = dilewati, perlu keputusan pemilik)
        if it.get("ig", True) and st.get("ig") in (None, "pending") and w <= now:
            if now - w > timedelta(hours=6):
                st["ig"] = "missed"; changed = True; print(it["code"], "IG terlewat >6 jam, dilewati"); continue
            print(it["code"], "IG posting", "(dry run)" if DRY else "")
            if not DRY:
                try: st["ig"] = "posted:" + post_ig(it)
                except Exception as e: st["ig_error"] = str(e)
                changed = True
        # Facebook: dijadwalkan di Meta bila jam tayang 11 menit - 24 jam lagi
        if it.get("fb", True) and st.get("fb") in (None, "pending"):
            d = w - now
            if timedelta(minutes=11) < d <= timedelta(hours=24):
                print(it["code"], "FB jadwalkan", "(dry run)" if DRY else "")
                if not DRY:
                    try: st["fb"] = "scheduled:" + schedule_fb(it)
                    except Exception as e: st["fb_error"] = str(e)
                    changed = True
            elif d <= timedelta(minutes=11):
                st["fb"] = "missed"; changed = True; print(it["code"], "FB terlewat")
    if changed and not DRY:
        json.dump(q, open(QUEUE, "w", encoding="utf-8"), ensure_ascii=False, indent=2)

if __name__ == "__main__":
    main()
