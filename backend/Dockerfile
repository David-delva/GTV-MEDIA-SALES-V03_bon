# backend/Dockerfile — image Django (dev et prod). Contexte de build : racine du dépôt.
FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app/backend

COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ /app/backend/

# Production : DJANGO_SETTINGS_MODULE=gtvmediasales.settings.prod
CMD ["gunicorn", "gtvmediasales.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3", "--access-logfile", "-"]
