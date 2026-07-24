terraform {
  required_version = ">= 1.5.0"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 5.20.0"
    }
  }
}

variable "hub_project_id" {
  type    = string
  default = "wortz-project"
}

variable "spoke_project_id" {
  type    = string
  default = "agent-spoke"
}

variable "region" {
  type    = string
  default = "us-central1"
}

provider "google" {
  project = var.hub_project_id
  region  = var.region
}

# 1. Enable Required Cloud APIs on Hub (`wortz-project`)
resource "google_project_service" "hub_apis" {
  for_each = toset([
    "container.googleapis.com",
    "gkehub.googleapis.com",
    "mesh.googleapis.com",
    "multiclusterservicediscovery.googleapis.com",
    "dns.googleapis.com",
    "cloudtrace.googleapis.com"
  ])
  project            = var.hub_project_id
  service            = each.key
  disable_on_destroy = false
}

# 2. Enable Required Cloud APIs on Spoke (`agent-spoke`)
resource "google_project_service" "spoke_apis" {
  for_each = toset([
    "container.googleapis.com",
    "gkehub.googleapis.com",
    "mesh.googleapis.com",
    "multiclusterservicediscovery.googleapis.com",
    "cloudtrace.googleapis.com"
  ])
  project            = var.spoke_project_id
  service            = each.key
  disable_on_destroy = false
}

# 3. GKE Hub Cluster (`wortz-project`)
resource "google_container_cluster" "hub_cluster" {
  name                     = "hub-cluster-central"
  project                  = var.hub_project_id
  location                 = var.region
  initial_node_count       = 3
  deletion_protection      = false
  workload_identity_config {
    workload_pool = "${var.hub_project_id}.svc.id.goog"
  }
  depends_on = [google_project_service.hub_apis]
}

# 4. GKE Spoke Cluster (`agent-spoke`)
resource "google_container_cluster" "spoke_cluster" {
  name                     = "spoke-cluster-agents"
  project                  = var.spoke_project_id
  location                 = var.region
  initial_node_count       = 3
  deletion_protection      = false
  workload_identity_config {
    workload_pool = "${var.spoke_project_id}.svc.id.goog"
  }
  depends_on = [google_project_service.spoke_apis]
}

# 5. Fleet Membership for Hub Cluster
resource "google_gke_hub_membership" "hub_membership" {
  provider      = google
  project       = var.hub_project_id
  membership_id = "hub-cluster-central-membership"
  endpoint {
    gke_cluster {
      resource_link = "//container.googleapis.com/${google_container_cluster.hub_cluster.id}"
    }
  }
  authority {
    issuer = "https://container.googleapis.com/v1/${google_container_cluster.hub_cluster.id}"
  }
}

# 6. Fleet Membership linking Spoke Project to Hub Project Fleet
resource "google_gke_hub_membership" "spoke_membership" {
  provider      = google
  project       = var.hub_project_id # Connected to Hub fleet host
  membership_id = "spoke-cluster-agents-membership"
  endpoint {
    gke_cluster {
      resource_link = "//container.googleapis.com/${google_container_cluster.spoke_cluster.id}"
    }
  }
  authority {
    issuer = "https://container.googleapis.com/v1/${google_container_cluster.spoke_cluster.id}"
  }
}

# 7. Managed Cloud Service Mesh Feature on Fleet
resource "google_gke_hub_feature" "mesh_feature" {
  name     = "servicemesh"
  project  = var.hub_project_id
  location = "global"
  depends_on = [
    google_gke_hub_membership.hub_membership,
    google_gke_hub_membership.spoke_membership
  ]
}

resource "google_gke_hub_feature_membership" "hub_mesh_membership" {
  location   = "global"
  feature    = google_gke_hub_feature.mesh_feature.name
  membership = google_gke_hub_membership.hub_membership.membership_id
  project    = var.hub_project_id
  mesh {
    management = "MANAGED"
  }
}

resource "google_gke_hub_feature_membership" "spoke_mesh_membership" {
  location   = "global"
  feature    = google_gke_hub_feature.mesh_feature.name
  membership = google_gke_hub_membership.spoke_membership.membership_id
  project    = var.hub_project_id
  mesh {
    management = "MANAGED"
  }
}
