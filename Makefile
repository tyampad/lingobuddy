.PHONY: install lint test eval web run deploy-cloud-run deploy-agent-engine tf-validate

PYTHON ?= .venv/bin/python
ADK ?= .venv/bin/adk
PYTEST ?= .venv/bin/pytest
RUFF ?= .venv/bin/ruff

install:
	python3 -m venv .venv
	.venv/bin/pip install --upgrade pip
	.venv/bin/pip install -e ".[dev]"

lint:
	$(RUFF) check lingobuddy tests runner.py deploy.py

test:
	$(PYTEST)

eval:
	$(ADK) eval lingobuddy tests/eval/lingobuddy_golden.evalset.json \
		--config_file_path tests/eval/test_config.json \
		--print_detailed_results

web:
	$(ADK) web --host 0.0.0.0 --port 8000

run:
	$(PYTHON) runner.py

deploy-cloud-run:
	$(ADK) deploy cloud_run \
		--project=$${GOOGLE_CLOUD_PROJECT:?Set GOOGLE_CLOUD_PROJECT} \
		--region=$${LINGOBUDDY_DEPLOY_REGION:-us-central1} \
		--service_name=lingobuddy \
		--with_ui \
		lingobuddy

deploy-agent-engine:
	$(PYTHON) deploy.py

tf-validate:
	terraform -chdir=terraform init -backend=false
	terraform -chdir=terraform validate
