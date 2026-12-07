# Security

Please report a vulnerability privately, through GitHub's
[private vulnerability reporting](https://github.com/Leonxu6/dealora/security/advisories/new), not in a
public issue. We aim to answer within a week.

What is in scope: this repository's code (the plugin, the scripts, the workbench overlay and patch, the
Docker setup). Issues in the agent runtime itself belong to
[its project](https://github.com/NousResearch/hermes-agent/security).

How Dealora is meant to be run, so you can judge an issue against it:

- The workbench listens on 127.0.0.1 and signs you in with one-use links. In Docker it listens on all
  interfaces behind a password; put it behind HTTPS before exposing it.
- The webhook for buyer replies listens on 127.0.0.1 only, and every request must carry an HMAC signature.
- Her API key lives in her profile's `.env`. Guardrails refuse tool calls that touch the databases, the
  runtime's command line or secret files, and dangerous shell commands wait for a person's approval.
