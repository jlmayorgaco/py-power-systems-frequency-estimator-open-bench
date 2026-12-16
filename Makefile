# ===== OpenFreqBench Makefile =====
.PHONY: type docs bench-smoke default help venv install dev smoke unit test lint lint-fix typecheck run-smoke clean

# ---- Config ----
PY      ?= python3
VENV    ?= .venv-ofb
PIP     := $(VENV)/bin/pip
PYBIN   ?= $(if $(wildcard $(VENV)/bin/python),$(VENV)/bin/python,$(PY))
TEST_PATHS ?= $(TESTS)/
OUT ?= artifacts/frame-smoke
OFB     := $(VENV)/bin/ofb
SRC     := src
TESTS   := tests

default: smoke

help:
	@echo "Targets:"
	@echo "  venv       create local $(VENV)"
	@echo "  install    pip install -e . into venv"
	@echo "  dev        pip install -e .[dev] into venv"
	@echo "  smoke      run smoke tests (fast, < 30s)"
	@echo "  unit       run unit tests"
	@echo "  test       run all tests"
	@echo "  lint       ruff check"
	@echo "  lint-fix   ruff check --fix"
	@echo "  typecheck  mypy"
	@echo "  run-smoke  ofb run examples/quick_smoke.yaml"
	@echo "  clean      remove local test and type caches"

venv:
	$(PY) -m venv $(VENV)
	@echo ">> venv created at $(VENV)"

install: venv
	$(PIP) install --upgrade pip
	$(PIP) install -e .
	@echo ">> installed openfreqbench into $(VENV)"

dev: venv
	$(PIP) install --upgrade pip
	$(PIP) install -e ".[dev]"
	@echo ">> installed openfreqbench[dev] into $(VENV)"

smoke:
	$(PYBIN) -m pytest $(TESTS)/smoke/ -v --tb=short

unit:
	$(PYBIN) -m pytest $(TESTS)/unit/ -v --tb=short

test:
	$(PYBIN) -m pytest $(TEST_PATHS) -v --tb=short

lint:
	$(PYBIN) -m ruff check $(SRC)/ $(TESTS)/

lint-fix:
	$(PYBIN) -m ruff check --fix $(SRC)/ $(TESTS)/

typecheck:
	$(PYBIN) -m mypy $(SRC)/openfreqbench --ignore-missing-imports

run-smoke:
	$(OFB) run examples/quick_smoke.yaml

type: typecheck

docs:
	$(PYBIN) -m mkdocs build --strict

bench-smoke:
	$(PYBIN) scripts/profile_estimators.py --output "$(OUT)"

clean:
	rm -rf -- .pytest_cache .mypy_cache .ruff_cache
	@echo ">> cleaned"
