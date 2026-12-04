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
  apis = toset([
    "aiplatform.googleapis.com",
    "artifactregistry.googleapis.com",
    "cloudtrace.googleapis.com",
    "dlp.googleapis.com",
    "logging.googleapis.com",
    "run.googleapis.com",
    "secretmanager.googleapis.com",
  ])

  runtime_roles = toset([
    "roles/aiplatform.user",
    "roles/cloudtrace.agent",
    "roles/dlp.user",
    "roles/logging.logWriter",
    "roles/secretmanager.secretAccessor",
  ])
}

resource "google_project_service" "enabled" {
  for_each           = local.apis
  service            = each.value
  disable_on_destroy = false
}

resource "google_service_account" "runtime" {
  account_id   = "lingobuddy-sa"
  display_name = "LingoBuddy ADK Runtime Service Account"
  depends_on   = [google_project_service.enabled]
}

resource "google_project_iam_member" "runtime_roles" {
  for_each = local.runtime_roles
  project  = var.project_id
  role     = each.value
  member   = "serviceAccount:${google_service_account.runtime.email}"
}

resource "google_artifact_registry_repository" "lingobuddy" {
  location      = var.region
  repository_id = "lingobuddy"
  format        = "DOCKER"
  depends_on    = [google_project_service.enabled]
}

resource "google_cloud_run_v2_service" "lingobuddy" {
  name     = "lingobuddy"
  location = var.region

  template {
    service_account = google_service_account.runtime.email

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
        name  = "LINGOBUDDY_FAST_MODEL"
        value = var.fast_model
      }
      env {
        name  = "LINGOBUDDY_STORY_MODEL"
        value = var.story_model
      }
      env {
        name  = "LINGOBUDDY_ENABLE_CLOUD_TRACE"
        value = "true"
      }
    }
  }

  depends_on = [google_project_iam_member.runtime_roles]
}

output "service_account_email" {
  value = google_service_account.runtime.email
}

output "cloud_run_url" {
  value = google_cloud_run_v2_service.lingobuddy.uri
}
