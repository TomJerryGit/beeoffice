#!/usr/bin/env python3
"""Small Gitea release API helper used by tools/release_providers.ps1.

This intentionally keeps HTTP/multipart handling in Python: PowerShell 5.1
lacks -Form, and HttpClient in a PowerShell class method was unreliable.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import requests


def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def _base() -> tuple[str, str, str]:
    api = _env("BEEOFFICE_GITEA_API").rstrip("/")
    repo = _env("BEEOFFICE_GITEA_REPO").strip("/")
    token = _env("BEEOFFICE_GITEA_TOKEN")
    if not api or not repo or not token:
        raise SystemExit("set BEEOFFICE_GITEA_API, BEEOFFICE_GITEA_REPO, BEEOFFICE_GITEA_TOKEN")
    return api, repo, token


def _req(method: str, path: str, **kwargs):
    api, _, token = _base()
    url = f"{api}/repos/{_base()[1]}{path}"
    headers = {"Authorization": f"token {token}"}
    resp = requests.request(method, url, headers=headers, timeout=1800, **kwargs)
    if resp.status_code == 404:
        return None
    if not resp.ok:
        raise SystemExit(f"Gitea {method} {path} -> {resp.status_code}: {resp.text[:500]}")
    if resp.status_code == 204 or not resp.content:
        return {}
    return resp.json()


def _assets(release: dict) -> list[dict]:
    raw = _req("GET", f"/releases/{release['id']}/assets") or []
    return [
        {
            "name": a.get("name", ""),
            "size": int(a.get("size") or 0),
            "digest": "",
            "id": str(a.get("id", "")),
        }
        for a in raw
    ]


def _release(tag: str) -> dict | None:
    release = _req("GET", f"/releases/tags/{requests.utils.quote(tag, safe='')}")
    if release is None:
        return None
    return {
        "Id": str(release.get("id", "")),
        "Tag": tag,
        "Url": release.get("html_url", ""),
        "IsDraft": bool(release.get("draft", False)),
        "IsPrerelease": bool(release.get("prerelease", False)),
        "Assets": _assets(release),
    }


def cmd_get(args) -> None:
    print(json.dumps(_release(args.tag), ensure_ascii=False))


def cmd_create(args) -> None:
    body = Path(args.notes).read_text(encoding="utf-8")
    data = {
        "tag_name": args.tag,
        "name": args.title,
        "body": body,
        "draft": bool(args.draft),
        "prerelease": bool(args.prerelease),
    }
    _req("POST", "/releases", json=data)


def cmd_update(args) -> None:
    body = Path(args.notes).read_text(encoding="utf-8")
    _req(
        "PATCH",
        f"/releases/{args.id}",
        json={"name": args.title, "body": body, "prerelease": bool(args.prerelease)},
    )


def cmd_upload(args) -> None:
    path = Path(args.path)
    with path.open("rb") as fh:
        _req(
            "POST",
            f"/releases/{args.id}/assets",
            params={"name": path.name},
            files={"attachment": (path.name, fh)},
        )


def cmd_delete(args) -> None:
    _req("DELETE", f"/releases/{args.id}/assets/{args.asset_id}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("get")
    p.add_argument("--tag", required=True)
    p.set_defaults(func=cmd_get)

    p = sub.add_parser("create")
    p.add_argument("--tag", required=True)
    p.add_argument("--title", required=True)
    p.add_argument("--notes", required=True)
    p.add_argument("--prerelease", action="store_true")
    p.add_argument("--draft", action="store_true")
    p.set_defaults(func=cmd_create)

    p = sub.add_parser("update")
    p.add_argument("--id", required=True)
    p.add_argument("--title", required=True)
    p.add_argument("--notes", required=True)
    p.add_argument("--prerelease", action="store_true")
    p.set_defaults(func=cmd_update)

    p = sub.add_parser("upload")
    p.add_argument("--id", required=True)
    p.add_argument("--path", required=True)
    p.set_defaults(func=cmd_upload)

    p = sub.add_parser("delete")
    p.add_argument("--id", required=True)
    p.add_argument("--asset-id", required=True)
    p.set_defaults(func=cmd_delete)

    args = ap.parse_args(argv)
    try:
        args.func(args)
    except requests.RequestException as e:
        print(f"Gitea request failed: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
