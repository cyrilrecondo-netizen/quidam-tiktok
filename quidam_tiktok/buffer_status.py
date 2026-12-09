"""Affiche les dernières publications Buffer de la chaîne TikTok (état, heure prévue, envoi)."""
import json

from . import buffer


def main():
    org, ch = buffer.find_tiktok()
    q = """query($org: OrganizationId!, $ch: [ChannelId!]) {
      posts(first: 15, input: {organizationId: $org, filter: {channelIds: $ch}}) {
        edges { node { id status dueAt sentAt error { message } text } } } }"""
    try:
        d = buffer.gql(q, {"org": org, "ch": [ch["id"] if isinstance(ch, dict) else ch]})
        for e in d["posts"]["edges"]:
            n = e["node"]
            print(n["id"], n["status"], "prévu", n.get("dueAt"), "envoyé", n.get("sentAt"),
                  (n.get("error") or {}).get("message"), "|", (n.get("text") or "")[:60].replace("\n", " "))
    except Exception as ex:
        print("Requête posts refusée :", ex)
        t = buffer.gql('query { __type(name: "Post") { fields { name } } }')
        print(json.dumps(t)[:1500])


if __name__ == "__main__":
    main()
