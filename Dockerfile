FROM python:3.13-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
# Download the small embedding model and build the policy index at build time.
RUN python -m src.retrieval && useradd --create-home app && chown -R app data models
USER app
