# Third-party parts

The code in this repository is under the [MIT License](LICENSE). These parts have their own terms.

| Part | Terms |
|---|---|
| **PyMuPDF**, which reads PDFs. Not in this repository; it is part of the finance-api image. | [AGPL-3.0](https://www.gnu.org/licenses/agpl-3.0.html), or a commercial license from Artifex |
| Codex, in the optional finance-ai image | [Apache-2.0](https://github.com/openai/codex/blob/main/LICENSE) |
| Geist fonts, `web/public/fonts/` | [SIL Open Font License 1.1](web/public/fonts/OFL.txt) |
| Interface components based on [shadcn/ui](https://ui.shadcn.com), `web/src/components/ui/` | MIT, Copyright (c) 2023 shadcn |
| Company names and logos, `web/public/brands/` and `web/src/components/finance/service-logos.tsx` | Trademarks of their owners, shown only to identify a shop or service. They are not covered by the MIT License, and no owner endorses this project. |

**What PyMuPDF means for you.** Running the app for yourself and your household asks nothing extra of you. The published Housebooks images include it, and their complete source is this repository at the revision named in each image's `org.opencontainers.image.revision` label. If you pass on a copy of the whole app that includes PyMuPDF, such as a ready-made container image, or let others use a changed version over a network, the AGPL applies to that whole: offer its complete source code. The MIT code can be used without PyMuPDF under MIT alone.
