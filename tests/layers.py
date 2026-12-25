"""Which folders of a package use which others, read from the import statements."""

import ast
from pathlib import Path


def imports(path: Path, package: str):
    """Yield (module inside the package, line), including imports inside functions. An empty package yields all."""
    prefix = f'{package}.' if package else ''
    for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
        if isinstance(node, ast.ImportFrom):
            modules = [f'{node.module}.{alias.name}' for alias in node.names]
        elif isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        else:
            continue
        for module in modules:
            if module.startswith(prefix):
                yield module.removeprefix(prefix), node.lineno


def upward_imports(root: Path, allowed: dict[str, set[str]]):
    """Imports of a folder that its entry in `allowed` does not name."""
    return [f'{path.relative_to(root)}:{line} uses {module.split(".")[0]}'
            for folder, below in allowed.items() for path in sorted((root / folder).glob('*.py'))
            for module, line in imports(path, root.name)
            if module.split('.')[0] not in {folder, *below}]


def circle(root: Path):
    """The first circle of modules that import each other, or an empty tuple."""
    files = {'.'.join(path.relative_to(root).with_suffix('').parts): path for path in root.rglob('*.py')}
    uses = {name: {used for module, _ in imports(path, root.name) for used in (module, module.rpartition('.')[0])
                   if used in files and used != name} for name, path in files.items()}

    def visit(name, trail):
        if name in trail:
            return *trail[trail.index(name):], name
        return next((found for used in sorted(uses[name]) if (found := visit(used, (*trail, name)))), ())

    return next((found for name in sorted(files) if (found := visit(name, ()))), ())
