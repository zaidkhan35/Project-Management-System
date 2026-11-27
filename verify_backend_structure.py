"""Verify backend imports, schemas, and API route registrations.

Does not call API endpoints or explicitly perform database writes,
send emails, or run migrations.

Application modules are imported, so their module-level code executes.
"""

import argparse
import importlib
import importlib.util
import json
from collections import defaultdict
from pathlib import Path

from fastapi.routing import APIRoute
from sqlalchemy.orm import configure_mappers
from starlette.routing import Route, WebSocketRoute


# Additional endpoints introduced after the original manifest.
# The manifest remains the source for the original moved endpoints.
ADDITIONAL_REQUIRED_ROUTES = {
    ("PATCH", "/notifications/read-all"),
    ("GET", "/blockers/responsible-for-me"),
    ("GET", "/projects/{project_id}/scope-history"),
    ("GET", "/employees/directory"),
    ("POST", "/auth/password-reset/request"),
    ("POST", "/auth/password-reset/confirm"),
    ("PUT", "/tasks/{task_id}/details"),
    ("POST", "/tasks/{task_id}/archive"),
    ("POST", "/daily-reports/entries/{entry_id}/reviewer/reassign"),
}


def describe_endpoint(route) -> str:
    endpoint = getattr(route, "endpoint", None)

    module = getattr(endpoint, "__module__", "")
    name = getattr(
        endpoint,
        "__qualname__",
        getattr(route, "name", type(route).__name__),
    )

    return f"{module}.{name}" if module else str(name)


def collect_http_routes(
    routes,
    *,
    prefix="",
    include_in_schema=True,
    ancestors=frozenset(),
):
    """Walk flattened routes and lazy included-router branches.

    Count each inclusion separately. A global visited-router set
    would incorrectly hide duplicate router registrations.
    """
    collected = []

    for route in routes:
        if isinstance(route, APIRoute):
            for method in sorted(route.methods or set()):
                collected.append({
                    "method": method.upper(),
                    "path": prefix + route.path_format,
                    "documented": (
                        include_in_schema
                        and route.include_in_schema
                    ),
                    "source": describe_endpoint(route),
                    "fastapi": True,
                })

            continue

        # Some FastAPI versions keep included routers as branches
        # instead of copying every APIRoute into app.routes.
        original_router = getattr(route, "original_router", None)
        context = getattr(route, "include_context", None)

        if original_router is not None and context is not None:
            if not all(
                hasattr(context, name)
                for name in ("prefix", "include_in_schema")
            ):
                raise RuntimeError(
                    "Unsupported FastAPI router inclusion structure. "
                    "Update this verifier for the installed version."
                )

            router_id = id(original_router)

            if router_id in ancestors:
                raise RuntimeError(
                    "A circular router inclusion was detected."
                )

            collected.extend(
                collect_http_routes(
                    original_router.routes,
                    prefix=prefix + context.prefix,
                    include_in_schema=(
                        include_in_schema
                        and context.include_in_schema
                    ),
                    ancestors=ancestors | {router_id},
                )
            )

            continue

        # Includes documentation routes and ordinary Starlette
        # HTTP routes. Count them for duplicate detection too.
        if isinstance(route, Route):
            for method in sorted(route.methods or set()):
                collected.append({
                    "method": method.upper(),
                    "path": prefix + route.path_format,
                    "documented": False,
                    "source": describe_endpoint(route),
                    "fastapi": False,
                })

            continue

        # This verifier checks HTTP operations, not WebSockets.
        if isinstance(route, WebSocketRoute):
            continue

        # Do not silently ignore mounted applications or a future
        # FastAPI route representation.
        raise RuntimeError(
            "Unsupported route type encountered: "
            f"{type(route).__module__}.{type(route).__name__}. "
            "Extend the verifier before treating coverage as complete."
        )

    return collected


def check_route_registrations(app, manifest):
    registrations = collect_http_routes(app.routes)

    if not any(item["fastapi"] for item in registrations):
        raise RuntimeError(
            "No FastAPI HTTP operations were discovered."
        )

    grouped = defaultdict(list)

    for item in registrations:
        key = (item["method"], item["path"])
        grouped[key].append(item)

    duplicates = {
        key: items
        for key, items in grouped.items()
        if len(items) > 1
    }

    if duplicates:
        details = []

        for (method, path), items in sorted(duplicates.items()):
            sources = "\n".join(
                f"    - {item['source']}"
                for item in items
            )
            details.append(
                f"{method} {path}: registered {len(items)} times\n"
                f"{sources}"
            )

        raise RuntimeError(
            "Duplicate HTTP registrations detected:\n"
            + "\n".join(details)
        )

    required = {
        (item["method"].upper(), item["path"])
        for item in manifest["routes"]
    }
    required.update(ADDITIONAL_REQUIRED_ROUTES)

    missing = sorted(required - set(grouped))

    if missing:
        raise RuntimeError(
            "Required endpoints are not registered:\n"
            + "\n".join(
                f"{method} {path}"
                for method, path in missing
            )
        )

    # Discard a previously generated OpenAPI cache.
    app.openapi_schema = None
    api_schema = app.openapi()
    paths = api_schema.get("paths", {})

    missing_from_openapi = []

    for item in registrations:
        if not item["documented"]:
            continue

        if item["method"].lower() not in paths.get(item["path"], {}):
            missing_from_openapi.append(
                f"{item['method']} {item['path']}"
            )

    # Required endpoints must also be documented.
    for method, path in required:
        if method.lower() not in paths.get(path, {}):
            missing_from_openapi.append(f"{method} {path}")

    if missing_from_openapi:
        raise RuntimeError(
            "Endpoints missing from OpenAPI:\n"
            + "\n".join(sorted(set(missing_from_openapi)))
        )

    # Catch stale/custom OpenAPI operations without matching routes.
    http_methods = {
        "get",
        "put",
        "post",
        "delete",
        "options",
        "head",
        "patch",
        "trace",
    }

    unexpected_openapi = []

    for path, operations in paths.items():
        for method in operations:
            if method not in http_methods:
                continue

            if (method.upper(), path) not in grouped:
                unexpected_openapi.append(
                    f"{method.upper()} {path}"
                )

    if unexpected_openapi:
        raise RuntimeError(
            "OpenAPI documents operations without matching registrations:\n"
            + "\n".join(sorted(unexpected_openapi))
        )

    api_operation_count = sum(
        item["fastapi"] for item in registrations
    )

    print(
        f"PASS: inspected {api_operation_count} registered "
        "FastAPI HTTP operations."
    )
    print("PASS: no duplicate HTTP method/path registrations.")
    print(
        f"PASS: all {len(required)} explicitly required endpoints "
        "are registered and documented."
    )
    print(
        "PASS: all schema-visible FastAPI HTTP operations "
        "appear in OpenAPI."
    )

    return api_schema


def main():
    parser = argparse.ArgumentParser(description=__doc__)

    parser.add_argument(
        "--baseline",
        type=Path,
        help=(
            "Optional trusted pre-refactor main.py. "
            "Requires an exact OpenAPI match."
        ),
    )

    args = parser.parse_args()

    root = Path(__file__).resolve().parent
    manifest_path = root / "backend_structure_manifest.json"

    if not manifest_path.is_file():
        raise RuntimeError(
            "backend_structure_manifest.json must be beside "
            "verify_backend_structure.py"
        )

    manifest = json.loads(
        manifest_path.read_text(encoding="utf-8")
    )

    import main as application
    import schemas
    import model  # Registers model mappings through compatibility imports.

    print(f"Checking application: {application.__file__}")

    configure_mappers()

    for name, feature in manifest["schemas"].items():
        module = importlib.import_module(
            f"app.schemas.core.{feature}"
        )

        if getattr(schemas, name) is not getattr(module, name):
            raise RuntimeError(
                f"Schema compatibility import does not match: {name}"
            )

    for feature in sorted(set(manifest["services"].values())):
        importlib.import_module(
            f"app.services.core.{feature}"
        )

    api_schema = check_route_registrations(
        application.app,
        manifest,
    )

    print(
        f"PASS: all {len(manifest['schemas'])} schema "
        "compatibility exports work."
    )
    print("PASS: all manifest-listed service modules import.")
    print("PASS: SQLAlchemy relationships configure.")

    if args.baseline is not None:
        baseline_path = args.baseline.resolve()

        if not baseline_path.is_file():
            raise RuntimeError(
                f"Baseline file was not found: {baseline_path}"
            )

        spec = importlib.util.spec_from_file_location(
            "pms_baseline_main",
            baseline_path,
        )

        if spec is None or spec.loader is None:
            raise RuntimeError("Could not load the baseline file")

        old_application = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(old_application)

        if old_application.app.openapi() != api_schema:
            raise RuntimeError(
                "OpenAPI differs from your saved main.py. "
                "New endpoints also cause this exact comparison to fail. "
                "Inspect the differences before continuing."
            )

        print("PASS: full OpenAPI matches your saved main.py.")

    print(
        "Scope: checks actual registrations plus explicitly required "
        "endpoints. An unregistered feature absent from the required "
        "list cannot be detected."
    )

    print(
        "No API endpoints were called, and this verifier did not "
        "explicitly send emails, write to the database, or run migrations."
    )


if __name__ == "__main__":
    main()