# One image definition for development, CI and the installed CLI.
FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 OMP_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 \
    MPLBACKEND=Agg
WORKDIR /app

FROM base AS builder
RUN apt-get update && apt-get install -y --no-install-recommends g++ \
    && rm -rf /var/lib/apt/lists/*
COPY native/ native/
COPY scripts/build_native.py scripts/
RUN python scripts/build_native.py --compiler g++
COPY pyproject.toml README.md LICENSE THIRD_PARTY_NOTICES.md ./
COPY src/ src/
ARG EXTRAS=""
RUN --mount=type=cache,target=/root/.cache/pip \
    python -m pip wheel --wheel-dir /wheels ".${EXTRAS:+[$EXTRAS]}"

FROM builder AS dev
RUN python scripts/build_native.py --panel233 --compiler g++
COPY CITATION.cff CHANGELOG.md ./
COPY legacy_sgsma/chamorro_case7_3ph.csv legacy_sgsma/
COPY scripts/ scripts/
COPY tests/ tests/
COPY web/lab/candidate.js web/lab/index.html web/lab/app.ts web/lab/
COPY web/panel/ web/panel/
COPY web/catalog/ web/catalog/
COPY assets/opendss/ieee13/case.json assets/opendss/ieee13/reference.csv assets/opendss/ieee13/
COPY examples/ examples/
COPY docs/next/ docs/next/
COPY docs/guide/ docs/guide/
COPY docs/overrides/ docs/overrides/
COPY mkdocs.yml .pre-commit-config.yaml ./
COPY .github/ .github/
RUN python -m pip install --no-cache-dir -e '.[dev]'
ENV OFB_NATIVE_LIBRARY=/app/build/native/ofb_kernels.so
ENTRYPOINT ["ofb"]
CMD ["--help"]

FROM dev AS workspace
RUN apt-get update && apt-get install -y --no-install-recommends git make \
    && rm -rf /var/lib/apt/lists/*
COPY Makefile ./
COPY docs/requirements.txt docs/requirements.txt
RUN python -m pip install --no-cache-dir -r docs/requirements.txt
ENTRYPOINT []
CMD ["bash"]

FROM base AS runtime
# Keep compilers, source checkout and installer caches out of the runtime image.
RUN --mount=type=bind,from=builder,source=/wheels,target=/wheels \
    python -m pip install --no-cache-dir --no-index --find-links=/wheels /wheels/*.whl \
    && python -m pip check
COPY --from=builder /app/build/native/ofb_kernels.so /opt/ofb/ofb_kernels.so
COPY examples/*.yaml /app/examples/
RUN useradd --create-home --uid 10001 researcher && mkdir -p /work && chown researcher /work
ENV OFB_NATIVE_LIBRARY=/opt/ofb/ofb_kernels.so HOME=/home/researcher
USER researcher
WORKDIR /work
RUN ofb version && python -c "from openfreqbench.adapters.native import NativeBackend; NativeBackend('/opt/ofb/ofb_kernels.so')"
ENTRYPOINT ["ofb"]
CMD ["--help"]
