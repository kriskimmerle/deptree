# deptree

Python import dependency analyzer. Map your project's internal import graph, find circular imports, and measure module coupling — with zero dependencies.

## Why?

Python projects develop tangled import graphs over time. Circular imports cause `ImportError` at runtime. Tightly coupled modules resist refactoring. But understanding your project's dependency structure usually requires tools with heavy dependencies themselves (Graphviz, pylint, etc.).

**deptree** uses only the Python standard library to analyze your code's `import` and `from ... import` statements via AST parsing. It builds the full internal dependency graph and surfaces problems.

## Features

- **Circular import detection** — Find import cycles before they cause runtime errors
- **Coupling metrics** — Afferent/efferent coupling and instability index per module
- **Dependency tree** — Visual tree showing the full import chain
- **Module focus** — Deep-dive into any module's dependencies and dependents
- **Hub detection** — Find the most depended-on modules (hardest to change safely)
- **DOT output** — Generate Graphviz-compatible graphs with cycle highlighting
- **CI mode** — `--check` exits 1 if circular imports exist
- **JSON output** — Machine-readable analysis for tooling integration
- **Zero dependencies** — Python 3.9+ stdlib only

## Installation

```bash
# Just download and use
curl -O https://raw.githubusercontent.com/kriskimmerle/deptree/main/deptree.py
chmod +x deptree.py

# Or clone
git clone https://github.com/kriskimmerle/deptree.git
cd deptree
```

## Usage

```bash
# Analyze current project
python deptree.py .

# Find circular imports
python deptree.py src/ --cycles

# Show dependency statistics
python deptree.py . --stats

# Visualize as a tree
python deptree.py . --tree

# Focus on a specific module
python deptree.py . --focus myapp.models

# Generate Graphviz graph
python deptree.py . --dot | dot -Tpng -o deps.png

# CI mode (exit 1 if cycles found)
python deptree.py . --check

# JSON output
python deptree.py . --json

# Exclude directories
python deptree.py . --exclude tests --exclude migrations
```

## Example Output

### Statistics + Cycle Detection (default)

```
═══ Dependency Statistics ═══

  Modules:              8
  Internal deps:        13
  Avg deps/module:      1.62
  Circular imports:     2
  Isolated modules:     1

  Most depended-on (hubs):
    myapp.models: ████ (4 dependents)
    myapp.config: ██ (2 dependents)
    myapp.utils:  ██ (2 dependents)

  Most dependencies (fans):
    myapp.views:    ███ (3 imports)
    myapp.services: ███ (3 imports)

  Most stable (hard to change safely):
    myapp.utils:  I=0.00 (Ca=2, Ce=0)
    myapp.config: I=0.33 (Ca=2, Ce=1)

✗ Found 2 circular import(s):

  Cycle 1:
    myapp.cache →
    myapp.config →
    myapp.cache (back to start)

  Cycle 2:
    myapp.cache →
    myapp.models →
    myapp.config →
    myapp.cache (back to start)

Suggestions:
  • Move shared types/interfaces to a separate module
  • Use lazy imports (import inside functions)
  • Restructure to break the dependency chain
  • Consider dependency injection patterns
```

### Dependency Tree

```
myapp.views
├── myapp.auth
│   ├── myapp.models
│   │   ├── myapp.config
│   │   │   └── myapp.cache
│   │   │       ├── myapp.config ⟲ circular
│   │   │       └── myapp.models ⟲ circular
│   │   └── myapp.utils
│   └── myapp.services
│       ├── myapp.cache
│       ├── myapp.models
│       └── myapp.utils
├── myapp.models
└── myapp.services
```

### Module Focus

```
═══ Module: myapp.models ═══

  File: /project/myapp/models.py

  Imports (2 internal):
    → myapp.config
    → myapp.utils

  Imported by (4):
    ← myapp.auth
    ← myapp.cache
    ← myapp.services
    ← myapp.views

  Coupling:
    Afferent (Ca):   4 (modules depend on this)
    Efferent (Ce):   2 (this depends on)
    Instability (I): 0.33
    Balanced

  ⚠ Involved in 1 cycle(s):
    myapp.cache → myapp.models → myapp.config → myapp.cache
```

## Metrics Explained

**Afferent Coupling (Ca):** How many other modules depend on this module. High Ca = many things break if you change it.

**Efferent Coupling (Ce):** How many modules this module imports. High Ce = this module knows about many things.

**Instability (I = Ce / (Ca + Ce)):**
- **I = 0.0** — Maximally stable. Many dependents, few dependencies. Hard to change safely.
- **I = 1.0** — Maximally unstable. Few dependents, many dependencies. Easy to change.
- **I ≈ 0.5** — Balanced.

**Hubs:** Modules with highest Ca. Changes here have the widest blast radius.

**Fans:** Modules with highest Ce. These "know about everything" and may be doing too much.

## Graphviz Integration

Generate a visual dependency graph:

```bash
# Generate PNG
python deptree.py . --dot | dot -Tpng -o deps.png

# Generate SVG
python deptree.py . --dot | dot -Tsvg -o deps.svg

# Generate PDF
python deptree.py . --dot | dot -Tpdf -o deps.pdf
```

Cycle edges are highlighted in red. Nodes involved in cycles have a red background.

## CI Integration

```yaml
# GitHub Actions
- name: Check for circular imports
  run: python deptree.py src/ --check
```

```yaml
# GitLab CI
dependency-check:
  script:
    - python deptree.py src/ --check
```

## Limitations

- Analyzes static import statements only (not dynamic `__import__()` or `importlib`)
- Resolves relative imports based on file location
- Does not execute code or follow conditional imports (`if TYPE_CHECKING:`)
- Package detection based on file structure (requires `__init__.py` for packages)

## License

MIT
