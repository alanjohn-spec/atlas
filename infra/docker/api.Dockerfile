# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
FROM python:3.11-slim
WORKDIR /srv
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY packages/atlas_core packages/atlas_core
COPY apps/api apps/api
RUN pip install --no-cache-dir ./packages/atlas_core ./apps/api
WORKDIR /srv/apps/api
USER nobody
EXPOSE 8100
CMD ["sh", "-c", "alembic upgrade head && uvicorn --factory atlas_api.main:app --host 0.0.0.0 --port 8100"]
