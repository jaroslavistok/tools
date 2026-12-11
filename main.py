from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.responses import Response
import io
import json
import subprocess
import tempfile
import pdfplumber
from PIL import Image, ImageOps, ImageSequence

app = FastAPI(title="OCR API")

def pdf_page_texts(pdf) -> list[str]:
    with pdfplumber.open(pdf) as doc:
        return [page.extract_text() or "" for page in doc.pages]


IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp")


def ocrmypdf_bytes(pdf_bytes: bytes, lang: str, force_ocr: bool) -> tuple[bytes, str]:
    """The PDF with a text layer on every page (rotated and deskewed), and the text OCR found."""
    with tempfile.TemporaryDirectory() as tmp:
        src, out, sidecar = f"{tmp}/in.pdf", f"{tmp}/out.pdf", f"{tmp}/out.txt"
        with open(src, "wb") as f:
            f.write(pdf_bytes)

        result = subprocess.run(
            ["ocrmypdf", "-l", lang, "--force-ocr" if force_ocr else "--skip-text",
             "--rotate-pages", "--deskew", "--output-type", "pdf", "--optimize", "0",
             "--sidecar", sidecar, src, out],
            capture_output=True, text=True,
        )
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip()[-500:])

        with open(out, "rb") as f, open(sidecar, encoding="utf-8") as text:
            return f.read(), text.read().replace("\f", "\n").strip()


def ocr_pdf_bytes(pdf_bytes: bytes, lang: str, force_ocr: bool, has_text_pages: bool) -> str:
    out, sidecar = ocrmypdf_bytes(pdf_bytes, lang, force_ocr)
    # sidecar contains only OCR'd pages, so mixed PDFs are read from the output PDF
    if has_text_pages:
        return "\n".join(pdf_page_texts(io.BytesIO(out))).strip()
    return sidecar


def image_to_pdf_bytes(image_bytes: bytes) -> bytes:
    """Every frame of the image as a PDF page, turned upright by its EXIF orientation (phone photos)."""
    img = Image.open(io.BytesIO(image_bytes))
    pages = [ImageOps.exif_transpose(frame).convert("RGB") for frame in ImageSequence.Iterator(img)]
    buf = io.BytesIO()
    pages[0].save(buf, "PDF", resolution=300, save_all=True, append_images=pages[1:])
    return buf.getvalue()


def ocr_image_bytes(image_bytes: bytes, lang: str) -> str:
    # through ocrmypdf like a scan, for its rotation and deskew
    return ocr_pdf_bytes(image_to_pdf_bytes(image_bytes), lang, force_ocr=False, has_text_pages=False)


def searchable_pdf(file: UploadFile, lang: str) -> bytes:
    """The upload as a PDF with a text layer on every page - /lines and /redact both work on it, so the
    line boxes one returns are where the other draws."""
    filename = (file.filename or "").lower()
    file_bytes = file.file.read()
    if filename.endswith(IMAGE_EXTENSIONS):
        file_bytes = image_to_pdf_bytes(file_bytes)
    elif not filename.endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Unsupported file type")

    pages = pdf_page_texts(io.BytesIO(file_bytes))
    if pages and all(p.strip() for p in pages):
        return file_bytes
    return ocrmypdf_bytes(file_bytes, lang, force_ocr=False)[0]


@app.post("/ocr-upload")
def ocr_upload(
    file: UploadFile = File(...),
    lang: str = "eng+slk",
    force_ocr: bool = False,
):
    filename = (file.filename or "uploaded").lower()
    file_bytes = file.file.read()

    if not file_bytes:
        raise HTTPException(status_code=400, detail="Empty file")

    if filename.endswith(".pdf"):
        pages = []
        if not force_ocr:
            try:
                pages = pdf_page_texts(io.BytesIO(file_bytes))
            except Exception:
                pass

            if pages and all(p.strip() for p in pages):
                return {
                    "filename": file.filename,
                    "language": lang,
                    "source": "text",
                    "text": "\n".join(pages).strip(),
                }

        try:
            text = ocr_pdf_bytes(file_bytes, lang, force_ocr, has_text_pages=any(p.strip() for p in pages))
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"OCR failed: {e}")

        return {
            "filename": file.filename,
            "language": lang,
            "source": "ocr",
            "text": text,
        }

    elif filename.endswith(IMAGE_EXTENSIONS):
        try:
            text = ocr_image_bytes(file_bytes, lang=lang)
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"OCR failed: {e}")
        return {
            "filename": file.filename,
            "language": lang,
            "source": "ocr-image",
            "text": text,
        }
    else:
        raise HTTPException(status_code=400, detail="Unsupported file type")


@app.post("/lines")
def lines(file: UploadFile = File(...), lang: str = "eng+slk"):
    """Text lines of every page with their boxes ([x0, top, x1, bottom] in PDF points), to pick lines for /redact."""
    try:
        with pdfplumber.open(io.BytesIO(searchable_pdf(file, lang))) as doc:
            return {"pages": [
                {
                    "page": number,
                    "lines": [
                        {"text": line["text"], "bbox": [round(line[k], 2) for k in ("x0", "top", "x1", "bottom")]}
                        for line in page.extract_text_lines()
                    ],
                }
                for number, page in enumerate(doc.pages)
            ]}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Reading lines failed: {e}")


@app.post("/redact")
def redact(
    file: UploadFile = File(...),
    boxes: str = Form(...),
    lang: str = "eng+slk",
    resolution: int = 200,
):
    """The document with black boxes over the given areas (JSON [{"page": n, "bbox": [x0, top, x1, bottom]}], as
    /lines returns them). Every page is flattened to an image, so the text under a box is gone, not just covered."""
    try:
        areas = json.loads(boxes)
        with pdfplumber.open(io.BytesIO(searchable_pdf(file, lang))) as doc:
            images = []
            for number, page in enumerate(doc.pages):
                image = page.to_image(resolution=resolution)
                rects = [area["bbox"] for area in areas if area["page"] == number]
                if rects:
                    image.draw_rects(rects, fill=(0, 0, 0, 255), stroke=(0, 0, 0, 255), stroke_width=1)
                images.append(image.annotated.convert("RGB"))
        buf = io.BytesIO()
        images[0].save(buf, "PDF", resolution=resolution, save_all=True, append_images=images[1:])
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Redaction failed: {e}")
    return Response(content=buf.getvalue(), media_type="application/pdf")


@app.get("/health")
def health():
    return {"status": "ok"}
