(function (root, factory) {
  "use strict";
  const api = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = api;
  }
  root.PolyMDNotebookSanitizer = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  const ANSI_ESCAPE_RE = /\x1b\[[0-9;?]*[ -/]*[@-~]/g;
  const BASE64_RE = /^[A-Za-z0-9+/=]+$/;
  const CTRL_AND_WS_RE = /[\x00-\x20\x7f]+/g;
  const SAFE_IMAGE_DATA_URI_RE =
    /^data:image\/(?:png|jpeg|jpg|webp);base64,[A-Za-z0-9+/=\s]+$/i;
  const LOCAL_ID_REF_RE = /^#[A-Za-z_][A-Za-z0-9_.:-]*$/;
  const URI_SCHEME_RE = /^[a-z][a-z0-9+.-]*:/;
  const UNSAFE_STYLE_RE =
    /(?:expression\s*\(|javascript\s*:|vbscript\s*:|url\s*\(|@import|behavior\s*:|-moz-binding)/i;

  const DROP_HTML_SUBTREE_TAGS = new Set([
    "script",
    "style",
    "iframe",
    "object",
    "embed",
    "applet",
    "form",
    "meta",
    "base",
    "link",
    "foreignobject",
    "title",
    "noscript",
    "textarea",
    "template",
    "button",
    "input",
    "select",
    "option",
    "handler",
    "listener",
  ]);

  const DROP_SVG_SUBTREE_TAGS = new Set([
    "script",
    "style",
    "iframe",
    "object",
    "embed",
    "applet",
    "form",
    "meta",
    "base",
    "link",
    "foreignobject",
    "animate",
    "set",
    "animatetransform",
    "animatemotion",
    "mpath",
    "discard",
    "handler",
    "listener",
  ]);

  const HTML_VOID_TAGS = new Set([
    "area",
    "br",
    "col",
    "hr",
    "img",
    "source",
    "track",
    "wbr",
  ]);

  const HTML_DROP_VOID_TAGS = new Set(["embed", "meta", "base", "link", "input"]);

  const ALLOWED_HTML_TAGS = new Set([
    "a",
    "abbr",
    "b",
    "blockquote",
    "br",
    "caption",
    "cite",
    "code",
    "col",
    "colgroup",
    "dd",
    "del",
    "details",
    "dfn",
    "div",
    "dl",
    "dt",
    "em",
    "figcaption",
    "figure",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "hr",
    "i",
    "img",
    "ins",
    "kbd",
    "li",
    "mark",
    "ol",
    "p",
    "pre",
    "q",
    "s",
    "samp",
    "small",
    "span",
    "strong",
    "sub",
    "summary",
    "sup",
    "table",
    "tbody",
    "td",
    "tfoot",
    "th",
    "thead",
    "tr",
    "u",
    "ul",
    "var",
    "wbr",
  ]);

  const ALLOWED_SVG_TAGS = new Set([
    "a",
    "circle",
    "clippath",
    "defs",
    "desc",
    "ellipse",
    "fecomposite",
    "feflood",
    "fegaussianblur",
    "femerge",
    "femergenode",
    "feoffset",
    "filter",
    "g",
    "image",
    "line",
    "lineargradient",
    "marker",
    "mask",
    "path",
    "pattern",
    "polygon",
    "polyline",
    "radialgradient",
    "rect",
    "stop",
    "svg",
    "symbol",
    "text",
    "textpath",
    "title",
    "tspan",
    "use",
  ]);

  const SVG_TAG_CASE_MAP = Object.freeze({
    clippath: "clipPath",
    fecomposite: "feComposite",
    feflood: "feFlood",
    fegaussianblur: "feGaussianBlur",
    femerge: "feMerge",
    femergenode: "feMergeNode",
    feoffset: "feOffset",
    lineargradient: "linearGradient",
    radialgradient: "radialGradient",
    textpath: "textPath",
  });

  const SVG_ATTR_CASE_MAP = Object.freeze({
    attributename: "attributeName",
    clippathunits: "clipPathUnits",
    gradienttransform: "gradientTransform",
    gradientunits: "gradientUnits",
    markerheight: "markerHeight",
    markerunits: "markerUnits",
    markerwidth: "markerWidth",
    maskcontentunits: "maskContentUnits",
    maskunits: "maskUnits",
    patterncontentunits: "patternContentUnits",
    patterntransform: "patternTransform",
    patternunits: "patternUnits",
    preserveaspectratio: "preserveAspectRatio",
    refx: "refX",
    refy: "refY",
    spreadmethod: "spreadMethod",
    stddeviation: "stdDeviation",
    viewbox: "viewBox",
  });

  const URL_ATTRS = new Set(["href", "src", "xlink:href", "poster", "cite", "data"]);

  const DROPPED_ATTRS = new Set([
    "srcdoc",
    "formaction",
    "action",
    "ping",
    "background",
    "dynsrc",
    "lowsrc",
    "xlink:actuate",
  ]);

  const NAMED_ENTITIES = Object.freeze({
    amp: "&",
    lt: "<",
    gt: ">",
    quot: '"',
    apos: "'",
    nbsp: "\u00a0",
  });

  function stripAnsi(text) {
    return String(text == null ? "" : text).replace(ANSI_ESCAPE_RE, "");
  }

  function decodeEntities(raw) {
    return String(raw).replace(/&(#x[0-9a-fA-F]+|#[0-9]+|[a-zA-Z]+);/g, (match, entity) => {
      if (entity[0] === "#") {
        const isHex = entity[1] === "x" || entity[1] === "X";
        const code = parseInt(entity.slice(isHex ? 2 : 1), isHex ? 16 : 10);
        if (Number.isFinite(code) && code >= 0 && code <= 0x10ffff) {
          return String.fromCodePoint(code);
        }
        return match;
      }
      const lower = entity.toLowerCase();
      return Object.prototype.hasOwnProperty.call(NAMED_ENTITIES, lower)
        ? NAMED_ENTITIES[lower]
        : match;
    });
  }

  function escapeText(text) {
    return String(text).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  }

  function escapeAttr(text) {
    return escapeText(text).replace(/"/g, "&quot;");
  }

  function sanitizeUrl(tagLower, attrName, rawValue) {
    const stripped = String(rawValue == null ? "" : rawValue).trim();
    if (!stripped) {
      return null;
    }
    const compact = stripped.replace(CTRL_AND_WS_RE, "").toLowerCase();
    if (tagLower === "use" && (attrName === "href" || attrName === "xlink:href")) {
      return LOCAL_ID_REF_RE.test(stripped) ? stripped : null;
    }
    if (
      (tagLower === "img" || tagLower === "image") &&
      (attrName === "src" || attrName === "href" || attrName === "xlink:href")
    ) {
      if (compact.startsWith("data:")) {
        return SAFE_IMAGE_DATA_URI_RE.test(stripped) ? stripped : null;
      }
      if (compact.startsWith("//") || URI_SCHEME_RE.test(compact)) {
        return null;
      }
      return stripped;
    }
    if (
      compact.startsWith("javascript:") ||
      compact.startsWith("vbscript:") ||
      compact.startsWith("livescript:") ||
      compact.startsWith("mocha:") ||
      compact.startsWith("blob:") ||
      compact.startsWith("filesystem:")
    ) {
      return null;
    }
    if (compact.startsWith("data:")) {
      if (
        (attrName === "src" || attrName === "xlink:href") &&
        SAFE_IMAGE_DATA_URI_RE.test(stripped)
      ) {
        return stripped;
      }
      return null;
    }
    if (compact.startsWith("mailto:")) {
      return attrName === "href" ? stripped : null;
    }
    return stripped;
  }

  function sanitizeStyle(rawStyle) {
    const safeDecls = [];
    const parts = String(rawStyle == null ? "" : rawStyle).split(";");
    for (let i = 0; i < parts.length; i += 1) {
      const decl = parts[i].trim();
      if (!decl || decl.indexOf(":") === -1) {
        continue;
      }
      if (UNSAFE_STYLE_RE.test(decl)) {
        continue;
      }
      safeDecls.push(decl);
    }
    return safeDecls.length > 0 ? safeDecls.join("; ") : null;
  }

  function sanitizeBase64Image(raw) {
    const text =
      typeof raw === "string"
        ? raw
        : Array.isArray(raw)
          ? raw.join("")
          : null;
    if (text === null) {
      return null;
    }
    const compact = text.replace(/\s+/g, "");
    if (!compact || !BASE64_RE.test(compact)) {
      return null;
    }
    return compact;
  }

  function parseAttributes(attrChunk) {
    const attrs = [];
    const attrRe =
      /([^\s=/"'<>]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+)))?/g;
    let match;
    while ((match = attrRe.exec(attrChunk)) !== null) {
      const name = match[1];
      let value = null;
      if (match[2] !== undefined) {
        value = decodeEntities(match[2]);
      } else if (match[3] !== undefined) {
        value = decodeEntities(match[3]);
      } else if (match[4] !== undefined) {
        value = decodeEntities(match[4]);
      }
      attrs.push([name, value]);
    }
    return attrs;
  }

  function sanitizeMarkup(rawInput, mode) {
    const input = String(rawInput == null ? "" : rawInput);
    const allowedTags = mode === "svg" ? ALLOWED_SVG_TAGS : ALLOWED_HTML_TAGS;
    const dropSubtreeTags =
      mode === "svg" ? DROP_SVG_SUBTREE_TAGS : DROP_HTML_SUBTREE_TAGS;

    const parts = [];
    const dropStack = [];
    const openTags = [];

    function emitTagName(tagLower) {
      return mode === "svg" && Object.prototype.hasOwnProperty.call(SVG_TAG_CASE_MAP, tagLower)
        ? SVG_TAG_CASE_MAP[tagLower]
        : tagLower;
    }

    function renderAttrs(tagLower, attrs) {
      const out = [];
      for (let i = 0; i < attrs.length; i += 1) {
        const rawName = attrs[i][0];
        const rawValue = attrs[i][1];
        const attrLower = rawName.toLowerCase();
        if (attrLower.startsWith("on") || DROPPED_ATTRS.has(attrLower)) {
          continue;
        }
        if (
          attrLower === "href" &&
          mode === "svg" &&
          tagLower !== "a" &&
          tagLower !== "use" &&
          tagLower !== "image"
        ) {
          continue;
        }
        let val = rawValue === null ? "" : rawValue;
        if (URL_ATTRS.has(attrLower)) {
          const safeUrl = sanitizeUrl(tagLower, attrLower, val);
          if (safeUrl === null) {
            continue;
          }
          val = safeUrl;
        } else if (attrLower === "style") {
          const safeStyle = sanitizeStyle(val);
          if (safeStyle === null) {
            continue;
          }
          val = safeStyle;
        }
        const emitName =
          mode === "svg" && Object.prototype.hasOwnProperty.call(SVG_ATTR_CASE_MAP, attrLower)
            ? SVG_ATTR_CASE_MAP[attrLower]
            : attrLower;
        if (rawValue === null) {
          out.push(" " + emitName);
        } else {
          out.push(" " + emitName + '="' + escapeAttr(val) + '"');
        }
      }
      return out.join("");
    }

    let pos = 0;
    const len = input.length;
    while (pos < len) {
      const lt = input.indexOf("<", pos);
      if (lt === -1) {
        if (dropStack.length === 0) {
          parts.push(escapeText(decodeEntities(input.slice(pos))));
        }
        break;
      }

      if (lt > pos && dropStack.length === 0) {
        parts.push(escapeText(decodeEntities(input.slice(pos, lt))));
      }

      // Comments: strip completely.
      if (input.startsWith("<!--", lt)) {
        const endComment = input.indexOf("-->", lt + 4);
        pos = endComment === -1 ? len : endComment + 3;
        continue;
      }

      // Declarations / CDATA / processing instructions: strip completely.
      if (input.startsWith("<!", lt) || input.startsWith("<?", lt)) {
        const endDecl = input.indexOf(">", lt + 2);
        pos = endDecl === -1 ? len : endDecl + 1;
        continue;
      }

      // Find closing '>' outside quoted attribute values.
      let gt = -1;
      let quoteChar = "";
      for (let i = lt + 1; i < len; i += 1) {
        const ch = input[i];
        if (quoteChar) {
          if (ch === quoteChar) {
            quoteChar = "";
          }
        } else if (ch === '"' || ch === "'") {
          quoteChar = ch;
        } else if (ch === ">") {
          gt = i;
          break;
        }
      }
      if (gt === -1) {
        // Malformed unclosed tag; treat remainder as text only when not dropping.
        if (dropStack.length === 0) {
          parts.push(escapeText(input.slice(lt)));
        }
        break;
      }

      const rawTagBody = input.slice(lt + 1, gt).trim();
      pos = gt + 1;

      if (!rawTagBody) {
        continue;
      }

      // End tag.
      if (rawTagBody[0] === "/") {
        const endMatch = /^\/([a-zA-Z][a-zA-Z0-9:_-]*)/.exec(rawTagBody);
        if (!endMatch) {
          continue;
        }
        const tagLower = endMatch[1].toLowerCase();
        if (dropStack.length > 0) {
          if (tagLower === dropStack[dropStack.length - 1]) {
            dropStack.pop();
          } else if (dropStack.indexOf(tagLower) !== -1) {
            while (dropStack.length > 0) {
              const popped = dropStack.pop();
              if (popped === tagLower) {
                break;
              }
            }
          }
          continue;
        }
        if (!allowedTags.has(tagLower) || (mode === "html" && HTML_VOID_TAGS.has(tagLower))) {
          continue;
        }
        const emitTag = emitTagName(tagLower);
        if (openTags.indexOf(emitTag) !== -1) {
          while (openTags.length > 0) {
            const popped = openTags.pop();
            parts.push("</" + popped + ">");
            if (popped === emitTag) {
              break;
            }
          }
        }
        continue;
      }

      // Start or self-closing tag.
      const startMatch = /^([a-zA-Z][a-zA-Z0-9:_-]*)([\s\S]*)$/.exec(rawTagBody);
      if (!startMatch) {
        if (dropStack.length === 0) {
          parts.push(escapeText(input.slice(lt, gt + 1)));
        }
        continue;
      }

      const tagLower = startMatch[1].toLowerCase();
      let rest = startMatch[2];
      const selfClosing = /\/\s*$/.test(rest);
      if (selfClosing) {
        rest = rest.replace(/\/\s*$/, "");
      }

      if (dropStack.length > 0) {
        if (
          !selfClosing &&
          dropSubtreeTags.has(tagLower) &&
          !HTML_VOID_TAGS.has(tagLower) &&
          !HTML_DROP_VOID_TAGS.has(tagLower)
        ) {
          dropStack.push(tagLower);
        }
        continue;
      }

      if (dropSubtreeTags.has(tagLower)) {
        if (
          !selfClosing &&
          !HTML_VOID_TAGS.has(tagLower) &&
          !HTML_DROP_VOID_TAGS.has(tagLower)
        ) {
          dropStack.push(tagLower);
        }
        continue;
      }

      if (!allowedTags.has(tagLower)) {
        continue;
      }

      const attrs = parseAttributes(rest);
      const emitTag = emitTagName(tagLower);
      const attrStr = renderAttrs(tagLower, attrs);

      if (selfClosing) {
        if (mode === "svg") {
          parts.push("<" + emitTag + attrStr + "/>");
        } else {
          parts.push("<" + emitTag + attrStr + ">");
        }
      } else if (mode === "html" && HTML_VOID_TAGS.has(tagLower)) {
        parts.push("<" + emitTag + attrStr + ">");
      } else {
        parts.push("<" + emitTag + attrStr + ">");
        openTags.push(emitTag);
      }
    }

    while (openTags.length > 0) {
      parts.push("</" + openTags.pop() + ">");
    }

    return parts.join("");
  }

  function sanitizeHtml(rawHtml) {
    return sanitizeMarkup(rawHtml, "html");
  }

  function sanitizeSvg(rawSvg) {
    return sanitizeMarkup(rawSvg, "svg");
  }

  function sanitizeOutput(rawOutput) {
    if (!rawOutput || typeof rawOutput !== "object") {
      return null;
    }
    const outType = rawOutput.output_type;
    if (outType === "stream") {
      const text =
        typeof rawOutput.text === "string"
          ? rawOutput.text
          : Array.isArray(rawOutput.text)
            ? rawOutput.text.join("")
            : "";
      return {
        output_type: "stream",
        name: rawOutput.name === "stderr" ? "stderr" : "stdout",
        text: stripAnsi(text),
      };
    }
    if (outType === "error") {
      return {
        output_type: "error",
        ename: rawOutput.ename != null ? String(rawOutput.ename) : "Error",
        evalue: rawOutput.evalue != null ? stripAnsi(String(rawOutput.evalue)) : "",
        traceback: Array.isArray(rawOutput.traceback)
          ? rawOutput.traceback.map((line) => stripAnsi(String(line)))
          : [],
      };
    }
    if (outType === "execute_result" || outType === "display_data") {
      const rawData =
        rawOutput.data && typeof rawOutput.data === "object" ? rawOutput.data : {};
      const data = {};
      if (rawData["text/plain"] != null) {
        const plain = Array.isArray(rawData["text/plain"])
          ? rawData["text/plain"].join("")
          : String(rawData["text/plain"]);
        data["text/plain"] = stripAnsi(plain);
      }
      if (rawData["text/html"] != null) {
        const htmlStr = Array.isArray(rawData["text/html"])
          ? rawData["text/html"].join("")
          : String(rawData["text/html"]);
        data["text/html"] = sanitizeHtml(htmlStr);
      }
      if (rawData["image/svg+xml"] != null) {
        const svgStr = Array.isArray(rawData["image/svg+xml"])
          ? rawData["image/svg+xml"].join("")
          : String(rawData["image/svg+xml"]);
        data["image/svg+xml"] = sanitizeSvg(svgStr);
      }
      ["image/png", "image/jpeg", "image/webp"].forEach((mime) => {
        if (rawData[mime] != null) {
          const safeB64 = sanitizeBase64Image(rawData[mime]);
          if (safeB64 !== null) {
            data[mime] = safeB64;
          }
        }
      });
      const result = {
        output_type: outType,
        data,
        metadata: {},
      };
      if (outType === "execute_result") {
        result.execution_count =
          typeof rawOutput.execution_count === "number"
            ? rawOutput.execution_count
            : null;
      }
      return result;
    }
    return null;
  }

  return {
    stripAnsi,
    sanitizeUrl,
    sanitizeStyle,
    sanitizeBase64Image,
    sanitizeHtml,
    sanitizeSvg,
    sanitizeOutput,
  };
});
