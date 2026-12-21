def user_ref(user) -> dict | None:
    return {"id": user.id, "username": user.username} if user else None


def user_full(user) -> dict:
    return user_ref(user) | {
        "email": user.email,
        "role": user.role,
        "is_active": user.is_active,
        "created_at": user.created_at.isoformat(),
    }


def issue_summary(issue) -> dict:
    return {
        "id": issue.id,
        "title": issue.title,
        "category": issue.category,
        "severity": issue.severity,
        "status": issue.status,
        "reporter": user_ref(issue.reporter),
        "assignee": user_ref(issue.assignee),
        "duplicate_of_id": issue.duplicate_of_id,
        "due_date": issue.due_date.isoformat() if issue.due_date else None,
        "overdue": issue.is_overdue,
        "created_at": issue.created_at.isoformat(),
        "updated_at": issue.updated_at.isoformat(),
    }


def comment(item) -> dict:
    return {
        "id": item.id,
        "issue_id": item.issue_id,
        "author": user_ref(item.author),
        "body": item.body,
        "created_at": item.created_at.isoformat(),
    }


def attachment(item) -> dict:
    return {"id": item.id, "filename": item.filename, "size": item.size}


def triage(issue) -> dict:
    p = issue.prediction
    return {
        "prediction": p
        and {
            "category": {"value": p.category, "confidence": round(p.category_confidence, 3)},
            "severity": {"value": p.severity, "confidence": round(p.severity_confidence, 3)},
            "needs_review": p.needs_review,
            "reasons": p.review_reasons,
            "auto_applied": p.auto_applied,
            "review_status": p.review_status,
            "reviewed_by": user_ref(p.reviewed_by),
            "model_version": p.model_version,
        },
        "duplicates": [
            {
                "issue_id": d.candidate_id,
                "title": d.candidate.title,
                "score": round(d.score, 3),
                "status": d.status,
            }
            for d in issue.duplicate_candidates
        ],
    }


def issue_detail(issue) -> dict:
    return (
        issue_summary(issue)
        | {
            "description": issue.description,
            "attachments": [attachment(a) for a in issue.attachments],
        }
        | {"triage": triage(issue)}
    )
