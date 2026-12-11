import io

from flask import Response, current_app, g, jsonify, request, send_file, url_for

from bugtracker.api import api, serializers
from bugtracker.api.helpers import body
from bugtracker.errors import Invalid
from bugtracker.schemas import (
    CommentIn,
    DuplicateReviewIn,
    IssueCreate,
    IssueQuery,
    IssueUpdate,
    ReviewIn,
    TriagePreviewIn,
)
from bugtracker.security.auth import require_auth
from bugtracker.services import issues, triage

STAFF = ("developer", "admin")


@api.get("/issues")
@require_auth()
def list_issues():
    query = IssueQuery.model_validate(request.args.to_dict())
    page = issues.list_issues(query)
    return jsonify(
        items=[serializers.issue_summary(i) for i in page.items],
        page=query.page,
        per_page=query.per_page,
        total=page.total,
        pages=page.pages,
    )


@api.post("/issues")
@require_auth()
def create_issue():
    issue = issues.create_issue(g.user, body(IssueCreate))
    location = url_for("api.get_issue", issue_id=issue.id)
    return jsonify(serializers.issue_detail(issue)), 201, {"Location": location}


@api.get("/issues/<int:issue_id>")
@require_auth()
def get_issue(issue_id):
    return jsonify(serializers.issue_detail(issues.get_issue(issue_id)))


@api.patch("/issues/<int:issue_id>")
@require_auth()
def update_issue(issue_id):
    issue = issues.update_issue(g.user, issues.get_issue(issue_id), body(IssueUpdate))
    return jsonify(serializers.issue_detail(issue))


@api.delete("/issues/<int:issue_id>")
@require_auth("admin")
def delete_issue(issue_id):
    issues.delete_issue(g.user, issues.get_issue(issue_id))
    return "", 204


@api.get("/issues/<int:issue_id>/comments")
@require_auth()
def list_comments(issue_id):
    issue = issues.get_issue(issue_id)
    return jsonify(items=[serializers.comment(c) for c in issue.comments])


@api.post("/issues/<int:issue_id>/comments")
@require_auth()
def add_comment(issue_id):
    issue = issues.get_issue(issue_id)
    comment = issues.add_comment(g.user, issue, body(CommentIn).body)
    return jsonify(serializers.comment(comment)), 201


@api.delete("/comments/<int:comment_id>")
@require_auth()
def delete_comment(comment_id):
    issues.delete_comment(g.user, comment_id)
    return "", 204


@api.post("/issues/<int:issue_id>/attachments")
@require_auth()
def add_attachment(issue_id):
    file = request.files.get("file")
    if file is None:
        raise Invalid("Send the file as multipart form field 'file'")
    attachment = issues.add_attachment(
        g.user,
        issues.get_issue(issue_id),
        file.filename,
        file.read(),
        current_app.config["MAX_ATTACHMENT_BYTES"],
    )
    return jsonify(serializers.attachment(attachment)), 201


@api.get("/attachments/<int:attachment_id>")
@require_auth()
def download_attachment(attachment_id):
    item = issues.get_attachment(attachment_id)
    # Always a download with a neutral type, so uploads can never run in the browser.
    return send_file(
        io.BytesIO(item.data),
        mimetype="application/octet-stream",
        as_attachment=True,
        download_name=item.filename,
    )


@api.post("/triage/preview")
@require_auth()
def preview():
    data = body(TriagePreviewIn)
    result = triage.preview(data.title, data.description)
    p = result["prediction"]
    return jsonify(
        category={"value": p.category, "confidence": round(p.category_confidence, 3)},
        severity={"value": p.severity, "confidence": round(p.severity_confidence, 3)},
        model_version=p.model_version,
        duplicates=[
            {"issue_id": i.id, "title": i.title, "score": round(s, 3)}
            for i, s in result["similar"]
        ],
    )


@api.get("/issues/<int:issue_id>/triage")
@require_auth()
def get_triage(issue_id):
    return jsonify(serializers.triage(issues.get_issue(issue_id)))


@api.post("/issues/<int:issue_id>/triage/review")
@require_auth(*STAFF)
def review_triage(issue_id):
    data = body(ReviewIn)
    issue = triage.review(
        g.user, issues.get_issue(issue_id), data.action, data.category, data.severity
    )
    return jsonify(serializers.issue_detail(issue))


@api.patch("/issues/<int:issue_id>/duplicates/<int:candidate_id>")
@require_auth(*STAFF)
def review_duplicate(issue_id, candidate_id):
    data = body(DuplicateReviewIn)
    issue = triage.review_duplicate(issues.get_issue(issue_id), candidate_id, data.status)
    return jsonify(serializers.issue_detail(issue))


@api.get("/stats")
@require_auth()
def stats():
    return jsonify(issues.stats())


@api.get("/issues/export.csv")
@require_auth(*STAFF)
def export_csv():
    return Response(
        issues.export_csv(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=bugs.csv"},
    )
