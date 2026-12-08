terraform {
  backend "s3" {
    key = "bootstrap/terraform.tfstate"   # each stack sets only its own key
  }
}
