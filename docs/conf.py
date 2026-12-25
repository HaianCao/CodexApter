"""Sphinx configuration for the CodexApter documentation site."""

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

project = "CodexApter"
author = "HaianCao"
copyright = "HaianCao"
try:
    release = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
except (OSError, KeyError):
    release = "unknown"
version = release

extensions = ["myst_parser", "sphinx_design", "sphinx_copybutton"]
source_suffix = {".md": "markdown"}
root_doc = "index"
exclude_patterns = ["_build", "images/README.md"]

myst_enable_extensions = ["colon_fence", "deflist", "attrs_inline"]
myst_heading_anchors = 3
copybutton_prompt_text = r"^\$ |^PS> "
copybutton_prompt_is_regexp = True

templates_path = ["_templates"]
html_theme = "furo"
html_title = f"CodexApter {release}"
html_static_path = ["_static"]
html_css_files = [
    "https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;600&display=swap",
    "site.css",
]
html_favicon = "_static/favicon.png"
_FONTS = {
    "font-stack": "Inter, system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif",
    "font-stack--monospace": "'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace",
}
html_theme_options = {
    "light_logo": "logo-light-icon.png",
    "dark_logo": "logo-dark-icon.png",
    "sidebar_hide_name": False,
    "light_css_variables": {
        **_FONTS,
        "color-brand-primary": "#6554dd",
        "color-brand-content": "#5141c5",
        "color-brand-visited": "#5141c5",
    },
    "dark_css_variables": {
        **_FONTS,
        "color-brand-primary": "#a99dff",
        "color-brand-content": "#a99dff",
        "color-brand-visited": "#a99dff",
        "color-background-primary": "#111114",
        "color-background-secondary": "#17171c",
    },
    "source_repository": "https://github.com/HaianCao/CodexApter/",
    "source_branch": "main",
    "source_directory": "docs/",
}

# Some guides link to repository files outside the docs tree.
suppress_warnings = ["myst.xref_missing"]
