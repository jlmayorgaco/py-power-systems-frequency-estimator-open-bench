FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir andes==2.0.0 openpyxl
COPY . /app
RUN pip install --no-cache-dir --no-deps .
ENV OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
ENTRYPOINT ["python", "-m", "scripts.andes236"]
