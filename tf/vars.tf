variable "proxmox_endpoint" {
  type = string
}

variable "proxmox_root_password" {
  type      = string
  sensitive = true
}

variable "ssh_public_key_content" {
  type = string
  default = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIEj4WmbHfk0Ah/NwYMq9g2/WSRuLevCu8FgtJsfJDgbl"
}
