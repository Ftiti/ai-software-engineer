"""Package ecosystems. To support one, implement :class:`Ecosystem` in a new module and add it to
:func:`default_ecosystems`."""

from app.capabilities.project.ecosystems.base import (
    DeclaredEntryPoint,
    DeclaredModule,
    Ecosystem,
    EcosystemRegistry,
    Manifest,
)
from app.capabilities.project.ecosystems.node import NodeEcosystem
from app.capabilities.project.ecosystems.other import (
    BundlerEcosystem,
    CargoEcosystem,
    GoEcosystem,
    GradleEcosystem,
    MavenEcosystem,
)
from app.capabilities.project.ecosystems.php import PhpEcosystem
from app.capabilities.project.ecosystems.python import PythonEcosystem


def default_ecosystems() -> EcosystemRegistry:
    """Registry of every built-in ecosystem."""
    return EcosystemRegistry(
        [
            NodeEcosystem(),
            PhpEcosystem(),
            PythonEcosystem(),
            GoEcosystem(),
            CargoEcosystem(),
            BundlerEcosystem(),
            MavenEcosystem(),
            GradleEcosystem(),
        ]
    )


__all__ = [
    "DeclaredEntryPoint",
    "DeclaredModule",
    "Ecosystem",
    "EcosystemRegistry",
    "Manifest",
    "NodeEcosystem",
    "PhpEcosystem",
    "PythonEcosystem",
    "default_ecosystems",
]
