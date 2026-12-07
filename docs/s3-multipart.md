# S3 / R2 / MinIO 分片续传

脚本：`tools/s3_multipart.py`

## 依赖

```powershell
pip install boto3
```

## MinIO 本地测试桶

```powershell
# Docker
docker run -d --name beeoffice-minio `
  -p 9000:9000 -p 9001:9001 `
  -e MINIO_ROOT_USER=minioadmin `
  -e MINIO_ROOT_PASSWORD=minioadmin `
  minio/minio server /data --console-address ":9001"
```

或直接运行 MinIO 二进制：

```powershell
$env:MINIO_ROOT_USER = "minioadmin"
$env:MINIO_ROOT_PASSWORD = "minioadmin"
.\minio.exe server D:\minio-data --address ":9000" --console-address ":9001"
```

创建 bucket：

```powershell
python tools\s3_multipart.py `
  --endpoint http://127.0.0.1:9000 `
  --access-key minioadmin `
  --secret-key minioadmin `
  create-bucket --bucket beeoffice-release-test
```

正式环境请使用只允许指定 bucket/prefix 的密钥，不要用 root。

## 上传

```powershell
python tools\s3_multipart.py `
  --endpoint http://127.0.0.1:9000 `
  --access-key minioadmin `
  --secret-key minioadmin `
  upload `
  --file .\BeeOffice-v5.10.4-windows.zip `
  --bucket beeoffice-release-test `
  --key releases/v5.10.4/BeeOffice-v5.10.4-windows.zip `
  --part-size-mb 16
```

状态文件默认：

```text
<file>.s3-upload.json
```

断线/中断后重跑同一条命令即可：

- 已完成的 part 会通过 `ListParts` 跳过；
- 文件 size/SHA-256 变化会 abort 旧 upload 并重新开始；
- 状态文件绑定 endpoint/bucket/key，换桶不会误续传。

## 分阶段测试

```powershell
# 只传 1 个 part 后暂停
python tools\s3_multipart.py ... upload ... --stop-after-parts 1

# 恢复并完成
python tools\s3_multipart.py ... upload ...
```

## 校验

```powershell
python tools\s3_multipart.py `
  --endpoint http://127.0.0.1:9000 `
  --access-key minioadmin --secret-key minioadmin `
  verify --bucket beeoffice-release-test `
  --key releases/v5.10.4/BeeOffice-v5.10.4-windows.zip `
  --size 287073904 --sha256 <sha256>
```

## 中止

```powershell
python tools\s3_multipart.py ... abort --state .\BeeOffice-v5.10.4-windows.zip.s3-upload.json
```

## 边界

- GitHub/Gitea Release API 不支持按字节续传；本工具是 S3/R2/MinIO 专用；
- 需要 boto3；
- 不把密钥写进仓库，使用环境变量或命令行（命令行会进历史，建议环境变量）。

## 环境变量

```powershell
$env:BEEOFFICE_S3_ENDPOINT = "http://127.0.0.1:9000"
$env:BEEOFFICE_S3_ACCESS_KEY = "minioadmin"
$env:BEEOFFICE_S3_SECRET_KEY = "minioadmin"
$env:BEEOFFICE_S3_REGION = "us-east-1"
```
