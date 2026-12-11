# Deploying to AWS

Creates one EC2 instance (Caddy + app), a private RDS PostgreSQL 16 with pgvector, an ECR
repository, secrets in SSM Parameter Store, CloudWatch logs and a GitHub deploy role.
There is no SSH; use Session Manager.

**This costs money** while it exists (EC2, RDS, storage, public IP). Check current prices
for your region and set an AWS Budget alert.

The configuration passes `tofu validate`, but **it has not been applied to a real AWS
account**. Read the plan before approving it.

## Steps

1. Install Terraform (or OpenTofu) and the AWS CLI, then sign in (`aws configure sso`).
2. Push this project to your GitHub repository.
3. Create `deploy/aws/terraform.tfvars`:

   ```hcl
   github_repository = "your-name/BugTracker"
   region            = "eu-west-2"
   # Either a domain (public HTTPS) ...
   domain = "bugs.example.com"
   # ... or no domain, reachable only from your own address (plain HTTP):
   # allowed_cidrs = ["203.0.113.4/32"]
   ```

4. Run `terraform -chdir=deploy/aws init`, then `plan`, then `apply`.
5. With a domain, point its A record at the `public_ip` output.
6. In GitHub, under *Settings → Secrets and variables → Actions → Variables*, add:

   | Variable | Value |
   |---|---|
   | `AWS_ROLE_ARN` | `github_role_arn` output |
   | `AWS_REGION` | your region |
   | `ECR_REPOSITORY` | `ecr_repository` output |
   | `EC2_INSTANCE_ID` | `instance_id` output |

7. Run the **Deploy to AWS** workflow. Later pushes to `main` deploy automatically.
8. Create the first admin:

   ```bash
   aws ssm start-session --target <instance_id>
   cd /opt/bugtracker
   CID=$(sudo docker ps -qf name=web)
   sudo docker exec -it $CID flask --app bugtracker create-user yourname you@example.com
   ```

## Know before you rely on it

- Without a domain, passwords travel unencrypted. Use that only for a short test.
- Public registration is off in production; set `ALLOW_REGISTRATION` in `deploy/deploy.sh`
  if you want it. Admins can then only manage existing accounts, so create others with
  `create-user --role reporter`.
- Terraform state contains the generated secrets. Keep it private, ideally in an encrypted
  S3 backend.
- If your account already has GitHub's OIDC provider, set `create_oidc_provider = false`.
- Changing files under `deploy/` replaces the instance on the next `apply`; redeploy after.
- Prometheus and Grafana are part of the local Compose setup only.
- **Rollback:** run `/opt/bugtracker/deploy.sh <earlier-commit-sha>` on the instance.
  Database migrations are not reversed automatically.
- **Remove everything:** set `deletion_protection = false` on the database, `apply`, then
  `destroy`.
