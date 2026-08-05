VENV ?= .venv
PYTHON ?= $(VENV)/bin/python
BOOTSTRAP_PYTHON ?= python3
PRIVATE_ROOT ?= ../policy_comparison_private
NOTE ?=

.PHONY: install test show-example experiment holdout-baseline holdout-final reset
install:
	$(BOOTSTRAP_PYTHON) -m venv "$(VENV)"
	$(PYTHON) -m pip install -r requirements.txt

test:
	$(PYTHON) -m unittest discover -s tests -v

show-example:
	$(PYTHON) runner.py show-example

experiment:
	$(PYTHON) runner.py experiment --note "$(NOTE)"

holdout-baseline:
	$(PYTHON) judge.py baseline --private-root "$(PRIVATE_ROOT)"

holdout-final:
	$(PYTHON) judge.py final --private-root "$(PRIVATE_ROOT)"

reset:
	git restore --source=HEAD -- solution.py results.tsv
	rm -rf .demo
