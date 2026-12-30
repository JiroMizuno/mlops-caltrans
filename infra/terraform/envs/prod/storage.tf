# Level 2 · Fluent
module "s3" {
  source = "../../modules/s3"

  name = var.project

  # DECISION: two buckets, because versioning is a per-bucket switch. Frames are
  # disposable, so a deleted frame should really be gone. Artifacts must be recoverable.
  buckets = {
    # DECISION: everything here expires. A frame worth keeping is copied to
    # artifacts/datasets/ when it is labeled, so a forgotten step can't run up cost.
    frames = { versioned = false, expire_after_days = 30 }

    # datasets/, models/, mlflow-artifacts/, argo-artifacts/, backups/
    # DECISION: no expiry on models/candidates/. The promoted model is served from
    # that path, so a 30-day rule would delete the live model.
    artifacts = { versioned = true }
  }
}
