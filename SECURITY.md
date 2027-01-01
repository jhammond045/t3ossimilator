# Report a security problem

Use **Report a vulnerability** on the repository’s [Security page](https://github.com/jhammond045/t3ossimilator/security) to keep the report private while a fix is prepared. Include the distribution and version, what happened and how to reproduce it.

Review and redact attachments first. The plan and journal can reveal hostnames, account names and local paths. Avoid sending entire run directories. They contain logs and copies of private files.

If the problem also exists in the original files under `src/t3ossimilator/payload/t3os`, check [our changes](docs/upstream.patch). Report issues in unchanged upstream code through the [t3os security process](https://github.com/pingdotgg/t3os/blob/main/SECURITY.md). If you’re unsure where the problem belongs, report it here.

Only the latest release receives fixes. See [Security choices](docs/SECURITY-CHOICES.md) for intentional changes and their risks.
