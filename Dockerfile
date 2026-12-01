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
RUN useradd -m -u 1000 user && mkdir -p data/raw && chown -R user /app
USER user

# 1) Téléchargement du VRAI jeu YelpChi (DGL FraudYelp ; secours : copie CARE-GNN sur GitHub)
RUN python -c "import urllib.request as u; u.urlretrieve('https://data.dgl.ai/dataset/FraudYelp.zip','/tmp/y.zip')" \
 || python -c "import urllib.request as u; u.urlretrieve('https://raw.githubusercontent.com/YingtongDou/CARE-GNN/master/data/YelpChi.zip','/tmp/y.zip')"
RUN python -c "import zipfile; zipfile.ZipFile('/tmp/y.zip').extractall('/app/data/raw')" && ls -la /app/data/raw

# 2) Chargement, entraînement (baselines + GNN, explications) et graphe de connaissances
RUN ADMIN_PASSWORD=mot-de-passe-de-construction python -m fraudkg load-data \
 && ADMIN_PASSWORD=mot-de-passe-de-construction python -m fraudkg train --epochs 80 \
 && ADMIN_PASSWORD=mot-de-passe-de-construction python -m fraudkg build-kg --max-reviews 5000

# 3) Le fichier brut (200 Mo) n'est plus nécessaire
RUN rm -f /app/data/raw/YelpChi.mat /tmp/y.zip
EXPOSE 7860
CMD ["sh", "start.sh"]
