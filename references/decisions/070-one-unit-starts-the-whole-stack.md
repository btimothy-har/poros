---
status: active
areas: [systemd, .github/deploy]
---

## 70. One systemd unit starts and stops the whole stack

The owner decided on 1 January 2027 that the server's stack starts from a systemd user unit, `poros.service`, in the app's account. drydock expects that of every app: it stops and starts the whole account, and calls no unit. Until then a deploy
started the containers by hand, and podman's own `podman-restart.service` started them again after a reboot, but not after the move to another volume. How it works is in [deploying](../deploying.md#the-unit).

- **One unit around the compose file, and not one for each container.** The compose file already says what there is, what waits for what and what healthy means. A unit for each container would say it all a second time, in podman's own format (Quadlet), while the
  Mac goes on using the compose file, so the two would drift apart.
- **Cost:** systemd knows the stack only as a whole. One container can't be restarted or read through it, and a container that dies comes back by podman's `restart: always`, and not by the unit.
- **Only the unit starts the stack:** at boot, after a move and in a deploy, which installs the unit of its version and starts that. A deploy switches `podman-restart.service` off, because two would start the stack twice.
- **A stop may take 90 seconds,** of the 5 minutes that drydock gives. Writers get 20 seconds and then the databases 35, and what is left is killed. A capture, a load or an admission is cut off and not waited for: each can take far longer
  than any stop may, and the next run goes on from what was finished.

**Chosen by the agent who built it:**

- **Each start makes the containers anew,** from the files and images of the deployed version. An old container remembers the settings that it was made with, so a stack that is started again could differ from the one that a deploy makes.
- **Each start runs `poros migrate`.** So a deploy and a boot are the same start. Nothing changes where nothing is new.
- **A start that fails takes everything down and is tried again,** without end. A broken version therefore goes up and down until somebody deploys another, and a fault that passes needs nobody.
- **A tag from before the unit gets today's,** so that going back does not bring the old way back.
