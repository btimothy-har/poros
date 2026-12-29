---
status: active
areas: [.github/workflows, .github/deploy]
amended_by: [36]
---

## 34. A deploy is a workflow started by hand, for a tag

One GitHub Actions run builds a tag's image, publishes it and puts that version on the server. Going back is the same run
with an older tag. The owner, on 28 December 2026: "our deploy should be a workflow running on github actions", and "the
deploy action should be a one off trigger, not automatic. that accepts a version tag".

- **The runner joins the tailnet** with a tag of its own: "github urnners need to join the tailnet with the tag
  tag:github-actions". The server stays closed to the internet (decision 9).
- **The image is published** to GitHub's registry and is public, as the code is (decision 20). The owner: "building our own
  poros container feels weird but i suppose we could preload our own poros image and call that?"
- **Secrets are secrets of the repository,** with no approval step and no rule on who may start a run. Only the owner can
  write to the repository. "we will prob need to load the ssh keys into the github secret env".
- **The plain settings are a file on the server,** apart from the secrets, because the owner's Mac reads the same secrets.
- **Poros's own secrets come from drydock alone,** which keeps them in memory. The owner: "drydock is setting up secrets
  from the same environment we set up on the mac". It cannot yet, and the first deploy waits for it: "yeah thats fine, we
  wait for drydock to finish".
- **Cost:** GitHub holds a key that can log in as the app's account, and through it reach all that Poros keeps. The runs'
  logs are public, so a failure says little there, and the rest is on the server.
