locals {
  node_name = "pve-master"
  gateway   = "10.23.4.1"
  memory    = 4096
  disk_size = 50

  vms = {
    ubuntu-0 = { ip = "10.23.4.10", cores = 2, tags = ["kubernetes-master", "rl-env"] }
    ubuntu-1 = { ip = "10.23.4.11", cores = 4, tags = ["kubernetes-worker", "rl-env"] }
    ubuntu-2 = { ip = "10.23.4.12", cores = 4, tags = ["kubernetes-worker", "rl-env"] }
  }
}

# Trap: Proxmox keeps SDN changes pending until they are applied. This applies them after a destroy.
# Source: https://registry.terraform.io/providers/bpg/proxmox/latest/docs/resources/sdn_applier
resource "proxmox_sdn_applier" "finalizer" {}

resource "proxmox_sdn_zone_simple" "rl_env" {
  id         = "rlenv"
  nodes      = [local.node_name]
  depends_on = [proxmox_sdn_applier.finalizer]
}

resource "proxmox_sdn_vnet" "rl_env" {
  id         = "vmbr2304"
  zone       = proxmox_sdn_zone_simple.rl_env.id
  alias      = "RL environment"
  depends_on = [proxmox_sdn_applier.finalizer]
}

resource "proxmox_sdn_subnet" "rl_env" {
  vnet       = proxmox_sdn_vnet.rl_env.id
  cidr       = "10.23.4.0/24"
  gateway    = local.gateway
  snat       = true
  depends_on = [proxmox_sdn_applier.finalizer]
}

resource "proxmox_sdn_applier" "rl_env" {
  depends_on = [proxmox_sdn_subnet.rl_env]

  lifecycle {
    replace_triggered_by = [
      proxmox_sdn_zone_simple.rl_env,
      proxmox_sdn_vnet.rl_env,
      proxmox_sdn_subnet.rl_env,
    ]
  }
}

resource "proxmox_download_file" "ubuntu_2404" {
  node_name          = local.node_name
  datastore_id       = "local"
  content_type       = "import"
  file_name          = "rl-env-noble-20261215.qcow2"
  url                = "https://cloud-images.ubuntu.com/noble/20261215/noble-server-cloudimg-amd64.img"
  checksum           = "8b30889c4dd7210ebb9a875fb57ea0a678064afcbeea2c73fc921352dacf8757"
  checksum_algorithm = "sha256"
  overwrite          = false
}

resource "proxmox_virtual_environment_vm" "ubuntu" {
  for_each = local.vms

  name            = each.key
  node_name       = local.node_name
  tags            = each.value.tags
  on_boot         = true
  stop_on_destroy = true

  cpu {
    cores = each.value.cores
    type  = "host"
  }

  memory {
    dedicated = local.memory
    floating  = 0
  }

  disk {
    datastore_id = "local-lvm"
    import_from  = proxmox_download_file.ubuntu_2404.id
    interface    = "virtio0"
    size         = local.disk_size
    iothread     = true
  }

  initialization {
    datastore_id = "local-lvm"

    # Trap: without this, the VM gets the Proxmox host's DNS server, which is unreachable if it is on the LAN.
    # Source: https://pve.proxmox.com/pve-docs/qm.conf.5.html (nameserver)
    dns {
      servers = ["1.1.1.1", "8.8.8.8"]
    }

    ip_config {
      ipv4 {
        address = "${each.value.ip}/24"
        gateway = local.gateway
      }
    }
    user_account {
      username = "ubuntu"
      keys     = [var.ssh_public_key_content]
    }
  }

  network_device {
    bridge = proxmox_sdn_vnet.rl_env.id
  }

  operating_system {
    type = "l26"
  }

  serial_device {}

  depends_on = [proxmox_sdn_applier.rl_env]
}

output "vm_ips" {
  value = { for name, vm in local.vms : name => vm.ip }
}
