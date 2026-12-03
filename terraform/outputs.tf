output "service_account_email" {
  description = "Least-privilege runtime service account email."
  value       = google_service_account.lingobuddy_runtime.email
}

output "cloud_run_url" {
  description = "URL of the deployed LingoBuddy Cloud Run service."
  value       = google_cloud_run_v2_service.lingobuddy.uri
}

output "artifact_registry_repo" {
  description = "Artifact Registry repository for LingoBuddy container images."
  value       = google_artifact_registry_repository.lingobuddy.id
}

output "agent_staging_bucket" {
  description = "GCS staging bucket for Vertex AI Agent Engine deployments."
  value       = google_storage_bucket.agent_staging.url
}

output "tts_secret_resource_name" {
  description = "Secret Manager resource name for the audio partner token."
  value       = google_secret_manager_secret.tts_partner_token.name
}
