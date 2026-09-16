import os


SOURCE_EXTENSIONS = {
    ".kt",
    ".java",
    ".xml",
    ".gradle",
    ".kts",
    ".properties",
    ".json",
    ".md"
}


MAX_FILE_SIZE = 8 * 1024 * 1024  # Source/config safety limit; runtime logs use the streaming extractor.


def scan_project(project_path):
    """
    Recursively scans the project folder.

    Returns a list of source files.
    """

    files = []

    for root, dirs, filenames in os.walk(project_path):

        # Ignore unnecessary folders
        dirs[:] = sorted(
            d for d in dirs
            if d not in {
                ".git",
                ".gradle",
                ".idea",
                "build",
                ".cxx",
                "__pycache__",
                "workspace_logs",
                "archive",
                "node_modules",
                ".venv",
                "venv",
            }
        )

        for filename in sorted(filenames):

            extension = os.path.splitext(filename)[1].lower()

            if extension not in SOURCE_EXTENSIONS:
                continue

            files.append({
                "name": filename,
                "path": os.path.join(root, filename),
                "extension": extension
            })

    return files


def search_by_name(project_path, keyword):
    """
    Finds files by filename keyword.
    """

    keyword = keyword.lower()

    results = []

    for file in scan_project(project_path):

        if keyword in file["name"].lower():
            results.append(file)

    return results


def search_by_extension(project_path, extension):
    """
    Finds files by extension.
    """

    extension = extension.lower()

    if not extension.startswith("."):
        extension = "." + extension

    results = []

    for file in scan_project(project_path):

        if file["extension"] == extension:
            results.append(file)

    return results


def read_file(filepath):
    """
    Reads a source file safely.
    """

    try:

        if not os.path.isfile(filepath):
            return None

        if os.path.getsize(filepath) > MAX_FILE_SIZE:
            return None

        with open(
            filepath,
            "r",
            encoding="utf-8",
            errors="ignore"
        ) as file:

            return file.read()

    except Exception:
        return None


def build_file_context(files):
    """
    Reads selected files and creates AI context.
    """

    context = ""

    for file in files:

        override = file.get("content_override")
        content = str(override) if override is not None else read_file(file["path"])

        if content is None:
            continue

        context += "\n"
        context += "=" * 70
        context += "\nFILE: "
        context += file["path"]
        context += "\n"
        context += "=" * 70
        context += "\n\n"

        context += content
        context += "\n\n"

    return context


def print_results(results):
    """
    Prints search results.
    """

    if not results:

        print("\nNo matching files found.")
        return


    print(f"\nFound {len(results)} file(s):\n")


    for index, file in enumerate(results, start=1):

        print(f"{index}. {file['name']}")
        print(f"   {file['path']}")