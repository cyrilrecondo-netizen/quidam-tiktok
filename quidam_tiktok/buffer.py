"""Publication sur TikTok via l'API Buffer (offre gratuite). Clé dans BUFFER_API_KEY."""
import base64
import os
import time

import requests

API = "https://api.buffer.com"
UPLOADS = "https://uploads.buffer.com/uploads"


def available():
    return bool(os.environ.get("BUFFER_API_KEY"))


def _headers():
    return {"Authorization": f"Bearer {os.environ['BUFFER_API_KEY']}", "Content-Type": "application/json"}


def gql(query, variables=None):
    r = requests.post(API, json={"query": query, "variables": variables or {}}, headers=_headers(), timeout=60)
    if not r.ok:
        raise RuntimeError(f"Buffer {r.status_code}: {r.text[:500]}")
    data = r.json()
    if data.get("errors"):
        raise RuntimeError(f"Buffer: {data['errors']}")
    return data["data"]


def organization_id():
    if os.environ.get("BUFFER_ORG_ID"):
        return os.environ["BUFFER_ORG_ID"]
    d = gql("query { account { organizations { id name } } }")
    return d["account"]["organizations"][0]["id"]


def tiktok_channel(org):
    if os.environ.get("BUFFER_CHANNEL_ID"):
        return os.environ["BUFFER_CHANNEL_ID"]
    d = gql(
        "query($org: OrganizationId!) { channels(input: {organizationId: $org}) { id name displayName service } }",
        {"org": org},
    )
    chans = [c for c in d["channels"] if c["service"].lower() == "tiktok"]
    if not chans:
        raise RuntimeError(f"Aucun compte TikTok dans Buffer : {d['channels']}")
    want = os.environ.get("BUFFER_TIKTOK_NAME", "quidam.lactu")
    for c in chans:
        if want in (c.get("name") or "") or want in (c.get("displayName") or ""):
            return c["id"]
    return chans[0]["id"]


def upload_video(path, org):
    size = os.path.getsize(path)
    meta = ",".join(
        f"{k} {base64.b64encode(v.encode()).decode()}"
        for k, v in (("filename", os.path.basename(path)), ("organizationId", org))
    )
    with open(path, "rb") as f:
        r = requests.post(
            UPLOADS,
            data=f,
            headers={
                "Authorization": f"Bearer {os.environ['BUFFER_API_KEY']}",
                "Tus-Resumable": "1.0.0",
                "Content-Type": "application/offset+octet-stream",
                "Upload-Length": str(size),
                "Upload-Metadata": meta,
            },
            timeout=600,
        )
    if r.status_code not in (200, 201):
        raise RuntimeError(f"Envoi vidéo Buffer {r.status_code}: {r.text[:500]}")
    asset = r.json()
    wait = 5
    while asset.get("status") not in ("ready", None):
        if asset.get("status") == "failed":
            raise RuntimeError("Buffer n'a pas pu traiter la vidéo")
        time.sleep(wait)
        wait = min(wait * 2, 60)
        d = gql(
            "query($org: OrganizationId!, $ids: [AssetId!]!) { assets(input: {organizationId: $org, ids: $ids})"
            " { edges { node { id status type } } } }",
            {"org": org, "ids": [asset["id"]]},
        )
        asset = d["assets"]["edges"][0]["node"]
    return asset["id"]


def find_tiktok():
    """Parcourt les organisations du compte et renvoie (organisation, canal TikTok)."""
    d = gql("query { account { email organizations { id name channelCount } } }")
    acc = d["account"]
    em = acc.get("email") or ""
    print(f"Compte Buffer : {em[:2]}***{em[em.find('@'):] if '@' in em else ''}")
    for o in acc["organizations"]:
        print(f"Organisation : {o['name']} ({o.get('channelCount')} canaux)")
    orgs = [o["id"] for o in acc["organizations"]]
    last = None
    for org in orgs:
        try:
            return org, tiktok_channel(org)
        except RuntimeError as e:
            last = e
    raise last or RuntimeError("Aucune organisation Buffer")


def publish_tiktok(video_path, caption, mode=None, draft=None, due_at=None):
    """Publie (shareNow) ou met en file d'attente (addToQueue) la vidéo sur TikTok."""
    org, channel = find_tiktok()
    asset = upload_video(video_path, org)
    mode = mode or os.environ.get("BUFFER_MODE", "shareNow")
    if due_at:
        mode = "customScheduled"
    if draft is None:
        draft = os.environ.get("BUFFER_DRAFT", "0") == "1"
    d = gql(
        """mutation($input: CreatePostInput!) {
          createPost(input: $input) {
            ... on PostActionSuccess { post { id text } }
            ... on MutationError { message }
          }
        }""",
        {"input": {
            "text": caption,
            "channelId": channel,
            "schedulingType": "automatic",
            "mode": mode,
            "assets": [{"video": {"id": asset, "metadata": {"thumbnailOffset": 1500}}}],
            **({"saveToDraft": True} if draft else {}),
            **({"dueAt": due_at} if due_at else {}),
        }},
    )
    res = d["createPost"]
    if res.get("message"):
        raise RuntimeError(f"Buffer a refusé la publication : {res['message']}")
    print(f"Publié via Buffer : {res['post']['id']}")
    return res["post"]["id"]
