"""Sphinx configuration for the JuContract ERP documentation."""

import os
import sys
from pathlib import Path

import django

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent / "_ext"))

# autodoc imports the Django apps, so Django must be configured. DEBUG mode
# avoids requiring a real secret key; nothing connects to a database.
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("DJANGO_DEBUG", "1")
django.setup()

project = "JuContract ERP"
author = "JuContract ERP contributors"
release = "1.0"
copyright = "2026, JuContract ERP contributors"

extensions = [
    "sphinx.ext.autodoc",
    "sphinx.ext.napoleon",
    "sphinx.ext.viewcode",
    "django_models",
]
autodoc_member_order = "bysource"
autodoc_typehints = "description"
exclude_patterns = ["_build", "Thumbs.db", ".DS_Store", "requirements.txt"]
html_theme = "alabaster"
html_static_path = ["_static"]
html_css_files = ["custom.css"]
html_title = "JuContract ERP"
html_theme_options = {
    "page_width": "1120px",
    "sidebar_width": "280px",
    "fixed_sidebar": True,
    "description": "Contract manager and mini-ERP (Django)",
}
