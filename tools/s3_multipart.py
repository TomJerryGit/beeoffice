#!/usr/bin/env python3
"""Resumable S3/R2/MinIO multipart uploader.

State file records upload_id + completed parts. Re-running `upload` resumes
missing parts. The file identity is size + SHA-256; a changed file aborts the
old upload instead of mixing bytes.

Requires: boto3
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

try:
    import boto3
    from botocore.config import Config
    from botocore.exceptions import ClientError
except ImportError:  # pragma: no cover
    boto3 = None


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def atomic_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(str(tmp), str(path))


def make_client(args):
    if boto3 is None:
        raise SystemExit("boto3 is required: pip install boto3")
    access = args.access_key or env("BEEOFFICE_S3_ACCESS_KEY")
    secret = args.secret_key or env("BEEOFFICE_S3_SECRET_KEY")
    endpoint = args.endpoint or env("BEEOFFICE_S3_ENDPOINT")
    region = args.region or env("BEEOFFICE_S3_REGION", "us-east-1")
    if not access or not secret:
        raise SystemExit("set BEEOFFICE_S3_ACCESS_KEY and BEEOFFICE_S3_SECRET_KEY")
    return boto3.client(
        "s3",
        endpoint_url=endpoint or None,
        region_name=region,
        aws_access_key_id=access,
        aws_secret_access_key=secret,
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": args.addressing_style},
            retries={"max_attempts": 5, "mode": "standard"},
        ),
    )


def ensure_bucket(client, bucket: str) -> None:
    try:
        client.head_bucket(Bucket=bucket)
    except ClientError:
        client.create_bucket(Bucket=bucket)


def load_state(path: Path) -> dict | None:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def abort_upload(client, state: dict, state_path: Path) -> None:
    upload_id = state.get("upload_id")
    if upload_id:
        try:
            client.abort_multipart_upload(
                Bucket=state["bucket"], Key=state["key"], UploadId=upload_id
            )
        except ClientError:
            pass
    if state_path.exists():
        state_path.unlink()


def list_uploaded_parts(client, bucket: str, key: str, upload_id: str) -> dict[int, str]:
    parts: dict[int, str] = {}
    marker = 0
    while True:
        resp = client.list_parts(
            Bucket=bucket, Key=key, UploadId=upload_id, PartNumberMarker=marker
        )
        for p in resp.get("Parts", []):
            parts[int(p["PartNumber"])] = p["ETag"]
        if not resp.get("IsTruncated"):
            break
        marker = int(resp.get("NextPartNumberMarker", 0))
    return parts


def cmd_create_bucket(args) -> int:
    client = make_client(args)
    ensure_bucket(client, args.bucket)
    print(json.dumps({"bucket": args.bucket, "ok": True}))
    return 0


def cmd_upload(args) -> int:
    file_path = Path(args.file)
    if not file_path.is_file():
        raise SystemExit(f"file not found: {file_path}")
    size = file_path.stat().st_size
    digest = sha256_file(file_path)
    state_path = Path(args.state) if args.state else Path(str(file_path) + ".s3-upload.json")

    client = make_client(args)
    ensure_bucket(client, args.bucket)

    state = load_state(state_path)
    if state and state.get("status") == "completed":
        if state.get("key") == args.key and state.get("sha256") == digest:
            print(json.dumps({"status": "already_complete", "key": args.key}))
            return 0
        abort_upload(client, state, state_path)
        state = None
    if state:
        identity = (
            state.get("endpoint", ""),
            state.get("bucket"),
            state.get("key"),
            state.get("size"),
            state.get("sha256"),
        )
        wanted = (args.endpoint or env("BEEOFFICE_S3_ENDPOINT"), args.bucket, args.key, size, digest)
        if identity != wanted:
            abort_upload(client, state, state_path)
            state = None

    if not state:
        part_size = max(5 * 1024 * 1024, int(args.part_size_mb * 1024 * 1024))
        resp = client.create_multipart_upload(
            Bucket=args.bucket,
            Key=args.key,
            Metadata={"sha256": digest, "size": str(size)},
        )
        state = {
            "status": "uploading",
            "endpoint": args.endpoint or env("BEEOFFICE_S3_ENDPOINT"),
            "bucket": args.bucket,
            "key": args.key,
            "file": str(file_path),
            "size": size,
            "sha256": digest,
            "upload_id": resp["UploadId"],
            "part_size": part_size,
            "parts": {},
        }
        atomic_json(state_path, state)
        print(f"created multipart upload: {resp['UploadId']}", file=sys.stderr)
    else:
        part_size = int(state["part_size"])
        print(f"resuming multipart upload: {state['upload_id']}", file=sys.stderr)

    uploaded = list_uploaded_parts(
        client, args.bucket, args.key, state["upload_id"]
    )
    total_parts = max(1, (size + part_size - 1) // part_size)
    emitted = 0
    with file_path.open("rb") as f:
        for number in range(1, total_parts + 1):
            if number in uploaded:
                state["parts"][str(number)] = uploaded[number]
                continue
            f.seek((number - 1) * part_size)
            chunk = f.read(part_size)
            resp = client.upload_part(
                Bucket=args.bucket,
                Key=args.key,
                UploadId=state["upload_id"],
                PartNumber=number,
                Body=chunk,
            )
            state["parts"][str(number)] = resp["ETag"]
            atomic_json(state_path, state)
            print(f"part {number}/{total_parts} uploaded", file=sys.stderr)
            emitted += 1
            if args.stop_after_parts and emitted >= args.stop_after_parts:
                print(json.dumps({"status": "paused", "upload_id": state["upload_id"]}))
                return 0

    completed = [
        {"PartNumber": int(n), "ETag": etag}
        for n, etag in sorted(state["parts"].items(), key=lambda kv: int(kv[0]))
    ]
    if len(completed) != total_parts:
        raise SystemExit(f"incomplete parts: {len(completed)}/{total_parts}")
    client.complete_multipart_upload(
        Bucket=args.bucket,
        Key=args.key,
        UploadId=state["upload_id"],
        MultipartUpload={"Parts": completed},
    )
    state["status"] = "completed"
    atomic_json(state_path, state)
    print(json.dumps({"status": "completed", "key": args.key, "parts": total_parts, "sha256": digest}))
    return 0


def cmd_abort(args) -> int:
    state_path = Path(args.state)
    state = load_state(state_path)
    if not state:
        raise SystemExit(f"state not found: {state_path}")
    client = make_client(args)
    abort_upload(client, state, state_path)
    print(json.dumps({"status": "aborted"}))
    return 0


def cmd_verify(args) -> int:
    client = make_client(args)
    resp = client.head_object(Bucket=args.bucket, Key=args.key)
    meta = resp.get("Metadata", {})
    size = int(resp.get("ContentLength", 0))
    want_size = int(args.size)
    want_sha = args.sha256
    ok = size == want_size and meta.get("sha256") == want_sha
    print(json.dumps({"ok": ok, "size": size, "sha256": meta.get("sha256")}))
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--endpoint", default="")
    ap.add_argument("--region", default="")
    ap.add_argument("--access-key", default="")
    ap.add_argument("--secret-key", default="")
    ap.add_argument("--addressing-style", default="path", choices=["path", "virtual", "auto"])
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("create-bucket")
    p.add_argument("--bucket", required=True)
    p.set_defaults(func=cmd_create_bucket)

    p = sub.add_parser("upload")
    p.add_argument("--file", required=True)
    p.add_argument("--bucket", required=True)
    p.add_argument("--key", required=True)
    p.add_argument("--state", default="")
    p.add_argument("--part-size-mb", type=int, default=16)
    p.add_argument("--stop-after-parts", type=int, default=0)
    p.set_defaults(func=cmd_upload)

    p = sub.add_parser("abort")
    p.add_argument("--state", required=True)
    p.set_defaults(func=cmd_abort)

    p = sub.add_parser("verify")
    p.add_argument("--bucket", required=True)
    p.add_argument("--key", required=True)
    p.add_argument("--size", required=True)
    p.add_argument("--sha256", required=True)
    p.set_defaults(func=cmd_verify)

    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
