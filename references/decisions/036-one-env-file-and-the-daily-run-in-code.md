---
status: active
areas: [.github/workflows, .github/deploy, airflow]
amends: [34]
amended_by: [38]
---

## 36. The server has one env file, and the daily run's schedule and limits are code

Three parts of decision 34 changed on 30 December 2026, once the owner had set up the server's side. The rest of it holds.

- **The plain settings are in the same file as the secrets.** Decision 34 kept them apart because the owner's Mac read the
  same secrets. That reason is gone: "i've split the environments so there's poros-development (for the mac) and
  poros-production (for the production app)". To moving the settings there too: "sure, ahppy to move those settings into
  the environment". Two are left, `POROS_ROOT` and `AIRFLOW_PORT`.
- **The daily run's time, time zone, first session and cap on requests are in the DAG.** The owner: "shouldnt these just be
  the dag schedule?", and "these 4 things could just be in the dag schedule/config instead of the config file". The cap
  starts low, for the first run on the server: "put 10 in the code. then run, we release/deploy again at 900".
- **The deploy's own secrets are those of GitHub's environment `production`,** which only `main` may use, and no longer the
  repository's: `DEPLOY_SSH_KEY`, `DEPLOY_HOST`, `DEPLOY_SSH_USER` and `ENVIRONMENT_CONFIG_FILE`. The last one "is the path
  to secrets.env that we should read from", so neither the account nor the path is written into the workflow. The tailnet's
  two stay secrets of the repository.

What decision 34 waited for is there: drydock writes an app's secrets since its version 0.6.0.

- **Weighed:** a settings file on the server beside the secrets, as decision 34 had it.
- **Cost:** another cap or another time takes a new version and a deploy. And `poros capture`, run by hand on the server,
  has no cap unless it is given one.
