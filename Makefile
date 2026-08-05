PYTHON ?= python3
PRIVATE_ROOT ?=
EXPORT_ROOT ?= ../policy_comparison_exports
SOLUTION_FROM ?=
WORKSPACE ?=
LEDGER ?= autoresearch/results.tsv

.PHONY: install test validate-data validate-private debug-validation score-validation record-experiment export-development export-final score-final clean
install:
	$(PYTHON) -m pip install -r requirements.txt

test:
	$(PYTHON) -m unittest discover -s tests -v

validate-data:
	$(PYTHON) scripts/validate_dataset.py --public data/v2

validate-private:
	test -n "$(PRIVATE_ROOT)" || (echo "PRIVATE_ROOT is required" >&2; exit 2)
	$(PYTHON) scripts/validate_dataset.py --public data/v2 --private "$(PRIVATE_ROOT)/data/v2"

debug-validation:
	$(PYTHON) autoresearch/solution.py --input data/v2/validation.jsonl --output autoresearch/outputs/debug-validation.jsonl --manifest autoresearch/runs/debug-validation.manifest.json --no-llm

score-validation:
	$(PYTHON) score_autoresearch.py --gold data/v2/validation.jsonl --predictions autoresearch/outputs/validation.jsonl --manifest autoresearch/runs/validation.manifest.json --ledger "$(LEDGER)" --input-label validation --solution autoresearch/solution.py

record-experiment:
	test -n "$(WORKSPACE)" || (echo "WORKSPACE is required" >&2; exit 2)
	$(PYTHON) scripts/record_experiment.py --workspace "$(WORKSPACE)" --ledger "$(LEDGER)"

export-development:
	$(PYTHON) scripts/export_workspace.py --mode development --destination "$(EXPORT_ROOT)/development" --force

export-final:
	test -n "$(SOLUTION_FROM)" || (echo "SOLUTION_FROM is required" >&2; exit 2)
	$(PYTHON) scripts/export_workspace.py --mode final --destination "$(EXPORT_ROOT)/final" --solution-from "$(SOLUTION_FROM)" --force

score-final:
	test -n "$(PRIVATE_ROOT)" || (echo "PRIVATE_ROOT is required" >&2; exit 2)
	test -n "$(WORKSPACE)" || (echo "WORKSPACE is required" >&2; exit 2)
	test -n "$(SOLUTION_FROM)" || (echo "SOLUTION_FROM is required" >&2; exit 2)
	$(PYTHON) scripts/score_final.py --private-root "$(PRIVATE_ROOT)" --workspace "$(WORKSPACE)" --solution-from "$(SOLUTION_FROM)" --ledger "$(LEDGER)"

clean:
	rm -rf autoresearch/cache autoresearch/outputs/* autoresearch/runs/*
