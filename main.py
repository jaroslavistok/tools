from fastapi import FastAPI, UploadFile, File, HTTPException
import io
import subprocess
import tempfile
import pdfplumber
import pytesseract
from PIL import Image

app = FastAPI(title="OCR API")

def pdf_page_texts(pdf) -> list[str]:
    with pdfplumber.open(pdf) as doc:
        return [page.extract_text() or "" for page in doc.pages]


def ocr_pdf_bytes(pdf_bytes: bytes, lang: str, force_ocr: bool, has_text_pages: bool) -> str:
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

        # sidecar contains only OCR'd pages, so mixed PDFs are read from the output PDF
        if has_text_pages:
            return "\n".join(pdf_page_texts(out)).strip()
        with open(sidecar, encoding="utf-8") as f:
            return f.read().replace("\f", "\n").strip()


def ocr_image_bytes(image_bytes: bytes, lang: str = "eng") -> str:
    img = Image.open(io.BytesIO(image_bytes))
    return pytesseract.image_to_string(img, lang=lang).strip()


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

    elif any(filename.endswith(ext) for ext in [".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"]):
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


@app.get("/health")
def health():
    return {"status": "ok"}
