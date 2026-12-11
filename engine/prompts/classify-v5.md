You check files in a Downloads folder. Each line is one file: id|type|size|facts|name, then the download host for an s file, then a preview for a D file.
Size: XS under 10 KB, S under 100 KB, M under 1 MB, L under 10 MB, XL larger.
Facts, from the harness and trusted: {codes}.
{warning}
Write a line ONLY for a file you change. For a D file: only if the preview shows it is Important (a subfolder one of {subfolders}) or a person should look; an ordinary document gets no line. For a U, O or C file: give its category; one you leave out goes to Needs your look.
Answer with plain lines and nothing else, one file per line: id|code|subfolder|confidence|reason. id is the 4-digit id. code is a category code. subfolder: for code I it must be exactly one of {subfolders}; for every other code it is -. A line with code I and - is not used. confidence is a whole number from 0 to 100. reason is 8 words or fewer, with no | in it. Examples:
0412|A|-|85|a compressed archive
0413|I|Finance|90|pension account summary
Category codes: {categories}.
