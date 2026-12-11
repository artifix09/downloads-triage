// D63: file names, and any text that may hold one, are data. They are shown
// only as React text (never markup), each control, format, bidirectional or
// zero-width character is shown as a visible mark, and a name is isolated from
// the text around it, so `invoice<U+202E>fdp.exe` cannot pass for a PDF.

import { t } from "./strings";

// Cc: controls (C0, DEL, C1). Cf: format characters, which include every
// bidirectional control, the zero-width characters and the byte order mark.
// Zl, Zp: line and paragraph separators.
const INVISIBLE = /[\p{Cc}\p{Cf}\p{Zl}\p{Zp}]/u;

export type Part = { text: string } | { mark: string };

function mark(ch: string): string {
  return `⟨U+${ch.codePointAt(0)!.toString(16).toUpperCase().padStart(4, "0")}⟩`;
}

export function visible(text: string, keepNewlines = false): Part[] {
  const parts: Part[] = [];
  let run = "";
  for (const ch of text) {
    if (INVISIBLE.test(ch) && !(keepNewlines && ch === "\n")) {
      if (run) parts.push({ text: run });
      run = "";
      parts.push({ mark: mark(ch) });
    } else {
      run += ch;
    }
  }
  if (run) parts.push({ text: run });
  return parts;
}

function Parts({ parts }: { parts: Part[] }) {
  return (
    <>
      {parts.map((part, i) =>
        "mark" in part ? (
          <span key={i} className="mark" title="an invisible character in the name">
            {part.mark}
          </span>
        ) : (
          <span key={i}>{part.text}</span>
        ),
      )}
    </>
  );
}

export function SafeName({ name }: { name: string | null | undefined }) {
  if (name == null || name === "") {
    return <bdi className="name missing">{t.untitled}</bdi>;
  }
  return (
    <bdi className="name" dir="ltr">
      <Parts parts={visible(name)} />
    </bdi>
  );
}

export function SafeText({ text }: { text: string | null | undefined }) {
  return (
    <span className="safe-text">
      <Parts parts={visible(text ?? "", true)} />
    </span>
  );
}
