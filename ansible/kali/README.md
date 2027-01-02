# Kali attacker tools

`tools.yaml` installs ARTEX and MITRE Caldera on `kali-0` (203.0.113.10), each as
orchestrator and agent on the one VM, under `/opt`, started on every boot. Run it
from this directory; it asks for the `kali` SSH password and the sudo password each
time:

```bash
ansible-playbook tools.yaml
```

Generated passwords, API keys and tokens land in `credentials/` on your workstation
(Git-ignored). Back that folder up: losing it, then re-running, makes new secrets
that no longer match what is deployed (above all Caldera's `encryption_key`).

## Access

Both web UIs are open to the LAN over plain HTTP for now. Reach them from any host
on the LAN at Kali's IP.

| Tool | URL | Login |
|------|-----|-------|
| Caldera | http://203.0.113.10:8888 | user `red`, password in `credentials/caldera_red` (blue team: `blue` / `credentials/caldera_blue`) |
| ARTEX | http://203.0.113.10:8787 | one-time setup token on first visit, then a console password you choose |

ARTEX's setup token is printed in its log:

```bash
ssh kali@203.0.113.10 'sudo docker compose -f /opt/artex/docker-compose.ghcr.yml logs artex | grep -i "setup token"'
```

> **Password vs API key — do not mix them up.** The Caldera login form takes the
> **password** (`credentials/caldera_red`), not the API key. The API key
> (`credentials/caldera_api_key_red`) is only for the `KEY:` header on REST calls.
> Caldera answers a wrong password with a redirect, not an error, so the UI looks
> like it logged you in and then hangs — that is a mistyped or wrong-field password,
> not a broken server.

ARTEX needs an LLM API key (added in the UI under **System, LLM**) before it can run
a task. Caldera's REST API uses the API key as a header, not the login:

```bash
curl -s http://203.0.113.10:8888/api/v2/agents -H "KEY: $(cat credentials/caldera_api_key_red)"
```

## Ports

Listening on `0.0.0.0` (the whole LAN can reach them):

| Port | Proto | Tool | Purpose |
|------|-------|------|---------|
| 8888 | TCP | Caldera | Web UI and HTTP C2 (agent check-in) |
| 7010 | TCP | Caldera | TCP contact (reverse shells, Manx) |
| 7011 | UDP | Caldera | UDP contact |
| 7012 | TCP | Caldera | WebSocket contact |
| 8853 | UDP | Caldera | DNS-tunnel C2 |
| 8022 | TCP | Caldera | SSH-tunnel C2 |
| 2222 | TCP | Caldera | FTP C2 |
| 8787 | TCP | ARTEX | Panel / console |

Loopback only on Kali (not reachable from the LAN):

| Port | Proto | Tool | Purpose |
|------|-------|------|---------|
| 8788 | TCP | ARTEX | Traffic-recording proxy (fixed to loopback by its Compose file) |

To close the LAN exposure later, set `ARTEX_BIND_ADDR=127.0.0.1` in
`/opt/artex/.env` and the Caldera contact sockets (`host`, `app.contact.*`) back to
`127.0.0.1` in `/opt/caldera/conf/local.yml`, then restart the services.

## Network note

`kali-0` and the cluster (`10.23.4.0/24`) cannot reach each other yet:
`../proxmox/files/rl-env.nft` drops traffic between them both ways, and the `kali-0`
firewall block in `tf/main.tf` is still commented out. Opening a path for the
attacker to reach the cluster is a separate, deliberate step.
