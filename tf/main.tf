locals {
  node_name = "pve-master"
  gateway   = "10.23.4.1"
  memory    = 4096
  disk_size = 50

  red_gateway = "203.0.113.1"
  kali_ip     = "203.0.113.10"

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
  on_boot         = false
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

  # VMs are started and stopped by hand.
  lifecycle {
    ignore_changes = [started]
  }
}

output "vm_ips" {
  value = { for name, vm in local.vms : name => vm.ip }
}


### Attacker emulator environment


resource "proxmox_sdn_zone_simple" "red" {
  id         = "redzone"
  nodes      = [local.node_name]
  depends_on = [proxmox_sdn_applier.finalizer]
}

resource "proxmox_sdn_vnet" "red" {
  id         = "rednet"
  zone       = proxmox_sdn_zone_simple.red.id
  alias      = "Red zone"
  depends_on = [proxmox_sdn_applier.finalizer]
}

# 203.0.113.0/24 is reserved for documentation (RFC 5737), so it looks public but is never routed.
resource "proxmox_sdn_subnet" "red" {
  vnet       = proxmox_sdn_vnet.red.id
  cidr       = "203.0.113.0/24"
  gateway    = local.red_gateway
  snat       = true
  depends_on = [proxmox_sdn_applier.finalizer]
}

resource "proxmox_sdn_applier" "red" {
  depends_on = [proxmox_sdn_subnet.red]

  lifecycle {
    replace_triggered_by = [
      proxmox_sdn_zone_simple.red,
      proxmox_sdn_vnet.red,
      proxmox_sdn_subnet.red,
    ]
  }
}

resource "proxmox_download_file" "kali" {
  node_name          = local.node_name
  datastore_id       = "local"
  content_type       = "iso"
  file_name          = "kali-linux-2026.4-installer-amd64.iso"
  url                = "https://kali.download/base-images/kali-2026.4/kali-linux-2026.4-installer-amd64.iso"
  checksum           = "d5adef136e9d94ab207dd4d12418907b839692ceb759516cd2eeb65bef7da56e"
  checksum_algorithm = "sha256"
  overwrite          = false
  upload_timeout     = 3600
}

resource "proxmox_virtual_environment_vm" "kali" {
  name            = "kali-0"
  description     = "Attacker VM for testing the defense agent. Expected tools: ARTEX, MITRE Caldera. IP: ${local.kali_ip}"
  node_name       = local.node_name
  tags            = ["attacker", "red-zone"]
  on_boot         = false
  stop_on_destroy = true
  boot_order      = ["virtio0", "ide3"]

  cpu {
    cores = 4
    type  = "host"
  }
  memory {
    dedicated = 8192
    floating  = 0
  }
  disk {
    datastore_id = "local-lvm"
    interface    = "virtio0"
    size         = 120
    iothread     = false
  }
  cdrom {
    file_id   = proxmox_download_file.kali.id
    interface = "ide3"
  }
  network_device {
    bridge   = proxmox_sdn_vnet.red.id
    firewall = true
  }
  operating_system {
    type = "l26"
  }

  depends_on = [proxmox_sdn_applier.red]

  # VMs are started and stopped by hand.
  lifecycle {
    ignore_changes = [started]
  }
}

# Isolation for kali-0. Uncomment and apply when its tools are ready.
#
# # VM firewalls do nothing while the datacenter firewall is off. Skip this resource if it is already on.
# # ACCEPT keeps the Proxmox host reachable as it is today; the default is DROP.
# resource "proxmox_virtual_environment_cluster_firewall" "this" {
#   enabled       = true
#   input_policy  = "ACCEPT"
#   output_policy = "ACCEPT"
# }
#
# resource "proxmox_virtual_environment_firewall_options" "kali" {
#   node_name     = local.node_name
#   vm_id         = proxmox_virtual_environment_vm.kali.vm_id
#   enabled       = true
#   input_policy  = "DROP"
#   output_policy = "DROP"
#   depends_on    = [proxmox_virtual_environment_firewall_rules.kali]
# }
#
# resource "proxmox_virtual_environment_firewall_rules" "kali" {
#   node_name = local.node_name
#   vm_id     = proxmox_virtual_environment_vm.kali.vm_id
#
#   # Trap: 10.23.4.1 is the Proxmox host itself, so this must come before the subnet rule.
#   rule {
#     type    = "out"
#     action  = "DROP"
#     dest    = local.gateway
#     comment = "Block the Proxmox host"
#   }
#   rule {
#     type    = "out"
#     action  = "ACCEPT"
#     dest    = "10.23.4.0/24"
#     comment = "Attack the cluster"
#   }
#   rule {
#     type    = "in"
#     action  = "ACCEPT"
#     source  = "10.23.4.0/24"
#     comment = "Caldera agents and reverse shells"
#   }
#   rule {
#     type    = "in"
#     action  = "ACCEPT"
#     source  = "192.168.1.0/24"
#     comment = "Workstation access"
#   }
# }
