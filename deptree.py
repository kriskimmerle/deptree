#!/usr/bin/env python3
"""deptree - Python Import Dependency Analyzer.

Analyze your Python project's internal import graph.
Find circular imports, measure coupling, detect layering violations.
Zero dependencies - Python 3.9+ stdlib only.

Usage:
    python deptree.py .                    # Analyze current directory
    python deptree.py src/                 # Analyze specific directory
    python deptree.py . --cycles           # Find circular imports
    python deptree.py . --stats            # Show dependency statistics
    python deptree.py . --tree             # Show dependency tree
    python deptree.py . --json             # JSON output
"""

from __future__ import annotations

import argparse
import ast
import json as json_mod
import os
import sys
from collections import defaultdict
from pathlib import Path

__version__ = "1.0.0"

# ─── Import Extraction ──────────────────────────────────────────────────────


def find_python_files(root: str, exclude: list[str] | None = None) -> list[Path]:
    """Find all Python files in a directory."""
    exclude = exclude or []
    exclude_set = {
        "__pycache__", ".git", ".hg", ".svn", "node_modules",
        ".tox", ".venv", "venv", "env", ".env", ".eggs",
        "build", "dist", "*.egg-info",
    }
    exclude_set.update(exclude)

    files = []
    root_path = Path(root).resolve()

    for dirpath, dirnames, filenames in os.walk(root_path):
        # Filter directories
        dirnames[:] = [
            d for d in dirnames
            if d not in exclude_set and not d.endswith('.egg-info')
        ]

        for fname in filenames:
            if fname.endswith('.py'):
                files.append(Path(dirpath) / fname)

    return sorted(files)


def file_to_module(filepath: Path, root: Path) -> str:
    """Convert a file path to a module name relative to root."""
    rel = filepath.resolve().relative_to(root.resolve())
    parts = list(rel.parts)

    # Remove .py extension
    if parts[-1].endswith('.py'):
        parts[-1] = parts[-1][:-3]

    # __init__ → package name
    if parts[-1] == '__init__':
        parts = parts[:-1]

    if not parts:
        return ''

    return '.'.join(parts)


def extract_imports(filepath: Path) -> list[dict]:
    """Extract import statements from a Python file."""
    try:
        with open(filepath, 'r', encoding='utf-8', errors='ignore') as f:
            source = f.read()
    except (OSError, UnicodeDecodeError):
        return []

    try:
        tree = ast.parse(source, filename=str(filepath))
    except SyntaxError:
        return []

    imports = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append({
                    'type': 'import',
                    'module': alias.name,
                    'name': alias.asname or alias.name,
                    'line': node.lineno,
                })
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ''
            level = node.level  # 0 = absolute, 1+ = relative

            for alias in node.names:
                imports.append({
                    'type': 'from',
                    'module': module,
                    'name': alias.name,
                    'asname': alias.asname,
                    'level': level,
                    'line': node.lineno,
                })

    return imports


# ─── Graph Building ──────────────────────────────────────────────────────────


def resolve_relative_import(
    importing_module: str,
    import_module: str,
    level: int,
) -> str:
    """Resolve a relative import to an absolute module name."""
    if level == 0:
        return import_module

    parts = importing_module.split('.')

    # Go up 'level' levels
    if level > len(parts):
        return import_module  # Can't resolve

    base_parts = parts[:-level] if level <= len(parts) else []

    if import_module:
        return '.'.join(base_parts + [import_module])
    else:
        return '.'.join(base_parts)


def build_dependency_graph(
    root: str,
    exclude: list[str] | None = None,
) -> dict:
    """Build the import dependency graph for a project."""
    root_path = Path(root).resolve()
    files = find_python_files(root, exclude)

    # Map file paths to module names
    modules: dict[str, Path] = {}
    for f in files:
        mod_name = file_to_module(f, root_path)
        if mod_name:
            modules[mod_name] = f

    # Build adjacency list
    graph: dict[str, set[str]] = defaultdict(set)
    reverse_graph: dict[str, set[str]] = defaultdict(set)
    all_imports: dict[str, list[dict]] = {}
    external_imports: dict[str, set[str]] = defaultdict(set)

    module_names = set(modules.keys())

    for mod_name, filepath in modules.items():
        imports = extract_imports(filepath)
        all_imports[mod_name] = imports
        graph[mod_name]  # ensure node exists

        for imp in imports:
            target = imp['module']
            level = imp.get('level', 0)

            # Resolve relative imports
            if level > 0:
                target = resolve_relative_import(mod_name, target, level)

            # Check if it's an internal import
            is_internal = False
            resolved_target = target

            # Direct match
            if target in module_names:
                is_internal = True
                resolved_target = target
            else:
                # Check if it's a sub-module of an internal package
                for known_mod in module_names:
                    if target.startswith(known_mod + '.'):
                        is_internal = True
                        resolved_target = known_mod
                        break
                    if known_mod.startswith(target + '.'):
                        is_internal = True
                        resolved_target = known_mod
                        break

                # Also check if 'from X import Y' where X.Y is a module
                if not is_internal and imp['type'] == 'from':
                    full_name = f"{target}.{imp['name']}" if target else imp['name']
                    if full_name in module_names:
                        is_internal = True
                        resolved_target = full_name

            if is_internal and resolved_target != mod_name:
                graph[mod_name].add(resolved_target)
                reverse_graph[resolved_target].add(mod_name)
            elif not is_internal:
                # Track top-level external package
                top_pkg = target.split('.')[0] if target else imp.get('name', '')
                if top_pkg:
                    external_imports[mod_name].add(top_pkg)

    return {
        'root': str(root_path),
        'modules': modules,
        'graph': graph,
        'reverse_graph': reverse_graph,
        'imports': all_imports,
        'external_imports': external_imports,
    }


# ─── Cycle Detection ────────────────────────────────────────────────────────


def find_cycles(graph: dict[str, set[str]]) -> list[list[str]]:
    """Find all cycles in the dependency graph using DFS."""
    cycles: list[list[str]] = []
    visited: set[str] = set()
    rec_stack: set[str] = set()
    path: list[str] = []

    def dfs(node: str):
        visited.add(node)
        rec_stack.add(node)
        path.append(node)

        for neighbor in sorted(graph.get(node, set())):
            if neighbor not in visited:
                dfs(neighbor)
            elif neighbor in rec_stack:
                # Found a cycle
                cycle_start = path.index(neighbor)
                cycle = path[cycle_start:] + [neighbor]
                # Normalize: start with the lexicographically smallest node
                min_idx = cycle.index(min(cycle[:-1]))
                normalized = cycle[min_idx:-1] + cycle[:min_idx] + [cycle[min_idx]]
                if normalized not in cycles:
                    cycles.append(normalized)

        path.pop()
        rec_stack.discard(node)

    for node in sorted(graph.keys()):
        if node not in visited:
            dfs(node)

    return cycles


# ─── Statistics ──────────────────────────────────────────────────────────────


def compute_stats(data: dict) -> dict:
    """Compute dependency statistics."""
    graph = data['graph']
    reverse_graph = data['reverse_graph']
    modules = data['modules']
    external = data['external_imports']

    total_modules = len(modules)
    total_internal_deps = sum(len(deps) for deps in graph.values())
    total_external_deps = sum(len(deps) for deps in external.values())

    # Afferent coupling (Ca): number of modules that depend on this module
    # Efferent coupling (Ce): number of modules this module depends on
    coupling: dict[str, dict] = {}
    for mod in modules:
        ca = len(reverse_graph.get(mod, set()))
        ce = len(graph.get(mod, set()))
        instability = ce / (ca + ce) if (ca + ce) > 0 else 0.0
        coupling[mod] = {
            'afferent': ca,
            'efferent': ce,
            'instability': round(instability, 3),
        }

    # Find most depended-on modules (hubs)
    hubs = sorted(coupling.items(), key=lambda x: x[1]['afferent'], reverse=True)

    # Find most dependent modules (fans)
    fans = sorted(coupling.items(), key=lambda x: x[1]['efferent'], reverse=True)

    # Find isolated modules (no deps, not depended on)
    isolated = [
        mod for mod in modules
        if not graph.get(mod) and not reverse_graph.get(mod)
    ]

    # All external packages used
    all_external = set()
    for deps in external.values():
        all_external.update(deps)

    # Cycles
    cycles = find_cycles(graph)

    return {
        'total_modules': total_modules,
        'total_internal_dependencies': total_internal_deps,
        'total_external_packages': len(all_external),
        'external_packages': sorted(all_external),
        'cycles': cycles,
        'cycle_count': len(cycles),
        'isolated_modules': sorted(isolated),
        'isolated_count': len(isolated),
        'coupling': coupling,
        'hubs': [(name, info) for name, info in hubs[:10] if info['afferent'] > 0],
        'fans': [(name, info) for name, info in fans[:10] if info['efferent'] > 0],
        'avg_dependencies': round(total_internal_deps / total_modules, 2)
            if total_modules > 0 else 0,
    }


# ─── Output Formatters ──────────────────────────────────────────────────────


class Colors:
    """ANSI colors for terminal output."""
    RED = '\033[91m'
    GREEN = '\033[92m'
    YELLOW = '\033[93m'
    BLUE = '\033[94m'
    MAGENTA = '\033[95m'
    CYAN = '\033[96m'
    BOLD = '\033[1m'
    DIM = '\033[2m'
    RESET = '\033[0m'


def _c(text: str, color: str, use_color: bool = True) -> str:
    """Colorize text."""
    if not use_color:
        return text
    return f"{color}{text}{Colors.RESET}"


def print_tree(data: dict, module: str | None = None, use_color: bool = True):
    """Print dependency tree."""
    graph = data['graph']
    modules = data['modules']

    if module:
        # Print tree for specific module
        roots = [module] if module in modules else []
        if not roots:
            print(f"Module '{module}' not found", file=sys.stderr)
            return
    else:
        # Find root modules (not imported by anyone or top-level)
        reverse = data['reverse_graph']
        roots = sorted([
            m for m in modules
            if not reverse.get(m) or len(reverse[m]) == 0
        ])
        if not roots:
            roots = sorted(modules.keys())[:10]

    def _print_node(node: str, prefix: str, connector: str, visited: set):
        deps = sorted(graph.get(node, set()))
        is_cycle = node in visited

        if is_cycle:
            print(f"{prefix}{connector}{_c(node, Colors.RED, use_color)} {_c('⟲ circular', Colors.RED, use_color)}")
            return

        print(f"{prefix}{connector}{_c(node, Colors.CYAN, use_color)}")
        visited = visited | {node}

        child_prefix = prefix + ("    " if connector.startswith("└") else "│   ") if connector else ""

        for i, dep in enumerate(deps):
            is_last = (i == len(deps) - 1)
            child_connector = "└── " if is_last else "├── "
            _print_node(dep, child_prefix, child_connector, visited)

    for root in roots:
        _print_node(root, "", "", set())
        print()


def print_cycles(cycles: list[list[str]], use_color: bool = True):
    """Print circular import cycles."""
    if not cycles:
        print(_c("✓ No circular imports found", Colors.GREEN, use_color))
        return

    print(_c(f"✗ Found {len(cycles)} circular import(s):", Colors.RED, use_color))
    print()

    for i, cycle in enumerate(cycles, 1):
        print(f"  {_c(f'Cycle {i}:', Colors.BOLD, use_color)}")
        for j, mod in enumerate(cycle):
            if j < len(cycle) - 1:
                arrow = _c(" → ", Colors.YELLOW, use_color)
                print(f"    {_c(mod, Colors.CYAN, use_color)}{arrow}")
            else:
                print(f"    {_c(mod, Colors.RED, use_color)} {_c('(back to start)', Colors.DIM, use_color)}")
        print()

    # Suggest fixes
    print(_c("Suggestions:", Colors.BOLD, use_color))
    print("  • Move shared types/interfaces to a separate module")
    print("  • Use lazy imports (import inside functions)")
    print("  • Restructure to break the dependency chain")
    print("  • Consider dependency injection patterns")


def print_stats(stats: dict, use_color: bool = True):
    """Print dependency statistics."""
    print(_c("═══ Dependency Statistics ═══", Colors.BOLD, use_color))
    print()

    # Overview
    print(f"  Modules:              {stats['total_modules']}")
    print(f"  Internal deps:        {stats['total_internal_dependencies']}")
    print(f"  External packages:    {stats['total_external_packages']}")
    print(f"  Avg deps/module:      {stats['avg_dependencies']}")
    print(f"  Circular imports:     ", end="")
    if stats['cycle_count'] > 0:
        print(_c(str(stats['cycle_count']), Colors.RED, use_color))
    else:
        print(_c("0", Colors.GREEN, use_color))
    print(f"  Isolated modules:     {stats['isolated_count']}")
    print()

    # Hubs (most depended-on)
    if stats['hubs']:
        print(_c("  Most depended-on (hubs):", Colors.BOLD, use_color))
        for name, info in stats['hubs'][:5]:
            bar = "█" * info['afferent']
            print(f"    {_c(name, Colors.CYAN, use_color)}: "
                  f"{_c(bar, Colors.BLUE, use_color)} ({info['afferent']} dependents)")
        print()

    # Fans (most dependencies)
    if stats['fans']:
        print(_c("  Most dependencies (fans):", Colors.BOLD, use_color))
        for name, info in stats['fans'][:5]:
            bar = "█" * info['efferent']
            print(f"    {_c(name, Colors.CYAN, use_color)}: "
                  f"{_c(bar, Colors.YELLOW, use_color)} ({info['efferent']} imports)")
        print()

    # Instability
    coupling = stats['coupling']
    if coupling:
        # Most stable (low instability, high afferent)
        stable = sorted(
            [(k, v) for k, v in coupling.items() if v['afferent'] > 0],
            key=lambda x: x[1]['instability']
        )
        if stable:
            print(_c("  Most stable (hard to change safely):", Colors.BOLD, use_color))
            for name, info in stable[:3]:
                i_val = info['instability']
                color = Colors.GREEN if i_val < 0.3 else Colors.YELLOW if i_val < 0.7 else Colors.RED
                print(f"    {_c(name, Colors.CYAN, use_color)}: "
                      f"I={_c(f'{i_val:.2f}', color, use_color)} "
                      f"(Ca={info['afferent']}, Ce={info['efferent']})")
            print()

    # External packages
    if stats['external_packages']:
        print(_c("  External packages:", Colors.BOLD, use_color))
        pkgs = stats['external_packages']
        # Show in rows
        line = "    "
        for pkg in pkgs:
            if len(line) + len(pkg) + 2 > 80:
                print(line)
                line = "    "
            line += _c(pkg, Colors.DIM, use_color) + ", "
        if line.strip():
            print(line.rstrip(', '))
        print()

    # Isolated modules
    if stats['isolated_modules']:
        print(_c("  Isolated modules (no internal deps):", Colors.BOLD, use_color))
        for mod in stats['isolated_modules'][:10]:
            print(f"    {_c(mod, Colors.DIM, use_color)}")
        if len(stats['isolated_modules']) > 10:
            print(f"    ... and {len(stats['isolated_modules']) - 10} more")
        print()


def print_graph(data: dict, use_color: bool = True):
    """Print the dependency graph as an adjacency list."""
    graph = data['graph']

    print(_c("═══ Dependency Graph ═══", Colors.BOLD, use_color))
    print()

    for mod in sorted(graph.keys()):
        deps = sorted(graph[mod])
        if deps:
            print(f"  {_c(mod, Colors.CYAN, use_color)}")
            for dep in deps:
                print(f"    → {_c(dep, Colors.DIM, use_color)}")
        else:
            print(f"  {_c(mod, Colors.DIM, use_color)} (no internal deps)")


def print_dot(data: dict):
    """Output graph in DOT format for Graphviz."""
    graph = data['graph']
    cycles = find_cycles(graph)

    # Collect cycle edges for highlighting
    cycle_edges: set[tuple[str, str]] = set()
    for cycle in cycles:
        for i in range(len(cycle) - 1):
            cycle_edges.add((cycle[i], cycle[i + 1]))

    print("digraph dependencies {")
    print('  rankdir=LR;')
    print('  node [shape=box, style="rounded,filled", fillcolor="#e8e8e8", fontname="Helvetica"];')
    print('  edge [color="#666666"];')
    print()

    for mod in sorted(graph.keys()):
        # Color cycle nodes
        in_cycle = any(mod in c for c in cycles)
        if in_cycle:
            print(f'  "{mod}" [fillcolor="#ffcccc"];')

        for dep in sorted(graph[mod]):
            if (mod, dep) in cycle_edges:
                print(f'  "{mod}" -> "{dep}" [color="red", penwidth=2];')
            else:
                print(f'  "{mod}" -> "{dep}";')

    print("}")


def output_json(data: dict, stats: dict):
    """Output analysis as JSON."""
    graph = data['graph']
    result = {
        'root': data['root'],
        'modules': sorted(data['modules'].keys()),
        'graph': {k: sorted(v) for k, v in graph.items()},
        'external_imports': {k: sorted(v) for k, v in data['external_imports'].items()},
        'stats': {
            'total_modules': stats['total_modules'],
            'total_internal_dependencies': stats['total_internal_dependencies'],
            'total_external_packages': stats['total_external_packages'],
            'external_packages': stats['external_packages'],
            'avg_dependencies': stats['avg_dependencies'],
            'cycle_count': stats['cycle_count'],
            'cycles': stats['cycles'],
            'isolated_count': stats['isolated_count'],
            'isolated_modules': stats['isolated_modules'],
        },
        'coupling': stats['coupling'],
    }
    print(json_mod.dumps(result, indent=2))


# ─── Module Focus ────────────────────────────────────────────────────────────


def print_module_focus(data: dict, module: str, use_color: bool = True):
    """Print detailed info about a specific module."""
    graph = data['graph']
    reverse = data['reverse_graph']
    modules = data['modules']
    external = data['external_imports']

    if module not in modules:
        # Try partial match
        matches = [m for m in modules if module in m]
        if len(matches) == 1:
            module = matches[0]
        elif matches:
            print(f"Multiple matches: {', '.join(matches)}", file=sys.stderr)
            return
        else:
            print(f"Module '{module}' not found", file=sys.stderr)
            return

    print(_c(f"═══ Module: {module} ═══", Colors.BOLD, use_color))
    print()
    print(f"  File: {modules[module]}")
    print()

    # Imports (efferent)
    deps = sorted(graph.get(module, set()))
    print(_c(f"  Imports ({len(deps)} internal):", Colors.BOLD, use_color))
    for dep in deps:
        print(f"    → {_c(dep, Colors.CYAN, use_color)}")
    if not deps:
        print(f"    {_c('(none)', Colors.DIM, use_color)}")

    ext = sorted(external.get(module, set()))
    if ext:
        print(f"\n  {_c(f'External ({len(ext)}):', Colors.BOLD, use_color)}")
        for pkg in ext:
            print(f"    → {_c(pkg, Colors.DIM, use_color)}")

    # Imported by (afferent)
    dependents = sorted(reverse.get(module, set()))
    print(f"\n  {_c(f'Imported by ({len(dependents)}):', Colors.BOLD, use_color)}")
    for dep in dependents:
        print(f"    ← {_c(dep, Colors.CYAN, use_color)}")
    if not dependents:
        print(f"    {_c('(none)', Colors.DIM, use_color)}")

    # Coupling metrics
    ca = len(dependents)
    ce = len(deps)
    instability = ce / (ca + ce) if (ca + ce) > 0 else 0.0
    print(f"\n  {_c('Coupling:', Colors.BOLD, use_color)}")
    print(f"    Afferent (Ca):   {ca} (modules depend on this)")
    print(f"    Efferent (Ce):   {ce} (this depends on)")
    color = Colors.GREEN if instability < 0.3 else Colors.YELLOW if instability < 0.7 else Colors.RED
    print(f"    Instability (I): {_c(f'{instability:.2f}', color, use_color)}")
    print(f"    {'Stable (careful changing)' if instability < 0.3 else 'Balanced' if instability < 0.7 else 'Unstable (easy to change)'}")

    # Cycle involvement
    cycles = find_cycles(graph)
    involved = [c for c in cycles if module in c]
    if involved:
        print(f"\n  {_c(f'⚠ Involved in {len(involved)} cycle(s):', Colors.RED, use_color)}")
        for cycle in involved:
            path = ' → '.join(cycle)
            print(f"    {_c(path, Colors.YELLOW, use_color)}")


# ─── CLI ─────────────────────────────────────────────────────────────────────


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="deptree",
        description="Python Import Dependency Analyzer",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Examples:
  deptree .                        Analyze current directory
  deptree src/ --cycles            Find circular imports
  deptree . --stats                Show dependency statistics
  deptree . --tree                 Show dependency tree
  deptree . --focus myapp.models   Detail view for a module
  deptree . --dot | dot -Tpng -o deps.png   Generate graph image
  deptree . --json                 JSON output
  deptree . --check                Exit 1 if cycles found (CI mode)""",
    )

    parser.add_argument("path", nargs="?", default=".",
                        help="Project root directory (default: .)")
    parser.add_argument("--cycles", action="store_true",
                        help="Find and display circular imports")
    parser.add_argument("--stats", action="store_true",
                        help="Show dependency statistics")
    parser.add_argument("--tree", action="store_true",
                        help="Show dependency tree")
    parser.add_argument("--graph", action="store_true",
                        help="Show dependency graph (adjacency list)")
    parser.add_argument("--dot", action="store_true",
                        help="Output DOT format for Graphviz")
    parser.add_argument("--focus", type=str,
                        help="Show detailed info for a specific module")
    parser.add_argument("--json", action="store_true",
                        help="JSON output")
    parser.add_argument("--check", action="store_true",
                        help="CI mode: exit 1 if circular imports found")
    parser.add_argument("--exclude", type=str, action="append", default=[],
                        help="Exclude directory names")
    parser.add_argument("--no-color", action="store_true",
                        help="Disable color output")
    parser.add_argument("--version", action="version",
                        version=f"deptree {__version__}")

    args = parser.parse_args()

    use_color = not args.no_color and sys.stdout.isatty()

    if not os.path.isdir(args.path):
        print(f"Error: '{args.path}' is not a directory", file=sys.stderr)
        return 1

    # Build graph
    data = build_dependency_graph(args.path, args.exclude)
    stats = compute_stats(data)

    if not data['modules']:
        print("No Python files found.", file=sys.stderr)
        return 1

    # Default action: show stats + cycles if any
    show_default = not any([
        args.cycles, args.stats, args.tree, args.graph,
        args.dot, args.focus, args.json, args.check
    ])

    if args.json:
        output_json(data, stats)
        return 1 if args.check and stats['cycle_count'] > 0 else 0

    if args.dot:
        print_dot(data)
        return 1 if args.check and stats['cycle_count'] > 0 else 0

    if args.focus:
        print_module_focus(data, args.focus, use_color)
        return 0

    if show_default or args.stats:
        print_stats(stats, use_color)

    if show_default or args.cycles:
        print_cycles(stats['cycles'], use_color)

    if args.tree:
        print()
        print(_c("═══ Dependency Tree ═══", Colors.BOLD, use_color))
        print()
        print_tree(data, use_color=use_color)

    if args.graph:
        print()
        print_graph(data, use_color)

    if args.check:
        return 1 if stats['cycle_count'] > 0 else 0

    return 0


if __name__ == "__main__":
    sys.exit(main())
