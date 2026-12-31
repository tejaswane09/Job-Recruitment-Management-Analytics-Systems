
from typing import Any, Dict, List, Set, Tuple

from flask import (
    Flask,
    render_template,
    request,
    flash,
    redirect,
    url_for,
    jsonify,
    send_from_directory,
    session
)
import requests
import mysql.connector
from mysql.connector import Error
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from config import DB_CONFIG
from flask import Flask, render_template

import pandas as pd
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import os
import uuid
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps


app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "change-this-local-secret-before-deployment")
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

# Simple single-admin authentication.
# Set ADMIN_USERNAME and ADMIN_PASSWORD in your .env file to change these defaults.
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "Admin@123")
ADMIN_PASSWORD_HASH = generate_password_hash(ADMIN_PASSWORD)


def admin_required(view_function):
    @wraps(view_function)
    def wrapped_view(*args, **kwargs):
        if not session.get("admin_logged_in"):
            flash("Please log in as admin to continue.", "warning")
            return redirect(url_for("login"))
        return view_function(*args, **kwargs)
    return wrapped_view


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("admin_logged_in"):
        return redirect(url_for("home"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        if (
            username == ADMIN_USERNAME
            and check_password_hash(ADMIN_PASSWORD_HASH, password)
        ):
            session.clear()
            session["admin_logged_in"] = True
            session["admin_username"] = username
            flash("Welcome, Admin. Login successful.", "success")
            return redirect(url_for("home"))

        flash("Invalid username or password.", "error")

    return render_template("login.html")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been logged out successfully.", "success")
    return redirect(url_for("login"))

# Candidate resume uploads (PDF/DOCX, maximum 5 MB)
RESUME_FOLDER = os.path.join(app.root_path, "candidate_resumes")
ALLOWED_RESUME_EXTENSIONS = {"pdf", "docx"}
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024
os.makedirs(RESUME_FOLDER, exist_ok=True)


def allowed_resume_file(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in ALLOWED_RESUME_EXTENSIONS
    )


# ==========================================
# 1. GET DASHBOARD STATISTICS
# ==========================================

def get_dashboard_stats():
    connection = None
    cursor = None

    stats = {
        "total_jobs": 0,
        "total_candidates": 0,
        "total_applications": 0,
        "interviews_scheduled": 0,
        "selected_candidates": 0,
        "open_jobs": 0
    }

    try:
        connection = mysql.connector.connect(**DB_CONFIG)
        cursor = connection.cursor(dictionary=True)

        queries = {
            "total_jobs": "SELECT COUNT(*) AS total FROM jobs",

            "total_candidates": """
                SELECT COUNT(*) AS total FROM candidates
            """,

            "total_applications": """
                SELECT COUNT(*) AS total FROM applications
            """,

            "interviews_scheduled": """
                SELECT COUNT(*) AS total
                FROM interviews
                WHERE result = 'Pending'
            """,

            "selected_candidates": """
                SELECT COUNT(*) AS total
                FROM applications
                WHERE status IN ('Selected', 'Hired')
            """,

            "open_jobs": """
                SELECT COUNT(*) AS total
                FROM jobs
                WHERE status = 'Open'
            """
        }

        for key, query in queries.items():
            cursor.execute(query)
            result = cursor.fetchone()
            stats[key] = result["total"]

    finally:
        if cursor is not None:
            cursor.close()

        if connection is not None and connection.is_connected():
            connection.close()

    return stats


# ==========================================
# 2. HOME / DASHBOARD PAGE
# ==========================================

@app.route("/")
@admin_required
def home():
    stats = get_dashboard_stats()
    return render_template("home.html", stats=stats)


# ==========================================
# 3. JOB MANAGEMENT PAGE
# ==========================================

@app.route("/jobs", methods=["GET", "POST"])
@admin_required
def jobs():

    # --------------------------------------
    # SAVE A NEW JOB
    # --------------------------------------

    if request.method == "POST":
        connection = None
        cursor = None

        try:
            # Read job title
            job_title = request.form.get(
                "job_title", ""
            ).strip()

            if not job_title:
                flash("Job title is required.", "error")
                return redirect(url_for("jobs"))

            # Read text fields
            department = (
                request.form.get("department", "").strip() or None
            )

            location = (
                request.form.get("location", "").strip() or None
            )

            employment_type = (
                request.form.get("employment_type", "").strip() or None
            )

            experience_required = (
                request.form.get("experience_required", "").strip() or None
            )

            job_description = (
                request.form.get("job_description", "").strip() or None
            )

            required_skills = (
                request.form.get("required_skills", "").strip() or None
            )

            status = request.form.get("status", "Open").strip()

            # Validate status
            if status not in ("Open", "Closed", "On Hold"):
                flash("Please select a valid job status.", "error")
                return redirect(url_for("jobs"))

            # Read salary values
            salary_min_text = request.form.get(
                "salary_min", ""
            ).strip()

            salary_max_text = request.form.get(
                "salary_max", ""
            ).strip()

            # Convert salary strings to Decimal
            salary_min = (
                Decimal(salary_min_text)
                if salary_min_text else None
            )

            salary_max = (
                Decimal(salary_max_text)
                if salary_max_text else None
            )

            # Validate salary values
            for salary in (salary_min, salary_max):
                if salary is not None:
                    if not salary.is_finite() or salary < 0:
                        flash(
                            "Salary must be a valid non-negative number.",
                            "error"
                        )
                        return redirect(url_for("jobs"))

                    if salary.as_tuple().exponent < -2:
                        flash(
                            "Salary can have at most two decimal places.",
                            "error"
                        )
                        return redirect(url_for("jobs"))

                    if salary >= Decimal("10000000000"):
                        flash("Salary value is too large.", "error")
                        return redirect(url_for("jobs"))

            if (
                salary_min is not None
                and salary_max is not None
                and salary_max < salary_min
            ):
                flash(
                    "Maximum salary must be at least the minimum salary.",
                    "error"
                )
                return redirect(url_for("jobs"))

            # Read and validate dates
            posted_text = request.form.get(
                "posted_date", ""
            ).strip()

            closing_text = request.form.get(
                "closing_date", ""
            ).strip()

            posted_date = (
                date.fromisoformat(posted_text)
                if posted_text else None
            )

            closing_date = (
                date.fromisoformat(closing_text)
                if closing_text else None
            )

            if (
                posted_date is not None
                and closing_date is not None
                and closing_date < posted_date
            ):
                flash(
                    "Closing date cannot be earlier than posted date.",
                    "error"
                )
                return redirect(url_for("jobs"))

            # Connect to MySQL
            connection = mysql.connector.connect(**DB_CONFIG)
            cursor = connection.cursor()

            # Insert job using parameterized SQL
            query = """
                INSERT INTO jobs (
                    job_title,
                    department,
                    location,
                    employment_type,
                    experience_required,
                    salary_min,
                    salary_max,
                    job_description,
                    required_skills,
                    posted_date,
                    closing_date,
                    status
                )
                VALUES (
                    %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s, %s
                )
            """

            values = (
                job_title,
                department,
                location,
                employment_type,
                experience_required,
                salary_min,
                salary_max,
                job_description,
                required_skills,
                posted_date,
                closing_date,
                status
            )

            cursor.execute(query, values)
            connection.commit()

            flash("Job added successfully!", "success")

        except (InvalidOperation, ValueError):
            flash(
                "Please enter valid salary values and dates.",
                "error"
            )

        except Error:
            if connection is not None and connection.is_connected():
                connection.rollback()

            app.logger.exception("MySQL error while saving a job")

            flash(
                "Could not save the job. Check the VS Code terminal "
                "for the database error.",
                "error"
            )

        finally:
            if cursor is not None:
                cursor.close()

            if connection is not None and connection.is_connected():
                connection.close()

        return redirect(url_for("jobs"))

    # --------------------------------------
    # DISPLAY JOBS FROM MYSQL
    # --------------------------------------

    connection = None
    cursor = None
    job_list = []

    try:
        connection = mysql.connector.connect(**DB_CONFIG)
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                job_id,
                job_title,
                department,
                location,
                employment_type,
                experience_required,
                salary_min,
                salary_max,
                posted_date,
                closing_date,
                status
            FROM jobs
            ORDER BY created_at DESC
        """)

        job_list = cursor.fetchall()

    except Error:
        app.logger.exception("MySQL error while retrieving jobs")

        flash(
            "Could not load jobs from the database. "
            "Check the VS Code terminal.",
            "error"
        )

    finally:
        if cursor is not None:
            cursor.close()

        if connection is not None and connection.is_connected():
            connection.close()

    return render_template(
        "jobs.html",
        job_list=job_list
    )



# ==========================================
# 4. EDIT AN EXISTING JOB
# ==========================================

@app.route("/jobs/edit/<int:job_id>", methods=["GET", "POST"])
@admin_required
def edit_job(job_id):
    connection = None
    cursor = None

    try:
        connection = mysql.connector.connect(**DB_CONFIG)
        cursor = connection.cursor(dictionary=True)

        # Find the existing job
        cursor.execute(
            "SELECT * FROM jobs WHERE job_id = %s",
            (job_id,)
        )
        job = cursor.fetchone()

        if job is None:
            flash("Job not found.", "error")
            return redirect(url_for("jobs"))

        # Update the job when the form is submitted
        if request.method == "POST":
            job_title = request.form.get("job_title", "").strip()

            if not job_title:
                flash("Job title is required.", "error")
                return redirect(url_for("edit_job", job_id=job_id))

            department = request.form.get("department", "").strip() or None
            location = request.form.get("location", "").strip() or None
            employment_type = request.form.get("employment_type", "").strip() or None
            experience_required = (
                request.form.get("experience_required", "").strip() or None
            )
            job_description = (
                request.form.get("job_description", "").strip() or None
            )
            required_skills = (
                request.form.get("required_skills", "").strip() or None
            )

            status = request.form.get("status", "Open").strip()

            if status not in ("Open", "Closed", "On Hold"):
                flash("Invalid job status.", "error")
                return redirect(url_for("edit_job", job_id=job_id))

            # Validate salaries
            salary_min_text = request.form.get("salary_min", "").strip()
            salary_max_text = request.form.get("salary_max", "").strip()

            salary_min = Decimal(salary_min_text) if salary_min_text else None
            salary_max = Decimal(salary_max_text) if salary_max_text else None

            for salary in (salary_min, salary_max):
                if salary is not None and (
                    not salary.is_finite()
                    or salary < 0
                    or salary >= Decimal("10000000000")
                    or salary.as_tuple().exponent < -2
                ):
                    flash("Enter a valid non-negative salary.", "error")
                    return redirect(url_for("edit_job", job_id=job_id))

            if (
                salary_min is not None
                and salary_max is not None
                and salary_max < salary_min
            ):
                flash("Maximum salary must be at least minimum salary.", "error")
                return redirect(url_for("edit_job", job_id=job_id))

            # Validate dates
            posted_text = request.form.get("posted_date", "").strip()
            closing_text = request.form.get("closing_date", "").strip()

            posted_date = date.fromisoformat(posted_text) if posted_text else None
            closing_date = date.fromisoformat(closing_text) if closing_text else None

            if (
                posted_date is not None
                and closing_date is not None
                and closing_date < posted_date
            ):
                flash("Closing date cannot be earlier than posted date.", "error")
                return redirect(url_for("edit_job", job_id=job_id))

            # Update the existing record, not insert a new one
            update_query = """
                UPDATE jobs
                SET job_title = %s,
                    department = %s,
                    location = %s,
                    employment_type = %s,
                    experience_required = %s,
                    salary_min = %s,
                    salary_max = %s,
                    job_description = %s,
                    required_skills = %s,
                    posted_date = %s,
                    closing_date = %s,
                    status = %s
                WHERE job_id = %s
            """

            values = (
                job_title,
                department,
                location,
                employment_type,
                experience_required,
                salary_min,
                salary_max,
                job_description,
                required_skills,
                posted_date,
                closing_date,
                status,
                job_id
            )

            cursor.execute(update_query, values)
            connection.commit()

            flash("Job updated successfully!", "success")
            return redirect(url_for("jobs"))

        # Display the form with the existing values
        return render_template("edit_job.html", job=job)

    except (InvalidOperation, ValueError):
        flash("Please enter valid salary values and dates.", "error")
        return redirect(url_for("edit_job", job_id=job_id))

    except Error:
        if connection is not None and connection.is_connected():
            connection.rollback()

        app.logger.exception("Database error while editing a job")
        flash("Could not load or update the job.", "error")
        return redirect(url_for("jobs"))

    finally:
        if cursor is not None:
            cursor.close()

        if connection is not None and connection.is_connected():
            connection.close()


@app.route("/jobs/delete/<int:job_id>", methods=["POST"])
@admin_required
def delete_job(job_id):
    connection = None
    cursor = None

    try:
        connection = mysql.connector.connect(**DB_CONFIG)
        cursor = connection.cursor()

        # Check whether this job has any applications.
        cursor.execute(
            "SELECT COUNT(*) FROM applications WHERE job_id = %s",
            (job_id,)
        )
        application_count = cursor.fetchone()[0]

        if application_count > 0:
            flash(
                "This job has applications linked to it. "
                "You cannot delete it. Consider closing the job instead.",
                "error"
            )
            return redirect(url_for("jobs"))

        # Delete the job only if it has no linked applications.
        cursor.execute(
            "DELETE FROM jobs WHERE job_id = %s",
            (job_id,)
        )

        if cursor.rowcount == 0:
            flash("Job not found.", "error")
        else:
            connection.commit()
            flash("Job deleted successfully.", "success")

    except Error:
        if connection and connection.is_connected():
            connection.rollback()

        flash("Could not delete the job. Please try again.", "error")

    finally:
        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()

    return redirect(url_for("jobs"))


@app.route("/candidates", methods=["GET", "POST"])
def candidates():
    connection = None
    cursor = None

    try:
        connection = mysql.connector.connect(**DB_CONFIG)
        cursor = connection.cursor(dictionary=True)

        if request.method == "POST":
            full_name = request.form.get("full_name", "").strip()
            email = request.form.get("email", "").strip()
            phone = request.form.get("phone", "").strip() or None
            location = request.form.get("location", "").strip() or None
            education = request.form.get("education", "").strip() or None
            skills = request.form.get("skills", "").strip() or None
            preferred_role = request.form.get("preferred_role", "").strip() or None
            experience = request.form.get("experience_years", "0").strip()
            resume = request.files.get("resume")

            if not full_name or not email:
                flash("Candidate name and email are required.", "error")
                return redirect(url_for("candidates"))

            if resume and resume.filename:
                if not allowed_resume_file(resume.filename):
                    flash("Resume must be a PDF or DOCX file.", "error")
                    return redirect(url_for("candidates"))

            try:
                experience = Decimal(experience)
                if (
                    not experience.is_finite()
                    or experience < 0
                    or experience >= Decimal("1000")
                    or experience.as_tuple().exponent < -1
                ):
                    raise ValueError("Invalid experience")
            except (InvalidOperation, ValueError):
                flash("Enter valid experience, such as 0, 1.5, or 2.", "error")
                return redirect(url_for("candidates"))

            cursor.execute(
                """
                INSERT INTO candidates
                (full_name, email, phone, location, education,
                preferred_role, skills, experience_years)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (full_name, email, phone, location, education, preferred_role, skills, experience)
            )
            candidate_id = cursor.lastrowid
            connection.commit()

            if resume and resume.filename:
                original_name = secure_filename(resume.filename)
                extension = original_name.rsplit(".", 1)[1].lower()
                stored_name = f"candidate_{candidate_id}_{uuid.uuid4().hex}.{extension}"
                resume.save(os.path.join(RESUME_FOLDER, stored_name))
                cursor.execute(
                    """
                    UPDATE candidates
                    SET resume_filename = %s, resume_path = %s
                    WHERE candidate_id = %s
                    """,
                    (original_name, stored_name, candidate_id)
                )
                connection.commit()

            flash("Candidate added successfully.", "success")
            return redirect(url_for("candidates"))

        cursor.execute(
            """
            SELECT candidate_id, full_name, email, phone, location,
                   education, preferred_role, skills, experience_years, created_at,
                   resume_filename, resume_path
            FROM candidates
            ORDER BY created_at DESC
            """
        )
        candidate_list = cursor.fetchall()
        return render_template("candidates.html", candidate_list=candidate_list)

    except Error as e:
        if connection and connection.is_connected():
            connection.rollback()
        if request.method == "POST" and getattr(e, "errno", None) == 1062:
            flash("A candidate with this email already exists.", "error")
            return redirect(url_for("candidates"))
        app.logger.exception("Candidate operation failed")
        flash("A database error occurred. Please try again.", "error")
        return redirect(url_for("home"))

    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@app.route("/candidates/<int:candidate_id>/resume", methods=["POST"])
@admin_required
def upload_candidate_resume(candidate_id):
    connection = None
    cursor = None
    saved_path = None

    try:
        resume = request.files.get("resume")
        if not resume or not resume.filename:
            flash("Please choose a PDF or DOCX resume.", "error")
            return redirect(url_for("candidates"))
        if not allowed_resume_file(resume.filename):
            flash("Resume must be a PDF or DOCX file.", "error")
            return redirect(url_for("candidates"))

        connection = mysql.connector.connect(**DB_CONFIG)
        cursor = connection.cursor(dictionary=True)
        cursor.execute(
            "SELECT candidate_id, resume_path FROM candidates WHERE candidate_id = %s",
            (candidate_id,)
        )
        candidate = cursor.fetchone()
        if not candidate:
            flash("Candidate not found.", "error")
            return redirect(url_for("candidates"))

        original_name = secure_filename(resume.filename)
        extension = original_name.rsplit(".", 1)[1].lower()
        stored_name = f"candidate_{candidate_id}_{uuid.uuid4().hex}.{extension}"
        saved_path = os.path.join(RESUME_FOLDER, stored_name)
        resume.save(saved_path)

        cursor.execute(
            """
            UPDATE candidates
            SET resume_filename = %s, resume_path = %s
            WHERE candidate_id = %s
            """,
            (original_name, stored_name, candidate_id)
        )
        connection.commit()

        old_name = candidate.get("resume_path")
        if old_name and old_name != stored_name:
            old_path = os.path.join(RESUME_FOLDER, old_name)
            if os.path.isfile(old_path):
                os.remove(old_path)

        flash("Resume uploaded/replaced successfully.", "success")

    except Error:
        if connection and connection.is_connected():
            connection.rollback()
        if saved_path and os.path.isfile(saved_path):
            os.remove(saved_path)
        app.logger.exception("Resume upload database operation failed")
        flash("Could not save the resume. Please try again.", "error")
    except OSError:
        if saved_path and os.path.isfile(saved_path):
            os.remove(saved_path)
        app.logger.exception("Resume file could not be saved")
        flash("Could not save the uploaded file. Check folder permissions.", "error")
    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()

    return redirect(url_for("candidates"))


@app.route("/candidates/<int:candidate_id>/resume/<action>")
@admin_required
def candidate_resume(candidate_id, action):
    if action not in {"view", "download"}:
        return "Invalid resume action", 400

    connection = None
    cursor = None
    try:
        connection = mysql.connector.connect(**DB_CONFIG)
        cursor = connection.cursor(dictionary=True)
        cursor.execute(
            "SELECT resume_filename, resume_path FROM candidates WHERE candidate_id = %s",
            (candidate_id,)
        )
        candidate = cursor.fetchone()
        if not candidate or not candidate.get("resume_path"):
            flash("No resume is available for this candidate.", "warning")
            return redirect(url_for("candidates"))

        stored_name = candidate["resume_path"]
        file_path = os.path.join(RESUME_FOLDER, stored_name)
        if not os.path.isfile(file_path):
            flash("The resume file could not be found on the server.", "error")
            return redirect(url_for("candidates"))

        is_pdf = stored_name.lower().endswith(".pdf")
        as_attachment = action == "download" or not is_pdf
        return send_from_directory(
            RESUME_FOLDER,
            stored_name,
            as_attachment=as_attachment,
            download_name=candidate.get("resume_filename") or stored_name
        )
    except Error:
        app.logger.exception("Could not retrieve candidate resume")
        flash("Could not retrieve the resume.", "error")
        return redirect(url_for("candidates"))
    finally:
        if cursor:
            cursor.close()
        if connection and connection.is_connected():
            connection.close()


@app.route("/candidates/edit/<int:candidate_id>", methods=["GET", "POST"])
@admin_required
def edit_candidate(candidate_id):
    connection = None
    cursor = None

    try:
        connection = mysql.connector.connect(**DB_CONFIG)
        cursor = connection.cursor(dictionary=True)

        cursor.execute(
            "SELECT * FROM candidates WHERE candidate_id = %s",
            (candidate_id,)
        )
        candidate = cursor.fetchone()

        if not candidate:
            flash("Candidate not found.", "error")
            return redirect(url_for("candidates"))

        if request.method == "POST":
            full_name = request.form.get("full_name", "").strip()
            email = request.form.get("email", "").strip()
            phone = request.form.get("phone", "").strip() or None
            location = request.form.get("location", "").strip() or None
            education = request.form.get("education", "").strip() or None
            preferred_role = request.form.get("preferred_role", "").strip() or None
            skills = request.form.get("skills", "").strip() or None
            experience_text = request.form.get(
                "experience_years", "0"
            ).strip()

            if not full_name or not email:
                flash("Name and email are required.", "error")
                return redirect(
                    url_for("edit_candidate", candidate_id=candidate_id)
                )

            try:
                experience = Decimal(experience_text)

                if (
                    not experience.is_finite()
                    or experience < 0
                    or experience >= Decimal("1000")
                    or experience.as_tuple().exponent < -1
                ):
                    raise ValueError("Invalid experience")

            except (InvalidOperation, ValueError):
                flash("Enter valid experience, such as 0 or 1.5.", "error")
                return redirect(
                    url_for("edit_candidate", candidate_id=candidate_id)
                )

            cursor.execute(
                """
                UPDATE candidates
                SET full_name = %s,
                    email = %s,
                    phone = %s,
                    location = %s,
                    education = %s,
                    preferred_role = %s,
                    skills = %s,
                    experience_years = %s
                WHERE candidate_id = %s
                """,
                (
                    full_name, email, phone, location, education,
                    preferred_role, skills, experience, candidate_id
                )
            )

            connection.commit()
            flash("Candidate updated successfully.", "success")
            return redirect(url_for("candidates"))

        return render_template("edit_candidate.html", candidate=candidate)

    except Error as e:
        if connection and connection.is_connected():
            connection.rollback()

        if getattr(e, "errno", None) == 1062:
            flash("That email is already registered to another candidate.", "error")
            return redirect(
                url_for("edit_candidate", candidate_id=candidate_id)
            )

        app.logger.error("Candidate update failed: %s", e)
        flash("Could not update the candidate. Please try again.", "error")
        return redirect(url_for("candidates"))

    finally:
        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()



@app.route("/candidates/delete/<int:candidate_id>", methods=["POST"])
@admin_required
def delete_candidate(candidate_id):
    connection = None
    cursor = None

    try:
        connection = mysql.connector.connect(**DB_CONFIG)
        cursor = connection.cursor()

        # Check whether the candidate has applications.
        cursor.execute(
            "SELECT COUNT(*) FROM applications WHERE candidate_id = %s",
            (candidate_id,)
        )
        application_count = cursor.fetchone()[0]

        if application_count > 0:
            flash(
                "This candidate has applications linked to them. "
                "Deletion is not allowed to protect recruitment records.",
                "error"
            )
            return redirect(url_for("candidates"))

        # Delete only if the candidate exists and has no applications.
        cursor.execute(
            "DELETE FROM candidates WHERE candidate_id = %s",
            (candidate_id,)
        )

        if cursor.rowcount == 0:
            flash("Candidate not found.", "error")
        else:
            connection.commit()
            flash("Candidate deleted successfully.", "success")

    except Error as e:
        if connection and connection.is_connected():
            connection.rollback()

        app.logger.error("Candidate deletion failed: %s", e)
        flash(
            "Could not delete the candidate. Related records may exist.",
            "error"
        )

    finally:
        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()

    return redirect(url_for("candidates"))


@app.route("/applications", methods=["GET", "POST"])
@admin_required
def applications():
    connection = None
    cursor = None

    try:
        connection = mysql.connector.connect(**DB_CONFIG)
        cursor = connection.cursor(dictionary=True)

        if request.method == "POST":
            candidate_id = request.form.get("candidate_id", "").strip()
            job_id = request.form.get("job_id", "").strip()
            application_date = request.form.get("application_date", "").strip()
            source = request.form.get("source", "").strip() or None
            status = request.form.get("status", "Applied").strip()
            notes = request.form.get("notes", "").strip() or None

            allowed_statuses = {
                "Applied", "Shortlisted", "Interview",
                "Selected", "Rejected", "Hired"
            }

            if not candidate_id or not job_id or not application_date:
                flash(
                    "Candidate, job, and application date are required.",
                    "error"
                )
                return redirect(url_for("applications"))

            if status not in allowed_statuses:
                flash("Invalid application status.", "error")
                return redirect(url_for("applications"))

            try:
                candidate_id = int(candidate_id)
                job_id = int(job_id)
                date.fromisoformat(application_date)
            except ValueError:
                flash("Please enter valid candidate, job, and date values.", "error")
                return redirect(url_for("applications"))

            # Confirm that the selected candidate and job exist.
            cursor.execute(
                "SELECT candidate_id FROM candidates WHERE candidate_id = %s",
                (candidate_id,)
            )
            if not cursor.fetchone():
                flash("Selected candidate does not exist.", "error")
                return redirect(url_for("applications"))

            cursor.execute(
                "SELECT job_id FROM jobs WHERE job_id = %s",
                (job_id,)
            )
            if not cursor.fetchone():
                flash("Selected job does not exist.", "error")
                return redirect(url_for("applications"))

            cursor.execute(
                """
                INSERT INTO applications
                (candidate_id, job_id, application_date, source, status, notes)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (
                    candidate_id, job_id, application_date,
                    source, status, notes
                )
            )

            connection.commit()
            flash("Application registered successfully.", "success")
            return redirect(url_for("applications"))

        # Load candidates for the dropdown.
        cursor.execute(
            "SELECT candidate_id, full_name FROM candidates ORDER BY full_name"
        )
        candidate_list = cursor.fetchall()

        # Load jobs for the dropdown.
        cursor.execute(
            "SELECT job_id, job_title, status FROM jobs ORDER BY job_title"
        )
        job_list = cursor.fetchall()

        # Display applications with candidate names and job titles.
        cursor.execute(
            """
            SELECT a.application_id, a.application_date, a.source,
                   a.status, a.notes,
                   c.full_name, j.job_title
            FROM applications a
            JOIN candidates c ON a.candidate_id = c.candidate_id
            JOIN jobs j ON a.job_id = j.job_id
            ORDER BY a.created_at DESC
            """
        )
        application_list = cursor.fetchall()

        return render_template(
            "applications.html",
            candidate_list=candidate_list,
            job_list=job_list,
            application_list=application_list
        )

    except Error as e:
        if connection and connection.is_connected():
            connection.rollback()

        if request.method == "POST" and getattr(e, "errno", None) == 1062:
            flash(
                "This candidate has already applied for this job.",
                "error"
            )
            return redirect(url_for("applications"))

        app.logger.error("Application operation failed: %s", e)
        flash("A database error occurred. Please try again.", "error")
        return redirect(url_for("home"))

    finally:
        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()




@app.route("/interviews", methods=["GET", "POST"])
@admin_required
def interviews():
    connection = None
    cursor = None

    try:
        connection = mysql.connector.connect(**DB_CONFIG)
        cursor = connection.cursor(dictionary=True)

        if request.method == "POST":
            application_id = request.form.get(
                "application_id", ""
            ).strip()
            interview_date = request.form.get(
                "interview_date", ""
            ).strip()
            interview_time = request.form.get(
                "interview_time", ""
            ).strip() or None
            interview_type = request.form.get(
                "interview_type", "Online"
            ).strip()
            interview_round = request.form.get(
                "interview_round", ""
            ).strip() or None
            interviewer = request.form.get(
                "interviewer", ""
            ).strip() or None
            result = request.form.get(
                "result", "Pending"
            ).strip()
            feedback = request.form.get(
                "feedback", ""
            ).strip() or None

            allowed_types = {"Online", "In-Person", "Phone"}
            allowed_results = {
                "Pending", "Passed", "Failed",
                "Rescheduled", "Cancelled"
            }

            if not application_id or not interview_date:
                flash(
                    "Application and interview date are required.",
                    "error"
                )
                return redirect(url_for("interviews"))

            try:
                application_id = int(application_id)
                date.fromisoformat(interview_date)
            except ValueError:
                flash(
                    "Please select a valid application and date.",
                    "error"
                )
                return redirect(url_for("interviews"))

            if interview_type not in allowed_types:
                flash("Invalid interview type.", "error")
                return redirect(url_for("interviews"))

            if result not in allowed_results:
                flash("Invalid interview result.", "error")
                return redirect(url_for("interviews"))

            cursor.execute(
                """
                SELECT application_id
                FROM applications
                WHERE application_id = %s
                """,
                (application_id,)
            )

            if not cursor.fetchone():
                flash("The selected application does not exist.", "error")
                return redirect(url_for("interviews"))

            cursor.execute(
                """
                INSERT INTO interviews
                (
                    application_id, interview_date, interview_time,
                    interview_type, interview_round, interviewer,
                    result, feedback
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    application_id, interview_date, interview_time,
                    interview_type, interview_round, interviewer,
                    result, feedback
                )
            )

            connection.commit()
            flash("Interview scheduled successfully.", "success")
            return redirect(url_for("interviews"))

        cursor.execute(
            """
            SELECT
                a.application_id,
                c.full_name,
                j.job_title,
                a.status
            FROM applications a
            JOIN candidates c
                ON a.candidate_id = c.candidate_id
            JOIN jobs j
                ON a.job_id = j.job_id
            ORDER BY a.application_id DESC
            """
        )
        application_list = cursor.fetchall()

        cursor.execute(
            """
            SELECT
                i.interview_id,
                i.application_id,
                i.interview_date,
                i.interview_time,
                i.interview_type,
                i.interview_round,
                i.interviewer,
                i.result,
                i.feedback,
                c.full_name,
                j.job_title
            FROM interviews i
            JOIN applications a
                ON i.application_id = a.application_id
            JOIN candidates c
                ON a.candidate_id = c.candidate_id
            JOIN jobs j
                ON a.job_id = j.job_id
            ORDER BY i.interview_date DESC, i.interview_time DESC
            """
        )
        interview_list = cursor.fetchall()

        return render_template(
            "interviews.html",
            application_list=application_list,
            interview_list=interview_list
    )

    except Error as e:
        if connection and connection.is_connected():
            connection.rollback()

        app.logger.error("Interview operation failed: %s", e)
        flash("A database error occurred. Please try again.", "error")
        return redirect(url_for("home"))

    finally:
        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()

@app.route('/interview/<int:interview_id>', methods=['GET', 'POST'])
@admin_required
def interview_details(interview_id):
    connection = None
    cursor = None

    try:
        connection = mysql.connector.connect(**DB_CONFIG)
        cursor = connection.cursor(dictionary=True)
        if request.method == "POST":
            result = request.form.get("result", "").strip()
            feedback = request.form.get("feedback", "").strip()

            allowed_results = {
                "Pending", "Passed", "Failed",
                "Rescheduled", "Cancelled"
            }

            if result not in allowed_results:
                flash("Invalid interview result.", "error")
                return redirect(
                    url_for("interview_details",
                            interview_id=interview_id)
                )

            cursor.execute(
                """
                UPDATE interviews
                SET result = %s, feedback = %s
                WHERE interview_id = %s
                """,
                (result, feedback or None, interview_id)
            )

            connection.commit()

            flash("Interview result updated successfully.", "success")

            return redirect(
                url_for("interview_details",
                        interview_id=interview_id)
            )

        cursor.execute(
            """
            SELECT
                i.interview_id,
                i.application_id,
                i.interview_date,
                i.interview_time,
                i.interview_type,
                i.interview_round,
                i.interviewer,
                i.result,
                i.feedback,
                c.full_name,
                c.email,
                c.phone,
                c.preferred_role,
                j.job_title
            FROM interviews i
            JOIN applications a
                ON i.application_id = a.application_id
            JOIN candidates c
                ON a.candidate_id = c.candidate_id
            JOIN jobs j
                ON a.job_id = j.job_id
            WHERE i.interview_id = %s
            """,
            (interview_id,)
        )

        interview = cursor.fetchone()

        if not interview:
            flash("Interview not found.", "error")
            return redirect(url_for("interviews"))

        scheduled_at = None

        if interview["interview_time"]:
            interview_time = interview["interview_time"]

            if isinstance(interview_time, timedelta):
                interview_time = (
                    datetime.min + interview_time
                ).time()

            scheduled_at = datetime.combine(
                interview["interview_date"],
                interview_time
            )
        else:
          scheduled_at = datetime.combine(
           interview["interview_date"],
            datetime.min.time()
        )

        if (
            interview["result"] == "Pending"
            and scheduled_at < datetime.now()
        ):
            interview["progress_status"] = "Awaiting HR Update"
        else:
            interview["progress_status"] = "Scheduled"

        return render_template(
            "interview_details.html",
            interview=interview
        )

    except Error as e:
        app.logger.error("Interview details error: %s", e)
        flash("Unable to load interview details.", "error")
        return redirect(url_for("interviews"))

    finally:
        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()

# ==========================================
# 8. RECRUITMENT ANALYTICS AND REPORTS
# ==========================================

@app.route("/analytics")
@admin_required
def analytics():
    connection = None
    cursor = None

    try:
        connection = mysql.connector.connect(**DB_CONFIG)
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT status, COUNT(*) AS total
            FROM applications
            GROUP BY status
        """)
        results = cursor.fetchall()
    
        # Get applications grouped by job title
        cursor.execute("""
            SELECT
                j.job_title,
                COUNT(a.application_id) AS total
            FROM jobs j
            LEFT JOIN applications a
                ON j.job_id = a.job_id
            GROUP BY j.job_id, j.job_title
            ORDER BY total DESC
        """)

        job_results = cursor.fetchall()
        # Get interview results
        cursor.execute("""
            SELECT
                result,
                COUNT(*) AS total
            FROM interviews
            GROUP BY result
        """)

        interview_results = cursor.fetchall()

        cursor.execute("""
            SELECT
                CASE
                    WHEN experience_years = 0 THEN 'Fresher'
                    WHEN experience_years BETWEEN 1 AND 2 THEN '1-2 Years'
                    WHEN experience_years BETWEEN 3 AND 5 THEN '3-5 Years'
                    ELSE 'Above 5 Years'
                END AS experience_level,
                COUNT(*) AS total
            FROM candidates
            GROUP BY experience_level
            ORDER BY MIN(experience_years)
        """)

        experience_results = cursor.fetchall()
        cursor.execute("""
            SELECT
                j.department,
                COUNT(a.application_id) AS total
            FROM jobs j
            LEFT JOIN applications a
                ON j.job_id = a.job_id
            GROUP BY j.department
            ORDER BY total DESC
        """)

        department_results = cursor.fetchall()
                # Create DataFrame for interview analysis
        interview_df = pd.DataFrame(
            interview_results,
            columns=["result", "total"]
        )
        experience_df = pd.DataFrame(
            experience_results,
            columns=["experience_level", "total"]
        )
        department_df = pd.DataFrame(
            department_results,
            columns=["department", "total"]
        )
        # Calculate interview performance metrics
        total_interviews = int(interview_df["total"].sum())

        passed_interviews = int(
            interview_df.loc[
                interview_df["result"] == "Passed", "total"
            ].sum()
        )

        failed_interviews = int(
            interview_df.loc[
                interview_df["result"] == "Failed", "total"
            ].sum()
        )

        pending_interviews = int(
            interview_df.loc[
                interview_df["result"] == "Pending", "total"
            ].sum()
        )

        # Create DataFrame for job-wise applications
        job_df = pd.DataFrame(
            job_results,
            columns=["job_title", "total"]
        )

        # Organize the database results using Pandas.
        df = pd.DataFrame(results, columns=["status", "total"])

        all_statuses = [
            "Applied", "Shortlisted", "Interview",
            "Selected", "Rejected", "Hired"
        ]

        if df.empty:
            df = pd.DataFrame(columns=["status", "total"])

        df = df.set_index("status").reindex(
            all_statuses, fill_value=0
        ).reset_index()

        # Calculate recruitment performance metrics.
        total_applications = int(df["total"].sum())

        selected_candidates = int(
            df.loc[
                df["status"].isin(["Selected", "Hired"]), "total"
            ].sum()
        )

        rejected_applications = int(
            df.loc[df["status"] == "Rejected", "total"].sum()
        )

        selection_rate = (
            round((selected_candidates / total_applications) * 100, 2)
            if total_applications > 0 else 0
        )

        # Create and save the application status bar chart.
        os.makedirs("static/charts", exist_ok=True)

        plt.figure(figsize=(9, 5))
        plt.bar(df["status"], df["total"])
        plt.title("Application Status Distribution")
        plt.xlabel("Application Status")
        plt.ylabel("Number of Applications")
        plt.xticks(rotation=20)
        plt.tight_layout()
        plt.savefig("static/charts/application_status.png")
        plt.close()

        # Create and save the job-wise application chart.
        plt.figure(figsize=(9, 5))
        plt.bar(job_df["job_title"], job_df["total"])
        plt.title("Applications by Job Title")
        plt.xlabel("Job Title")
        plt.ylabel("Number of Applications")
        plt.xticks(rotation=30, ha="right")
        plt.tight_layout()
        plt.savefig("static/charts/job_applications.png")
        plt.close()
                # Create interview results chart
        plt.figure(figsize=(8, 5))

        plt.bar(
            interview_df["result"],
            interview_df["total"]
        )

        plt.title("Interview Results Analysis")
        plt.xlabel("Interview Result")
        plt.ylabel("Number of Interviews")

        plt.xticks(rotation=20)
        plt.tight_layout()

        plt.savefig("static/charts/interview_results.png")
        plt.figure(figsize=(8, 5))

        if not experience_df.empty:
            plt.bar(
                experience_df["experience_level"],
                experience_df["total"]
            )

            plt.title("Candidate Experience Analysis")
            plt.xlabel("Experience Level")
            plt.ylabel("Number of Candidates")
            plt.tight_layout()

            plt.savefig("static/charts/candidate_experience.png")
            plt.figure(figsize=(9, 5))

        if not department_df.empty:
            plt.bar(
                department_df["department"].fillna("Not Specified"),
                department_df["total"]
            )

            plt.title("Department-Wise Recruitment Analysis")
            plt.xlabel("Department")
            plt.ylabel("Number of Applications")
            plt.xticks(rotation=30)
            plt.tight_layout()

            plt.savefig("static/charts/department_analysis.png")

            plt.close()
        else:
            plt.close()
        plt.close()

        # Display analytics on the webpage.
        return render_template(
            "analytics.html",
            job_data=job_df.to_dict(orient="records"),
            interview_data=interview_df.to_dict(orient="records"),
            data=df.to_dict(orient="records"),
            experience_data=experience_df.to_dict(orient="records"),
            department_data=department_df.to_dict(orient="records"),
            total_applications=total_applications,
            selected_candidates=selected_candidates,
            rejected_applications=rejected_applications,
            selection_rate=selection_rate,
            total_interviews=total_interviews,
            passed_interviews=passed_interviews,
            failed_interviews=failed_interviews,
            pending_interviews=pending_interviews,
        )
    
    except Error as e:
        app.logger.exception("Database error while loading analytics")
        return f"Database Error: {e}", 500

    finally:
        if cursor is not None:
            cursor.close()

        if connection is not None and connection.is_connected():
            connection.close()


@app.route("/reports")
@admin_required
def reports():
    return render_template("reports.html")


@app.route("/download_report")
@admin_required
def download_report():
    try:
        connection = mysql.connector.connect(**DB_CONFIG)

        query = """
            SELECT
                c.full_name AS Candidate_Name,
                c.email AS Candidate_Email,
                j.job_title AS Job_Title,
                a.application_date AS Application_Date,
                a.status AS Application_Status
            FROM applications a
            JOIN candidates c
                ON a.candidate_id = c.candidate_id
            JOIN jobs j
                ON a.job_id = j.job_id
            ORDER BY a.application_date DESC
        """

        df = pd.read_sql(query, connection)
        connection.close()

        os.makedirs("reports", exist_ok=True)

        file_path = "reports/recruitment_report.xlsx"
        df.to_excel(file_path, index=False, engine="openpyxl")

        from flask import send_file

        return send_file(
            file_path,
            as_attachment=True,
            download_name="Recruitment_Report.xlsx"
        )

    except Exception as e:
        return f"Report Generation Error: {e}"

def get_chatbot_database_summary():

    connection = None
    cursor = None

    try:
        connection = mysql.connector.connect(**DB_CONFIG)
        cursor = connection.cursor(dictionary=True)

        summary = {}

        # Basic recruitment statistics
        queries = {
            "total_candidates": "SELECT COUNT(*) AS total FROM candidates",

            "total_jobs": "SELECT COUNT(*) AS total FROM jobs",

            "open_jobs": """
                SELECT COUNT(*) AS total
                FROM jobs
                WHERE status = 'Open'
            """,

            "total_applications": """
                SELECT COUNT(*) AS total FROM applications
            """,

            "selected_candidates": """
                SELECT COUNT(*) AS total
                FROM applications
                WHERE status IN ('Selected', 'Hired')
            """,

            "total_interviews": """
                SELECT COUNT(*) AS total FROM interviews
            """,

            "pending_interviews": """
                SELECT COUNT(*) AS total
                FROM interviews
                WHERE result = 'Pending'
            """,

            "fresher_candidates": """
                SELECT COUNT(*) AS total
                FROM candidates
                WHERE experience_years = 0
            """
        }

        for key, query in queries.items():
            cursor.execute(query)
            result = cursor.fetchone()
            summary[key] = result["total"]

        # Selection rate
        if summary["total_applications"] > 0:
            summary["selection_rate"] = round(
                summary["selected_candidates"]
                / summary["total_applications"] * 100, 2
            )
        else:
            summary["selection_rate"] = 0

        # Interview success rate (Passed / Passed + Failed)
        cursor.execute("""
            SELECT
                SUM(CASE WHEN result = 'Passed' THEN 1 ELSE 0 END) AS passed,
                SUM(CASE WHEN result = 'Failed' THEN 1 ELSE 0 END) AS failed
            FROM interviews
        """)

        interview_data = cursor.fetchone()

        passed = interview_data["passed"] or 0
        failed = interview_data["failed"] or 0

        completed_interviews = passed + failed

        if completed_interviews > 0:
            summary["interview_success_rate"] = round(
                passed / completed_interviews * 100, 2
            )
        else:
            summary["interview_success_rate"] = 0

        # Job with the highest number of applications
        cursor.execute("""
            SELECT
                j.job_title,
                COUNT(a.application_id) AS application_count
            FROM jobs j
            LEFT JOIN applications a
                ON j.job_id = a.job_id
            GROUP BY j.job_id, j.job_title
            ORDER BY application_count DESC, j.job_title
            LIMIT 1
        """)

        summary["top_job"] = cursor.fetchone()

        # Department with the highest number of applications
        cursor.execute("""
            SELECT
                j.department,
                COUNT(a.application_id) AS application_count
            FROM jobs j
            LEFT JOIN applications a
                ON j.job_id = a.job_id
            GROUP BY j.department
            ORDER BY application_count DESC
            LIMIT 1
        """)

        summary["top_department"] = cursor.fetchone()

        return summary

    except mysql.connector.Error:
        app.logger.exception(
            "Unable to retrieve recruitment database summary"
        )
        return None

    finally:
        if cursor:
            cursor.close()

        if connection and connection.is_connected():
            connection.close()



@app.route("/chatbot", methods=["GET", "POST"])
def chatbot():

    if request.method == "POST":

        user_message = request.json.get("message", "").strip()

        if not user_message:
            return jsonify({"reply": "Please enter a message."})

        # Get live information from MySQL
        database_summary = get_chatbot_database_summary()

        if database_summary is None:
            return jsonify({
                "reply": "Unable to retrieve recruitment database information. Please check your database connection."
            }), 500

        try:
            response = requests.post(
                "http://localhost:11434/api/generate",
                json={
                    "model": "llama3.2:3b",
                    "prompt": (
                        "You are an AI Recruitment Assistant helping HR recruiters. "
                        "Give simple, practical and professional answers. "
                        "Use the following live recruitment database information "
                        "to answer questions about this recruitment system. "
                        "The database summary contains verified SQL query results. "
                        "Always use the values provided in the summary. "
                        "For top_job, use job_title and application_count. "
                        "For top_department, use department and application_count. "
                        "Never say information is unavailable if a value is present. "
                        "Do not invent or change any statistics.\n\n"

                        f"Recruitment Database Summary:\n{database_summary}\n\n"

                        f"User Question: {user_message}"
                    ),
                    "stream": False
                },
                timeout=120
            )

            response.raise_for_status()
            ai_reply = response.json().get("response", "")

            return jsonify({"reply": ai_reply})

        except requests.exceptions.RequestException:
            app.logger.exception("Ollama connection failed")

            return jsonify({
                "reply": "Unable to connect to the AI assistant. Please check that Ollama is running."
            }), 503

    return render_template("chatbot.html")


@app.errorhandler(413)
def resume_too_large(error):
    flash("Resume file is too large. Maximum allowed size is 5 MB.", "error")

    # Send candidates back to the page from which the upload was submitted.
    if request.path.startswith("/apply/"):
        return redirect(url_for("careers"))

    return redirect(url_for("candidates"))


@app.route("/careers")
def careers():
    connection = None
    cursor = None

    try:
        connection = mysql.connector.connect(**DB_CONFIG)
        cursor = connection.cursor(dictionary=True)

        # Show only open jobs whose closing date has not passed.
        cursor.execute("""
            SELECT
                job_id, job_title, department, location,
                employment_type, experience_required,
                salary_min, salary_max, job_description,
                required_skills, posted_date, closing_date, status
            FROM jobs
            WHERE status = 'Open'
              AND (closing_date IS NULL OR closing_date >= CURDATE())
            ORDER BY posted_date DESC, created_at DESC
        """)

        job_list = cursor.fetchall()
        return render_template("careers.html", job_list=job_list)

    except Error:
        app.logger.exception("Could not load careers page")
        flash("Unable to load available jobs. Please try again.", "error")
        return render_template("careers.html", job_list=[]), 500

    finally:
        if cursor is not None:
            cursor.close()
        if connection is not None and connection.is_connected():
            connection.close()


@app.route("/apply/<int:job_id>", methods=["GET", "POST"])
def apply_job(job_id):
    connection = None
    cursor = None
    saved_path = None
    stored_name = None

    try:
        connection = mysql.connector.connect(**DB_CONFIG)
        cursor = connection.cursor(dictionary=True)

        # A candidate can apply only while the job is open and not expired.
        cursor.execute("""
            SELECT
                job_id, job_title, department, location,
                employment_type, experience_required,
                salary_min, salary_max, job_description,
                required_skills, closing_date, status
            FROM jobs
            WHERE job_id = %s
              AND status = 'Open'
              AND (closing_date IS NULL OR closing_date >= CURDATE())
        """, (job_id,))

        job = cursor.fetchone()

        if not job:
            flash("This job is no longer available.", "error")
            return redirect(url_for("careers"))

        if request.method == "GET":
            return render_template("apply_job.html", job=job)

        # Read candidate information from the application form.
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        phone = request.form.get("phone", "").strip() or None
        location = request.form.get("location", "").strip() or None
        education = request.form.get("education", "").strip() or None
        preferred_role = (
            request.form.get("preferred_role", "").strip() or job["job_title"]
        )
        skills = request.form.get("skills", "").strip() or None
        experience_text = request.form.get("experience_years", "0").strip()
        resume = request.files.get("resume")

        if not full_name or not email:
            flash("Full name and email are required.", "error")
            return redirect(url_for("apply_job", job_id=job_id))

        if "@" not in email or email.startswith("@") or email.endswith("@"):
            flash("Please enter a valid email address.", "error")
            return redirect(url_for("apply_job", job_id=job_id))

        try:
            experience = Decimal(experience_text or "0")
            if (
                not experience.is_finite()
                or experience < 0
                or experience >= Decimal("1000")
                or experience.as_tuple().exponent < -1
            ):
                raise ValueError
        except (InvalidOperation, ValueError):
            flash("Enter valid experience, such as 0, 1.5, or 2.", "error")
            return redirect(url_for("apply_job", job_id=job_id))

        if resume and resume.filename and not allowed_resume_file(resume.filename):
            flash("Resume must be a PDF or DOCX file.", "error")
            return redirect(url_for("apply_job", job_id=job_id))

        # Find an existing candidate by email.
        cursor.execute("""
            SELECT candidate_id, resume_path
            FROM candidates
            WHERE email = %s
        """, (email,))
        candidate = cursor.fetchone()

        if candidate:
            candidate_id = candidate["candidate_id"]
            old_resume = candidate.get("resume_path")
        else:
            candidate_id = None
            old_resume = None

        # Prevent the same candidate from applying twice for this job.
        if candidate_id is not None:
            cursor.execute("""
                SELECT application_id
                FROM applications
                WHERE candidate_id = %s AND job_id = %s
                LIMIT 1
            """, (candidate_id, job_id))

            if cursor.fetchone():
                flash("You have already applied for this job.", "warning")
                return redirect(url_for("careers"))

        # Create or update the candidate record.
        if candidate_id is None:
            cursor.execute("""
                INSERT INTO candidates (
                    full_name, email, phone, location, education,
                    preferred_role, skills, experience_years
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """, (
                full_name, email, phone, location, education,
                preferred_role, skills, experience
            ))
            candidate_id = cursor.lastrowid
        else:
            cursor.execute("""
                UPDATE candidates
                SET full_name = %s,
                    phone = %s,
                    location = %s,
                    education = %s,
                    preferred_role = %s,
                    skills = %s,
                    experience_years = %s
                WHERE candidate_id = %s
            """, (
                full_name, phone, location, education,
                preferred_role, skills, experience, candidate_id
            ))

        # Save the optional resume and store its filename in MySQL.
        if resume and resume.filename:
            original_name = secure_filename(resume.filename)
            if not original_name or "." not in original_name:
                raise ValueError("Invalid resume filename.")

            extension = original_name.rsplit(".", 1)[1].lower()
            stored_name = (
                f"candidate_{candidate_id}_{uuid.uuid4().hex}.{extension}"
            )
            saved_path = os.path.join(RESUME_FOLDER, stored_name)
            resume.save(saved_path)

            cursor.execute("""
                UPDATE candidates
                SET resume_filename = %s, resume_path = %s
                WHERE candidate_id = %s
            """, (original_name, stored_name, candidate_id))

        # Register the application for the selected job.
        cursor.execute("""
            INSERT INTO applications (
                candidate_id, job_id, application_date, source, status
            )
            VALUES (%s, %s, %s, %s, %s)
        """, (
            candidate_id, job_id, date.today(), "Careers Website", "Applied"
        ))

        connection.commit()

        # Remove the old resume only after the new DB record is committed.
        if saved_path and old_resume and old_resume != stored_name:
            old_path = os.path.join(RESUME_FOLDER, old_resume)
            try:
                if os.path.isfile(old_path):
                    os.remove(old_path)
            except OSError:
                app.logger.warning("Could not remove previous resume: %s", old_path)

        flash("Your application was submitted successfully!", "success")
        return redirect(url_for("careers"))

    except (InvalidOperation, ValueError):
        if connection is not None and connection.is_connected():
            connection.rollback()
        if saved_path and os.path.isfile(saved_path):
            os.remove(saved_path)
        flash("Please check the details entered in the application form.", "error")
        return redirect(url_for("apply_job", job_id=job_id))

    except Error as error:
        if connection is not None and connection.is_connected():
            connection.rollback()
        if saved_path and os.path.isfile(saved_path):
            os.remove(saved_path)

        if getattr(error, "errno", None) == 1062:
            flash("You have already applied, or this email is already registered.", "warning")
            return redirect(url_for("careers"))

        app.logger.exception("Candidate application failed")
        flash("Unable to submit your application. Please try again.", "error")
        return redirect(url_for("careers"))

    except OSError:
        if connection is not None and connection.is_connected():
            connection.rollback()
        if saved_path and os.path.isfile(saved_path):
            os.remove(saved_path)
        app.logger.exception("Resume file operation failed")
        flash("The resume could not be saved. Please try again.", "error")
        return redirect(url_for("apply_job", job_id=job_id))

    finally:
        if cursor is not None:
            cursor.close()
        if connection is not None and connection.is_connected():
            connection.close()


if __name__ == "__main__":
    app.run(debug=True)
