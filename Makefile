PY := .venv/bin/python
PIP := .venv/bin/pip
PYTHONPATH := strategy:backend

.PHONY: help install data api web test lint format harness clean

help:
	@echo "make install  - create .venv and install Python dependencies"
	@echo "make data     - regenerate the reference datasets in datasets/"
	@echo "make api      - run the FastAPI backend on :8000"
	@echo "make web      - run the Vite cockpit on :3000"
	@echo "make test     - run backend + strategy tests"
	@echo "make lint     - ruff check"
	@echo "make harness  - run the organiser test.py against team_submission.py"

install:
	python3 -m venv .venv
	$(PIP) install --upgrade pip
	$(PIP) install -r requirements-dev.txt

data:
	$(PY) scripts/generate_datasets.py

api:
	PYTHONPATH=$(PYTHONPATH) $(PY) -m uvicorn race_engineer.main:app --host 0.0.0.0 --port 8000 --reload

web:
	cd frontend && npm run dev

test:
	PYTHONPATH=$(PYTHONPATH) $(PY) -m pytest

lint:
	$(PY) -m ruff check strategy backend scripts

format:
	$(PY) -m ruff format strategy backend scripts

harness:
	@if [ ! -f test.py ]; then \
		echo "The organiser harness (test.py) is supplied by BC Hacks, not this repo."; \
		echo "Place it at the repository root, then rerun make harness."; \
		exit 1; \
	fi
	$(PY) test.py --strategy team_submission.py --data-dir datasets --plots-dir eval_plots

clean:
	rm -rf eval_plots results.json
