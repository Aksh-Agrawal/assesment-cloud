"""Convert a captured MARKS bank to versioned offline packs and PNG assets.

Run with Pillow installed. The source and figure cache stay outside Git.
"""

import argparse
import base64
import json
import re
from dataclasses import dataclass, field
from decimal import Decimal
from hashlib import sha256
from html.parser import HTMLParser
from io import BytesIO
from pathlib import Path
from urllib.parse import urlsplit

from PIL import Image, ImageDraw, ImageOps

from shared.validator import validate_pack_bytes

HOSTS = {"cdn-question-pool.getmarks.app", "cdn.quizrr.in"}
VOID = {"img", "br", "hr", "meta", "col", "input", "wbr"}
BLOCK = {"p", "div", "li", "tr", "ul", "ol", "table", "blockquote"}
SYMBOLS = {
    "times": "×", "cdot": "·", "pm": "±", "leq": "≤", "geq": "≥", "neq": "≠",
    "infty": "∞", "rightarrow": "→", "leftrightarrow": "↔", "alpha": "α", "beta": "β",
    "gamma": "γ", "theta": "θ", "lambda": "λ", "mu": "μ", "pi": "π", "rho": "ρ",
    "sigma": "σ", "omega": "ω", "Delta": "Δ", "Omega": "Ω", "degree": "°",
}


@dataclass
class Element:
    tag: str
    attrs: dict = field(default_factory=dict)
    children: list = field(default_factory=list)


class Markup(HTMLParser):
    def __init__(self, raw):
        super().__init__(convert_charrefs=True)
        self.stack = [Element("")]
        self.feed(raw)
        self.close()

    def handle_starttag(self, tag, attrs):
        tag = tag.removeprefix("mml:").removeprefix("m:")
        element = Element(tag, dict(attrs))
        self.stack[-1].children.append(element)
        if tag not in VOID:
            self.stack.append(element)

    def handle_endtag(self, tag):
        tag = tag.removeprefix("mml:").removeprefix("m:")
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                del self.stack[index:]
                break

    def handle_data(self, data):
        self.stack[-1].children.append(data)


def text_content(raw, figures):
    def render(node):
        if isinstance(node, str):
            return node
        if node.tag in {"script", "style", "annotation", "annotation-xml"}:
            return ""
        if node.tag == "img":
            source = (node.attrs.get("src") or "").strip()
            if not source:
                return ""
            if source not in figures:
                figures.append(source)
            return f" [Figure {figures.index(source) + 1}] "
        children = [render(child) for child in node.children]
        value = "".join(children)
        if node.tag == "br":
            return "\n"
        if node.tag in BLOCK:
            return "\n" + value + "\n"
        if node.tag in {"td", "th", "mtd"}:
            return " " + value + " | "
        if node.tag == "mtr":
            return "\n" + value + "\n"
        if node.tag in {"sup", "sub"}:
            return ("^(" if node.tag == "sup" else "_(") + value + ")"
        if node.tag in {"msup", "msub", "mfrac", "mroot", "mover", "munder"} and len(children) == 2:
            a, b = children
            return {
                "msup": f"{a}^({b})", "msub": f"{a}_({b})", "mfrac": f"({a})/({b})",
                "mroot": f"root({b}, {a})", "mover": f"{a}^({b})", "munder": f"{a}_({b})",
            }[node.tag]
        if node.tag == "msubsup" and len(children) == 3:
            return f"{children[0]}_({children[1]})^({children[2]})"
        if node.tag == "msqrt":
            return f"√({value})"
        if node.tag == "mfenced":
            return (node.attrs.get("open", "(") + node.attrs.get("separators", ",").join(children)
                    + node.attrs.get("close", ")"))
        return value

    def tex(match):
        expression = match[1] or match[2]
        expression = re.sub(r"\\([A-Za-z]+)\b", lambda m: SYMBOLS.get(m[1], m[0]), expression)
        return expression

    value = render(Markup(raw).stack[0])
    value = re.sub(r"\$\$([\s\S]*?)\$\$|\$([^$]+)\$", tex, value)
    return "\n".join(line for raw_line in value.splitlines() if (line := " ".join(raw_line.split())))


def figure_bytes(source, cache):
    if source.startswith("data:image/"):
        return base64.b64decode(source.partition(",")[2], validate=True)
    url = urlsplit(source)
    if (url.scheme != "https" or url.hostname not in HOSTS or url.username or url.password or url.port):
        raise ValueError("Figure has an unsupported origin")
    return (cache / sha256(source.encode()).hexdigest()).read_bytes()


def montage(sources, cache, output, missing):
    if not sources:
        return None
    panels = []
    for index, source in enumerate(sources, start=1):
        try:
            with Image.open(BytesIO(figure_bytes(source, cache))) as original:
                if original.width * original.height > 36_000_000:
                    raise ValueError("Figure dimensions exceed limits")
                original.thumbnail((730, 1000))
                background = Image.new("RGB", original.size, "white")
                transparent = original.convert("RGBA")
                background.paste(transparent, mask=transparent.getchannel("A"))
        except (OSError, ValueError, Image.DecompressionBombError):
            missing.add(sha256(source.encode()).hexdigest())
            background = Image.new("RGB", (290, 36), "white")
            ImageDraw.Draw(background).text((4, 8), "Figure unavailable from source", fill="black")
        panel = ImageOps.expand(background, border=(8, 22, 8, 8), fill="white")
        ImageDraw.Draw(panel).text((8, 4), f"Figure {index}", fill="black")
        panels.append(panel)
    result = Image.new("RGB", (max(p.width for p in panels), sum(p.height for p in panels)), "white")
    offset = 0
    for panel in panels:
        result.paste(panel, (0, offset))
        offset += panel.height
    if result.width * result.height > 3_900_000:
        result.thumbnail((750, 5200))
    stream = BytesIO()
    result.save(stream, format="PNG", optimize=True)
    if stream.tell() > 5_000_000:
        stream = BytesIO()
        result.quantize(colors=256).save(stream, format="PNG", optimize=True)
    raw = stream.getvalue()
    if len(raw) > 5_000_000:
        raise ValueError("Converted figure exceeds device size limit")
    digest = sha256(raw).hexdigest()
    (output / f"figure-{digest}.png").write_bytes(raw)
    return f"media/{digest}.png"


def prepare(source, cache, output, *, only=None, version=1):
    manifest = json.loads((source / "jee-main-index.json").read_bytes())
    output.mkdir(parents=True, exist_ok=True)
    missing = set()
    total = 0
    for chapter in manifest["chapters"]:
        if only and chapter["id"] != only:
            continue
        rows = json.loads((source / f"jee-main-{chapter['id']}.json").read_bytes())
        items = []
        for position, row in enumerate(rows, start=1):
            figures, solution_figures = [], []
            prompt = text_content(row["prompt"], figures)
            options = [{"key": opt["key"], "text": text_content(opt["text"], figures)}
                       for opt in row["options"]]
            explanation = text_content(row["solution"], solution_figures)
            item = {
                "id": row["id"], "position": position, "topic": chapter["title"],
                "difficulty": 3, "question_text": f"{row['paper']}\n{prompt}",
                "options": options, "correct_key": row["answer"] if row["kind"] == "choice"
                else format(Decimal(row["answer"]), "f"),
                "media_ref": montage(figures, cache, output, missing),
            }
            if explanation:
                item["explanation"] = explanation
            if solution_figures:
                item["solution_ref"] = montage(solution_figures, cache, output, missing)
            items.append(item)
        identity = "jee-main-pi-" + chapter["id"]
        document = {
            "schema_version": 2,
            "set": {
                "id": identity, "version": version, "title": "JEE Main – " + chapter["title"],
                "subject": "JEE Main " + chapter["subject"], "chapter": chapter["title"],
                "marking": {"correct": 4, "wrong": -1, "skip": 0},
            },
            "questions": items,
        }
        raw = json.dumps(document, ensure_ascii=False, allow_nan=False).encode()
        validate_pack_bytes(raw)
        (output / (identity + ".json")).write_bytes(raw)
        total += len(items)
        print(f"{chapter['title']}: {len(items)} questions, {total} prepared", flush=True)
    return total, len(missing)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bank", type=Path)
    parser.add_argument("figure_cache", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--chapter")
    parser.add_argument("--version", type=int, default=1)
    args = parser.parse_args()
    total, missing = prepare(args.bank, args.figure_cache, args.destination, only=args.chapter,
                             version=args.version)
    print(f"Prepared {total} questions. {missing} source figures unavailable.")


if __name__ == "__main__":
    main()
