# State lives in an Infomaniak Object Storage bucket (S3 API), encrypted by OpenTofu before
# upload (TF_ENCRYPTION, see .github/workflows/infra-apply.yml). The bucket, endpoint and
# keys are given at `tofu init` time: -backend-config=... or the AWS_* variables.
terraform {
  backend "s3" {
    key                         = "heipy/prod.tfstate"
    region                      = "us-east-1" # unused by Infomaniak, required by the client
    use_path_style              = true
    skip_credentials_validation = true
    skip_region_validation      = true
    skip_requesting_account_id  = true
    skip_metadata_api_check     = true
    skip_s3_checksum            = true
  }
}
