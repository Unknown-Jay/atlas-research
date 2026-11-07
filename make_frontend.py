"""Build Atlas from maintained frontend sources.

Unlike the pre-v0.21 generator this never executes historical patch scripts.
Those files remain in the repository solely as migration history; the new
source of truth is frontend/src/{shell.html,atlas.css,atlas.js}.

Usage: python make_frontend.py [--check]
"""
from __future__ import annotations

import argparse
from pathlib import Path
from app.version import VERSION

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "frontend" / "src"
OUTPUT = ROOT / "app" / "static" / "index.html"

# Historical build order, retained for traceability only (NOT executed).
LEGACY_FRONTEND_ORDER = (
    "frontend_phase4_patch.py",
    "frontend_phase5_patch.py",
    "frontend_phase5_ai_patch.py",
    "frontend_phase6_ui_patch.py",
    "frontend_phase7_premium_patch.py",
    "frontend_phase8_luminous_patch.py",
    "frontend_phase9_operations_patch.py",
    "frontend_phase10_blacksite_patch.py",
    "frontend_phase11_contact_patch.py",
    "frontend_phase12_social_patch.py",
    "frontend_phase13_graph_intelligence_patch.py",
    "frontend_phase14_workflow_patch.py",
    "frontend_phase15_case_patch.py",
    "frontend_phase16_integration_patch.py",
    "frontend_phase17_spacetime_patch.py",
    "frontend_phase18_monitoring_patch.py",
 )

def render() -> str:
    shell = (SOURCE / "shell.html").read_text(encoding="utf-8")
    css = (SOURCE / "atlas.css").read_text(encoding="utf-8")
    js = (SOURCE / "atlas.js").read_text(encoding="utf-8")
    performance = (SOURCE / "graph_performance.js").read_text(encoding="utf-8")
    sources_js = (SOURCE / "intelligence_sources.js").read_text(encoding="utf-8")
    sources_css = (SOURCE / "intelligence_sources.css").read_text(encoding="utf-8")
    advanced_js = (SOURCE / "advanced_investigation.js").read_text(encoding="utf-8")
    advanced_css = (SOURCE / "advanced_investigation.css").read_text(encoding="utf-8")
    discovery_js = (SOURCE / "username_discovery.js").read_text(encoding="utf-8")
    contextual_js = (SOURCE / "contextual_transforms.js").read_text(encoding="utf-8")
    contextual_css = (SOURCE / "contextual_transforms.css").read_text(encoding="utf-8")
    hub_js = (SOURCE / "transform_hub.js").read_text(encoding="utf-8")
    hub_css = (SOURCE / "transform_hub.css").read_text(encoding="utf-8")
    visual_js = (SOURCE / "visual_workflows.js").read_text(encoding="utf-8")
    visual_css = (SOURCE / "visual_workflows.css").read_text(encoding="utf-8")
    vault_js = (SOURCE / "evidence_capture.js").read_text(encoding="utf-8")
    vault_css = (SOURCE / "evidence_capture.css").read_text(encoding="utf-8")
    views_js = (SOURCE / "graph_views.js").read_text(encoding="utf-8")
    views_css = (SOURCE / "graph_views.css").read_text(encoding="utf-8")
    # Insert the renderer before application initialization while preserving the
    # closure and all existing graph event handlers.
    anchor = "void initializeBackend();"
    if js.count(anchor) != 1:
        raise ValueError("Graph performance integration point is missing")
    js = js.replace(anchor, performance + "\n" + sources_js + "\n" + advanced_js + "\n" + discovery_js + "\n" + contextual_js + "\n" + hub_js + "\n" + visual_js + "\n" + vault_js + "\n" + views_js + "\n" + anchor)
    css += "\n" + sources_css + "\n" + advanced_css + "\n" + contextual_css + "\n" + hub_css + "\n" + visual_css + "\n" + vault_css + "\n" + views_css
    for marker in ("__ATLAS_STYLES__", "__ATLAS_SCRIPT__"):
        if shell.count(marker) != 1:
            raise ValueError(f"Frontend source must contain exactly one {marker}")
    if css.find("</style") != -1 or js.find("</script") != -1:
        raise ValueError("Frontend content contains an unexpected closing tag")
    generated = shell.replace("__ATLAS_STYLES__", css).replace("__ATLAS_SCRIPT__", js)
    if generated.count("__ATLAS_VERSION__") < 2:
        raise ValueError("Frontend version marker is missing")
    return generated.replace("__ATLAS_VERSION__", "v" + VERSION)

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true",
                        help="Compare generated output without modifying files")
    args = parser.parse_args()
    content = render()
    if args.check:
        if not OUTPUT.is_file() or OUTPUT.read_text(encoding="utf-8") != content:
            print("Frontend is stale; run: python make_frontend.py")
            return 1
        print(f"Frontend verified: Atlas {VERSION} ({len(content):,} characters)")
        return 0
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(content, encoding="utf-8")
    print(f"Generated Atlas {VERSION}: {OUTPUT} ({OUTPUT.stat().st_size:,} bytes)")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
