import os

DOCUMENTATION_FILES = [
    "PROJECT_STATE.md",
    "CHANGELOG.md"
]


def find_documentation(project_path):
    """
    Recursively searches the project folder for documentation files.
    Returns a dictionary:
    {
        "PROJECT_STATE.md": "...",
        "CHANGELOG.md": "..."
    }
    """

    found = {}

    for root, dirs, files in os.walk(project_path):

        for filename in DOCUMENTATION_FILES:

            if filename in files and filename not in found:
                found[filename] = os.path.join(root, filename)

    return found


def read_file(filepath):
    """
    Reads a text file safely.
    """

    try:
        with open(filepath, "r", encoding="utf-8") as file:
            return file.read()

    except Exception as e:
        return f"ERROR READING FILE:\n{e}"


def load_project_context(project_path):
    """
    Builds one large project context string.
    """

    found = find_documentation(project_path)

    context = []
    context.append("=" * 60)
    context.append("PROJECT CONTEXT")
    context.append("=" * 60)

    if not found:
        context.append("\nNo documentation files found.")
        return "\n".join(context)

    for filename in DOCUMENTATION_FILES:

        if filename not in found:
            continue

        context.append(f"\n{'=' * 20}")
        context.append(filename)
        context.append(f"{'=' * 20}\n")

        context.append(read_file(found[filename]))

    return "\n".join(context)


def print_documentation_summary(project_path):
    """
    Prints discovered documentation.
    """

    found = find_documentation(project_path)

    print("\nSearching for project documentation...")

    if not found:
        print("\n⚠ No documentation files found.")
        return

    for filename in DOCUMENTATION_FILES:

        if filename in found:
            print(f"\n✅ {filename}")
            print(found[filename])