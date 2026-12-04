import { describe, expect, test, vi } from "vitest";
import { ApiError, buildUrl, createClient, normaliseBase } from "./api";
import { racesWithAWetRace, stateAtLap20 } from "./fixtures";

type Call = { url: string; init?: RequestInit };

function fakeFetch(status: number, body: unknown, calls: Call[] = []) {
  return vi.fn(async (url: string | URL | Request, init?: RequestInit) => {
    calls.push({ url: String(url), init });
    return new Response(typeof body === "string" ? body : JSON.stringify(body), {
      status,
      headers: { "Content-Type": "application/json" },
    });
  }) as unknown as typeof fetch;
}

describe("urls", () => {
  test("base url without a trailing slash, params encoded", () => {
    expect(normaliseBase("http://localhost:8000/")).toBe("http://localhost:8000");
    expect(buildUrl("http://localhost:8000/", "/api/race/state", { race_id: "2024_monza", cut_lap: 38 })).toBe(
      "http://localhost:8000/api/race/state?race_id=2024_monza&cut_lap=38",
    );
    expect(buildUrl("http://x", "/api/races")).toBe("http://x/api/races");
    expect(buildUrl("http://x", "/api/race/state", { race_id: "a b&c", cut_lap: 0 })).toBe(
      "http://x/api/race/state?race_id=a+b%26c&cut_lap=0",
    );
  });
});

describe("requests", () => {
  test("getRaces is a GET of /api/races and returns the entries and the latency", async () => {
    const calls: Call[] = [];
    const client = createClient("http://api", fakeFetch(200, racesWithAWetRace, calls));
    const r = await client.getRaces();
    expect(calls[0].url).toBe("http://api/api/races");
    expect(calls[0].init?.method ?? "GET").toBe("GET");
    expect(r.data).toHaveLength(racesWithAWetRace.length);
    expect(r.ms).toBeGreaterThanOrEqual(0);
    expect(r.endpoint).toBe("/api/races");
    expect(r.raw).toEqual(racesWithAWetRace);
  });

  test("getRaceState sends race_id and cut_lap as the query", async () => {
    const calls: Call[] = [];
    const client = createClient("http://api", fakeFetch(200, stateAtLap20, calls));
    const r = await client.getRaceState("2024_monza", 20);
    expect(calls[0].url).toBe("http://api/api/race/state?race_id=2024_monza&cut_lap=20");
    expect(r.data.cut_lap).toBe(20);
  });

  test("decisionAudit POSTs the body as JSON with the view lap", async () => {
    const calls: Call[] = [];
    const client = createClient("http://api", fakeFetch(200, { status: "ok" }, calls));
    await client.decisionAudit({ race_id: "2024_monza", driver: "NOR", decision_lap: 20, view_lap: 38 });
    expect(calls[0].url).toBe("http://api/api/decision-audit");
    expect(calls[0].init?.method).toBe("POST");
    expect((calls[0].init?.headers as Record<string, string>)["Content-Type"]).toBe("application/json");
    expect(JSON.parse(String(calls[0].init?.body))).toEqual({
      race_id: "2024_monza",
      driver: "NOR",
      decision_lap: 20,
      view_lap: 38,
    });
  });

  test("whatIf, compare and ask hit their own endpoints", async () => {
    const calls: Call[] = [];
    const client = createClient("http://api", fakeFetch(200, {}, calls));
    await client.whatIf({ race_id: "r", driver: "NOR", cut_lap: 20, alt_pit_lap: 25, alt_compound: "HARD", n_runs: 200 });
    await client.compare({ race_id: "r", selections: [{ driver: "NOR", lap: 5 }, { driver: "VER", lap: 6 }] });
    await client.ask({ race_id: "r", cut_lap: 20, question: "why?", driver: "NOR" });
    expect(calls.map((c) => c.url)).toEqual(["http://api/api/what-if", "http://api/api/race/compare", "http://api/api/ask"]);
    expect(JSON.parse(String(calls[2].init?.body))).toEqual({ race_id: "r", cut_lap: 20, question: "why?", driver: "NOR" });
  });

  test("an unavailable result (HTTP 200) is data, not an error", async () => {
    const body = { status: "unavailable", code: "UNAVAILABLE", reason: "The agent is not available yet.", hint: "later" };
    const client = createClient("http://api", fakeFetch(200, body));
    const r = await client.ask({ race_id: "r", cut_lap: 1, question: "q" });
    expect(r.data.status).toBe("unavailable");
    expect(r.data.reason).toBe("The agent is not available yet.");
  });
});

describe("errors", () => {
  test("a structured error body becomes an ApiError with code, message and hint", async () => {
    const body = { code: "UNSUPPORTED_RACE_CONDITION", message: "A wet race.", hint: "Choose a dry race." };
    const client = createClient("http://api", fakeFetch(422, body));
    const err = await client.getRaceState("2024_wet", 3).catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.code).toBe("UNSUPPORTED_RACE_CONDITION");
    expect(err.message).toBe("A wet race.");
    expect(err.hint).toBe("Choose a dry race.");
    expect(err.status).toBe(422);
  });

  test("503 UNAVAILABLE keeps its structure", async () => {
    const client = createClient("http://api", fakeFetch(503, { code: "UNAVAILABLE", message: "m", hint: "h" }));
    const err = (await client.getRaces().catch((e) => e)) as ApiError;
    expect(err.code).toBe("UNAVAILABLE");
    expect(err.status).toBe(503);
  });

  test("a body that is not the structured error still gives a visible error", async () => {
    const client = createClient("http://api", fakeFetch(502, "<html>bad gateway</html>"));
    const err = (await client.getRaces().catch((e) => e)) as ApiError;
    expect(err).toBeInstanceOf(ApiError);
    expect(err.code).toBe("HTTP_502");
    expect(err.message.length).toBeGreaterThan(0);
    expect(err.hint.length).toBeGreaterThan(0);
  });

  test("an unreachable API says so and tells how to start it", async () => {
    const down = vi.fn(async () => {
      throw new TypeError("Failed to fetch");
    }) as unknown as typeof fetch;
    const err = (await createClient("http://api", down).getRaces().catch((e) => e)) as ApiError;
    expect(err.code).toBe("NETWORK");
    expect(err.message).toContain("http://api");
    expect(err.hint).toContain("uvicorn");
  });
});
