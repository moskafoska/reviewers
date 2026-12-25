# Setting up the alien review's runner

`scripts/alien-review` runs one pass in a sandbox. `--check` and `--merge` need only `python3`; a pass needs
all of this, and fails (exit 2) where any is missing.

## The host

- Linux, with `bubblewrap` (`bwrap`) allowed to make user namespaces. On Ubuntu 24.04 and later,
  AppArmor needs a profile for it:

  ```bash
  sudo apt-get install --no-install-recommends -y bubblewrap
  printf 'abi <abi/4.0>,\ninclude <tunables/global>\nprofile bwrap /usr/bin/bwrap flags=(unconfined) {\n  userns,\n}\n' \
    | sudo tee /etc/apparmor.d/bwrap-alien-review >/dev/null
  sudo apparmor_parser -r /etc/apparmor.d/bwrap-alien-review
  ```

- `python3` at `/usr/bin/python3` (3.9 or later, standard library only), `git`, `openssl`, and the
  system's CA bundle at `/etc/ssl/certs/ca-certificates.crt` (Debian and Ubuntu's path).

## The reviewers

Each is its maker's CLI, as a single executable in `~/.local/bin`, signed in as the user who runs
the review. The sandbox gets a dummy token; a proxy outside it reads the real login from the file
below and adds it to each request.

| Reviewer | CLI | Login the proxy reads | Model |
|---|---|---|---|
| Astra | `~/.local/bin/codex`, with `codex-code-mode-host` beside it | `~/.codex/auth.json` (a ChatGPT sign-in) | `gpt-6-astra` |
| Fable | `~/.local/bin/claude` | `~/.config/claude/oauth-token`, a file holding a Claude Code OAuth token, such as `claude setup-token` prints, mode 600 | `claude-fable-5-2` |
| Gemini | `~/.local/bin/agy` | `~/.gemini/antigravity-cli/antigravity-oauth-token` | `gemini-4-neon-<effort>` |

Check that your logins can use these models: a CLI that does not know its model fails the pass with
exit 2. A change by one maker needs the other two's; one by a person alone needs all three. The
models, their makers and the lineups are in `scripts/alien_review/lineup.py`, the CLIs' flags in
`scripts/alien_review/run.py`; the hosts and paths each CLI may reach are the allowlists at the top
of `scripts/alien_review/proxy.py`. A CLI release that changes its API paths is refused by the proxy
until its allowlist says so: the pass's `-proxy.log` names what was refused.

The proxy refreshes the ChatGPT and Google logins when they are about to expire, and writes them
back to those files. Check that this use of each CLI's login fits its maker's terms for you.

## What the sandbox holds

No network but a loopback bridge to the proxy; a throwaway home; `/usr` and the CA bundle,
read-only; the pass's folder (the export, the diff, the request, the records it is given),
read-only; one folder to answer in. One review at a time per login: a second waits.

A pass's working folder is under `~/.cache/alien-review/`. It is removed when the pass succeeds,
and kept, with its logs, when it fails.
