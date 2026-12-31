"use strict";

const { describe, it } = require("node:test");
const assert = require("node:assert/strict");

const Sanitizer = require("../../src/polymd/web/static/js/notebook-sanitizer.js");

describe("notebook-sanitizer", () => {
  it("strips dangerous HTML subtrees, inline handlers, srcdoc, comments, and unsafe URLs", () => {
    const dirty = [
      "<div>",
      "<script>alert(1)</script>",
      "<style>body{background:url(javascript:alert(2))}</style>",
      '<iframe src="https://evil.example" srcdoc="<script>alert(3)</script>">fallback</iframe>',
      "<object data='evil.swf'><embed src='x'></object>",
      "<applet code='Evil.class'>bad</applet>",
      "<form action='https://evil.example'><input name='pw'><button>Go</button></form>",
      "<meta http-equiv='refresh' content='0;url=https://evil.example'>",
      "<base href='https://evil.example/'>",
      "<link rel='stylesheet' href='https://evil.example/x.css'>",
      "<!-- hidden comment -->",
      '<p onclick="alert(4)" style="color: green; background: url(https://evil.example)">Safe <strong>table</strong></p>',
      '<a href="javascript:alert(5)">Bad link</a>',
      '<a href="java\nscript:alert(6)">Obfuscated link</a>',
      '<a href="https://example.org/docs">Good link</a>',
      '<img src="data:text/html;base64,PHNjcmlwdD4=" alt="bad">',
      '<img src="data:image/png;base64,iVBORw0KGgo=" alt="good">',
      "</div>",
    ].join("");

    const clean = Sanitizer.sanitizeHtml(dirty);
    assert.ok(!clean.includes("<script"));
    assert.ok(!clean.includes("alert("));
    assert.ok(!clean.includes("<style"));
    assert.ok(!clean.includes("<iframe"));
    assert.ok(!clean.includes("srcdoc"));
    assert.ok(!clean.includes("<object"));
    assert.ok(!clean.includes("<embed"));
    assert.ok(!clean.includes("<applet"));
    assert.ok(!clean.includes("<form"));
    assert.ok(!clean.includes("<input"));
    assert.ok(!clean.includes("<button"));
    assert.ok(!clean.includes("<meta"));
    assert.ok(!clean.includes("<base"));
    assert.ok(!clean.includes("<link"));
    assert.ok(!clean.includes("<!--"));
    assert.ok(!clean.includes("onclick"));
    assert.ok(!clean.includes("javascript:"));
    assert.ok(!clean.includes("url("));
    assert.ok(!clean.includes("data:text/html"));
    assert.ok(clean.includes("Safe <strong>table</strong>"));
    assert.ok(clean.includes('style="color: green"'));
    assert.ok(clean.includes('href="https://example.org/docs"'));
    assert.ok(clean.includes('src="data:image/png;base64,iVBORw0KGgo="'));
    assert.ok(clean.includes("<a>Bad link</a>"));
  });

  it("preserves safe pandas-style HTML tables and escapes attribute quotes", () => {
    const table =
      '<table class="dataframe"><thead><tr><th>x</th><th>y</th></tr></thead><tbody><tr><td>1</td><td>2</td></tr></tbody></table>';
    const clean = Sanitizer.sanitizeHtml(table);
    assert.equal(clean, table);
  });

  it("sanitizes SVG while preserving camelCase tags/attributes and dropping active vectors", () => {
    const dirtySvg = [
      '<svg viewBox="0 0 100 100" onload="alert(1)" href="javascript:alert(2)">',
      "<script>alert(3)</script>",
      "<style>.a{fill:red}</style>",
      '<foreignObject><div onclick="alert(4)">bad</div></foreignObject>',
      '<animate attributeName="x" from="0" to="10"/>',
      '<defs><linearGradient id="g1" gradientUnits="userSpaceOnUse"><stop offset="0%"/></linearGradient></defs>',
      '<clipPath id="c1"><rect width="10" height="10"/></clipPath>',
      '<a href="javascript:alert(5)"><circle cx="50" cy="50" r="20"/></a>',
      '<rect x="1" y="2" width="10" height="10" onclick="evil()"/>',
      "</svg>",
    ].join("");

    const clean = Sanitizer.sanitizeSvg(dirtySvg);
    assert.ok(!clean.includes("<script"));
    assert.ok(!clean.includes("<style"));
    assert.ok(!clean.includes("foreignObject"));
    assert.ok(!clean.includes("<animate"));
    assert.ok(!clean.includes("onload"));
    assert.ok(!clean.includes("onclick"));
    assert.ok(!clean.includes("javascript:"));
    assert.ok(clean.includes('viewBox="0 0 100 100"'));
    assert.ok(clean.includes("<linearGradient"));
    assert.ok(clean.includes('gradientUnits="userSpaceOnUse"'));
    assert.ok(clean.includes("<clipPath"));
    assert.ok(clean.includes('<circle cx="50" cy="50" r="20"/>'));
    assert.ok(clean.includes('<rect x="1" y="2" width="10" height="10"/>'));
  });

  it("restricts SVG <use> to local #id refs, blocks external images, and drops void tags inside SVG", () => {
    const dirtySvg = [
      '<svg viewBox="0 0 100 100">',
      '<defs><circle id="dot_1" cx="5" cy="5" r="2"/></defs>',
      '<use href="#dot_1"/>',
      '<use xlink:href="#dot_1"/>',
      '<use href="https://evil.example/sprite.svg#x"/>',
      '<use xlink:href="sprite.svg#x"/>',
      '<use href="//evil.example/x#y"/>',
      '<use href="#bad/slash"/>',
      '<image href="assets/local.png" width="10" height="10"/>',
      '<image xlink:href="data:image/webp;base64,UklGRg==" width="10" height="10"/>',
      '<image href="https://evil.example/tracker.png" width="10" height="10"/>',
      '<image href="http://evil.example/tracker.png" width="10" height="10"/>',
      '<image href="//evil.example/tracker.png" width="10" height="10"/>',
      '<image href="data:image/gif;base64,R0lGODlhAQABAAAAACw=" width="10" height="10"/>',
      '<meta charset="utf-8">',
      '<link href="https://evil.example/x.css">',
      '<embed src="evil.swf">',
      '<rect x="1" y="2" width="10" height="10"/>',
      "</svg>",
    ].join("");
    const cleanSvg = Sanitizer.sanitizeSvg(dirtySvg);
    assert.ok(cleanSvg.includes('href="#dot_1"'));
    assert.ok(cleanSvg.includes('xlink:href="#dot_1"'));
    assert.ok(!cleanSvg.includes("sprite.svg"));
    assert.ok(!cleanSvg.includes("#bad/slash"));
    assert.ok(cleanSvg.includes('href="assets/local.png"'));
    assert.ok(cleanSvg.includes('xlink:href="data:image/webp;base64,UklGRg=="'));
    assert.ok(!cleanSvg.includes("tracker.png"));
    assert.ok(!cleanSvg.includes("data:image/gif"));
    assert.ok(!cleanSvg.toLowerCase().includes("<meta"));
    assert.ok(!cleanSvg.toLowerCase().includes("<link"));
    assert.ok(!cleanSvg.toLowerCase().includes("<embed"));
    assert.ok(cleanSvg.includes('<rect x="1" y="2" width="10" height="10"/>'));

    const dirtyHtml = [
      '<img src="assets/fig.png" alt="local">',
      '<img src="data:image/jpeg;base64,iVBORw0KGgo=" alt="b64">',
      '<img src="https://evil.example/tracker.png" alt="ext">',
      '<img src="http://evil.example/tracker2.png" alt="ext2">',
      '<img src="//evil.example/tracker3.png" alt="proto-rel">',
      '<img src="data:image/gif;base64,R0lGODlhAQABAAAAACw=" alt="gif">',
      '<a href="https://example.org/docs">ok</a>',
    ].join("");
    const cleanHtml = Sanitizer.sanitizeHtml(dirtyHtml);
    assert.ok(cleanHtml.includes('src="assets/fig.png"'));
    assert.ok(cleanHtml.includes('src="data:image/jpeg;base64,iVBORw0KGgo="'));
    assert.ok(!cleanHtml.includes("tracker.png"));
    assert.ok(!cleanHtml.includes("tracker2.png"));
    assert.ok(!cleanHtml.includes("tracker3.png"));
    assert.ok(!cleanHtml.includes("data:image/gif"));
    assert.ok(cleanHtml.includes('href="https://example.org/docs"'));
  });

  it("handles nested dropped subtrees and unclosed tags safely", () => {
    const dirty = "<script><script>x</script>alert(1)</script><p>ok";
    const clean = Sanitizer.sanitizeHtml(dirty);
    assert.ok(!clean.includes("alert(1)"));
    assert.equal(clean, "<p>ok</p>");
  });

  it("sanitizes full nbformat output objects and strips ANSI escapes", () => {
    const streamOut = Sanitizer.sanitizeOutput({
      output_type: "stream",
      name: "stderr",
      text: "\x1b[31mboom\x1b[0m\n",
    });
    assert.deepEqual(streamOut, {
      output_type: "stream",
      name: "stderr",
      text: "boom\n",
    });

    const richOut = Sanitizer.sanitizeOutput({
      output_type: "display_data",
      data: {
        "text/plain": "\x1b[32mok\x1b[0m",
        "text/html": "<p><script>bad()</script>hi</p>",
        "image/svg+xml": '<svg viewBox="0 0 4 4" onmouseover="bad()"><rect width="4" height="4"/></svg>',
        "image/png": "not-valid-base64!!!",
        "image/jpeg": "iVBORw0KGgo=\n",
      },
    });
    assert.equal(richOut.data["text/plain"], "ok");
    assert.equal(richOut.data["text/html"], "<p>hi</p>");
    assert.equal(
      richOut.data["image/svg+xml"],
      '<svg viewBox="0 0 4 4"><rect width="4" height="4"/></svg>'
    );
    assert.equal("image/png" in richOut.data, false);
    assert.equal(richOut.data["image/jpeg"], "iVBORw0KGgo=");
  });
});
