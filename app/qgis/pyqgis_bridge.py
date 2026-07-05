from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class PyQGISStatus:
    available: bool
    import_name: str
    message: str
    next_steps: list[str]
    qgis_app_path: str | None = None
    qgis_process_path: str | None = None
    qgis_process_available: bool = False


def check_pyqgis_status() -> PyQGISStatus:
    qgis_app_path = _find_qgis_app_path()
    qgis_process_path = _find_qgis_process_path(qgis_app_path)

    try:
        import qgis.core  # type: ignore[import-not-found]  # noqa: F401
    except ModuleNotFoundError:
        return PyQGISStatus(
            available=False,
            import_name="qgis.core",
            message=(
                "PyQGIS is not available in this Python environment. The app can still create "
                "QGIS-readable .qgs project files, but it cannot call QGIS libraries directly."
            ),
            next_steps=[
                "Install QGIS on the machine.",
                "Run the app with QGIS's Python environment or configure PYTHONPATH for PyQGIS.",
                "Then use qgis.core APIs for advanced styling, validation, and project packaging.",
            ],
            qgis_app_path=str(qgis_app_path) if qgis_app_path else None,
            qgis_process_path=str(qgis_process_path) if qgis_process_path else None,
            qgis_process_available=qgis_process_path is not None,
        )
    except Exception as exc:
        return PyQGISStatus(
            available=False,
            import_name="qgis.core",
            message=(
                "QGIS files are present, but direct PyQGIS import failed in this Python "
                f"environment: {type(exc).__name__}."
            ),
            next_steps=[
                "Use the installed qgis_process CLI for QGIS-side checks.",
                "Keep generating .qgs project files from the app.",
                "For direct PyQGIS, run code inside the exact QGIS Python runtime instead of the app venv.",
            ],
            qgis_app_path=str(qgis_app_path) if qgis_app_path else None,
            qgis_process_path=str(qgis_process_path) if qgis_process_path else None,
            qgis_process_available=qgis_process_path is not None,
        )

    return PyQGISStatus(
        available=True,
        import_name="qgis.core",
        message="PyQGIS is available. Direct QGIS project/layer operations can be enabled.",
        next_steps=[
            "Use QgsApplication for headless project generation.",
            "Load exported GeoJSON layers through QgsVectorLayer.",
            "Apply QGIS-native styles and save the project.",
        ],
        qgis_app_path=str(qgis_app_path) if qgis_app_path else None,
        qgis_process_path=str(qgis_process_path) if qgis_process_path else None,
        qgis_process_available=qgis_process_path is not None,
    )


def pyqgis_status_dict() -> dict[str, object]:
    status = check_pyqgis_status()
    return {
        "available": status.available,
        "import_name": status.import_name,
        "message": status.message,
        "next_steps": status.next_steps,
        "qgis_app_path": status.qgis_app_path,
        "qgis_process_path": status.qgis_process_path,
        "qgis_process_available": status.qgis_process_available,
    }


def _find_qgis_app_path() -> Path | None:
    applications = Path("/Applications")
    candidates = sorted(applications.glob("QGIS*.app"))
    return candidates[0] if candidates else None


def _find_qgis_process_path(qgis_app_path: Path | None) -> Path | None:
    if not qgis_app_path:
        return None
    candidate = qgis_app_path / "Contents" / "MacOS" / "qgis_process"
    return candidate if candidate.exists() else None
