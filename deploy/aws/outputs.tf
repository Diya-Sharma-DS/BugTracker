output "public_ip" { value = aws_eip.app.public_ip }
output "instance_id" { value = aws_instance.app.id }
output "ecr_repository" { value = aws_ecr_repository.app.name }
output "github_role_arn" { value = aws_iam_role.github.arn }
