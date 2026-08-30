#!/usr/bin/env bash
set -euo pipefail

git checkout main
git pull
git checkout -b ai-proposal/unknown-alarm-selfhealingpipeline-app-errorrate-ec2-instance
git apply --ignore-whitespace ops/pr-proposals/unknown-alarm-selfhealingpipeline-app-errorrate-ec2-instance/proposed_changes.patch
pytest
git status

# After human review:
# git add app/main.py tests/test_app.py
# git commit -m "Propose fix for app error rate"
# git push -u origin ai-proposal/unknown-alarm-selfhealingpipeline-app-errorrate-ec2-instance
# gh pr create --title "Propose fix for app error rate" --body-file ops/pr-proposals/unknown-alarm-selfhealingpipeline-app-errorrate-ec2-instance/PR_BODY.md
