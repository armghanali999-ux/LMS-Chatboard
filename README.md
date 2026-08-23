# Student Performance Analysis & Prediction System

A Django application covering role-based access, student management, validated academic-data imports, performance analysis, visualization dashboards, a permission-aware AI assistant, machine-learning predictions, and printable reports.

## Technology

- Python 3 and Django
- SQLite for local development
- Pandas and NumPy for preprocessing and analytics
- Matplotlib for server-generated charts
- Scikit-learn for classification and regression
- Bootstrap 5, HTML, CSS, and JavaScript

## Install and run on Windows

Open PowerShell in the project directory:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Open `http://127.0.0.1:8000/`. The Django administration site is available at `http://127.0.0.1:8000/admin/` to superusers.

To add the safe development demonstration accounts and academic records:

```powershell
python manage.py seed_demo_data
```

The demo usernames are `demo_teacher1` through `demo_teacher3` and `demo_student1` through `demo_student4`. Their development-only password is `DemoPass123!`. Do not use these credentials in production.

## Roles and permissions

- Admin: full student, academic, visualization, model-training, prediction, and reporting access.
- Teacher: student management plus analysis, predictions, chatbot context, and reports for classes assigned through `TeacherClassAccess`.
- Student: only their linked profile, academic analysis, predictions, chatbot context, and individual report.

Public signup supports Teacher and Student accounts only. Admin accounts must be created with `createsuperuser`.

## Academic CSV format

Admin and Teacher users can validate, preview, and confirm imports at `/academics/upload/`. CSV files must be UTF-8 and contain exactly these columns:

```text
student_id,subject_code,subject_name,academic_year,term,marks_obtained,max_marks,grade,attendance_percentage
```

Academic years use `YYYY-YYYY`; terms are First, Second, or Annual; marks must be within the maximum; attendance must be from 0 to 100. Cleaning, corrections, failures, duplicate rows, and duplicate imports are reported explicitly. Imports use database transactions.

## Analytics, predictions, and reports

- `/academics/analysis/`: descriptive statistics and detected patterns.
- `/academics/dashboard/`: charts for marks, attendance, grades, subjects, correlation, and pass/fail ratio.
- `/predictions/`: expected marks, pass/fail estimates, probabilities, model metrics, and Admin model training.
- `/reports/`: printable individual, class, and prediction reports with authorized filters and charts.

Machine-learning inputs are attendance, subject, academic year, term, class, and section. Student identity, existing marks, and grades are excluded from inputs to prevent identity-based learning and target leakage. Training requires at least ten usable records and both pass and fail examples. Predictions are estimates, not guaranteed outcomes.

Model artifacts are generated only by the server and saved under `model_artifacts/`. They are versioned and linked to database training metadata. The system has no model-upload endpoint and never loads a user-supplied model path.

## AI assistant configuration

Configure and validate a Groq key with the interactive command below. The key input is hidden and, after a successful provider test, is stored only in the local gitignored `.env` file:

```powershell
python manage.py configure_chatbot --runserver
```

If `CHATBOT_API_KEY` is already set and tested in the current terminal, reuse it without another hidden prompt:

```powershell
python manage.py configure_chatbot --use-environment --runserver
```

If your Groq project blocks the default `openai/gpt-oss-20b` model, select an allowed model from Groq's Models page. For example:

```powershell
python manage.py configure_chatbot --use-environment --model llama-3.3-70b-versatile --runserver
```

To use Mistral instead, create a Mistral API key and run:

```powershell
python manage.py configure_chatbot --mistral --runserver
```

The application automatically loads local `.env` values, while explicit operating-system environment variables take precedence. Never put a real API key in source code, `.env.example`, screenshots, or commits. Optional variables are documented in `.env.example`, including timeout, history, context, and throttling limits.

The chatbot receives only server-built authorized context and cannot run arbitrary SQL. Prediction questions use the controlled saved-model service; if no trained model exists, it reports that predictions are unavailable rather than fabricating an answer.

## Production environment

Set at minimum:

```text
DJANGO_SECRET_KEY=<long-random-secret>
DJANGO_DEBUG=False
DJANGO_ALLOWED_HOSTS=your-domain.example
```

SQLite is suitable for local development. Review database, static-file, HTTPS, email, backup, and deployment settings before production use.

## Verification

```powershell
python manage.py migrate
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
```

## Files excluded from version control

The `.gitignore` excludes `.env`, `db.sqlite3`, virtual environments, uploaded media, collected static files, Matplotlib caches, and generated model artifacts. Do not commit databases containing personal information, API keys, generated models, or temporary uploads.
