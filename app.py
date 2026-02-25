import os
import sqlite3
import smtplib
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path

from apscheduler.schedulers.background import BackgroundScheduler
from flask import (
    Flask,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

BASE_DIR = Path(__file__).parent
DB_PATH = BASE_DIR / "aquastar.db"
UPLOAD_DIR = BASE_DIR / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)

app = Flask(__name__)
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "dev-secret-change-me")


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(_exception):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    db = sqlite3.connect(DB_PATH)
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS projects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            description TEXT,
            start_date TEXT,
            due_date TEXT,
            created_by INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (created_by) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS project_members (
            project_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            PRIMARY KEY (project_id, user_id),
            FOREIGN KEY (project_id) REFERENCES projects(id),
            FOREIGN KEY (user_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            description TEXT,
            due_date TEXT,
            priority TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'A fazer',
            assignees TEXT,
            tags TEXT,
            start_date TEXT,
            end_date TEXT,
            created_by INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (project_id) REFERENCES projects(id),
            FOREIGN KEY (created_by) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS comments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            email_thread TEXT,
            body TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (task_id) REFERENCES tasks(id),
            FOREIGN KEY (user_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS attachments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_id INTEGER NOT NULL,
            filename TEXT NOT NULL,
            stored_name TEXT NOT NULL,
            uploaded_by INTEGER NOT NULL,
            uploaded_at TEXT NOT NULL,
            FOREIGN KEY (task_id) REFERENCES tasks(id),
            FOREIGN KEY (uploaded_by) REFERENCES users(id)
        );
        """
    )
    db.commit()
    db.close()


def current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None
    return get_db().execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


def login_required():
    if not current_user():
        return redirect(url_for("login"))
    return None


def is_member(project_id, user_id):
    row = get_db().execute(
        "SELECT 1 FROM project_members WHERE project_id = ? AND user_id = ?",
        (project_id, user_id),
    ).fetchone()
    return row is not None


def send_email(subject, body, recipients):
    host = os.getenv("SMTP_HOST")
    port = int(os.getenv("SMTP_PORT", "587"))
    user = os.getenv("SMTP_USER")
    password = os.getenv("SMTP_PASS")
    sender = os.getenv("SMTP_FROM", user if user else "noreply@aquastar.local")

    if not host or not recipients:
        print(f"[EMAIL MOCK] {subject} -> {recipients}\n{body}")
        return

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = sender
    message["To"] = ", ".join(recipients)
    message.set_content(body)

    with smtplib.SMTP(host, port) as smtp:
        smtp.starttls()
        if user and password:
            smtp.login(user, password)
        smtp.send_message(message)


def notify_overdue_tasks():
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    today = datetime.now().date().isoformat()
    overdue = db.execute(
        """
        SELECT t.id, t.title, t.due_date, p.name AS project_name
        FROM tasks t
        JOIN projects p ON p.id = t.project_id
        WHERE t.due_date IS NOT NULL AND t.due_date < ? AND t.status != 'Concluído'
        """,
        (today,),
    ).fetchall()

    for task in overdue:
        members = db.execute(
            """
            SELECT u.email
            FROM project_members pm
            JOIN users u ON u.id = pm.user_id
            JOIN tasks t ON t.project_id = pm.project_id
            WHERE t.id = ?
            """,
            (task["id"],),
        ).fetchall()
        emails = sorted({m["email"] for m in members if m["email"]})
        send_email(
            subject=f"[Aquastar] Tarefa atrasada: {task['title']}",
            body=f"Projeto: {task['project_name']}\nTarefa: {task['title']}\nVencimento: {task['due_date']}\nStatus: atrasada",
            recipients=emails,
        )

    db.close()


@app.route("/")
def home():
    if current_user():
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form["name"].strip()
        email = request.form["email"].strip().lower()
        password = request.form["password"]
        db = get_db()
        try:
            db.execute(
                "INSERT INTO users (name, email, password_hash, created_at) VALUES (?, ?, ?, ?)",
                (name, email, generate_password_hash(password), datetime.now().isoformat()),
            )
            db.commit()
            flash("Cadastro realizado com sucesso. Faça login.")
            return redirect(url_for("login"))
        except sqlite3.IntegrityError:
            flash("E-mail já cadastrado.")
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form["email"].strip().lower()
        password = request.form["password"]
        user = get_db().execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session["user_id"] = user["id"]
            return redirect(url_for("dashboard"))
        flash("Credenciais inválidas.")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/dashboard")
def dashboard():
    guard = login_required()
    if guard:
        return guard
    user = current_user()
    projects = get_db().execute(
        """
        SELECT p.*
        FROM projects p
        JOIN project_members pm ON pm.project_id = p.id
        WHERE pm.user_id = ?
        ORDER BY p.created_at DESC
        """,
        (user["id"],),
    ).fetchall()
    return render_template("dashboard.html", user=user, projects=projects)


@app.route("/projects/new", methods=["POST"])
def new_project():
    guard = login_required()
    if guard:
        return guard
    user = current_user()
    name = request.form["name"].strip()
    description = request.form.get("description", "").strip()
    start_date = request.form.get("start_date")
    due_date = request.form.get("due_date")
    member_emails = [e.strip().lower() for e in request.form.get("members", "").split(",") if e.strip()]

    db = get_db()
    cursor = db.execute(
        "INSERT INTO projects (name, description, start_date, due_date, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (name, description, start_date, due_date, user["id"], datetime.now().isoformat()),
    )
    project_id = cursor.lastrowid
    db.execute("INSERT INTO project_members (project_id, user_id) VALUES (?, ?)", (project_id, user["id"]))

    for email in member_emails:
        member = db.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        if member:
            db.execute(
                "INSERT OR IGNORE INTO project_members (project_id, user_id) VALUES (?, ?)",
                (project_id, member["id"]),
            )

    db.commit()
    flash("Projeto criado com sucesso.")
    return redirect(url_for("project_view", project_id=project_id))


@app.route("/projects/<int:project_id>")
def project_view(project_id):
    guard = login_required()
    if guard:
        return guard
    user = current_user()
    if not is_member(project_id, user["id"]):
        flash("Você não faz parte deste projeto.")
        return redirect(url_for("dashboard"))

    db = get_db()
    project = db.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    members = db.execute(
        """
        SELECT u.name, u.email
        FROM project_members pm
        JOIN users u ON u.id = pm.user_id
        WHERE pm.project_id = ?
        ORDER BY u.name
        """,
        (project_id,),
    ).fetchall()
    return render_template("project.html", project=project, members=members, user=user)


@app.route("/projects/<int:project_id>/tasks", methods=["POST"])
def create_task(project_id):
    guard = login_required()
    if guard:
        return guard
    user = current_user()
    if not is_member(project_id, user["id"]):
        return redirect(url_for("dashboard"))

    db = get_db()
    db.execute(
        """
        INSERT INTO tasks (project_id, title, description, due_date, priority, status, assignees, tags, start_date, end_date, created_by, created_at)
        VALUES (?, ?, ?, ?, ?, 'A fazer', ?, ?, ?, ?, ?, ?)
        """,
        (
            project_id,
            request.form["title"].strip(),
            request.form.get("description", "").strip(),
            request.form.get("due_date"),
            request.form.get("priority", "Média"),
            request.form.get("assignees", "").strip(),
            request.form.get("tags", "").strip(),
            request.form.get("start_date"),
            request.form.get("end_date"),
            user["id"],
            datetime.now().isoformat(),
        ),
    )
    db.commit()
    flash("Tarefa criada.")
    return redirect(url_for("project_view", project_id=project_id))


@app.route("/api/projects/<int:project_id>/tasks")
def tasks_api(project_id):
    guard = login_required()
    if guard:
        return jsonify({"error": "unauthorized"}), 401
    user = current_user()
    if not is_member(project_id, user["id"]):
        return jsonify({"error": "forbidden"}), 403

    rows = get_db().execute(
        "SELECT * FROM tasks WHERE project_id = ? ORDER BY created_at DESC",
        (project_id,),
    ).fetchall()
    return jsonify([dict(r) for r in rows])


@app.route("/api/tasks/<int:task_id>/status", methods=["POST"])
def update_status(task_id):
    guard = login_required()
    if guard:
        return jsonify({"error": "unauthorized"}), 401
    status = request.json.get("status")
    if status not in {"A fazer", "Em progresso", "Concluído"}:
        return jsonify({"error": "invalid status"}), 400
    db = get_db()
    task = db.execute("SELECT project_id FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if not task:
        return jsonify({"error": "not found"}), 404
    user = current_user()
    if not is_member(task["project_id"], user["id"]):
        return jsonify({"error": "forbidden"}), 403

    db.execute("UPDATE tasks SET status = ? WHERE id = ?", (status, task_id))
    db.commit()
    return jsonify({"ok": True})


@app.route("/tasks/<int:task_id>/comment", methods=["POST"])
def add_comment(task_id):
    guard = login_required()
    if guard:
        return guard
    user = current_user()
    db = get_db()
    task = db.execute("SELECT project_id FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if not task or not is_member(task["project_id"], user["id"]):
        flash("Sem permissão")
        return redirect(url_for("dashboard"))

    db.execute(
        "INSERT INTO comments (task_id, user_id, email_thread, body, created_at) VALUES (?, ?, ?, ?, ?)",
        (
            task_id,
            user["id"],
            request.form.get("email_thread", "").strip(),
            request.form["body"].strip(),
            datetime.now().isoformat(),
        ),
    )
    db.commit()
    flash("Comentário registrado.")
    return redirect(request.referrer or url_for("dashboard"))


@app.route("/tasks/<int:task_id>/attach", methods=["POST"])
def attach_file(task_id):
    guard = login_required()
    if guard:
        return guard
    file = request.files.get("file")
    if not file or not file.filename:
        flash("Selecione um arquivo.")
        return redirect(request.referrer or url_for("dashboard"))

    db = get_db()
    task = db.execute("SELECT project_id FROM tasks WHERE id = ?", (task_id,)).fetchone()
    user = current_user()
    if not task or not is_member(task["project_id"], user["id"]):
        flash("Sem permissão")
        return redirect(url_for("dashboard"))

    safe_name = secure_filename(file.filename)
    stored_name = f"{datetime.now().strftime('%Y%m%d%H%M%S')}_{safe_name}"
    file.save(UPLOAD_DIR / stored_name)
    db.execute(
        "INSERT INTO attachments (task_id, filename, stored_name, uploaded_by, uploaded_at) VALUES (?, ?, ?, ?, ?)",
        (task_id, safe_name, stored_name, user["id"], datetime.now().isoformat()),
    )
    db.commit()
    flash("Arquivo anexado.")
    return redirect(request.referrer or url_for("dashboard"))


@app.route("/uploads/<path:filename>")
def download_file(filename):
    guard = login_required()
    if guard:
        return guard
    return send_from_directory(UPLOAD_DIR, filename, as_attachment=True)


@app.route("/run-overdue-check")
def run_overdue_check():
    notify_overdue_tasks()
    return "ok"


scheduler = BackgroundScheduler()
scheduler.add_job(notify_overdue_tasks, "cron", hour=8, minute=0)
scheduler.start()


if __name__ == "__main__":
    init_db()
    app.run(host="0.0.0.0", port=5000, debug=True)
