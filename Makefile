PY := .venv/bin/python
PIP := .venv/bin/pip
PYTHONPATH := strategy:backend

.PHONY: help install data api restart web test lint format harness clean

help:
	@echo "make install  - create .venv and install Python dependencies"
	@echo "make restart  - stop the API on :8000 and start the current one"
	@echo "make data     - generate OPTIONAL synthetic data in datasets_synthetic/ (datasets/ holds the official CSVs)"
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

# A uvicorn started before a pull keeps serving the old replay format even after
# the code changes, and a second `make api` then fails because the port is taken.
# This stops whatever listens on :8000 first, then starts the current backend.
restart:
	-@lsof -ti tcp:8000 | xargs -r kill 2>/dev/null || true
	@sleep 1
	$(MAKE) api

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
