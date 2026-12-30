# Level 2 · Fluent
# Private data buckets: never public, HTTPS only, encrypted, cleaned up automatically.

terraform {
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }
}

# --- The buckets ------------------------------------------------------------

# DECISION: random suffix, as in bootstrap/state.tf. Bucket names are unique across
# all AWS customers, and the account ID must stay out of a public repo.
resource "random_id" "suffix" {
  byte_length = 4 # 8 hex chars
}

resource "aws_s3_bucket" "this" {
  for_each = var.buckets

  bucket = "${var.name}-${each.key}-${random_id.suffix.hex}"

  # DECISION: nothing in this repo can recreate the frames or the test set. This
  # stops a bad change at plan time, before any bucket setting has been removed.
  lifecycle {
    prevent_destroy = true
  }
}

# --- Access: no ACLs, no public access, HTTPS only --------------------------

resource "aws_s3_bucket_ownership_controls" "this" {
  for_each = aws_s3_bucket.this

  bucket = each.value.id

  # ACLs off: IAM and the bucket policy are the only two places access is decided.
  rule {
    object_ownership = "BucketOwnerEnforced"
  }
}

resource "aws_s3_bucket_public_access_block" "this" {
  for_each = aws_s3_bucket.this

  bucket = each.value.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

data "aws_iam_policy_document" "https_only" {
  for_each = aws_s3_bucket.this

  statement {
    sid       = "DenyInsecureTransport"
    effect    = "Deny"
    actions   = ["s3:*"]
    resources = [each.value.arn, "${each.value.arn}/*"] # the bucket and its objects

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
}

resource "aws_s3_bucket_policy" "this" {
  for_each = aws_s3_bucket.this

  bucket = each.value.id
  policy = data.aws_iam_policy_document.https_only[each.key].json

  # S3 rejects two bucket-level changes at the same moment, so go one at a time.
  depends_on = [aws_s3_bucket_public_access_block.this]
}

# --- Data protection and cleanup --------------------------------------------

resource "aws_s3_bucket_server_side_encryption_configuration" "this" {
  for_each = aws_s3_bucket.this

  bucket = each.value.id

  # DECISION: AES256, not a customer-managed KMS key; same reasoning as ECR and state.
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_versioning" "this" {
  for_each = { for name, bucket in var.buckets : name => bucket if bucket.versioned }

  bucket = aws_s3_bucket.this[each.key].id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "this" {
  for_each = var.buckets

  bucket = aws_s3_bucket.this[each.key].id

  rule {
    id     = "cleanup"
    status = "Enabled"

    filter {} # whole bucket

    # Present only when the bucket sets expire_after_days.
    dynamic "expiration" {
      for_each = each.value.expire_after_days == null ? [] : [each.value.expire_after_days]

      content {
        days = expiration.value
      }
    }

    # Old versions are billed like live objects. No effect on an unversioned bucket.
    noncurrent_version_expiration {
      noncurrent_days = var.old_version_retention_days
    }

    # Parts of a failed large upload are billed but don't show up in `aws s3 ls`.
    abort_incomplete_multipart_upload {
      days_after_initiation = var.incomplete_upload_cleanup_days
    }
  }

  # Rules about old versions need versioning to be in place first.
  depends_on = [aws_s3_bucket_versioning.this]
}
