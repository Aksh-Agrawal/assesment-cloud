"use client";
import katex from "katex";
import sanitizeHtml from "sanitize-html";
import { useMemo } from "react";

const figureHosts = new Set(["cdn-question-pool.getmarks.app", "cdn.quizrr.in"]);
const mathTags = [
  "math", "mi", "mn", "mo", "mtext", "mspace", "mrow", "mfrac", "msqrt", "mroot",
  "mstyle", "merror", "mpadded", "mphantom", "mfenced", "menclose", "msub", "msup",
  "msubsup", "munder", "mover", "munderover", "mmultiscripts", "mprescripts", "none",
  "mtable", "mtr", "mtd", "maligngroup", "malignmark", "mstack", "msrow", "msline",
  "maction", "semantics",
];
const mathAttributes = [
  "accent", "accentunder", "actiontype", "bevelled", "charalign", "close", "columnalign",
  "columnlines", "columnspacing", "dir", "display", "displaystyle", "equalcolumns",
  "equalrows", "frame", "largeop", "linebreak", "lspace", "mathbackground", "mathsize",
  "mathvariant", "notation", "open", "rowlines", "rowspacing", "separators", "stackalign",
  "stretchy", "underaccent", "voffset", "width",
];

function safeFigure(source: string) {
  const url = source.trim();
  if (url.length <= 2_000_000 && /^data:image\/(?:png|jpeg|webp);base64,[A-Za-z0-9+/=]+$/.test(url)) return url;
  try {
    const parsed = new URL(url);
    if (parsed.protocol === "https:" && !parsed.username && !parsed.password && !parsed.port &&
        figureHosts.has(parsed.hostname)) return parsed.href;
  } catch {
    return undefined;
  }
  return undefined;
}

export default function RichText({ text }: { text: string }) {
  const html = useMemo(() => {
    const math: string[] = [];
    const input = text.replace(/<(\/?)(?:mml|m):(?=[a-z])/gi, "<$1")
      .replace(/\\begin\{array\}[\s\S]*?\\end\{array\}/g,
        block => block.replace(/<br\s*\/?\s*>/gi, " ").replaceAll("$", ""));
    const marked = input.replace(/\$\$([\s\S]*?)\$\$|\$([^$]+)\$/g, (_, display, inline) => {
      const expression = (display ?? inline).replaceAll("&lt;", "<").replaceAll("&gt;", ">").replaceAll("&amp;", "&");
      return "ZZJEEMATH" + (math.push(katex.renderToString(expression, {
        displayMode: display !== undefined, trust: false, throwOnError: false,
        strict: "ignore", maxExpand: 500, maxSize: 30,
      })) - 1) + "ZZ";
    });
    return sanitizeHtml(marked, {
      allowedTags: ["p", "div", "span", "br", "b", "strong", "i", "em", "u", "sub", "sup",
        "ul", "ol", "li", "blockquote", "table", "thead", "tbody", "tr", "th", "td", "img", ...mathTags],
      allowedAttributes: {
        ...Object.fromEntries(mathTags.map(tag => [tag, mathAttributes])),
        img: ["src", "alt", "loading", "referrerpolicy"], th: ["colspan", "rowspan"], td: ["colspan", "rowspan"],
      },
      allowedSchemes: ["https"],
      allowedSchemesByTag: { img: ["https", "data"] },
      transformTags: {
        img: (_tag, attributes): sanitizeHtml.Tag => {
          const src = safeFigure(attributes.src || "");
          return src ? {
            tagName: "img", attribs: {
              src, alt: attributes.alt || "Figure supplied with the question",
              loading: "lazy", referrerpolicy: "no-referrer",
            },
          } : { tagName: "span", attribs: {}, text: "Figure unavailable." };
        },
      },
    }).split(/(<[^>]+>)/g).map(segment => segment.startsWith("<") ? segment :
      segment.replace(/ZZJEEMATH(\d+)ZZ/g, (_, index) => math[Number(index)] ?? "")).join("");
  }, [text]);
  return <div className="jee-rich-text" dangerouslySetInnerHTML={{ __html: html }} />;
}

