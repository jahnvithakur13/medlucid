# Stage 1: build the React UI
FROM node:22-slim AS ui
WORKDIR /ui
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: FastAPI backend that also serves the built UI
FROM python:3.12-slim
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY backend backend
COPY --from=ui /ui/dist frontend/dist
WORKDIR /app/backend
ENV PYTHONUNBUFFERED=1
# SEED_DEMO=true creates the demo accounts (public password!) - for a review demo only.
CMD ["sh", "-c", "if [ \"$SEED_DEMO\" = true ]; then python seed_demo.py; fi; exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
