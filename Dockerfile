FROM --platform=linux/amd64 python:3.12-slim

# system deps for tesseract + pdf2image + pdfplumber (needs poppler + cairo deps)
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        tesseract-ocr \
        poppler-utils \
        libjpeg62-turbo \
        zlib1g \
        # below ones help pdfplumber/pillow in some cases
        libopenjp2-7 \
        libtiff6 \
        ghostscript \
        && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt /app/requirements.txt
COPY entrypoint.sh /app/entrypoint.sh
RUN chmod +x /app/entrypoint.sh


RUN pip install --no-cache-dir -r requirements.txt

COPY main.py /app/main.py

EXPOSE 8000
#CMD ["sh", "-c", "uvicorn main:app --host $HOST --port 8000"]
ENTRYPOINT ["/app/entrypoint.sh"]