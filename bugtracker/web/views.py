import io
from functools import wraps

from flask import (
    Response,
    current_app,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from pydantic import ValidationError

from bugtracker.errors import AppError, Forbidden, validation_details
from bugtracker.extensions import limiter
from bugtracker.ml.taxonomy import CATEGORIES, SEVERITIES, STATUSES
from bugtracker.models import ROLES, utcnow
from bugtracker.schemas import (
    CommentIn,
    DuplicateReviewIn,
    IssueCreate,
    IssueQuery,
    IssueUpdate,
    LoginIn,
    RegisterIn,
    ReviewIn,
    UserUpdate,
)
from bugtracker.security import permissions
from bugtracker.security.auth import user_for_claims
from bugtracker.services import issues, schedule, triage, users
from bugtracker.web import web

STATUS_LABELS = {"open": "Open", "progress": "In Progress", "closed": "Closed"}
BOARD_PAGE_SIZE = 100  # the board shows whole groups, so it asks for the largest page
BOARD_VIEWS = ("table", "kanban", "calendar")

auth_limit = limiter.shared_limit(
    lambda: current_app.config["AUTH_RATE_LIMIT"],
    scope="web-auth",
    methods=["POST"],
)


@web.app_template_filter("avatar_tone")
def avatar_tone(name: str) -> int:
    """A stable colour (0-7) per username, so a person looks the same everywhere."""
    return sum(str(name).encode()) % 8


@web.before_request
def load_user():
    g.user = None
    if "uid" in session:
        try:
            g.user = user_for_claims({"sub": session["uid"], "ver": session["ver"]})
        except AppError:
            session.clear()


@web.app_context_processor
def template_globals():
    return {
        "CATEGORIES": CATEGORIES,
        "SEVERITIES": SEVERITIES,
        "STATUSES": STATUSES,
        "STATUS_LABELS": STATUS_LABELS,
        "TRANSITIONS": issues.TRANSITIONS,
        "can": permissions,
        "current_user": g.get("user"),
    }


def login_required(*roles):
    def decorator(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            if g.user is None:
                return redirect(url_for("web.login"))
            if roles and g.user.role not in roles:
                raise Forbidden("Your role does not allow this")
            return view(*args, **kwargs)

        return wrapper

    return decorator


def form_data(*fields) -> dict:
    """Only the named fields, with blank values treated as absent."""
    return {f: request.form[f] for f in fields if request.form.get(f)}


def flash_errors(error: Exception) -> None:
    if isinstance(error, ValidationError):
        for item in validation_details(error):
            flash(f"{item['field'] or 'form'}: {item['message']}", "error")
    else:
        flash(error.message, "error")


def back(issue_id: int):
    return redirect(url_for("web.bug_detail", bug_id=issue_id))


def start_session(user):
    session.clear()  # a fresh session on login prevents fixation
    session.permanent = True
    session["uid"], session["ver"] = user.id, user.token_version


@web.route("/login", methods=["GET", "POST"])
@auth_limit
def login():
    if request.method == "POST":
        try:
            data = LoginIn(**form_data("username", "password"))
            start_session(users.authenticate(data.username, data.password))
            return redirect(url_for("web.dashboard"))
        except (AppError, ValidationError) as error:
            flash_errors(error)
            return render_template("login.html", title="Log in"), 401
    return render_template("login.html", title="Log in")


@web.route("/register", methods=["GET", "POST"])
@auth_limit
def register():
    if not current_app.config["ALLOW_REGISTRATION"]:
        raise Forbidden("Registration is disabled")
    if request.method == "POST":
        try:
            data = RegisterIn(**form_data("username", "email", "password"))
            start_session(users.create_user(data.username, data.email, data.password))
            return redirect(url_for("web.dashboard"))
        except (AppError, ValidationError) as error:
            flash_errors(error)
            return render_template("register.html", title="Register"), 422
    return render_template("register.html", title="Register")


@web.post("/logout")
@login_required()
def logout():
    users.revoke_logins(g.user)
    session.clear()
    return redirect(url_for("web.login"))


@web.get("/")
def landing():
    if g.user is not None:
        return redirect(url_for("web.dashboard"))
    return render_template("landing.html")


@web.get("/dashboard")
@login_required()
def dashboard():
    recent = issues.list_issues(IssueQuery(per_page=5)).items
    return render_template(
        "dashboard.html",
        title="Dashboard",
        stats=issues.stats(),
        recent_bugs=recent,
        due_soon=issues.due_soon(),
    )


@web.route("/report", methods=["GET", "POST"])
@login_required()
def report_bug():
    if request.method == "GET":
        return render_template("report_bug.html", title="Report Bug", values={})
    try:
        data = IssueCreate(**form_data("title", "description", "category", "severity"))
    except ValidationError as error:
        flash_errors(error)
        return render_template("report_bug.html", title="Report Bug", values=request.form), 422
    issue = issues.create_issue(g.user, data)
    file = request.files.get("attachment")
    if file and file.filename:
        try:
            _attach(issue, file)
        except AppError as error:
            flash(f"The bug was saved, but not the attachment: {error.message}", "error")
    flash(f"Bug #{issue.id} reported", "success")
    return back(issue.id)


def _attach(issue, file):
    limit = current_app.config["MAX_ATTACHMENT_BYTES"]
    issues.add_attachment(g.user, issue, file.filename, file.read(), limit)


def _calendar_context(args: dict) -> dict:
    """What the calendar view needs: a month of days, its bugs, and the unscheduled bugs."""
    today = utcnow().date()
    month = schedule.parse_month(request.args.get("month"), today)
    weeks = schedule.month_grid(month)
    first, last = weeks[0][0], weeks[-1][-1]
    by_severity = {"sort": "-severity"}
    scheduled = issues.list_issues(
        IssueQuery.model_validate(
            args | by_severity | {"due_from": first.isoformat(), "due_to": last.isoformat()}
        )
    )
    by_day: dict = {}
    for bug in scheduled.items:
        by_day.setdefault(bug.due_date, []).append(bug)
    waiting = issues.list_issues(
        IssueQuery.model_validate(args | by_severity | {"unscheduled": "true"})
    )
    earlier, later = schedule.neighbours(month)
    return {
        "today": today,
        "month": month,
        "weeks": weeks,
        "by_day": by_day,
        "prev_month": earlier,
        "next_month": later,
        "unscheduled": [bug for bug in waiting.items if bug.status != "closed"],
    }


@web.get("/bugs")
@login_required()
def all_bugs():
    view = request.args.get("view")
    view = view if view in BOARD_VIEWS else "table"
    args = {
        k: v for k, v in request.args.items() if v and k not in ("assigned", "view", "month")
    }
    # The filter form uses one "assigned" select for both cases.
    assigned = request.args.get("assigned", "")
    if assigned == "none":
        args["unassigned"] = "true"
    elif assigned:
        args["assignee_id"] = assigned
    if "search" in args:
        args["q"] = args.pop("search")
    args.setdefault("per_page", str(BOARD_PAGE_SIZE))
    query = IssueQuery.model_validate(args)
    page = issues.list_issues(query)
    groups = {status: [] for status in STATUSES}
    for bug in page.items:
        groups[bug.status].append(bug)
    link_args = {k: v for k, v in request.args.items() if k != "page" and v}
    tab_args = {k: v for k, v in link_args.items() if k not in ("view", "month")}
    extra = _calendar_context(args) if view == "calendar" else {}
    return render_template(
        "all_bug.html",
        title="Bugs",
        page=page,
        view=view,
        groups=groups,
        visible_statuses=[query.status] if query.status else list(STATUSES),
        transitions={status: sorted(to) for status, to in issues.TRANSITIONS.items()},
        filters=request.args,
        link_args=link_args,
        tab_args=tab_args,
        users=users.assignable_users(),
        **extra,
    )


@web.get("/bug/<int:bug_id>")
@login_required()
def bug_detail(bug_id):
    bug = issues.get_issue(bug_id)
    return render_template(
        "bug_detail.html",
        title=f"Bug #{bug_id}",
        bug=bug,
        users=users.assignable_users() if permissions.is_staff(g.user) else [],
        next_statuses=sorted(issues.TRANSITIONS[bug.status]),
    )


def _update(bug_id: int, data: dict, message: str):
    try:
        issues.update_issue(g.user, issues.get_issue(bug_id), IssueUpdate(**data))
        flash(message, "success")
    except ValidationError as error:
        flash_errors(error)
    return back(bug_id)


@web.post("/bug/<int:bug_id>/assign")
@login_required("developer", "admin")
def assign_bug(bug_id):
    assignee = request.form.get("assigned_to") or None
    return _update(bug_id, {"assignee_id": assignee}, "Assignment updated")


@web.post("/bug/<int:bug_id>/status")
@login_required("developer", "admin")
def update_status(bug_id):
    return _update(bug_id, form_data("status"), "Status updated")


@web.post("/bug/<int:bug_id>/move")
@login_required("developer", "admin")
def move_bug(bug_id):
    """Change a bug's status from the board (drag and drop or the status cell).

    Answers JSON, because the page stays where it is. The same transition and
    permission rules as the detail page apply, since both go through update_issue.
    """
    try:
        data = IssueUpdate(**form_data("status"))
        bug = issues.update_issue(g.user, issues.get_issue(bug_id), data)
    except ValidationError:
        return jsonify(ok=False, message="Choose a valid status"), 422
    except AppError as error:
        return jsonify(ok=False, message=error.message), error.status
    label = STATUS_LABELS[bug.status]
    return jsonify(ok=True, status=bug.status, message=f"Bug #{bug.id} moved to {label}")


@web.post("/bug/<int:bug_id>/due")
@login_required("developer", "admin")
def set_due_date(bug_id):
    """The detail page's form. An empty date removes the due date."""
    due = request.form.get("due_date") or None
    return _update(bug_id, {"due_date": due}, "Due date updated")


@web.post("/bug/<int:bug_id>/schedule")
@login_required("developer", "admin")
def schedule_bug(bug_id):
    """Set or clear a due date from the board (the date cell, or dragging in the calendar).

    Answers JSON like move_bug, because the page stays where it is.
    """
    try:
        data = IssueUpdate(due_date=request.form.get("due_date") or None)
        bug = issues.update_issue(g.user, issues.get_issue(bug_id), data)
    except ValidationError:
        return jsonify(ok=False, message="Choose a valid date"), 422
    except AppError as error:
        return jsonify(ok=False, message=error.message), error.status
    if bug.due_date is None:
        message = f"Bug #{bug.id} no longer has a due date"
        return jsonify(ok=True, due_date=None, message=message)
    return jsonify(
        ok=True,
        due_date=bug.due_date.isoformat(),
        message=f"Bug #{bug.id} is due {bug.due_date:%d %b %Y}",
    )


@web.post("/bug/<int:bug_id>/delete")
@login_required("admin")
def delete_bug(bug_id):
    issues.delete_issue(g.user, issues.get_issue(bug_id))
    flash(f"Bug #{bug_id} deleted", "success")
    return redirect(url_for("web.dashboard"))


@web.post("/bug/<int:bug_id>/comment")
@login_required()
def add_comment(bug_id):
    try:
        data = CommentIn(body=request.form.get("comment", ""))
        issues.add_comment(g.user, issues.get_issue(bug_id), data.body)
        flash("Comment added successfully", "success")
    except ValidationError as error:
        flash_errors(error)
    return back(bug_id)


@web.post("/comment/<int:comment_id>/delete")
@login_required()
def delete_comment(comment_id):
    issue_id = issues.delete_comment(g.user, comment_id)
    flash("Comment deleted successfully", "success")
    return back(issue_id)


@web.post("/bug/<int:bug_id>/triage")
@login_required("developer", "admin")
def review_triage(bug_id):
    fields = ["action"]
    if request.form.get("action") == "override":
        fields += ["category", "severity"]
    try:
        data = ReviewIn(**form_data(*fields))
        triage.review(
            g.user, issues.get_issue(bug_id), data.action, data.category, data.severity
        )
        flash("Review saved", "success")
    except ValidationError as error:
        flash_errors(error)
    return back(bug_id)


@web.post("/bug/<int:bug_id>/duplicate/<int:candidate_id>")
@login_required("developer", "admin")
def review_duplicate(bug_id, candidate_id):
    data = DuplicateReviewIn(**form_data("status"))
    triage.review_duplicate(issues.get_issue(bug_id), candidate_id, data.status)
    flash(f"Duplicate suggestion {data.status}", "success")
    return back(bug_id)


@web.post("/bug/<int:bug_id>/attachment")
@login_required()
def add_attachment(bug_id):
    file = request.files.get("attachment")
    if file and file.filename:
        try:
            _attach(issues.get_issue(bug_id), file)
            flash("Attachment added", "success")
        except Forbidden:
            raise
        except AppError as error:
            flash_errors(error)
    return back(bug_id)


@web.get("/attachment/<int:attachment_id>")
@login_required()
def download_attachment(attachment_id):
    item = issues.get_attachment(attachment_id)
    return send_file(
        io.BytesIO(item.data),
        mimetype="application/octet-stream",
        as_attachment=True,
        download_name=item.filename,
    )


@web.get("/export/csv")
@login_required("developer", "admin")
def export_csv():
    return Response(
        issues.export_csv(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=bugs.csv"},
    )


@web.get("/users")
@login_required("admin")
def manage_users():
    return render_template("users.html", title="Users", users=users.list_users(), roles=ROLES)


@web.post("/users/<int:user_id>")
@login_required("admin")
def update_user(user_id):
    try:
        data = UserUpdate(**form_data("role", "is_active"))
        users.update_user(user_id, data.role, data.is_active)
        flash("User updated", "success")
    except (AppError, ValidationError) as error:
        flash_errors(error)
    return redirect(url_for("web.manage_users"))
