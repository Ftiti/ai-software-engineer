"""FastAPI (Python). The application module is found through Code Intelligence: the file that
imports ``fastapi.FastAPI`` and binds a module variable such as ``app``."""

from app.capabilities.project.frameworks.base import FrameworkDetector
from app.capabilities.project.schemas import CommandPurpose, FrameworkCategory


class FastAPIDetector(FrameworkDetector):
    name = "FastAPI"
    category = FrameworkCategory.BACKEND
    language = "Python"
    dependencies = ("fastapi",)
    application_imports = ("fastapi.FastAPI", "fastapi")
    application_command = "{prefix}uvicorn {module}:{variable}"
    commands = ((CommandPurpose.DEV, "{prefix}uvicorn {module}:app --reload"),)
