# LingoBuddy (Minimal Japanese Kids Edition)

**LingoBuddy** is a compact, kid-safe Japanese learning companion built with the **Google Agent Development Kit (ADK)**. With mascot *Mochi the Space-Cat*, children ages 6 to 12 practice Japanese words in short roleplay adventures, earn XP stars stored in SQLite, save favorite topics, and request parent approval before redeeming rewards.

> **Synthetic Demo Notice:** All starter vocabulary words, profiles, and rewards in this public repository are synthetic toy data with no personal data or hardcoded credentials.

## Project structure

```text
lingobuddy/
├── lingobuddy/
│   ├── __init__.py       # Exports app and root_agent for ADK
│   ├── agent.py          # Coordinator (3.5 Flash-Lite) + Story Guide (3.8 Flash)
│   ├── observability.py  # Structured JSON logs, Intent/Outcome, OpenTelemetry spans, PII redaction
│   └── tools.py          # 4 Japanese vocab, XP, interest, and parent-approval tools (SQLite)
├── tests/
│   ├── test_lingobuddy.py # Offline unit tests (tools, routing, tracing, PII scrubbing)
│   └── eval/
│       ├── lingobuddy_golden.evalset.json # ADK golden dataset for regression evaluation
│       ├── test_config.json               # ADK evaluation metric thresholds
│       └── test_eval_suite.py             # Offline + live ADK AgentEvaluator harness
├── terraform/
│   ├── main.tf                            # GCP APIs, IAM service account, Artifact Registry, Cloud Run
│   ├── variables.tf                       # Region, Vertex global endpoint, and model variables
│   └── terraform.tfvars.example
├── .env.example
└── pyproject.toml
```

## Quickstart

1. Install dependencies:

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -e ".[dev]"
   ```

2. Configure Vertex AI authentication (no API key required):

   ```bash
   cp .env.example .env
   gcloud auth application-default login
   gcloud auth application-default set-quota-project YOUR_GCP_PROJECT_ID
   ```

   Update `GOOGLE_CLOUD_PROJECT` in `.env` and keep `GOOGLE_CLOUD_LOCATION=global`.

3. Start the ADK Web UI:

   ```bash
   adk web --host 0.0.0.0 --port 8000
   ```

   Open `http://localhost:8000` and select **`lingobuddy`**.

## Demo prompts to try

- *"Let's play a Japanese ramen shop adventure with Mochi the cat!"*
- *"Remember I love dinosaurs and space rockets!"*
- *"I said 'arigatou' to Chef Tanuki! Record my practice."*
- *"Can I spend 20 XP stars on an extra bedtime story?"* (Triggers ADK parent confirmation.)

## Run tests, linting, and golden evaluations

```bash
# Lint + offline unit tests + golden dataset regression checks
ruff check lingobuddy tests
pytest

# Live LLM regression evaluation via ADK CLI (uses Vertex AI / Gemini credentials)
adk eval lingobuddy tests/eval/lingobuddy_golden.evalset.json \
  --config_file_path tests/eval/test_config.json \
  --print_detailed_results
```

## Deploy to Google Cloud (Terraform and ADK CLI)

1. Provision required Google Cloud APIs, a least-privilege service account, Artifact Registry, and Cloud Run with Terraform:

   ```bash
   cp terraform/terraform.tfvars.example terraform/terraform.tfvars
   # Update project_id in terraform/terraform.tfvars
   terraform -chdir=terraform init
   terraform -chdir=terraform plan
   terraform -chdir=terraform apply
   ```

2. Deploy directly with the ADK CLI (`adk deploy cloud_run`):

   ```bash
   adk deploy cloud_run \
     --project="$GOOGLE_CLOUD_PROJECT" \
     --region="us-central1" \
     --service_name=lingobuddy \
     --with_ui \
     lingobuddy
   ```
