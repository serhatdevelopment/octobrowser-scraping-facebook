.PHONY: install run test lint format demo verify clean help

PY := python3

help:
	@echo "Common targets:"
	@echo "  make install   – install deps + Playwright Chromium"
	@echo "  make verify    – preflight: can we reach Octo + the profile?"
	@echo "  make run       – start the FastAPI app on :8000"
	@echo "  make demo      – verify then run (for live demos)"
	@echo "  make test      – run pytest"
	@echo "  make lint      – ruff + black --check"
	@echo "  make format    – ruff --fix + black"
	@echo "  make clean     – drop local DB, artifacts, caches"

install:
	$(PY) -m pip install -e ".[dev]"
	$(PY) -m playwright install chromium

run:
	$(PY) -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

test:
	$(PY) -m pytest -v

lint:
	$(PY) -m ruff check app tests
	$(PY) -m black --check app tests

format:
	$(PY) -m ruff check --fix app tests
	$(PY) -m black app tests

verify:
	$(PY) scripts/verify_octo.py

demo: verify run

clean:
	rm -rf artifacts/ poc.db .pytest_cache .ruff_cache
	find . -type d -name "__pycache__" -exec rm -rf {} +
