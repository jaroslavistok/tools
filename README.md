# OCR API

Local OCR API for regular and scanned PDFs and images (Tesseract + OCRmyPDF + pdfplumber). Runs fully offline.

## Run

Image is multi-arch (amd64 + arm64) since `v0.0.8`.

```bash
docker run -d --name ocr-api -p 127.0.0.1:9000:8000 jaroslavistok/ocr-api:v0.0.10
```

Or with compose (port from `.env`, `EXPOSED_PORT=9000`):

```bash
docker compose up -d
```

Stop:

```bash
docker rm -f ocr-api   # or: docker compose down
```

## Usage

```bash
# health check
curl http://127.0.0.1:9000/health

# PDF: uses the text layer if present, otherwise OCR (per page, with auto-rotation and deskew)
curl -X POST http://127.0.0.1:9000/ocr-upload -F "file=@document.pdf"

# force OCR even if the PDF has a text layer
curl -X POST "http://127.0.0.1:9000/ocr-upload?force_ocr=true" -F "file=@document.pdf"

# image (png, jpg, jpeg, tif, tiff, bmp, webp)
curl -X POST http://127.0.0.1:9000/ocr-upload -F "file=@scan.jpg"

# text only
curl -s -X POST http://127.0.0.1:9000/ocr-upload -F "file=@document.pdf" | jq -r .text
```

### Redaction

```bash
# text lines of every page with their boxes ([x0, top, x1, bottom] in PDF points); scans are OCR'd first
curl -X POST http://127.0.0.1:9000/lines -F "file=@statement.pdf"

# black out areas returned by /lines; every page is flattened to an image (200 dpi), so the text under a box is gone
curl -X POST http://127.0.0.1:9000/redact -F "file=@statement.pdf" \
  -F 'boxes=[{"page": 0, "bbox": [40, 312.5, 560, 324.1]}]' -o redacted.pdf
```

Interactive docs: http://127.0.0.1:9000/docs

### Parameters

| Param | Default | Description |
|-------|---------|-------------|
| `file` | – | Uploaded file (multipart form) |
| `lang` | `eng+slk` | Tesseract language: `eng`, `slk` or `eng+slk` |
| `force_ocr` | `false` | Skip the PDF text layer and always OCR |

### Response

```json
{
  "filename": "document.pdf",
  "language": "eng+slk",
  "source": "text | ocr | ocr-image",
  "text": "..."
}
```

## Known limitations

- Images go through OCRmyPDF like scans (EXIF orientation applied first, every TIFF frame is a page).
- Installed languages: `eng`, `slk`.

## Build

Multi-arch (amd64 + arm64), builds and pushes:

```bash
docker buildx build --platform linux/amd64,linux/arm64 -t jaroslavistok/ocr-api:<tag> --push .
```
