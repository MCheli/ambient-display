# Python deps live in pyproject.toml / uv.lock; `uv sync` keeps them in .venv, the interpreter the launchd plists run.
.PHONY: setup lock test run install

setup:            ## .venv from uv.lock (needs uv: brew install uv)
	uv sync --frozen

lock:             ## re-lock after editing pyproject.toml
	uv lock

test:             ## Python tests (plus the node slide tests when node is installed)
	uv run --frozen python -m unittest discover -s tests

run:              ## data server in the foreground
	uv run --frozen python server.py

install:          ## setup + load the LaunchAgents
	./install.sh
