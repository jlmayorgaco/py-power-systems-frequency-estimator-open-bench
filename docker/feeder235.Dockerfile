FROM python:3.11-slim
WORKDIR /app
COPY pyproject.toml README.md LICENSE THIRD_PARTY_NOTICES.md ./
COPY src ./src
COPY scripts/feeder235.py ./scripts/feeder235.py
COPY assets/opendss/ieee13/case.json assets/opendss/ieee13/reference.csv ./assets/opendss/ieee13/
RUN pip install --no-cache-dir '.[opendss]'
ENTRYPOINT ["python", "-m", "scripts.feeder235"]
