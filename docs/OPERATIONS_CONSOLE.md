# Atlas Research v0.11 — Operations Console

This release adds a **desktop-style application menu**, multi-node selection,
cluster dragging, and an **Atlas-native** command interface to the v0.10 graph
workstation. It requires no database migration and does not expose Bash, Zsh,
Python, SSH, Docker, or other operating-system commands.

## Installation and source integrity

Update your Git branch from the correct baseline. The small v0.10→v0.11 Git
patch applies only if the currently checked-out source matches the v0.10 full
source release. Check before applying:

```bash
cd ~/Archive/Atlas_Research/atlas-research-phase4
git status --short
git switch main
git pull --ff-only
git switch -c feature/operations-console

git apply --check patches/atlas_v0_10_to_v0_11_operations.patch
git apply patches/atlas_v0_10_to_v0_11_operations.patch
python3 make_frontend.py
python3 -m pytest -q tests
docker compose up --build -d web
```

**Do not apply a patch after `git apply --check` fails.** If the repository is
still v0.7, use the separately labeled consolidated upgrade patch instead;
never assume that a patch for v0.10 works against v0.7. Do not copy `.env`,
SQLite files, or Docker volumes out of a release ZIP.

Check the application at `http://127.0.0.1:8000`, then commit only the reviewed
source files and open a pull request. A successful GitHub Actions run does not
automatically rebuild the local Docker application.

## Graph multi-selection

- Click **Select area**, then drag a rectangle across the graph.
- Hold **Shift** and click any node to add or remove it from the selection.
- Hold **Shift** and drag empty space to select a rectangular region without
  enabling the selection tool first.
- Drag **one of the selected nodes** to move the entire selection, preserving
  the layout relative to each other.
- **Select all**, **Neighbors**, and **Clear** are also in the graph toolbar.
- Undo and redo are available for **group moves only**. Ordinary, single-node
  movements and layout changes use the existing graph tools.
- After group movement, the existing version-checked FastAPI project save
  persists the new coordinates in PostgreSQL.

Selected node sets are transient. A "named persistent group" or collapsed
cluster is **not** implemented in this release; those would need a formal data
model and collaboration policy. Node coordinates are durable.

## Application menu bar

| Menu | Included actions |
| --- | --- |
| Investigation | New/switch/save investigation; import/export JSON |
| Edit | Add entity/relationship; select group; undo/redo group move |
| Graph | Rectangle selection, fit, radial/grid/hierarchical layouts |
| Research | Evidence review, AI assistant, DNS, RDAP, CT and Wikidata actions |
| Tools | Command center modes, existing command palette, FastAPI docs |
| View | Show/hide minimap, analytics, and command center |
| Help | Shortcut reference, console help, version information |

Third-party transforms require selecting a compatible entity first. They
continue using the existing explicit action and authorization flows.

## Command center windows

Open **Tools → Command center** as **Dock**, **Float** or **Expanded**. Float
mode can be dragged by its title bar. The `+` button adds a separate console
tab with its own history and output, all operating on the same active project.
Use `Ctrl+\`` (or `Cmd+\``) to toggle the command center. `Esc` closes it.

Examples:

```text
atlas > help
atlas > status
atlas > project list
atlas > entity list example.org
atlas > entity focus "Meridian Lab"
atlas > graph select type Organization
atlas > graph select neighbors
atlas > graph move 20 -10
atlas > graph undo
atlas > graph fit
atlas > evidence review
atlas > console float
atlas > export json
```

There is command history (up/down arrows) and unique-prefix completion (Tab).
The parser accepts only explicit Atlas command families. It cannot execute
arbitrary shell commands, run scripts, install packages, or access filesystem
paths. There is no Bash/Zsh interpreter inside the application.

## Security and limitations

- Commands use the existing authenticated API and current project state.
- All output uses text nodes rather than inserting command output as HTML.
- A command center tab is not a separate operating-system process and does not
  preserve its output after reloading the page.
- This is a local, single-operator prototype, not an internet-ready shared
  terminal. Do not publish port 8000 directly to the public internet.
- Full-screen, docked and floating **in-app windows** are implemented; detachable
  browser pop-out windows are not included yet.
- Shift/area selection and dragging are intended for desktop use; on touch
  devices use the Select area button where supported.

## Test instructions

```bash
python3 make_frontend.py
python3 -m pytest -q tests
python3 tests/browser_smoke.py
```

Test with a disposable investigation: select multiple nodes, drag one, verify
all positions persist after reloading; open the command console and run
`status`, `graph select all`, `graph move 20 0`, `graph undo`; switch between
Dock, Float and Expand; add another command tab; use the menus to launch
Evidence Review and the AI assistant.
