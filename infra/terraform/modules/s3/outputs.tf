output "bucket_names" {
  description = "Short name => real bucket name, for uploads and app config."
  value       = { for name, bucket in aws_s3_bucket.this : name => bucket.bucket }
}

output "bucket_arns" {
  description = "Short name => ARN, for the least-privilege node policies in iam.tf."
  value       = { for name, bucket in aws_s3_bucket.this : name => bucket.arn }
}
