from fastapi import FastAPI, UploadFile, File, HTTPException
from typing import Optional
import io
import pdfplumber
import pytesseract
from pdf2image import convert_from_bytes
from PIL import Image

app = FastAPI(title="OCR API")

def extract_text_from_generated_pdf(pdf_bytes: bytes) -> str:
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        texts = []
        for page in pdf.pages:
            t = page.extract_text() or ""
            texts.append(t)
    return "\n".join(texts).strip()


def ocr_pdf_bytes(pdf_bytes: bytes, lang: str = "eng") -> str:
    pages = convert_from_bytes(pdf_bytes, dpi=300)
    out = []
    for page in pages:
        text = pytesseract.image_to_string(page, lang=lang)
        out.append(text)
    return "\n".join(out).strip()


def ocr_image_bytes(image_bytes: bytes, lang: str = "eng") -> str:
    img = Image.open(io.BytesIO(image_bytes))
    return pytesseract.image_to_string(img, lang=lang).strip()


@app.post("/ocr-upload")
async def ocr_upload(
    file: UploadFile = File(...),
    lang: str = "eng",
    force_ocr: bool = False,
):
    filename = (file.filename or "uploaded").lower()
    file_bytes = await file.read()

    if not file_bytes:
        raise HTTPException(status_code=400, detail="Empty file")

    if filename.endswith(".pdf"):
        if not force_ocr:
            try:
                text = extract_text_from_generated_pdf(file_bytes)
            except Exception as e:
                text = ""

            if text:
                return {
                    "filename": file.filename,
                    "language": lang,
                    "source": "text",
                    "text": text,
                }

        try:
            text = ocr_pdf_bytes(file_bytes, lang=lang)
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