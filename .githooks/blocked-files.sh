#!/bin/sh
# Reads file paths on stdin and fails if any of them must never be in Git.
blocked=$(grep -E '(\.tfstate|\.tfvars)|(^|/)(artifacts|credentials)/|(^|/)admin\.conf$|(^|/)id_(rsa|ed25519)[^/]*$|\.(pem|key)$' | sort -u)
if [ -n "$blocked" ]; then
    echo "Blocked: these files can contain secrets:" >&2
    echo "$blocked" | sed 's/^/  /' >&2
    exit 1
fi
