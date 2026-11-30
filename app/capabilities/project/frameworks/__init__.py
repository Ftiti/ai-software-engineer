"""Framework detectors. To support a framework, subclass :class:`FrameworkDetector` in a new module
and add it to :func:`default_frameworks`."""

from app.capabilities.project.frameworks.angular import AngularDetector
from app.capabilities.project.frameworks.base import ConventionalEntry, FrameworkDetector, FrameworkRegistry
from app.capabilities.project.frameworks.django import DjangoDetector
from app.capabilities.project.frameworks.fastapi import FastAPIDetector
from app.capabilities.project.frameworks.flask import FlaskDetector
from app.capabilities.project.frameworks.laravel import LaravelDetector
from app.capabilities.project.frameworks.node import ExpressDetector, NestDetector
from app.capabilities.project.frameworks.react import NextDetector, ReactDetector
from app.capabilities.project.frameworks.symfony import SymfonyDetector
from app.capabilities.project.frameworks.vue import VueDetector


def default_frameworks() -> FrameworkRegistry:
    """Registry of every built-in framework detector."""
    return FrameworkRegistry(
        [
            LaravelDetector(),
            SymfonyDetector(),
            FastAPIDetector(),
            DjangoDetector(),
            FlaskDetector(),
            ReactDetector(),
            NextDetector(),
            VueDetector(),
            AngularDetector(),
            ExpressDetector(),
            NestDetector(),
        ]
    )


__all__ = ["ConventionalEntry", "FrameworkDetector", "FrameworkRegistry", "default_frameworks"]
