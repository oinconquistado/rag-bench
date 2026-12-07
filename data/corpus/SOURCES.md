# Corpus sources

The loader skips this file. Every corpus file is listed here with its origin and licence.

public: true

| File | Document | Source | Collected (UTC) | Licence |
|---|---|---|---|---|
| `cdc.txt` | Lei nº 8.078/1990 — Código de Defesa do Consumidor (texto compilado) | https://www.planalto.gov.br/ccivil_03/leis/l8078compilado.htm | 2026-12-07 | Not protected by copyright: Lei 9.610/98, art. 8º, IV (texts of laws) |

## How `cdc.txt` was produced

1. Downloaded the compiled page above (windows-1252 HTML, sha256 `b5df09b865ab361297ae9aa69708658d1b57155f5011fe4de348ef0f6ad80769`).
2. Decoded to UTF-8 (NFC), dropped markup, `&nbsp;` became spaces, whitespace inside a paragraph collapsed to one space, one blank line between paragraphs.
3. Kept the text from the title (`LEI Nº 8.078, DE 11 DE SETEMBRO DE 1990.`) and the summary (`Dispõe sobre...`) to the end, dropping the page's navigation links (Vigência, Regulamento, Vide…) between them.
4. Kept the compiled-text annotations, such as `(Redação dada pela Lei nº …)`, `(Incluído pela Lei nº …)` and `(Vetado)`, as published.
