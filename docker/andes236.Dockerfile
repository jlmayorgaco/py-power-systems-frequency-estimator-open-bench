FROM python:3.12-slim
WORKDIR /app
ENV OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
COPY pyproject.toml README.md LICENSE THIRD_PARTY_NOTICES.md ./
COPY src ./src
COPY scripts/andes236.py ./scripts/andes236.py
RUN pip install --no-cache-dir . andes==2.0.0 openpyxl
ENTRYPOINT ["python", "-m", "scripts.andes236"]
