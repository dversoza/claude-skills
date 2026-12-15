#!/usr/bin/env python3
"""Read-only Zendesk Support API tool.

Auth is the OAuth client credentials grant with read-only scopes. The OAuth client
itself is read-only, and this script only issues GET requests to the API.

Credentials come from a ```zendesk-config``` block in the nearest CLAUDE.local.md
(walking up from cwd):

    subdomain=yourcompany
    client_id=...
    client_secret=...

Subcommands:
    ticket   <id>                      Ticket, named custom fields, all comments
    search   <query> [--limit N]       Zendesk search syntax, e.g. "type:ticket status:new"
    get      <path>                    Raw GET, e.g. /api/v2/users/123.json
    download <content_url> <out_dir>   Save an attachment

JSON goes to stdout. Errors go to stderr as JSON with an `error` field.
"""

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

TOKEN_CACHE = os.path.expanduser("~/.cache/zendesk-skill/token.json")
# Must be within the OAuth client's allowed scopes, or the token request fails (invalid_scope).
DEFAULT_SCOPE = "read"


def _die(error, **extra):
    print(json.dumps({"error": error, **extra}), file=sys.stderr)
    sys.exit(1)


def _load_config():
    directory = os.getcwd()
    while True:
        path = os.path.join(directory, "CLAUDE.local.md")
        if os.path.isfile(path):
            with open(path) as f:
                match = re.search(r"```zendesk-config\n(.*?)```", f.read(), re.S)
            if match:
                pairs = (
                    line.split("=", 1)
                    for line in match.group(1).splitlines()
                    if "=" in line
                )
                config = {k.strip(): v.strip() for k, v in pairs}
                missing = {"subdomain", "client_id", "client_secret"} - config.keys()
                if missing:
                    _die(f"zendesk-config in {path} is missing {sorted(missing)}")
                return config
        parent = os.path.dirname(directory)
        if parent == directory:
            _die(
                "No ```zendesk-config``` block found in any CLAUDE.local.md above cwd."
            )
        directory = parent


def _request(url, *, data=None, headers=None):
    # Cloudflare in front of Zendesk rejects the default Python-urllib agent (error 1010).
    request = urllib.request.Request(
        url,
        data=data,
        headers={"User-Agent": "claude-skills-zendesk/1.0", **(headers or {})},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.read()
    except urllib.error.HTTPError as e:
        _die(
            f"HTTP {e.code} from {urllib.parse.urlsplit(url).path}",
            body=e.read().decode()[:500],
        )


def _access_token(config):
    scope = config.get("scope", DEFAULT_SCOPE)
    try:
        with open(TOKEN_CACHE) as f:
            cached = json.load(f)
        if (
            cached["subdomain"] == config["subdomain"]
            and cached.get("scope") == scope
            and cached["expires_at"] > time.time() + 60
        ):
            return cached["access_token"]
    except (OSError, ValueError, KeyError):
        pass

    body = urllib.parse.urlencode(
        {
            "grant_type": "client_credentials",
            "client_id": config["client_id"],
            "client_secret": config["client_secret"],
            "scope": scope,
        }
    ).encode()
    token = json.loads(
        _request(f"https://{config['subdomain']}.zendesk.com/oauth/tokens", data=body)
    )
    os.makedirs(os.path.dirname(TOKEN_CACHE), mode=0o700, exist_ok=True)
    fd = os.open(TOKEN_CACHE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(
            {
                "subdomain": config["subdomain"],
                "scope": scope,
                "access_token": token["access_token"],
                "expires_at": time.time() + token.get("expires_in", 1800),
            },
            f,
        )
    return token["access_token"]


class Zendesk:
    def __init__(self):
        self.config = _load_config()
        self.base = f"https://{self.config['subdomain']}.zendesk.com"
        self.headers = {"Authorization": f"Bearer {_access_token(self.config)}"}

    def get(self, path_or_url):
        url = (
            path_or_url
            if path_or_url.startswith("https://")
            else self.base + path_or_url
        )
        if (
            urllib.parse.urlsplit(url).hostname
            != urllib.parse.urlsplit(self.base).hostname
        ):
            _die("Refusing to send the token to a non-Zendesk host.", url=url)
        return _request(url, headers=self.headers)

    def get_json(self, path):
        return json.loads(self.get(path))

    def get_all(self, path, key):
        items, url = [], path
        while url:
            page = self.get_json(url)
            items.extend(page[key])
            url = page.get("next_page")
        return items


def cmd_ticket(zd, args):
    data = zd.get_json(f"/api/v2/tickets/{args.id}.json")
    ticket = data["ticket"]
    field_names = {
        f["id"]: f["title"]
        for f in zd.get_all("/api/v2/ticket_fields.json", "ticket_fields")
    }
    comments = zd.get_all(
        f"/api/v2/tickets/{args.id}/comments.json?include=users", "comments"
    )
    return {
        "ticket": {
            k: ticket.get(k)
            for k in (
                "id",
                "subject",
                "status",
                "priority",
                "type",
                "tags",
                "requester_id",
                "assignee_id",
                "organization_id",
                "created_at",
                "updated_at",
            )
        },
        "custom_fields": {
            field_names.get(f["id"], str(f["id"])): f["value"]
            for f in ticket.get("custom_fields", [])
            if f["value"] not in (None, "", [], False)
        },
        "comments": [
            {
                "author_id": c["author_id"],
                "created_at": c["created_at"],
                "public": c["public"],
                "body": c["body"],
                "attachments": [
                    {"file_name": a["file_name"], "content_url": a["content_url"]}
                    for a in c.get("attachments", [])
                ],
            }
            for c in comments
        ],
    }


def cmd_search(zd, args):
    query = urllib.parse.urlencode({"query": args.query, "per_page": args.limit})
    return zd.get_json(f"/api/v2/search.json?{query}")


def cmd_get(zd, args):
    return zd.get_json(args.path)


def cmd_download(zd, args):
    name = (
        os.path.basename(urllib.parse.urlsplit(args.content_url).path) or "attachment"
    )
    name = urllib.parse.parse_qs(urllib.parse.urlsplit(args.content_url).query).get(
        "name", [name]
    )[0]
    os.makedirs(args.out_dir, exist_ok=True)
    path = os.path.join(args.out_dir, os.path.basename(name))
    with open(path, "wb") as f:
        f.write(zd.get(args.content_url))
    return {"saved": path}


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("ticket").add_argument("id", type=int)
    search = sub.add_parser("search")
    search.add_argument("query")
    search.add_argument("--limit", type=int, default=25)
    sub.add_parser("get").add_argument("path")
    download = sub.add_parser("download")
    download.add_argument("content_url")
    download.add_argument("out_dir")
    args = parser.parse_args()

    handlers = {
        "ticket": cmd_ticket,
        "search": cmd_search,
        "get": cmd_get,
        "download": cmd_download,
    }
    json.dump(
        handlers[args.command](Zendesk(), args), sys.stdout, indent=2, default=str
    )
    print()


if __name__ == "__main__":
    main()
