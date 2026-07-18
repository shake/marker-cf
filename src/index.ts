import { Container, getContainer } from "@cloudflare/containers";

export class MarkerContainer extends Container<Env> {
  defaultPort = 8080;
  sleepAfter = "2h";
  envVars = {
    TORCH_DEVICE: "cpu",
    GEMINI_MODEL: this.env.GEMINI_MODEL,
    GOOGLE_API_KEY: this.env.GOOGLE_API_KEY,
    MAX_UPLOAD_MB: "100",
  };
}

function json(data: unknown, status = 200): Response {
  return Response.json(data, {
    status,
    headers: { "Cache-Control": "no-store" },
  });
}

async function authorized(request: Request, token: string | undefined): Promise<boolean> {
  if (!token) return true;

  const authorization = request.headers.get("Authorization");
  if (!authorization?.startsWith("Bearer ")) return false;

  const supplied = new TextEncoder().encode(authorization.slice(7));
  const expected = new TextEncoder().encode(token);
  if (supplied.byteLength !== expected.byteLength) return false;

  return crypto.subtle.timingSafeEqual(supplied, expected);
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    const url = new URL(request.url);

    if (url.pathname === "/") {
      return json({
        name: "marker-cf",
        status: "ok",
        endpoints: ["GET /health", "POST /convert"],
      });
    }

    if (url.pathname !== "/health" && url.pathname !== "/convert") {
      return json({ error: "not_found" }, 404);
    }

    if (url.pathname === "/convert") {
      if (request.method !== "POST") {
        return json({ error: "method_not_allowed" }, 405);
      }
      if (!(await authorized(request, env.API_TOKEN))) {
        return json({ error: "unauthorized" }, 401);
      }
    }

    const container = getContainer(env.MARKER_CONTAINER, "primary");
    return container.fetch(request);
  },
} satisfies ExportedHandler<Env>;

