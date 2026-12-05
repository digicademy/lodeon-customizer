"""Assemble the External Tools design review as a standalone HTML file."""

import argparse
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
DEFAULT_OUTPUT = HERE.parents[1] / "build/document-sync/index.html"


def build(output):
    # Keep the accepted navigation, including the later Stories addition.
    page = run_path(str(HERE.parent / "story-sync/build_preview.py"))["render"]()
    scripts = "\n".join((HERE / name).read_text(encoding="utf-8")
                        for name in ("sources.js", "review.js", "workspace.js"))
    css = (HERE / "workspace.css").read_text(encoding="utf-8")
    replacements = {
        "parts=(location.hash.slice(1)||'stories').split('/')":
            "parts=(location.hash.slice(1)||'graphs/culture-kg/tools').split('/')",
        "(?:query-builder|prompts|questions|scenarios|rules|search|explorer)":
            "(?:query-builder|prompts|questions|scenarios|rules|search|explorer|tools)",
        "return [lead('External Tools','See which additional sources the Assistant can use while working with this graph.')+":
            "return [DocumentSync.heading(tools)+",
        "setFooter('Package requests · authorization is checked by the instance',href('Done','graphs'))":
            "setFooter(DocumentSync.footer(tools),href('Done','graphs'))",
        "</head>\n<body>\n  <header": f"<style>\n{css}\n</style>\n</head>\n<body>\n  <header",
        "<script>boot()</script>": f"<script>\n{scripts}\n</script>\n<script>boot()</script>",
    }
    for existing, replacement in replacements.items():
        if page.count(existing) != 1:
            raise ValueError(f"Missing or ambiguous mockup integration point: {existing}")
        page = page.replace(existing, replacement)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(page, encoding="utf-8")
    print(output.resolve())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?", type=Path, default=DEFAULT_OUTPUT)
    build(parser.parse_args().output)
