#!/usr/bin/env bash

declare -a APPS=("accounts" "candidates" "resumes" "job_sources" "jobs" "matching" "ai_assistant" "applications" "notifications")

for app in "${APPS[@]}"; do
    mkdir -p "apps/$app/migrations"
    touch "apps/$app/__init__.py"
    touch "apps/$app/migrations/__init__.py"
    
    # Capitalize first letter for AppConfig class name
    class_name="$(tr '[:lower:]' '[:upper:]' <<< ${app:0:1})${app:1}"
    # Handle snake_case to CamelCase properly (e.g., job_sources -> JobSources)
    class_name=$(echo "$app" | awk -F'_' '{for(i=1;i<=NF;i++) $i=toupper(substr($i,1,1)) substr($i,2)} 1' | tr -d ' ')
    
    cat > "apps/$app/apps.py" <<EOF
from django.apps import AppConfig

class ${class_name}Config(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.$app"
EOF

    cat > "apps/$app/models.py" <<EOF
"""Domain models for the $app app.

Models will be implemented strictly according to the Daily Build Plan phases.
Do not add models ahead of their assigned phase gate.
"""
EOF
done

echo "Successfully scaffolded ${#APPS[@]} modular apps under apps/"