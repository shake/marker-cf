# marker-cf

High-quality PDF-to-Markdown/HTML conversion using Marker on Cloudflare Containers (CPU).

## Architecture

- Cloudflare Worker routes requests and optionally checks a bearer token.
- A single `standard-4` Container runs Marker with 4 vCPU, 12 GiB RAM, and 20 GB ephemeral disk.
- Marker models are downloaded at image-build time and reused while the Container is warm.
- Conversions run one at a time and return a ZIP containing the document, extracted images, and metadata.

## API

Health check:

```bash
curl https://marker-cf.<workers-subdomain>.workers.dev/health
```

Convert a PDF:

```bash
curl -fS https://marker-cf.<workers-subdomain>.workers.dev/convert \
  -H "Authorization: Bearer $MARKER_API_TOKEN" \
  -F "file=@book.pdf" \
  -F "output_format=markdown" \
  -F "force_ocr=false" \
  -F "redo_inline_math=true" \
  -F "use_llm=true" \
  -o result.zip
```

`force_ocr` should be enabled for scanned or broken-text PDFs, not for every document.

## Local development

Requirements:

- Node.js 20+
- Docker or Colima

```bash
npm install
cp .dev.vars.example .dev.vars
npm run types
npm run dev
```

## Deployment

Cloudflare Containers require the Workers Paid plan and a local Docker-compatible daemon during deployment.

Set secrets interactively:

```bash
npx wrangler secret put GOOGLE_API_KEY
npx wrangler secret put API_TOKEN
```

Then deploy:

```bash
npm run check
npm run deploy
```

The upstream converter is pinned to `marker-pdf==1.10.2`. Marker is GPL-3.0-or-later and its model weights have separate commercial-use terms; review both before offering a commercial public service.

