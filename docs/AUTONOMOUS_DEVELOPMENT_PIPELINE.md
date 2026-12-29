# JARVIS Autonomous Development Pipeline

## Purpose

Provide a safe, repeatable development lane for JARVIS without touching the
currently running CreatorStudio installation. Development starts on an
isolated Git branch, is checked by Windows CI, and can be tested locally in a
separate workspace.

## Current lane

- Repository: `Mianhaiderrrr/Agent`
- Base commit: `2dbad0b9b951e9d6d595fce9e5c554c3b481cf4f`
- Development branch: `agent/autonomous-development-pipeline`
- CI: GitHub Actions on Windows with Python 3.12.
- Python checks: compileall and the complete unittest suite.
- PowerShell checks: isolated workspace path safety and workspace script validation.
- Independent CI checks run as separate jobs in parallel.

## Safety boundaries

1. CI has read-only repository permissions.
2. The workflow runs tests; it does not publish releases, deploy, or merge.
3. Local development uses a new, isolated workspace. The live
   `C:\\CreatorStudioAI\\agent` folder is never updated by the workspace
   bootstrapper.
4. Existing local uncommitted files and CreatorStudio modules are not reset,
   stashed, cleaned, deleted, or overwritten.
5. A failed test run leaves its isolated workspace and log available for
   diagnosis. It does not roll back or alter the live installation.
6. Payments, purchases, sending messages, account changes, deletion, and
   other sensitive or irreversible actions remain approval-gated.

## Local isolated workspace

After this branch is available on the PC, run the PowerShell bootstrapper from
the checked-out branch:

```powershell
& ".\\scripts\\start_dev_workspace.ps1"
```

The script clones this branch into a timestamped directory under
`%LOCALAPPDATA%\\CreatorStudioAI\\dev-workspaces`, creates a local Python
virtual environment, installs the repository's test dependencies, and runs
the complete unittest suite. It never deploys into the live agent directory.

The PC must have Git, Python 3.12, and valid GitHub access for this private
repository. No administrator rights or paid service is required.

## Promotion policy

A development workspace is not a production release. Promotion is a separate,
explicit step after:
- CI passes;
- the same regression suite passes in the isolated Windows workspace;
- integration differences between the remote repository and the PC's
  uncommitted local work have been reconciled;
- a backup and rollback plan for the exact target files has been prepared.

No automatic merge to `master`, live deployment, service restart, or removal
of existing modules is permitted by this pipeline.
