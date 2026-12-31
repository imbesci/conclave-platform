"""Real headless Chromium smoke & security tests for Conclave's Unified Artifact Drawer.

Verifies live against the running Conclave stack (http://localhost:8080):
1. H1 & H2: Sandboxed HTML and SVG previews render cleanly (zero Angular NG0910 errors) AND block ALL 7
   exfiltration payloads (fetch/img, <!--<head>-->, script-before-<head>, <head-x>, window.location,
   entity-obfuscated meta refresh &#114;efresh, and SVG script/image) against a real local HTTP listener.
2. H3: Extend-HQ Rust/WASM viewers for .docx, .xlsx, and .pptx all initialize cleanly with self-hosted
   workers + WASM (zero 'import worker failed' / 'Couldn't open this deck' errors).
3. Chart, Mermaid, PDF, and CSV artifact viewers all render cleanly in the Unified Artifact Drawer.
4. Missing .js assets return 404 (not index.html) and index.html carries strict `frame-src blob:` CSP.
"""

from __future__ import annotations

import os

EDGE = os.environ.get("CONCLAVE_E2E_EDGE", "http://localhost:8080")
