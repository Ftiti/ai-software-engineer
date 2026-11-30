"""Sample projects, as ``{relative path: content}``, written to a temporary workspace by the tests.

Each sample holds the files a real project of that kind has (manifests, framework markers, a few
sources), plus traps: vendored code, secret files, generated folders.
"""

import json
from typing import Any

Files = dict[str, str]


def _json(data: Any) -> str:
    return json.dumps(data, indent=2)


LARAVEL: Files = {
    "composer.json": _json(
        {
            "name": "acme/shop",
            "type": "project",
            "require": {"php": "^8.2", "ext-json": "*", "laravel/framework": "^11.0"},
            "require-dev": {"phpunit/phpunit": "^11.0", "laravel/pint": "^1.13"},
            "autoload": {"psr-4": {"App\\": "app/", "Database\\Seeders\\": "database/seeders/"}},
        }
    ),
    "composer.lock": "{}",
    "artisan": "#!/usr/bin/env php\n<?php\n",
    "bootstrap/app.php": "<?php\n",
    "public/index.php": "<?php\n",
    "routes/web.php": "<?php\n",
    "routes/api.php": "<?php\n",
    "config/app.php": "<?php return [];\n",
    "app/Http/Controllers/Controller.php": (
        "<?php\nnamespace App\\Http\\Controllers;\nabstract class Controller {}\n"
    ),
    "app/Models/User.php": "<?php\nnamespace App\\Models;\nclass User {}\n",
    "resources/views/welcome.blade.php": "<h1>{{ $title }}</h1>\n",
    "resources/js/app.js": "import './bootstrap';\n",
    "phpunit.xml": "<phpunit/>\n",
    "tests/Feature/ExampleTest.php": "<?php\nclass ExampleTest {}\n",
    "package.json": _json(
        {
            "private": True,
            "type": "module",
            "scripts": {"build": "vite build", "dev": "vite"},
            "devDependencies": {"vite": "^5.0", "laravel-vite-plugin": "^1.0"},
        }
    ),
    "package-lock.json": "{}",
    "vite.config.js": "export default {};\n",
    ".env.example": "APP_NAME=Laravel\nAPP_KEY=\nDB_PASSWORD=example-password\n# MAIL_HOST=smtp\n",
    ".env": "APP_KEY=base64:TOP-SECRET-VALUE\n",
    "vendor/laravel/framework/composer.json": _json({"name": "laravel/framework"}),
    "vendor/autoload.php": "<?php\n",
    "storage/logs/laravel.log": "log\n",
    ".editorconfig": "root = true\n\n[*]\nindent_style = space\nindent_size = 4\n\n[*.md]\nindent_size = 2\n",
}

SYMFONY: Files = {
    "composer.json": _json(
        {
            "name": "acme/catalog",
            "type": "project",
            "require": {"php": ">=8.2", "symfony/framework-bundle": "7.1.*", "symfony/console": "7.1.*"},
            "require-dev": {"phpunit/phpunit": "^10.5", "phpstan/phpstan": "^1.10"},
            "autoload": {"psr-4": {"App\\": "src/"}},
            "scripts": {"test": "phpunit"},
        }
    ),
    "symfony.lock": "{}",
    "bin/console": "#!/usr/bin/env php\n<?php\n",
    "public/index.php": "<?php\n",
    "config/bundles.php": "<?php return [];\n",
    "config/services.yaml": "services: {}\n",
    "config/packages/framework.yaml": "framework: {}\n",
    "src/Kernel.php": "<?php\n",
    "src/Controller/HomeController.php": "<?php\n",
    "src/Entity/Product.php": "<?php\n",
    "src/Repository/ProductRepository.php": "<?php\n",
    "templates/base.html.twig": "<html></html>\n",
    "phpunit.xml.dist": "<phpunit/>\n",
    "phpstan.neon": "parameters: {}\n",
    "tests/Controller/HomeControllerTest.php": "<?php\n",
    "var/cache/dev/container.php": "<?php\n",
}

FASTAPI: Files = {
    "pyproject.toml": """\
[project]
name = "inventory-api"
version = "0.1.0"
dependencies = ["fastapi>=0.110", "uvicorn[standard]>=0.29", "SQLAlchemy>=2.0"]

[dependency-groups]
dev = ["pytest>=8", "ruff>=0.5", "mypy>=1.10"]

[tool.ruff]
line-length = 100

[tool.pytest.ini_options]
testpaths = ["tests"]
""",
    "uv.lock": "version = 1\n",
    "app/__init__.py": "",
    "app/main.py": (
        "from fastapi import FastAPI\n\nfrom app.api.routes import router\n\n"
        "app = FastAPI(title='Inventory')\napp.include_router(router)\n"
    ),
    "app/api/__init__.py": "",
    "app/api/routes.py": (
        "from fastapi import APIRouter\n\nfrom app.services.item_service import ItemService\n\n"
        "router = APIRouter()\n\n\n@router.get('/items')\ndef list_items() -> list[str]:\n"
        "    return ItemService().get_items()\n"
    ),
    "app/services/__init__.py": "",
    "app/services/item_service.py": (
        "from app.repositories.item_repository import ItemRepository\n\n\nclass ItemService:\n"
        "    def get_items(self) -> list[str]:\n        return ItemRepository().find_all_items()\n"
    ),
    "app/repositories/__init__.py": "",
    "app/repositories/item_repository.py": (
        "class ItemRepository:\n    def find_all_items(self) -> list[str]:\n        return []\n"
    ),
    "app/models/__init__.py": "",
    "app/models/item.py": "class InventoryItem:\n    pass\n",
    "tests/__init__.py": "",
    "tests/test_main.py": "def test_read_items():\n    assert True\n",
    "Dockerfile": 'FROM python:3.12-slim\nCOPY . .\nCMD ["uvicorn", "app.main:app", "--host", "0.0.0.0"]\n',
    ".github/workflows/ci.yml": "name: CI\non: push\njobs:\n  test:\n    runs-on: ubuntu-latest\n",
    ".venv/lib/site-packages/fastapi/__init__.py": "class FastAPI: ...\n",
}

DJANGO: Files = {
    "requirements.txt": "Django==5.0.6\npsycopg[binary]>=3.1  # database\n-r requirements-dev.txt\n",
    "requirements-dev.txt": "pytest-django>=4.8\n",
    "manage.py": "import os\nimport sys\n",
    "mysite/__init__.py": "",
    "mysite/settings.py": "INSTALLED_APPS = ['polls']\n",
    "mysite/urls.py": "urlpatterns = []\n",
    "mysite/wsgi.py": "application = None\n",
    "mysite/asgi.py": "application = None\n",
    "polls/__init__.py": "",
    "polls/apps.py": "class PollsConfig:\n    name = 'polls'\n",
    "polls/models.py": "class Question:\n    pass\n",
    "polls/views.py": "def index(request):\n    return None\n",
    "polls/urls.py": "urlpatterns = []\n",
    "polls/tests.py": "",
}

FLASK: Files = {
    "requirements.txt": "flask>=3.0\n",
    "app.py": (
        "from flask import Flask\n\napp = Flask(__name__)\n\n\n"
        "@app.route('/')\ndef index():\n    return 'hi'\n"
    ),
    "templates/index.html": "<p>hi</p>\n",
}

REACT: Files = {
    "package.json": _json(
        {
            "name": "dashboard",
            "private": True,
            "scripts": {"dev": "vite", "build": "tsc && vite build", "test": "vitest", "lint": "eslint ."},
            "dependencies": {"react": "^18.3.1", "react-dom": "^18.3.1"},
            "devDependencies": {
                "vite": "^5.2.0",
                "@vitejs/plugin-react": "^4.2.1",
                "vitest": "^1.6.0",
                "eslint": "^8.57.0",
                "typescript": "^5.4.0",
            },
        }
    ),
    "package-lock.json": "{}",
    "vite.config.ts": "export default {};\n",
    "tsconfig.json": "{}\n",
    ".eslintrc.json": "{}\n",
    "index.html": "<div id='root'></div>\n",
    "src/main.tsx": "import App from './App';\n",
    "src/App.tsx": "export default function App() { return null; }\n",
    "src/components/Button.tsx": "export const Button = () => null;\n",
    "src/App.test.tsx": "test('x', () => {});\n",
    "node_modules/react/package.json": _json({"name": "react"}),
    "dist/assets/index.js": "minified();\n",
}

NEXT: Files = {
    "package.json": _json(
        {
            "name": "storefront",
            "private": True,
            "scripts": {"dev": "next dev", "build": "next build", "start": "next start"},
            "dependencies": {"next": "14.2.3", "react": "^18", "react-dom": "^18"},
        }
    ),
    "yarn.lock": "",
    "next.config.js": "module.exports = {};\n",
    "app/layout.tsx": "export default function Layout() { return null; }\n",
    "app/page.tsx": "export default function Page() { return null; }\n",
    ".next/cache/x.json": "{}",
}

VUE: Files = {
    "package.json": _json(
        {
            "name": "admin",
            "private": True,
            "scripts": {"dev": "vite", "build": "vite build"},
            "dependencies": {"vue": "^3.4.0"},
            "devDependencies": {"vite": "^5.0", "@vitejs/plugin-vue": "^5.0"},
        }
    ),
    "pnpm-lock.yaml": "lockfileVersion: '6.0'\n",
    "vite.config.ts": "export default {};\n",
    "src/main.ts": "import { createApp } from 'vue';\n",
    "src/App.vue": "<template><div/></template>\n",
    "src/components/HelloWorld.vue": "<template><p/></template>\n",
}

ANGULAR: Files = {
    "package.json": _json(
        {
            "name": "portal",
            "private": True,
            "scripts": {"start": "ng serve", "build": "ng build", "test": "ng test"},
            "dependencies": {"@angular/core": "^17.3.0", "@angular/common": "^17.3.0"},
            "devDependencies": {"@angular/cli": "^17.3.0", "karma": "~6.4.0", "jasmine-core": "~5.1.0"},
        }
    ),
    "package-lock.json": "{}",
    "angular.json": "{}\n",
    "karma.conf.js": "module.exports = () => {};\n",
    "tsconfig.json": "{}\n",
    "src/main.ts": "import { bootstrapApplication } from '@angular/platform-browser';\n",
    "src/app/app.component.ts": "export class AppComponent {}\n",
    "src/app/app.module.ts": "export class AppModule {}\n",
    "src/app/app.component.spec.ts": "describe('x', () => {});\n",
}

EXPRESS: Files = {
    "package.json": _json(
        {
            "name": "orders-api",
            "main": "server.js",
            "scripts": {"start": "node server.js", "test": "jest"},
            "dependencies": {"express": "^4.19.2"},
            "devDependencies": {"jest": "^29.7.0"},
        }
    ),
    "package-lock.json": "{}",
    "server.js": "const express = require('express');\nconst app = express();\n",
    "routes/users.js": "module.exports = {};\n",
}

NEST: Files = {
    "package.json": _json(
        {
            "name": "billing",
            "private": True,
            "scripts": {"build": "nest build", "start": "nest start", "test": "jest"},
            "dependencies": {
                "@nestjs/core": "^10.0.0",
                "@nestjs/common": "^10.0.0",
                "@nestjs/platform-express": "^10.0.0",
            },
            "devDependencies": {"jest": "^29.5.0", "typescript": "^5.1.3"},
        }
    ),
    "package-lock.json": "{}",
    "nest-cli.json": "{}\n",
    "tsconfig.json": "{}\n",
    "src/main.ts": "import { NestFactory } from '@nestjs/core';\n",
    "src/app.module.ts": "export class AppModule {}\n",
    "src/users/users.module.ts": "export class UsersModule {}\n",
    "src/users/users.service.ts": "export class UsersService {}\n",
}

FRAMEWORK_SAMPLES: dict[str, Files] = {
    "Laravel": LARAVEL,
    "Symfony": SYMFONY,
    "FastAPI": FASTAPI,
    "Django": DJANGO,
    "Flask": FLASK,
    "React": REACT,
    "Next.js": NEXT,
    "Vue": VUE,
    "Angular": ANGULAR,
    "Express": EXPRESS,
    "NestJS": NEST,
}
# Frameworks legitimately reported together with the sample's own (Next.js is built on React).
COMPANIONS: dict[str, set[str]] = {"Next.js": {"React"}}


def nested(prefix: str, files: Files) -> Files:
    return {f"{prefix}/{path}": content for path, content in files.items()}


MIXED: Files = {
    **nested("backend", SYMFONY),
    **nested("frontend", VUE),
    "docker-compose.yml": """\
services:
  backend:
    build: ./backend
  frontend:
    build:
      context: ./frontend
  db:
    image: postgres:16
""",
    ".gitlab-ci.yml": "stages: [test]\n",
    "README.md": "# Shop\n",
}

MONOREPO: Files = {
    "package.json": _json({"name": "acme", "private": True, "workspaces": ["packages/*", "apps/*"]}),
    "package-lock.json": "{}",
    "turbo.json": "{}\n",
    "packages/ui/package.json": _json({"name": "@acme/ui", "dependencies": {"react": "^18.3.0"}}),
    "packages/ui/src/index.tsx": "export const Button = () => null;\n",
    "packages/utils/package.json": _json({"name": "@acme/utils", "main": "index.js"}),
    "packages/utils/index.js": "module.exports = {};\n",
    "apps/web/package.json": _json(
        {
            "name": "web",
            "dependencies": {"next": "14.2.0", "react": "^18.3.0", "@acme/ui": "*", "@acme/utils": "*"},
        }
    ),
    "apps/web/app/page.tsx": "export default function Page() { return null; }\n",
}

MICROSERVICES: Files = {
    "docker-compose.yml": """\
services:
  users:
    build: ./services/users
  orders:
    build: ./services/orders
  gateway:
    build: ./services/gateway
  broker:
    image: rabbitmq:3
""",
    "services/users/requirements.txt": "fastapi\n",
    "services/users/main.py": "from fastapi import FastAPI\n\napp = FastAPI()\n",
    "services/users/Dockerfile": 'FROM python:3.12\nCMD ["uvicorn", "main:app"]\n',
    "services/orders/package.json": _json({"name": "orders", "dependencies": {"express": "^4"}}),
    "services/orders/server.js": "require('express');\n",
    "services/orders/Dockerfile": "FROM node:20\nCMD node server.js\n",
    "services/gateway/package.json": _json({"name": "gateway", "dependencies": {"express": "^4"}}),
    "services/gateway/index.js": "require('express');\n",
    "services/gateway/Dockerfile": "FROM node:20\n",
}
