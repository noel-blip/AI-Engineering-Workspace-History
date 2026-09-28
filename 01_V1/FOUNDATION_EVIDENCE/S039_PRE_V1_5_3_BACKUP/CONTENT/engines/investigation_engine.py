import re
from collections import OrderedDict

from support.source_finder import build_file_context, scan_project


MAX_FILES = 5

STOP_WORDS = {
    "the", "this", "that", "with", "from", "into", "about", "there",
    "their", "would", "should", "could", "please", "investigate",
    "explain", "check", "find", "look", "show", "tell", "what",
    "where", "when", "which", "using", "only", "supplied", "source",
    "evidence", "determine", "verified", "role", "defect", "proven",
    "invent", "state", "implementation", "change", "justified",
    "modify", "files", "create", "smallest", "plan", "current",
    "project", "and", "not", "any", "for",
}

FILE_PATTERN = re.compile(
    r"[A-Za-z0-9_.-]+\.(?:kt|java|xml|gradle|kts|properties|json|md)",
    re.IGNORECASE,
)


def _explicit_filenames(user_request):
    names = []
    for match in FILE_PATTERN.findall(user_request):
        if match.lower() not in {name.lower() for name in names}:
            names.append(match)
    return names


def _keywords(user_request):
    words = re.findall(r"[A-Za-z0-9_.-]+", user_request.lower())
    result = []

    for word in words:
        word = word.strip(".,:;!?()[]{}\"'")

        if len(word) < 3 or word in STOP_WORDS:
            continue

        if FILE_PATTERN.fullmatch(word):
            continue

        if word not in result:
            result.append(word)

    return result


def investigate_request(project_path, user_request):
    """Collect a small filename-ranked evidence package for the LLM."""

    print("\n========== Evidence Collection ==========\n")

    matched = OrderedDict()
    scanned_files = scan_project(project_path)

    # Exact filenames named by the Project Owner always come first.
    for requested_name in _explicit_filenames(user_request):
        for file_info in scanned_files:
            if file_info["name"].lower() == requested_name.lower():
                matched[file_info["path"]] = file_info

    # Preserve the v0.9 filename-keyword behavior without rescanning the
    # entire project separately for every keyword.
    for keyword in _keywords(user_request):
        for file_info in scanned_files:
            if keyword in file_info["name"].lower():
                matched.setdefault(file_info["path"], file_info)

    files = list(matched.values())[:MAX_FILES]

    if files:
        print(f"Found {len(files)} relevant file(s):\n")
        for file_info in files:
            print(file_info["name"])
            print(file_info["path"])
            print()
    else:
        print("No matching files found.")

    print("Reading evidence...\n")
    context = build_file_context(files)

    summary = [
        f"Investigation Goal: {user_request}",
        f"Relevant Files Found: {len(files)}",
    ]

    if files:
        summary.append("Evidence Files:")
        summary.extend(f"- {file_info['name']}" for file_info in files)
    else:
        summary.append("No evidence files were located.")

    return {
        "goal": user_request,
        "files": files,
        "summary": "\n".join(summary),
        "context": context,
    }
