"""A sample project with planted problems, the platform's real read-only tools around it, and helpers."""

from pathlib import Path
from typing import Any

import pytest

from app.config import Settings
from app.container import build_components
from app.runtime import AuthorizationPolicy, Dispatcher, ExecutionContext, WorkTask
from app.runtime.dispatcher import TaskToolbox
from app.tools import ToolManager, ToolRegistry
from app.tools.adapters import LocalToolAdapter
from tests.conftest import make_settings

LONG = "\n".join(f"    x{i} = {i}" for i in range(65))

SOURCES = {
    "pyproject.toml": '[project]\nname = "shop"\nversion = "1.0"\n',
    "shop/__init__.py": "",
    "shop/api/__init__.py": "",
    "shop/api/routes.py": "from shop.services.orders import place_order\nfrom shop.core.util import log\n\n"
    "def create(data):\n    log('create')\n    return place_order(data)\n",
    "shop/services/__init__.py": "",
    "shop/services/orders.py": "from shop.models.order import Order\nfrom shop.services import billing\n"
    "from shop.core.util import log\n\nclass OrderService:\n    pass\n\n"
    "def place_order(data):\n    log('order')\n    return billing.charge(Order())\n",
    "shop/services/billing.py": "from shop.services import orders\nfrom shop.core.util import log\n\n"
    "class PaymentAdapter:\n    pass\n\ndef charge(order):\n    log('charge')\n    return orders\n",
    "shop/models/__init__.py": "",
    "shop/models/order.py": "from shop.core.util import log\nimport requests\n\nclass Order:\n    pass\n",
    "shop/core/__init__.py": "",
    "shop/core/util.py": "import json\nfrom shop.core import registry\nfrom shop.core import settings\n\n"
    "def log(message):\n    return json.dumps(message)\n",
    "shop/core/registry.py": "class ToolRegistry:\n    pass\n",
    "shop/core/settings.py": "DEBUG = False\n",
    "shop/big.py": "\n".join(f"def helper_{i}():\n    return {i}\n" for i in range(12))
    + "".join(f"\ndef long_{i}():\n{LONG}\n    return 0\n" for i in range(3)),
}


def write_project(root: Path) -> Path:
    for relative, content in SOURCES.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
    return root


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    return write_project(tmp_path / "workspace")


@pytest.fixture
def settings(workspace: Path, tmp_path: Path) -> Settings:
    return make_settings(
        fs_workspace_root=workspace,
        knowledge_enabled=False,
        memory_dir=tmp_path / "memory",
        memory_semantic=False,
        documents_dir=tmp_path / "documents",
        planning_use_llm=False,
        architect_hub_fan=4,
        architect_god_module_symbols=10,
    )


def tool_manager(settings: Settings) -> ToolManager:
    built = build_components(settings)
    return ToolManager(ToolRegistry(LocalToolAdapter(t) for c in built.capabilities for t in c.tools))


def catalog(settings: Settings) -> dict[str, list[str]]:
    return {c.name: [t.name for t in c.tools] for c in build_components(settings).capabilities}


def design_task(task_id: str = "T02", kind: str = "design", **extra: Any) -> WorkTask:
    values: dict[str, Any] = {
        "id": task_id,
        "title": "Design a refund flow for billing",
        "description": "Add refunds to shop/services/billing.py and expose them in shop/api/routes.py",
        "kind": kind,
        "capabilities": ["project", "code_intelligence", "knowledge", "memory", "documents", "filesystem"],
        "modifies": False,
        "requires_approval": False,
    }
    return WorkTask(**{**values, **extra})


def toolbox(settings: Settings, task: WorkTask, context: ExecutionContext) -> tuple[TaskToolbox, list[Any]]:
    tools = tool_manager(settings)
    calls: list[Any] = []

    async def record(call: Any) -> None:
        calls.append(call)

    dispatcher = Dispatcher(_NoPlan(), tools, catalog=catalog(settings), policy=AuthorizationPolicy())
    return dispatcher.toolbox(task, lambda: context, record), calls


class _NoPlan:
    name = "none"

    async def plan(self, context: ExecutionContext) -> Any:
        raise NotImplementedError


CONTEXT = ExecutionContext(execution_id="e1", request="design refunds for the shop")


def snapshot(root: Path) -> dict[str, str]:
    return {str(p.relative_to(root)): p.read_text() for p in root.rglob("*") if p.is_file()}
