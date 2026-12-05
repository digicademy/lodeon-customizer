"""Build the Stories design review on top of the accepted desktop mockup."""

import argparse
from pathlib import Path
from zipfile import ZipFile


HERE = Path(__file__).resolve().parent
PACKAGE = HERE.parents[1]


def render():
    with ZipFile(HERE.parent / "approved-mockup.zip") as archive:
        page = archive.read("tmp/lodeon-customizer-mockups/index.html").decode()
    scripts = "\n".join((HERE / name).read_text(encoding="utf-8")
                        for name in ("forms.js", "preview.js", "stories.js"))
    css = (HERE / "stories.css").read_text(encoding="utf-8")
    insertions = {
        "['package','models','brokers','graphs','files']":
            "['package','models','brokers','graphs','stories','files']",
        "else if(current==='files')v=filesPage();":
            "else if(current==='stories')v=parts[1]==='git-sync'?StorySync.page():StorySync.home();\n"
            "  else if(current==='files')v=filesPage();",
        "const pageTitle=current==='files'":
            "const pageTitle=current==='stories'&&parts[1]==='git-sync'?'Git sync':current==='files'",
        "parts=(location.hash.slice(1)||'package').split('/')":
            "parts=(location.hash.slice(1)||'stories').split('/')",
        "</head>\n<body>\n  <header": f"<style>\n{css}\n</style>\n</head>\n<body>\n  <header",
        "<script>boot()</script>": f"<script>\n{scripts}\n</script>\n<script>boot()</script>",
    }
    for existing, replacement in insertions.items():
        if page.count(existing) != 1:
            raise ValueError(f"Cannot locate the approved mockup integration point: {existing}")
        page = page.replace(existing, replacement)
    return page


def build(output):
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(render(), encoding="utf-8")
    print(output.resolve())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?", type=Path, default=PACKAGE / "build/story-sync/index.html")
    build(parser.parse_args().output)
