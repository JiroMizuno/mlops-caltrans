# Level 2 · Fluent
# S3 bucket that stores Terraform state for every stack (bootstrap, envs/prod).
# Locking uses S3 native lock files (use_lockfile), so there is no DynamoDB table.

locals {
  # DECISION: random suffix instead of the account ID, so the bucket name
  # (which appears in backend.hcl, logs and error messages) doesn't leak it.
  state_bucket_name = "${var.project}-tfstate-${random_id.state_suffix.hex}"

  noncurrent_version_retention_days = 90 # how long old state versions are kept
  noncurrent_versions_to_keep       = 10 # always keep at least this many old versions
  incomplete_upload_cleanup_days    = 7
  min_tls_version                   = "1.2"
}

resource "random_id" "state_suffix" {
  byte_length = 4 # 8 hex chars
}

# --- The bucket -------------------------------------------------------------

resource "aws_s3_bucket" "state" {
  bucket = local.state_bucket_name

  # DECISION: losing this bucket means losing track of every resource Terraform
  # manages. Block `terraform destroy` from deleting it; removing this line
  # is a deliberate, reviewable change.
  lifecycle {
    prevent_destroy = true
  }
}

# --- Access: no ACLs, no public access, TLS only ----------------------------

resource "aws_s3_bucket_ownership_controls" "state" {
  bucket = aws_s3_bucket.state.id

  # DECISION: ACLs disabled; access is controlled only by IAM + bucket policy.
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_public_access_block" "state" {
  bucket = aws_s3_bucket.state.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

data "aws_iam_policy_document" "state_tls_only" {
  statement {
    sid       = "DenyInsecureTransport"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [aws_s3_bucket.state.arn, "${aws_s3_bucket.state.arn}/*"]

    principals {
      type        = "*"
      identifiers = ["*"]
    }

    condition {
      test     = "Bool"
      variable = "aws:SecureTransport"
      values   = ["false"]
    }
  }

  statement {
    sid       = "DenyOldTls"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [aws_s3_bucket.state.arn, "${aws_s3_bucket.state.arn}/*"]

    principals {
      type        = "*"
      identifiers = ["*"]
    }

    condition {
      test     = "NumericLessThan"
      variable = "s3:TlsVersion"
      values   = [local.min_tls_version]
    }
  }
}

resource "aws_s3_bucket_policy" "state" {
  bucket = aws_s3_bucket.state.id
  policy = data.aws_iam_policy_document.state_tls_only.json

  # Apply the public access block first so S3 never sees two conflicting
  # bucket-level changes at once.
  depends_on = [aws_s3_bucket_public_access_block.state]
}

# --- Data protection: versioning, encryption, cleanup -----------------------

resource "aws_s3_bucket_versioning" "state" {
  bucket = aws_s3_bucket.state.id

  # DECISION: every state write keeps the previous version, so a corrupted or
  # bad write can be rolled back by restoring an older object version.
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "state" {
  bucket = aws_s3_bucket.state.id

  # DECISION: SSE-S3 (AES256) instead of a customer-managed KMS key. A CMK costs
  # ~$1/month plus requests and adds key-policy work; with one admin and no
  # cross-account access it adds little. Revisit if state must be readable
  # only by specific roles.
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "state" {
  bucket = aws_s3_bucket.state.id

  rule {
    id     = "expire-old-state-versions"
    status = "Enabled"

    filter {} # whole bucket

    noncurrent_version_expiration {
      noncurrent_days           = local.noncurrent_version_retention_days
      newer_noncurrent_versions = local.noncurrent_versions_to_keep
    }

    abort_incomplete_multipart_upload {
      days_after_initiation = local.incomplete_upload_cleanup_days
    }
  }

  # Lifecycle rules on noncurrent versions need versioning to exist first.
  depends_on = [aws_s3_bucket_versioning.state]
}
