# Security Checks

This document explains how automated security checks work in this repository, what they look for, and how to run them locally.

## Overview

The repository uses a GitHub Actions workflow defined in `.github/workflows/security.yml`. It runs in a clean Ubuntu environment with read-only repository permissions (`contents: read`) and performs two main checks:

1. **Dependency Vulnerability Audit (`pip-audit`)** — Checks installed Python packages against known vulnerability databases.
2. **Static Code Analysis (`bandit`)** — Scans the project's Python source code for common security issues and unsafe patterns.

## When It Runs

The security workflow is triggered automatically or manually in the following situations:

* **On a schedule:** Every Monday at 06:00 UTC.
* **On push:** Whenever changes are pushed to `main` or `feat/ai-and-mcp-support`.
* **On pull request:** Whenever a pull request is opened or updated.
* **Manually:** Anytime from the **Actions** tab on GitHub using `workflow_dispatch`.

## What Each Step Does

1. **Checkout & Python Setup**  
   Downloads the repository and sets up Python `3.12` on `ubuntu-latest`.

2. **Install Linux Dependencies**  
   Installs system libraries required to build and install `wxPython` and multimedia dependencies on Ubuntu (`libgtk-3-dev`, `libsdl2-2.0`, `libwxgtk3.2-dev`).

3. **Install Project Dependencies**  
   Upgrades `pip` and `wheel`, installs `attrdict3`, and installs the packages listed in `requirements.txt` (pulling prebuilt `wxPython` wheels for Ubuntu 24.04).

4. **Install Security Tools**  
   Installs `pip-audit` and `bandit`.

5. **Audit Dependencies (`pip-audit`)**  
   Inspects the installed Python environment and reports any packages with publicly disclosed security vulnerabilities (CVEs).

6. **Scan Python Code (`bandit`)**  
   Runs:
   ```bash
   bandit -r trelby scripts -ll -ii
