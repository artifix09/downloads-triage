// D63: a file name is data. It is shown as text, its invisible and
// direction-changing characters are made visible, and it can never become
// markup, a link or a script.

import { render } from "@testing-library/react";
import { SafeName, SafeText, visible } from "../names";

test("a right-to-left override is shown as a mark, so the extension cannot hide", () => {
  const { container } = render(<SafeName name={"invoice‮fdp.exe"} />);
  expect(container.textContent).toBe("invoice⟨U+202E⟩fdp.exe");
  expect(container.textContent).not.toContain("‮");
});

test.each([
  ["zero-width space", "a​b", "a⟨U+200B⟩b"],
  ["left-to-right mark", "a‎b", "a⟨U+200E⟩b"],
  ["isolate", "a⁦b", "a⟨U+2066⟩b"],
  ["byte order mark", "﻿a", "⟨U+FEFF⟩a"],
  ["newline", "a\nb", "a⟨U+000A⟩b"],
  ["tab", "a\tb", "a⟨U+0009⟩b"],
  ["line separator", "a b", "a⟨U+2028⟩b"],
  ["delete", "a\u007fb", "a⟨U+007F⟩b"],
])("a %s is shown as a mark", (_, name, shown) => {
  const { container } = render(<SafeName name={name} />);
  expect(container.textContent).toBe(shown);
});

test("ordinary names, accents and other scripts are left alone", () => {
  for (const name of ["Résumé 2026.pdf", "شناختی کارڈ.jpg", "身分証.png", "a b.txt"]) {
    expect(visible(name)).toEqual([{ text: name }]);
  }
});

test("markup in a name stays text", () => {
  const { container } = render(
    <SafeName name={'<img src=x onerror="alert(1)"><a href="http://x">y</a>.pdf'} />,
  );
  expect(container.querySelector("img")).toBeNull();
  expect(container.querySelector("a")).toBeNull();
  expect(container.textContent).toContain("<img src=x");
});

test("each name is isolated from the text around it", () => {
  const { container } = render(<SafeName name={"אב.pdf"} />);
  const node = container.querySelector("bdi");
  expect(node).not.toBeNull();
  expect(node!.className).toContain("name");
});

test("a missing name says so", () => {
  const { container } = render(<SafeName name={null} />);
  expect(container.textContent).toBe("(no name)");
});

test("an explanation keeps its line breaks but marks every other control", () => {
  const { container } = render(<SafeText text={"line one\nline two‮"} />);
  expect(container.textContent).toBe("line one\nline two⟨U+202E⟩");
});
