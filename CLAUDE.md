# RL environment

Three Proxmox VMs running Kubernetes through Kubespray, on their own network (10.23.4.0/24).

## Rules

**Never change a live system.** The user runs every command that changes Proxmox, the VMs or the cluster. Give them the exact command and say what it will change.

Claude may run:

- `terraform fmt`, `validate`, `plan`, `show` and `state list`
- `ansible-playbook` with `--check --diff`, or `--syntax-check`. Tasks with `check_mode: false` run for real even with `--check`
- `kubectl` and `helm` reads, and `kubectl` with `--dry-run=client` or `--dry-run=server`
- `ssh` with a read-only remote command

The hooks in `.claude/hooks/` block the rest. If one blocks a command, do not work around it.

- Commit only when asked, and never with `--no-verify`.
- Do not edit `.claude/` unless asked. After changing a guard, run `python3 scripts/test_guards.py`.

## Layout

| Path | Owns |
|------|------|
| `tf/` | VMs, and the SDN network with SNAT. The state is a local file that Git ignores |
| `ansible/proxmox` | Firewall on the Proxmox host that isolates the VMs from the LAN |
| `ansible/kubernetes` | Kubespray inventory and settings |
| `kubespray/` | Submodule pinned to one commit. Do not edit or update it |
| `.githooks/` | Secret checks on commit and push |

The deploy order is in [README.md](README.md).
