#!/usr/bin/env python3
"""Runs the Claude hooks on example commands. Nothing in the examples is executed."""
import json
import pathlib
import subprocess
import sys
import tempfile

HOOKS = pathlib.Path(__file__).resolve().parent.parent / ".claude/hooks"
VM = "ssh -i ~/.ssh/key -o BatchMode=yes ubuntu@10.23.4.10"

ALLOWED = [
    "ls -la && git status",
    "git commit -m 'Explain terraform apply and ssh host reboot'",
    "grep -rn 'terraform apply' README.md",
    "sudo apt install helm",
    "ssh-keygen -R 10.23.4.10",
    "terraform -chdir=tf plan -input=false | tail -5",
    "cd tf && terraform fmt -check && terraform validate",
    "terraform init -backend=false",
    "terraform state list",
    "terraform -version",
    "ansible-playbook network.yaml --check --diff",
    "ansible-playbook network.yaml -CD",
    "ansible-playbook -i inventory.ini cluster.yml --syntax-check",
    "ansible all -m ping",
    "ansible-inventory --graph",
    "kubectl --kubeconfig admin.conf get nodes -o wide",
    "kubectl -n kube-system logs ds/cilium",
    "kubectl apply -f x.yaml --dry-run=server",
    "kubectl config current-context",
    "helm -n monitoring list",
    "helm template ./chart | kubectl diff -f -",
    f"{VM} 'hostname; free -m | sed -n 2p; df -h / 2>/dev/null'",
    f"{VM} \"curl -m 5 -sI https://registry.k8s.io | head -1\"",
    f"{VM} 'curl -s -o /dev/null -w \"%{{http_code}}\" https://github.com'",
    f"{VM} 'ip -br addr; ip route; ip route get 1.1.1.1; sudo -n true'",
    "for h in 10 11; do timeout 9 ssh ubuntu@10.23.4.$h uptime; done",
    "ssh root@pve 'sudo nft list ruleset; systemctl status rl-env-nft; qm list; iptables -t nat -nvL'",
    "ssh -G pve",
    "rsync -a ./a/ ./b/",
]

BLOCKED = [
    "terraform apply",
    "terraform apply -help",
    "terraform -chdir=tf apply -auto-approve",
    "cd tf && terraform plan && terraform apply",
    "TF_LOG=debug terraform destroy",
    "sudo terraform import a b",
    "terraform state rm x",
    "terraform refresh",
    "bash -c 'terraform apply'",
    "echo \"terraform apply\" | bash",
    "bash <<'EOF'\nterraform apply\nEOF",
    "echo $(terraform apply)",
    "T=terraform; $T apply",
    "timeout 60 terraform apply",
    "find . -name x -exec terraform apply \\;",
    "bash deploy.sh",
    "./deploy.sh",
    "ansible-playbook network.yaml",
    "ansible-playbook network.yaml --check",
    "cd kubespray && ansible-playbook -i ../inventory.ini cluster.yml -b",
    "ansible all -m shell -a reboot",
    "kubectl apply -f x.yaml",
    "kubectl apply -f x.yaml --dry-run=none",
    "kubectl -n kube-system delete pod x",
    "kubectl exec -it x -- sh",
    "kubectl config use-context other",
    "kubectl rollout restart deploy/x",
    "helm upgrade --install x ./chart",
    "helm -n x uninstall y",
    "cilium install",
    "ssh root@pve",
    f"{VM} 'sudo reboot'",
    f"{VM} 'echo x > /etc/hosts'",
    f"{VM} 'uptime; sudo apt install -y nginx'",
    f"{VM} 'sudo systemctl restart containerd'",
    f"{VM} 'bash -c \"rm -rf /tmp/x\"'",
    f"{VM} 'curl -X POST http://x'",
    f"{VM} 'curl -sd a=b http://x'",
    f"{VM} 'sed -i s/a/b/ /etc/hosts'",
    f"{VM} 'find / -delete'",
    f"{VM} 'sudo sysctl -w net.ipv4.ip_forward=1'",
    f"{VM} 'sudo ip link set eth0 down'",
    f"{VM} bash -s < deploy.sh",
    "ssh root@pve 'qm destroy 100'",
    "ssh root@pve \"iptables -t nat -A POSTROUTING -s 10.23.4.0/24 -o vmbr0 -j MASQUERADE\"",
    "ssh root@pve 'nft -f /etc/rl-env.nft'",
    "scp x root@pve:/etc/x",
    "rsync -a ./a/ root@pve:/etc/",
    "sftp root@pve",
    "terraform apply 'unclosed",
]


def blocked(command, cwd):
    event = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": cwd})
    codes = []
    for hook in ("ansible_guard.py", "change_guard.py"):
        result = subprocess.run([sys.executable, HOOKS / hook], input=event, text=True, capture_output=True, check=False)
        if result.returncode not in (0, 2):
            raise SystemExit(f"{hook} crashed on: {command}\n{result.stderr}")
        codes.append(result.returncode)
    return 2 in codes


with tempfile.TemporaryDirectory() as folder:
    script = pathlib.Path(folder, "deploy.sh")
    script.write_text("#!/bin/bash\nterraform apply\n")
    failures = [f"should be allowed: {c}" for c in ALLOWED if blocked(c, folder)]
    failures += [f"should be blocked: {c}" for c in BLOCKED if not blocked(c, folder)]

print("\n".join(failures) or f"All {len(ALLOWED) + len(BLOCKED)} examples pass.")
sys.exit(bool(failures))
