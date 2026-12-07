import json
from pathlib import Path
from types import SimpleNamespace

import pytest

boto3 = pytest.importorskip("boto3")
from botocore.stub import ANY, Stubber

import tools.s3_multipart as s3m


def _args(file, state, stop=0):
    return SimpleNamespace(
        file=str(file),
        bucket="test-bucket",
        key="releases/v1/file.bin",
        state=str(state),
        part_size_mb=5,
        stop_after_parts=stop,
        endpoint="http://127.0.0.1:9000",
        region="us-east-1",
        access_key="a",
        secret_key="b",
        addressing_style="path",
    )


def _client():
    return boto3.client(
        "s3",
        endpoint_url="http://127.0.0.1:9000",
        region_name="us-east-1",
        aws_access_key_id="a",
        aws_secret_access_key="b",
    )


def test_pause_and_resume_multipart(tmp_path, monkeypatch):
    data = tmp_path / "file.bin"
    data.write_bytes(b"x" * (6 * 1024 * 1024 + 3))
    state = tmp_path / "upload.json"
    client = _client()
    stubber = Stubber(client)
    monkeypatch.setattr(s3m, "make_client", lambda args: client)

    # First run: create, list (empty), upload part 1, pause.
    stubber.add_response("head_bucket", {}, {"Bucket": "test-bucket"})
    stubber.add_response(
        "create_multipart_upload",
        {"UploadId": "upload-1"},
        {"Bucket": "test-bucket", "Key": "releases/v1/file.bin", "Metadata": ANY},
    )
    stubber.add_response(
        "list_parts",
        {"Parts": [], "IsTruncated": False},
        {
            "Bucket": "test-bucket",
            "Key": "releases/v1/file.bin",
            "UploadId": "upload-1",
            "PartNumberMarker": 0,
        },
    )
    stubber.add_response(
        "upload_part",
        {"ETag": '"etag-1"'},
        {
            "Bucket": "test-bucket",
            "Key": "releases/v1/file.bin",
            "UploadId": "upload-1",
            "PartNumber": 1,
            "Body": ANY,
        },
    )
    stubber.activate()
    assert s3m.cmd_upload(_args(data, state, stop=1)) == 0
    saved = json.loads(state.read_text(encoding="utf-8"))
    assert saved["status"] == "uploading"
    assert saved["upload_id"] == "upload-1"
    stubber.deactivate()

    # Second run: resume, part 1 already present, upload part 2, complete.
    client2 = _client()
    stubber2 = Stubber(client2)
    monkeypatch.setattr(s3m, "make_client", lambda args: client2)
    stubber2.add_response("head_bucket", {}, {"Bucket": "test-bucket"})
    stubber2.add_response(
        "list_parts",
        {"Parts": [{"PartNumber": 1, "ETag": '"etag-1"'}], "IsTruncated": False},
        {
            "Bucket": "test-bucket",
            "Key": "releases/v1/file.bin",
            "UploadId": "upload-1",
            "PartNumberMarker": 0,
        },
    )
    stubber2.add_response(
        "upload_part",
        {"ETag": '"etag-2"'},
        {
            "Bucket": "test-bucket",
            "Key": "releases/v1/file.bin",
            "UploadId": "upload-1",
            "PartNumber": 2,
            "Body": ANY,
        },
    )
    stubber2.add_response(
        "complete_multipart_upload",
        {},
        {
            "Bucket": "test-bucket",
            "Key": "releases/v1/file.bin",
            "UploadId": "upload-1",
            "MultipartUpload": {"Parts": [
                {"PartNumber": 1, "ETag": '"etag-1"'},
                {"PartNumber": 2, "ETag": '"etag-2"'},
            ]},
        },
    )
    stubber2.activate()
    assert s3m.cmd_upload(_args(data, state)) == 0
    saved = json.loads(state.read_text(encoding="utf-8"))
    assert saved["status"] == "completed"
    stubber2.deactivate()


def test_moto_real_multipart_pause_resume(tmp_path, monkeypatch):
    """用 moto 的真实 S3 API 验证暂停/恢复，而不只是 Stubber 顺序。"""
    moto = pytest.importorskip("moto")
    from moto import mock_aws
    import boto3

    data = tmp_path / "file.bin"
    data.write_bytes(b"x" * (6 * 1024 * 1024 + 3))
    state = tmp_path / "upload.json"

    with mock_aws():
        client = boto3.client(
            "s3",
            region_name="us-east-1",
            aws_access_key_id="a",
            aws_secret_access_key="b",
        )
        monkeypatch.setattr(s3m, "make_client", lambda args: client)
        client.create_bucket(Bucket="test-bucket")
        assert s3m.cmd_upload(_args(data, state, stop=1)) == 0
        assert json.loads(state.read_text(encoding="utf-8"))["status"] == "uploading"
        assert s3m.cmd_upload(_args(data, state)) == 0
        saved = json.loads(state.read_text(encoding="utf-8"))
        assert saved["status"] == "completed"
        head = client.head_object(Bucket="test-bucket", Key="releases/v1/file.bin")
        assert head["ContentLength"] == data.stat().st_size
        assert head["Metadata"]["sha256"] == saved["sha256"]
