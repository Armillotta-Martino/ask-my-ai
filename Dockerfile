# Raspberry Pi 4 (arm64) e PC (amd64).
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    FASTEMBED_CACHE_PATH=/modelli DATA_DIR=/data
RUN useradd --uid 1000 --create-home app && mkdir -p /data /modelli && chown app:app /data /modelli
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
USER app
# Il modello entra nell'immagine: si scarica solo alla prima build.
RUN python -c "from fastembed import TextEmbedding; TextEmbedding('sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2')"
COPY app.py prova.py valuta.py schede.md domande_test.txt ./
# Se una scheda e' scritta male la build si ferma e resta attiva la versione di prima.
RUN python -c "import app; print(len(app.leggi_schede(open('schede.md', encoding='utf-8').read())), 'schede ok')"
EXPOSE 8000
HEALTHCHECK --interval=60s --timeout=10s --start-period=90s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/salute', timeout=8)" || exit 1
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
