"""Flask (Python). The application module is found like FastAPI's (``flask.Flask``)."""

from app.capabilities.project.frameworks.base import FrameworkDetector
from app.capabilities.project.schemas import CommandPurpose, FrameworkCategory


class FlaskDetector(FrameworkDetector):
    name = "Flask"
    category = FrameworkCategory.BACKEND
    language = "Python"
    dependencies = ("flask",)
    application_imports = ("flask.Flask", "flask")
    application_command = "{prefix}flask --app {module} run"
    commands = ((CommandPurpose.DEV, "{prefix}flask --app {module} run --debug"),)
