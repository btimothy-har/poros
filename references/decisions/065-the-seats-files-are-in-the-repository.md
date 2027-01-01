---
status: active
areas: [seats, core/poros/thinking, .github/deploy]
amends: [60]
---

## 65. The seats' files are in the repository, and a deploy brings them

The owner decided on 1 January 2027 that the seats' files are public, and live in plain text in the repository, in `seats/`. This reverses decision [60](060-a-seat-is-a-file-with-recorded-versions.md) in where the files are. The rest of it stands: a seat
is a file, each change of it is a recorded version, and a turn points at its version. How it works is in [the thinking side](../thinking.md#a-seat).

- **Why:** a seat's file holds no secret. Every version of a prompt is then public, with its date, before the results that it led to. And git is their backup, which a folder on the server would not have.
- **Weighed: encrypted files,** and not taken.
- **Cost:** it cannot be taken back, and a change of a prompt is a pull request and a deploy.

**Chosen by the agent who built it:** the server reads the files from what a deploy copies beside `compose.yml`, and not from inside the image. `compose.yml` and the files then come from the same copy of one tag, and are replaced together. An image that is
published already is used as it is, so it could be older than the tag's files, and today it is built from `core/` alone.
