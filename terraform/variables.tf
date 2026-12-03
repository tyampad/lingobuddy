variable "project_id" {
  description = "Google Cloud project ID where LingoBuddy resources will be provisioned."
  type        = string
}

variable "region" {
  description = "Primary GCP region for regional infrastructure (Cloud Run, Artifact Registry, staging bucket)."
  type        = string
  default     = "us-central1"
}

variable "vertex_model_location" {
  description = "Vertex AI Gemini model endpoint location ('global' recommended for Gemini 3.x/4.x, or 'us'/'eu')."
  type        = string
  default     = "global"
}

variable "service_name" {
  description = "Logical service name prefix for LingoBuddy resources."
  type        = string
  default     = "lingobuddy"
}

variable "container_image" {
  description = "Container image URI for the Cloud Run LingoBuddy service."
  type        = string
  default     = "us-central1-docker.pkg.dev/example-project/lingobuddy/lingobuddy:latest"
}

variable "fast_model" {
  description = "Low-latency Gemini model for SRS triage, memory recall, rewards, and critique."
  type        = string
  default     = "gemini-3.5-flash-lite"
}

variable "story_model" {
  description = "Higher-capability Gemini model for creative bilingual roleplay storytelling."
  type        = string
  default     = "gemini-3.8-flash"
}

variable "tts_secret_id" {
  description = "Secret Manager ID for optional external pronunciation audio partner token."
  type        = string
  default     = "lingobuddy-audio-partner-token"
}

variable "gemini_secret_id" {
  description = "Secret Manager ID for optional Gemini API key fallback."
  type        = string
  default     = "lingobuddy-gemini-api-key"
}

variable "firestore_database_name" {
  description = "Name of the Firestore database for production learner state."
  type        = string
  default     = "lingobuddy-state"
}

variable "firestore_location" {
  description = "Firestore multi-region or regional location."
  type        = string
  default     = "nam5"
}

variable "max_instances" {
  description = "Maximum Cloud Run autoscaling instances."
  type        = number
  default     = 3
}

variable "enable_cloud_dlp" {
  description = "Enable Google Cloud DLP API alongside local child-PII regex scrubbing."
  type        = bool
  default     = false
}
