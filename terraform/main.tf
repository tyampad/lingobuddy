terraform {
  required_version = ">= 1.6.0"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 6.0"
    }
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
}

locals {
  required_apis = toset([
    "aiplatform.googleapis.com",
    "artifactregistry.googleapis.com",
    "cloudtrace.googleapis.com",
    "dlp.googleapis.com",
    "firestore.googleapis.com",
    "logging.googleapis.com",
    "run.googleapis.com",
    "secretmanager.googleapis.com",
    "telemetry.googleapis.com",
  ])
}

resource "google_project_service" "enabled_apis" {
  for_each           = local.required_apis
  service            = each.value
  disable_on_destroy = false
}

# Least-privilege runtime service account for LingoBuddy
resource "google_service_account" "lingobuddy_runtime" {
  account_id   = "${var.service_name}-sa"
  display_name = "LingoBuddy ADK Agent Runtime Service Account"
  description  = "Least-privilege identity for LingoBuddy on Cloud Run or Vertex AI Agent Engine."
  depends_on   = [google_project_service.enabled_apis]
}

locals {
  runtime_roles = toset([
    "roles/aiplatform.user",
    "roles/cloudtrace.agent",
    "roles/datastore.user",
    "roles/dlp.user",
    "roles/logging.logWriter",
    "roles/secretmanager.secretAccessor",
  ])
}

resource "google_project_iam_member" "lingobuddy_runtime_roles" {
  for_each = local.runtime_roles
  project  = var.project_id
  role     = each.value
  member   = "serviceAccount:${google_service_account.lingobuddy_runtime.email}"
}

resource "google_artifact_registry_repository" "lingobuddy" {
  location      = var.region
  repository_id = var.service_name
  description   = "Container images for the LingoBuddy ADK agent"
  format        = "DOCKER"
  depends_on    = [google_project_service.enabled_apis]
}

# Secret Manager containers (secret versions are populated out-of-band, never in Terraform state)
resource "google_secret_manager_secret" "tts_partner_token" {
  secret_id = var.tts_secret_id
  replication {
    auto {}
  }
  depends_on = [google_project_service.enabled_apis]
}

resource "google_secret_manager_secret" "gemini_api_key" {
  secret_id = var.gemini_secret_id
  replication {
    auto {}
  }
  depends_on = [google_project_service.enabled_apis]
}

resource "google_firestore_database" "lingobuddy_state" {
  name        = var.firestore_database_name
  location_id = var.firestore_location
  type        = "FIRESTORE_NATIVE"
  depends_on  = [google_project_service.enabled_apis]
}

resource "google_storage_bucket" "agent_staging" {
  name                        = "${var.project_id}-${var.service_name}-staging"
  location                    = var.region
  uniform_bucket_level_access = true
  force_destroy               = true
  depends_on                  = [google_project_service.enabled_apis]
}

resource "google_cloud_run_v2_service" "lingobuddy" {
  name     = var.service_name
  location = var.region
  ingress  = "INGRESS_TRAFFIC_INTERNAL_LOAD_BALANCER"

  template {
    service_account = google_service_account.lingobuddy_runtime.email

    scaling {
      min_instance_count = 0
      max_instance_count = var.max_instances
    }

    containers {
      image = var.container_image

      env {
        name  = "GOOGLE_GENAI_USE_VERTEXAI"
        value = "TRUE"
      }
      env {
        name  = "GOOGLE_CLOUD_PROJECT"
        value = var.project_id
      }
      env {
        name  = "GOOGLE_CLOUD_LOCATION"
        value = var.vertex_model_location
      }
      env {
        name  = "LINGOBUDDY_USE_SECRET_MANAGER"
        value = "true"
      }
      env {
        name  = "LINGOBUDDY_TTS_SECRET_ID"
        value = google_secret_manager_secret.tts_partner_token.secret_id
      }
      env {
        name  = "LINGOBUDDY_ENABLE_CLOUD_TRACE"
        value = "true"
      }
      env {
        name  = "LINGOBUDDY_ENABLE_CLOUD_DLP"
        value = tostring(var.enable_cloud_dlp)
      }
      env {
        name  = "LINGOBUDDY_FAST_MODEL"
        value = var.fast_model
      }
      env {
        name  = "LINGOBUDDY_STORY_MODEL"
        value = var.story_model
      }

      resources {
        limits = {
          cpu    = "2"
          memory = "1Gi"
        }
      }
    }
  }

  depends_on = [
    google_project_iam_member.lingobuddy_runtime_roles,
    google_secret_manager_secret.tts_partner_token,
  ]
}
