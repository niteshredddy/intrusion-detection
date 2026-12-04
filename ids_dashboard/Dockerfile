FROM python:3.12-slim

WORKDIR /app

# Install CPU-only PyTorch first to keep the container image compact.
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch \
    && pip install --no-cache-dir fastapi uvicorn[standard] python-multipart pandas numpy scikit-learn matplotlib

COPY backend/ ./backend/
COPY frontend/ ./frontend/
COPY ids_mtran/ ./ids_mtran/
COPY models/ ./models/
COPY demo_data/ ./demo_data/

ENV IDS_PUBLIC_DEMO=1 \
    IDS_WATCH_CAPTURES=0 \
    PORT=7860

EXPOSE 7860

CMD ["sh", "-c", "uvicorn backend.app:app --host 0.0.0.0 --port ${PORT:-7860}"]
