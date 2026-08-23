import hashlib
import base64
import io
import os
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

os.environ.setdefault("MPLCONFIGDIR", str(settings.BASE_DIR / ".matplotlib-cache"))

from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    mean_absolute_error,
    mean_squared_error,
    precision_score,
    r2_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from academics.access import authorized_students
from academics.models import AcademicRecord
from academics.services import calculated_grade
from accounts.models import User
from .models import ModelTrainingRun


ARTIFACT_SCHEMA_VERSION = 1
NUMERIC_FEATURES = ["attendance"]
CATEGORICAL_FEATURES = ["subject_code", "academic_year", "term", "class_name", "section"]
FEATURES = NUMERIC_FEATURES + CATEGORICAL_FEATURES
FEATURE_LABELS = ["Attendance", "Subject", "Academic year", "Term", "Class", "Section"]


class PredictionServiceError(Exception):
    user_message = "Predictions are temporarily unavailable."


class InsufficientTrainingData(PredictionServiceError):
    user_message = "Not enough usable academic data exists to train both prediction models."


class ModelUnavailable(PredictionServiceError):
    user_message = "No trained prediction model is available. An administrator must train a model first."


class InvalidModelArtifact(PredictionServiceError):
    user_message = "The saved model artifact is unavailable or invalid. Ask an administrator to retrain it."


def _record_queryset(students=None):
    records = AcademicRecord.objects.select_related("student", "subject", "result", "attendance").filter(
        result__isnull=False,
        attendance__isnull=False,
    )
    if students is not None:
        records = records.filter(student__in=students)
    return records


def records_frame(records):
    """Build leakage-safe features and targets from cleaned academic records."""
    rows = []
    for record in records:
        percentage = float(record.result.percentage)
        attendance = float(record.attendance.percentage)
        if not np.isfinite(percentage) or not np.isfinite(attendance):
            continue
        rows.append(
            {
                "record_id": record.pk,
                "student_id": record.student.student_id,
                "student_name": record.student.full_name,
                "subject": record.subject.name,
                "subject_code": record.subject.code,
                "academic_year": record.academic_year,
                "term": record.term,
                "term_label": record.get_term_display(),
                "class_name": record.student.class_name,
                "section": record.student.section,
                "attendance": attendance,
                "target_marks": percentage,
                "target_pass": int(percentage >= 50),
            }
        )
    return pd.DataFrame(rows)


def _preprocessor():
    numeric = Pipeline([("imputer", SimpleImputer(strategy="median"))])
    categorical = Pipeline(
        [
            ("imputer", SimpleImputer(strategy="most_frequent")),
            ("encoder", OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
        ]
    )
    return ColumnTransformer(
        [("numeric", numeric, NUMERIC_FEATURES), ("categorical", categorical, CATEGORICAL_FEATURES)],
        remainder="drop",
    )


def _classification_pipeline():
    return Pipeline(
        [
            ("preprocess", _preprocessor()),
            (
                "model",
                RandomForestClassifier(
                    n_estimators=150,
                    max_depth=6,
                    min_samples_leaf=1,
                    class_weight="balanced",
                    random_state=settings.ML_RANDOM_STATE,
                    n_jobs=1,
                ),
            ),
        ]
    )


def _regression_pipeline():
    return Pipeline(
        [
            ("preprocess", _preprocessor()),
            (
                "model",
                RandomForestRegressor(
                    n_estimators=150,
                    max_depth=6,
                    min_samples_leaf=1,
                    random_state=settings.ML_RANDOM_STATE,
                    n_jobs=1,
                ),
            ),
        ]
    )


def _artifact_path(filename):
    root = Path(settings.ML_ARTIFACT_DIR).resolve()
    if Path(filename).name != filename or not filename.startswith("performance_models_") or not filename.endswith(".joblib"):
        raise InvalidModelArtifact
    path = (root / filename).resolve()
    if path.parent != root:
        raise InvalidModelArtifact
    return path


def train_models(user):
    if user.effective_role != User.Role.ADMIN:
        raise PermissionDenied
    frame = records_frame(list(_record_queryset()))
    minimum = settings.ML_MIN_TRAINING_RECORDS
    if len(frame) < minimum:
        raise InsufficientTrainingData(
            f"At least {minimum} usable academic records are required; {len(frame)} are available."
        )
    class_counts = frame["target_pass"].value_counts()
    if set(class_counts.index) != {0, 1} or int(class_counts.min()) < 2:
        raise InsufficientTrainingData(
            "Training requires both pass and fail examples, with at least two records in each class."
        )

    train_indices, test_indices = train_test_split(
        frame.index,
        test_size=0.25,
        random_state=settings.ML_RANDOM_STATE,
        stratify=frame["target_pass"],
    )
    x_train, x_test = frame.loc[train_indices, FEATURES], frame.loc[test_indices, FEATURES]
    y_class_train = frame.loc[train_indices, "target_pass"]
    y_class_test = frame.loc[test_indices, "target_pass"]
    y_marks_train = frame.loc[train_indices, "target_marks"]
    y_marks_test = frame.loc[test_indices, "target_marks"]

    classifier = _classification_pipeline()
    regressor = _regression_pipeline()
    classifier.fit(x_train, y_class_train)
    regressor.fit(x_train, y_marks_train)

    class_prediction = classifier.predict(x_test)
    class_probability = classifier.predict_proba(x_test)[:, list(classifier.classes_).index(1)]
    marks_prediction = regressor.predict(x_test)
    class_metrics = {
        "accuracy": round(float(accuracy_score(y_class_test, class_prediction)), 4),
        "precision": round(float(precision_score(y_class_test, class_prediction, zero_division=0)), 4),
        "recall": round(float(recall_score(y_class_test, class_prediction, zero_division=0)), 4),
        "f1": round(float(f1_score(y_class_test, class_prediction, zero_division=0)), 4),
        "roc_auc": round(float(roc_auc_score(y_class_test, class_probability)), 4),
        "confusion_matrix": confusion_matrix(y_class_test, class_prediction, labels=[0, 1]).tolist(),
    }
    regression_metrics = {
        "mae": round(float(mean_absolute_error(y_marks_test, marks_prediction)), 4),
        "rmse": round(float(np.sqrt(mean_squared_error(y_marks_test, marks_prediction))), 4),
        "r2": round(float(r2_score(y_marks_test, marks_prediction)), 4),
    }

    hash_columns = FEATURES + ["target_marks", "target_pass"]
    normalized = frame[hash_columns].sort_values(FEATURES).to_json(orient="records", double_precision=6)
    data_hash = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    trained_at = timezone.now()
    version = f"v{ARTIFACT_SCHEMA_VERSION}-{trained_at:%Y%m%d%H%M%S%f}-{data_hash[:8]}"
    filename = f"performance_models_{version}.joblib"
    path = _artifact_path(filename)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    bundle = {
        "schema_version": ARTIFACT_SCHEMA_VERSION,
        "version": version,
        "trained_at": trained_at.isoformat(),
        "features": FEATURES,
        "classifier": classifier,
        "regressor": regressor,
    }
    joblib.dump(bundle, temporary)
    os.replace(temporary, path)
    try:
        with transaction.atomic():
            run = ModelTrainingRun.objects.create(
                version=version,
                trained_by=user,
                classification_algorithm="Random Forest Classifier",
                regression_algorithm="Random Forest Regressor",
                record_count=len(frame),
                train_count=len(train_indices),
                test_count=len(test_indices),
                features=FEATURE_LABELS,
                classification_metrics=class_metrics,
                regression_metrics=regression_metrics,
                data_hash=data_hash,
                artifact_filename=filename,
            )
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return run


def load_latest_models():
    run = ModelTrainingRun.objects.first()
    if run is None:
        raise ModelUnavailable
    path = _artifact_path(run.artifact_filename)
    if not path.is_file():
        raise ModelUnavailable
    try:
        bundle = joblib.load(path)
    except Exception as exc:
        raise InvalidModelArtifact from exc
    if not isinstance(bundle, dict) or bundle.get("schema_version") != ARTIFACT_SCHEMA_VERSION or bundle.get("version") != run.version:
        raise InvalidModelArtifact
    if bundle.get("features") != FEATURES or "classifier" not in bundle or "regressor" not in bundle:
        raise InvalidModelArtifact
    return run, bundle


def predictions_for_user(user, student_id=""):
    run, bundle = load_latest_models()
    students = authorized_students(user)
    if user.effective_role != User.Role.STUDENT and student_id:
        students = students.filter(student_id__iexact=student_id)
    frame = records_frame(list(_record_queryset(students)))
    if frame.empty:
        return run, []
    features = frame[FEATURES]
    marks = np.clip(bundle["regressor"].predict(features), 0, 100)
    classifier = bundle["classifier"]
    probabilities = classifier.predict_proba(features)[:, list(classifier.classes_).index(1)]
    output = []
    for (_, row), expected, probability in zip(frame.iterrows(), marks, probabilities):
        expected_value = round(float(expected), 2)
        pass_probability = round(float(probability) * 100, 2)
        output.append(
            {
                "student_id": row["student_id"],
                "student_name": row["student_name"],
                "subject": row["subject"],
                "subject_code": row["subject_code"],
                "academic_year": row["academic_year"],
                "term": row["term_label"],
                "attendance": row["attendance"],
                "expected_marks": expected_value,
                "expected_grade": calculated_grade(expected_value),
                "pass_probability": pass_probability,
                "prediction": "Pass" if probability >= 0.5 else "Fail",
            }
        )
    return run, output


def chatbot_prediction_summary(user, question):
    authorized = list(authorized_students(user))
    normalized = question.casefold()
    selected_id = ""
    for profile in authorized:
        if profile.student_id.casefold() in normalized or profile.full_name.casefold() in normalized:
            selected_id = profile.student_id
            break
    run, predictions = predictions_for_user(user, selected_id)
    if not predictions:
        return "No authorized academic records are available for prediction."
    average_marks = round(sum(item["expected_marks"] for item in predictions) / len(predictions), 2)
    average_probability = round(sum(item["pass_probability"] for item in predictions) / len(predictions), 2)
    label = predictions[0]["student_name"] if len({item["student_id"] for item in predictions}) == 1 else "the authorized records"
    return (
        f"Model {run.version} estimates average marks of {average_marks}% for {label}, "
        f"with an average pass probability of {average_probability}%. "
        "This is an estimate based on historical academic patterns, not a guaranteed outcome."
    )


def prediction_chart_image(predictions):
    """Create an aggregate prediction chart without including private identifiers."""
    if not predictions:
        return ""
    frame = pd.DataFrame(predictions)
    grouped = frame.groupby("subject_code", as_index=False).agg(
        expected_marks=("expected_marks", "mean"),
        pass_probability=("pass_probability", "mean"),
    ).sort_values("subject_code")
    figure = Figure(figsize=(7.2, 4.1), dpi=110, facecolor="white", layout="constrained")
    axis = figure.subplots()
    positions = np.arange(len(grouped))
    width = .36
    axis.bar(positions - width / 2, grouped["expected_marks"], width, label="Expected marks", color="#3974c6")
    axis.bar(positions + width / 2, grouped["pass_probability"], width, label="Pass probability", color="#e6a817")
    axis.set_title("Prediction overview by subject", loc="left", fontsize=12, fontweight="bold", color="#162a58")
    axis.set_ylabel("Percentage")
    axis.set_ylim(0, 100)
    axis.set_xticks(positions, grouped["subject_code"])
    axis.grid(axis="y", color="#e8ebf1", linewidth=.8, zorder=0)
    axis.spines[["top", "right"]].set_visible(False)
    axis.legend(frameon=False, fontsize=8)
    buffer = io.BytesIO()
    FigureCanvasAgg(figure).print_png(buffer)
    figure.clear()
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")
