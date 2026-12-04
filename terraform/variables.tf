variable "project_id" {
  description = "Google Cloud project ID where LingoBuddy resources are provisioned."
  type        = string
}

variable "region" {
  description = "GCP region for Cloud Run and Artifact Registry."
  type        = string
  default     = "us-central1"
}

variable "vertex_model_location" {
  description = "Vertex AI Gemini endpoint location ('global' recommended for Gemini 3.x)."
  type        = string
  default     = "global"
}

variable "container_image" {
  description = "Container image URI for the LingoBuddy Cloud Run service."
  type        = string
  default     = "us-central1-docker.pkg.dev/example-project/lingobuddy/lingobuddy:latest"
}

variable "fast_model" {
  description = "Fast Gemini model for the coordinator."
  type        = string
  default     = "gemini-3.5-flash-lite"
}

variable "story_model" {
  description = "Higher-capability Gemini model for Japanese storytelling."
  type        = string
  default     = "gemini-3.8-flash"
}
