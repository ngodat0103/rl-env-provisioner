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

resource "proxmox_network_linux_bridge" "rl_env" {
  node_name = local.node_name
  name      = "vmbr2304"
  address   = "${local.gateway}/24"
  comment   = "RL environment, isolated from the LAN"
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
    bridge = proxmox_network_linux_bridge.rl_env.name
  }

  operating_system {
    type = "l26"
  }

  serial_device {}
}

output "vm_ips" {
  value = { for name, vm in local.vms : name => vm.ip }
}
