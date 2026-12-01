FROM python:3.11-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app/src PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 ALLOW_EMBED_HF=1
WORKDIR /app
COPY requirements.txt requirements-ml.txt ./
RUN pip install -r requirements.txt \
 && pip install --extra-index-url https://download.pytorch.org/whl/cpu -r requirements-ml.txt
COPY src ./src
COPY ontology ./ontology
COPY frontend ./frontend
COPY start.sh ./
RUN useradd -m -u 1000 user && mkdir -p data && chown -R user /app
USER user
# Démo préparée à la construction (données SYNTHÉTIQUES, entraînement, graphe de connaissances)
RUN ADMIN_PASSWORD=mot-de-passe-de-construction python -m fraudkg demo --n 4000
EXPOSE 7860
CMD ["sh", "start.sh"]
