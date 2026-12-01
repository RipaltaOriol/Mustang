import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).parents[1]
GLOSSARY = ROOT / "GLOSSARY.md"


def drift_message(doc: Path) -> str:
    return f"{doc.relative_to(ROOT)} no longer matches the code: update it, or fix the code if this change was unintended."


def macro_calls(doc: Path, name: str, arity: int) -> list[tuple[str, ...]]:
    """
    Return the first `arity` arguments of each `\\name{...}` call in the document.
    """
    # Arguments nest braces at most one level deep, so a regex can read them.
    argument = r"\{((?:[^{}]|\{[^{}]*\})*)\}"
    pattern = re.compile(re.escape(f"\\{name}") + argument * arity)
    return [
        tuple(match.group(i).replace("\\_", "_").strip() for i in range(1, arity + 1))
        for match in pattern.finditer(doc.read_text())
    ]


def plain_text(text: str) -> str:
    text = re.sub(r"\\texttt\{([^{}]*)\}", r"\1", text).replace("\\&", "&").replace("~", " ")
    return " ".join(text.replace("`", "").split())


def glossary_definitions() -> dict[str, str]:
    return {term: plain_text(definition) for term, definition in re.findall(r"^\*\*(.+?)\*\*:\n(.+)$", GLOSSARY.read_text(), re.M)}


def misquoted_glossary_terms(doc: Path) -> list[str]:
    glossary = glossary_definitions()
    return [term for term, definition in macro_calls(doc, "glossaryterm", 2) if plain_text(definition) != glossary.get(term)]


def latex_available() -> bool:
    return shutil.which("latexmk") is not None


def build_errors(doc: Path, outdir: Path) -> str | None:
    result = subprocess.run(
        ["latexmk", "-pdf", "-interaction=nonstopmode", "-halt-on-error", f"-outdir={outdir}", str(doc)],
        capture_output=True,
        text=True,
        cwd=doc.parent,
    )
    return None if result.returncode == 0 else result.stdout[-3000:]
