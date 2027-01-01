#!/usr/bin/env python3
"""Claude Code PreToolUse hook: Claude may read live systems, never change them.

Allows only the read-only subcommands of terraform, kubectl, helm and cilium, and ssh only
with a remote command made of read-only programs. Anything not listed here is blocked.
Ansible is covered by ansible_guard.py, whose shell parser this hook uses.

It guards against mistakes, not a determined bypass: it cannot see a command started from
inside another program, such as a Python script.

Exit code 2 blocks the tool call and shows stderr to Claude.
"""
import json
import os
import re
import sys

import ansible_guard as shell

MENTION = re.compile(r"(?<![\w.-])(?:terraform|tofu|kubectl|helm|cilium|ssh|scp|sftp|rsync)(?![\w.-])")
RUNNERS = {"watch", "parallel", "sshpass", "strace", "script", "flock", "entr", "unbuffer", "find", "fd",
           "docker", "podman", "su", "runuser"}
SAFE_OUTPUTS = {"/dev/null", "/dev/stdout", "/dev/stderr", "1", "2", "-"}

TERRAFORM = {"init", "fmt", "validate", "plan", "show", "output", "providers", "graph", "version"}
TERRAFORM_NESTED = {"state": {"list", "show", "pull"}, "workspace": {"list", "show"}}

KUBECTL = {"get", "describe", "logs", "top", "explain", "version", "cluster-info", "api-resources",
           "api-versions", "diff", "events", "wait", "options", "completion", "help", "kustomize"}
KUBECTL_NESTED = {
    "auth": {"can-i", "whoami"},
    "config": {"view", "get-contexts", "get-clusters", "get-users", "current-context"},
    "rollout": {"status", "history"},
}
KUBECTL_DRY_RUN = {"apply", "create", "delete", "replace", "patch", "set", "scale", "label", "annotate", "run",
                   "expose", "autoscale", "taint", "drain", "cordon", "uncordon"}
HELM = {"list", "ls", "status", "get", "history", "template", "lint", "show", "inspect", "search", "version",
        "diff", "env", "help", "dependency", "dep", "pull", "repo", "verify", "completion"}
CLUSTER_VALUE_FLAGS = {
    "-n", "--namespace", "--kubeconfig", "--context", "--kube-context", "--cluster", "--user", "-s", "--server",
    "--token", "--as", "--as-group", "--request-timeout", "-v", "--v", "-o", "--output", "-l", "--selector",
}

SSH_VALUE_LETTERS = set("BbcDEeFIiJLlmOoPpQRSWw")
SSH_LOCAL_LETTERS = set("GVQ")

READ_ONLY = {
    "cat", "zcat", "head", "tail", "grep", "egrep", "fgrep", "zgrep", "ls", "stat", "file", "wc", "cut", "uniq",
    "tr", "column", "diff", "cmp", "df", "du", "free", "uptime", "uname", "whoami", "id", "groups", "echo",
    "printf", "true", "false", "test", "[", "[[", "pwd", "cd", "ps", "pgrep", "ss", "netstat", "lsof", "lsblk",
    "blkid", "findmnt", "ping", "ping6", "tracepath", "traceroute", "dig", "host", "nslookup", "getent", "which",
    "type", "md5sum", "sha256sum", "readlink", "realpath", "basename", "dirname", "jq", "sleep", "nproc", "lscpu",
    "lspci", "lsusb", "lsmod", "modinfo", "last", "who", "w", "printenv", "pveversion", "dpkg-query", "apt-cache",
    "iptables-save", "ip6tables-save", "for", "done", "fi",
}
READ_ONLY_VERBS = {
    "systemctl": {"status", "show", "cat", "list-units", "list-unit-files", "list-timers", "list-dependencies",
                  "is-active", "is-enabled", "is-failed", "get-default"},
    "apt": {"list", "show", "policy", "search"},
    "nft": {"list"},
    "qm": {"list", "config", "status", "showcmd", "pending", "listsnapshot"},
    "pct": {"list", "config", "status", "pending", "listsnapshot"},
    "pvesh": {"get", "ls", "usage"},
    "pvesm": {"status", "list", "path"},
    "pvecm": {"status", "nodes"},
    "crictl": {"ps", "pods", "images", "logs", "inspect", "inspecti", "inspectp", "stats", "info", "version"},
    "cilium": {"status", "version"},
    "resolvectl": {"status", "query", "statistics"},
    "timedatectl": {"status", "show"},
}
CHANGING_FLAGS = {
    "sort": r"-[a-zA-Z]*o|--output",
    "date": r"-[a-zA-Z]*s|--set",
    "dmesg": r"-[a-zA-Z]*[cCDEn]|--(?:clear|read-clear|console)",
    "journalctl": r"--(?:vacuum|rotate|flush|sync|relinquish|smart-relinquish|update-catalog|setup-keys)",
    "find": r"-(?:delete|exec|ok|fprint|fls)",
    "sed": r"-[a-zA-Z]*i|--in-place",
    "dpkg": r"(?!-[lsLS]$|--(?:list|status|listfiles|search)$)-",
    "sysctl": r"-[a-zA-Z]*[wpf]|--(?:write|load|system)|[^-].*=",
    "iptables": r"-[ADIRFXNPZE]|--(?!list|line-numbers|numeric|verbose|table)",
}
CHANGING_FLAGS["ip6tables"] = CHANGING_FLAGS["iptables"]
CURL_VALUE_LETTERS = set("AbCcDdEeFHhKmoPQrTtUuwXxYyz")
CURL_CHANGING = re.compile(r"--(?:data|form|json|upload-file|config|cookie-jar|dump-header|remote-name|quote)")


class Blocked(Exception):
    """The command may change a live system."""


def positionals(args, value_flags=frozenset()):
    words, i = [], 0
    while i < len(args) and args[i] != "--":
        if args[i] in value_flags:
            i += 1
        elif not args[i].startswith("-"):
            words.append(args[i])
        i += 1
    return words + [""] * 2


def check_verb(name, words, allowed, nested):
    verb, action = words[0], words[1]
    if not verb or verb in allowed or action in nested.get(verb, ()):
        return
    if verb in nested:
        raise Blocked(f"'{name} {verb} {action}'".replace(" '", "'") + " is not on the read-only list")
    raise Blocked(f"'{name} {verb}' is not on the read-only list")


def check_terraform(args):
    check_verb("terraform", positionals(args), TERRAFORM, TERRAFORM_NESTED)


def check_kubectl(args):
    words = positionals(args, CLUSTER_VALUE_FLAGS)
    if words[0] in KUBECTL_DRY_RUN and {"--dry-run=client", "--dry-run=server"} & set(args):
        return
    check_verb("kubectl", words, KUBECTL, KUBECTL_NESTED)


def check_helm(args):
    check_verb("helm", positionals(args, CLUSTER_VALUE_FLAGS), HELM, {})


def check_curl(args):
    i = 0
    while i < len(args):
        arg, value = args[i], None
        if arg.startswith("--"):
            option, has_value, value = arg.partition("=")
            if CURL_CHANGING.match(option):
                raise Blocked(f"curl {option} sends data or writes a file")
            letter = {"--request": "X", "--output": "o"}.get(option)
            if letter and not has_value:
                i += 1
                value = args[i] if i < len(args) else ""
            check_curl_value(letter, value)
        elif arg.startswith("-"):
            for position, letter in enumerate(arg[1:], start=2):
                if letter in "dFTKcDOQ":
                    raise Blocked(f"curl -{letter} sends data or writes a file")
                if letter in CURL_VALUE_LETTERS:
                    value = arg[position:]
                    if not value:
                        i += 1
                        value = args[i] if i < len(args) else ""
                    check_curl_value(letter, value)
                    break
        i += 1


def check_curl_value(letter, value):
    if letter == "X" and value not in ("GET", "HEAD"):
        raise Blocked(f"curl sends a {value} request")
    if letter == "o" and value not in SAFE_OUTPUTS:
        raise Blocked("curl writes a file")


def check_ip(args):
    words = positionals(args)
    if words[1] not in ("", "show", "list", "ls", "get"):
        raise Blocked(f"'ip {words[0]} {words[1]}' is not on the read-only list")


def check_remote(text, depth=0):
    """Raise Blocked unless every program in a remote command only reads."""
    if depth > shell.MAX_DEPTH:
        raise ValueError("nested too deeply")
    commands, nested = shell.parse(text)
    for inner in nested:
        check_remote(inner, depth + 1)
    for command in commands:
        if set(command.outputs) - SAFE_OUTPUTS:
            raise Blocked("the remote command writes a file")
        words = shell.unwrap(command.words)
        if not words:
            continue
        name, args = os.path.basename(words[0]), words[1:]
        if name in READ_ONLY:
            continue
        if name in shell.SHELLS and len(args) >= 2 and re.fullmatch(r"-[a-z]*c", args[0]):
            check_remote(args[1], depth + 1)
        elif name in TOOLS:
            TOOLS[name](args)
        elif name in READ_ONLY_VERBS:
            check_verb(name, positionals(args), READ_ONLY_VERBS[name], {})
        elif name in CHANGING_FLAGS:
            changing = next((a for a in args if re.match(CHANGING_FLAGS[name], a)), None)
            if changing:
                raise Blocked(f"'{name} {changing}' can change the remote host")
        elif name == "curl":
            check_curl(args)
        elif name == "ip":
            check_ip(args)
        elif name in ("hostname", "mount"):
            if any(not a.startswith("-") for a in args):
                raise Blocked(f"'{name}' with an argument can change the remote host")
        else:
            raise Blocked(f"the remote program '{name}' is not on the read-only list")


def check_ssh(args):
    i = 0
    while i < len(args) and args[i].startswith("-"):
        for position, letter in enumerate(args[i][1:], start=2):
            if letter in SSH_LOCAL_LETTERS:
                return
            if letter in SSH_VALUE_LETTERS:
                i += 0 if args[i][position:] else 1
                break
        i += 1
    remote = args[i + 1:]
    while remote and remote[0].startswith("-"):
        remote = remote[2:] if remote[0][-1] in SSH_VALUE_LETTERS else remote[1:]
    if not remote:
        raise Blocked("ssh without a command opens an interactive session")
    check_remote(" ".join(remote))


def check_copy(args):
    if any(re.match(r"[^/]+:", a) for a in args if not a.startswith("-")):
        raise Blocked("it copies files to or from another machine")


def check_sftp(_args):
    raise Blocked("sftp opens a session that can change files on another machine")


def check_cilium(args):
    check_verb("cilium", positionals(args, CLUSTER_VALUE_FLAGS), READ_ONLY_VERBS["cilium"], {})


TOOLS = {
    "terraform": check_terraform, "tofu": check_terraform, "kubectl": check_kubectl, "helm": check_helm,
    "cilium": check_cilium, "ssh": check_ssh, "scp": check_copy, "rsync": check_copy, "sftp": check_sftp,
}


class Checker:
    def __init__(self, cwd):
        self.cwd = cwd

    def check(self, text, depth=0):
        if depth > shell.MAX_DEPTH:
            raise ValueError("nested too deeply")
        commands, nested = shell.parse(text)
        for inner in nested:
            self.check(inner, depth + 1)
        for command in commands:
            self.check_command(command, commands, text, depth)

    def check_command(self, command, commands, text, depth):
        words = shell.unwrap(command.words)
        if not words:
            return
        program, args = words[0], words[1:]
        name = os.path.basename(program)
        if name in TOOLS:
            TOOLS[name](args)
        elif "$" in program or shell.SUBSTITUTION in program:
            if MENTION.search(text):
                raise Blocked("the program name is only known when the command runs")
        elif name in shell.SHELLS:
            self.check_shell(command, args, commands, depth)
        elif name == "eval":
            self.check(" ".join(args), depth + 1)
        elif name in ("source", "."):
            self.check_file((args or [""])[0], depth)
        elif name == "cd":
            if args and "$" not in args[0] and shell.SUBSTITUTION not in args[0]:
                self.cwd = os.path.join(self.cwd, os.path.expanduser(args[0]))
        elif name in RUNNERS:
            for i, arg in enumerate(args):
                if os.path.basename(arg) in TOOLS:
                    TOOLS[os.path.basename(arg)](args[i + 1:])
                    break
                if re.search(r"\s", arg) and MENTION.search(arg):
                    self.check(arg, depth + 1)
        elif "/" in program:
            self.check_file(program, depth)

    def check_shell(self, command, args, commands, depth):
        i = 0
        while i < len(args) and args[i][:1] in ("-", "+"):
            if not args[i].startswith("--") and "c" in args[i][1:]:
                rest = [a for a in args[i + 1:] if not a.startswith("-")]
                return self.check(rest[0], depth + 1) if rest else None
            if args[i] == "-s":
                args = []
                break
            i += 2 if args[i] in ("-o", "+o", "-O", "--rcfile", "--init-file") else 1
        if i < len(args):
            return self.check_file(args[i], depth)
        for path in command.inputs:
            self.check_file(path, depth)
        for other in commands:
            for text in other.bodies + [w for w in other.words if re.search(r"\s", w)]:
                if MENTION.search(text):
                    self.check(text, depth + 1)
        return None

    def check_file(self, path, depth):
        full = os.path.join(self.cwd, os.path.expanduser(path))
        if not os.path.isfile(full) or os.path.getsize(full) > shell.MAX_SCRIPT:
            return
        with open(full, "rb") as handle:
            data = handle.read()
        if b"\0" in data[:1024]:
            return
        script = data.decode("utf-8", "replace")
        first = script.split("\n", 1)[0]
        if first.startswith("#!") and not re.search(r"\b(?:ba|z|da|k)?sh\b", first):
            return
        if MENTION.search(script):
            self.check(script, depth + 1)


def block(reason):
    print(
        f"Blocked by the project's change check: {reason}.\n"
        "Claude may only read live systems here. The user runs every command that changes Proxmox, the VMs "
        "or the cluster.\n"
        "Do not reword the command or work around this. Give the user the exact command to run themselves, "
        "and say what it will change.",
        file=sys.stderr,
    )
    sys.exit(2)


def main():
    raw = sys.stdin.read()
    text = raw
    try:
        event = json.loads(raw)
        text = (event.get("tool_input") or {}).get("command") or ""
        Checker(event.get("cwd") or os.getcwd()).check(text)
    except Blocked as reason:
        block(reason)
    except Exception as error:
        if MENTION.search(text):
            block(f"could not understand this command ({type(error).__name__}: {error})")


if __name__ == "__main__":
    main()
