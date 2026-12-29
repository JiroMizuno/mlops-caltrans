#!/bin/bash
# Level 2 · Fluent
# First-boot script for the throwaway ONNX benchmark node (Amazon Linux 2023, arm64).
set -euo pipefail

# DECISION: safety stop. The node is launched with shutdown behaviour "terminate", so
# this deletes it after 90 minutes even if the laptop sleeps or cleanup is forgotten.
shutdown -h +90

dnf install -y python3.12
sudo -u ec2-user python3.12 -m venv /home/ec2-user/venv
sudo -u ec2-user /home/ec2-user/venv/bin/pip install --quiet \
  onnxruntime numpy opencv-python-headless
