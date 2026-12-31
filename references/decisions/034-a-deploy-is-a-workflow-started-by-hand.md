---
status: active
areas: [.github/workflows, .github/deploy]
amended_by: [36]
---

## 34. A deploy is a workflow started by hand, for a tag

One GitHub Actions run builds a tag's image, publishes it and puts that version on the server. Going back is the same run
with an older tag. The owner decided on 28 December 2026
that a deploy is a workflow on GitHub Actions, started once by hand and never by itself, that takes a version tag.

- **The runner joins the tailnet** with a tag of its own, `tag:github-actions`, as the owner asked. The server stays
  closed to the internet (decision 9).
- **The image is published** to GitHub's registry and is public, as the code is (decision 20). The owner found building an image
  of Poros's own odd, and suggested that it be preloaded and called.
- **Secrets are secrets of the repository,** with no approval step and no rule on who may start a run. Only the owner can
  write to the repository. The owner expected the SSH keys to go into GitHub's secrets.
- **The plain settings are a file on the server,** apart from the secrets, because the owner's Mac reads the same secrets.
- **Poros's own secrets come from drydock alone,** which keeps them in memory. The owner said
  that drydock was being set up to deliver secrets from the same environment as on the Mac. It cannot yet, and the owner
  agreed that the first deploy waits for it.
- **Cost:** GitHub holds a key that can log in as the app's account, and through it reach all that Poros keeps. The runs'
  logs are public, so a failure says little there, and the rest is on the server.
