variable "name" {
  type    = string
  default = "bugtracker"
}

variable "region" {
  type    = string
  default = "eu-west-2"
}

variable "github_repository" {
  type        = string
  description = "owner/repository that is allowed to deploy"
}

variable "domain" {
  type        = string
  default     = ""
  description = "DNS name pointing at the instance. Enables HTTPS."
}

variable "allowed_cidrs" {
  type        = list(string)
  default     = []
  description = "Who may connect when there is no domain, e.g. [\"203.0.113.4/32\"]"
}

variable "instance_type" {
  type    = string
  default = "t3.small"
}

variable "backup_days" {
  type    = number
  default = 1
}

variable "create_oidc_provider" {
  type        = bool
  default     = true
  description = "Set false if this AWS account already trusts GitHub's OIDC provider."
}
