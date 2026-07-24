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
  default = "wortz-project-352116"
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
    "compute.googleapis.com",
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
    "compute.googleapis.com",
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

# 2b. Create VPC Network in Spoke Project
resource "google_compute_network" "spoke_vpc" {
  name                    = "spoke-vpc"
  project                 = var.spoke_project_id
  auto_create_subnetworks = true
  depends_on              = [google_project_service.spoke_apis]
}

# 3. GKE Hub Cluster (`wortz-project`)
resource "google_container_cluster" "hub_cluster" {
  name                     = "hub-cluster-central"
  project                  = var.hub_project_id
  location                 = "us-west1-a"
  initial_node_count       = 1
  deletion_protection      = false
  
  ip_allocation_policy {}

  node_config {
    shielded_instance_config {
      enable_secure_boot = true
    }
  }

  workload_identity_config {
    workload_pool = "${var.hub_project_id}.svc.id.goog"
  }
  depends_on = [google_project_service.hub_apis]
}

# 4. GKE Spoke Cluster (`agent-spoke`)
resource "google_container_cluster" "spoke_cluster" {
  name                     = "spoke-cluster-agents"
  project                  = var.spoke_project_id
  location                 = "us-west1-a"
  initial_node_count       = 1
  deletion_protection      = false
  network                  = google_compute_network.spoke_vpc.name
  
  ip_allocation_policy {}

  private_cluster_config {
    enable_private_nodes    = true
    enable_private_endpoint = false
    master_ipv4_cidr_block  = "172.16.0.0/28"
  }

  node_config {
    shielded_instance_config {
      enable_secure_boot = true
    }
  }

  workload_identity_config {
    workload_pool = "${var.spoke_project_id}.svc.id.goog"
  }
  depends_on = [google_project_service.spoke_apis, google_compute_network.spoke_vpc]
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

data "google_project" "hub_project" {
  project_id = var.hub_project_id
}

# Grant GKE Hub Service Account from Hub Project permissions in Spoke Project
resource "google_project_iam_member" "gkehub_spoke_access" {
  project = var.spoke_project_id
  role    = "roles/gkehub.serviceAgent"
  member  = "serviceAccount:service-${data.google_project.hub_project.number}@gcp-sa-gkehub.iam.gserviceaccount.com"
  depends_on = [google_project_service.spoke_apis, google_project_service.hub_apis]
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
  depends_on = [google_project_iam_member.gkehub_spoke_access]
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
    management = "MANAGEMENT_AUTOMATIC"
  }
}

resource "google_gke_hub_feature_membership" "spoke_mesh_membership" {
  location   = "global"
  feature    = google_gke_hub_feature.mesh_feature.name
  membership = google_gke_hub_membership.spoke_membership.membership_id
  project    = var.hub_project_id
  mesh {
    management = "MANAGEMENT_AUTOMATIC"
  }
}
