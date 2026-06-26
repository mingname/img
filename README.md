# ID Photo Composer

Python HTTP 接口：支持两种证件照流程。

- 接收 remove.bg 返回的透明 PNG，换成蓝/白/红背景，并输出固定尺寸或自定义尺寸证件照。
- 接收普通 JPG/PNG，服务端本地抠图、换背景，并输出证件照。

## 启动

```powershell
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000
```

Linux 服务器第一次调用本地抠图接口时，`rembg` 可能会自动下载模型文件，请确保服务器可以联网。普通 CPU 服务器可以直接使用，不需要 GPU。

## 健康检查

```http
GET /health
```

## 接口 1：透明 PNG 换底和裁剪

```http
POST /compose-id-photo
Content-Type: multipart/form-data
```

表单参数：

| 参数 | 必填 | 示例 | 说明 |
| --- | --- | --- | --- |
| `image` | 是 | `transparent.png` | remove.bg 返回的透明 PNG |
| `background` | 否 | `blue` | 可选：`blue` / `white` / `red` |
| `size_type` | 否 | `1inch` | 可选：`1inch` / `2inch` / `custom` |
| `width` | 否 | `295` | `size_type=custom` 时使用 |
| `height` | 否 | `413` | `size_type=custom` 时使用 |

返回：

```http
Content-Type: image/jpeg
```

也就是一张 JPG 图片，Dify 的 HTTP 节点可以按文件结果继续往下传。

## curl 示例

```powershell
curl.exe -X POST "http://127.0.0.1:8000/compose-id-photo" `
  -F "image=@transparent.png" `
  -F "background=blue" `
  -F "size_type=1inch" `
  --output id_photo.jpg
```

## 接口 2：普通照片本地抠图并生成证件照

```http
POST /generate-id-photo
Content-Type: multipart/form-data
```

表单参数：

| 参数 | 必填 | 示例 | 说明 |
| --- | --- | --- | --- |
| `image` | 是 | `photo.jpg` | 普通 JPG/PNG 原图 |
| `background` | 否 | `blue` | 可选：`blue` / `white` / `red` |
| `size_type` | 否 | `1inch` | 可选：`1inch` / `2inch` / `custom` |
| `width` | 否 | `295` | `size_type=custom` 时使用 |
| `height` | 否 | `413` | `size_type=custom` 时使用 |
返回：

```http
Content-Type: image/jpeg
```

curl 示例：

```powershell
curl.exe -X POST "http://127.0.0.1:8000/generate-id-photo" `
  -F "image=@photo.jpg" `
  -F "background=blue" `
  -F "size_type=1inch" `
  --output generated_id_photo.jpg
```

## Linux systemd 示例

服务文件：

```ini
[Unit]
Description=Image Background Color API
After=network.target

[Service]
WorkingDirectory=/opt/imgchangecolor
ExecStart=/opt/imgchangecolor/.venv/bin/uvicorn main:app --host 0.0.0.0 --port 8000
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
```

启动：

```bash
sudo systemctl daemon-reload
sudo systemctl enable imgchangecolor
sudo systemctl start imgchangecolor
sudo systemctl status imgchangecolor
```
