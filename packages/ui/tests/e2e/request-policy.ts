import { expect, test } from "@playwright/test";
import { fakeApi, globalConfiguration, pid } from "../../sandbox/fixtures";

type Document = Record<string, unknown>;
const object = (value: unknown): Document =>
  value && typeof value === "object" ? (value as Document) : {};

const requestPolicy = {
  streaming: { enabled: false, fallback_to_non_stream: true },
  timeouts: {
    connect_seconds: 20,
    first_byte_seconds: 300,
    first_token_seconds: 300,
    stream_idle_seconds: 180,
    total_request_seconds: 600,
    task_seconds: 3600,
  },
  concurrency: {
    translation_tasks: 4,
    review_tasks: 2,
    autofix_tasks: 1,
    project_requests: 4,
    global_requests: 8,
    provider_requests: 4,
    model_requests: null,
  },
  retry: {
    max_retries: 4,
    backoff_enabled: true,
    initial_backoff_seconds: 1,
    backoff_multiplier: 2,
    max_backoff_seconds: 30,
    jitter: true,
    respect_retry_after: true,
    retry_connection_errors: true,
    retry_timeout_errors: true,
    retry_rate_limits: true,
    retry_server_errors: true,
    retry_empty_responses: true,
  },
};

export function registerTests() {
  test("global request policy basic and advanced controls save, validate and reload", async ({ page }) => {
    await fakeApi(page);
    const initial = {
      ...globalConfiguration,
      effective: {
        ...globalConfiguration.effective,
        llm: {
          ...object(globalConfiguration.effective.llm),
          request_policy: requestPolicy,
          providers: {
            ...object(object(globalConfiguration.effective.llm).providers),
            deepseek: { kind: "deepseek", timeout: 45 },
          },
        },
      },
    };
    let saved: Record<string, unknown> = structuredClone(initial);
    const writes: Document[] = [];
    await page.route("**/api/settings", async route => {
      if (route.request().method() === "PUT") {
        const input = route.request().postDataJSON() as { yaml: string };
        const parsed = JSON.parse(input.yaml) as Document;
        writes.push(parsed);
        saved = {
          ...saved,
          yaml: input.yaml,
          effective: parsed,
          revision: Number(saved.revision) + 1,
        };
      }
      await route.fulfill({ json: saved });
    });

    await page.goto("/settings/advanced");
    const policyCard = page.getByRole("group", { name: "Global provider request policy" });
    await expect(policyCard).toBeVisible();
    await expect(policyCard.getByRole("button", { name: "Show advanced settings" })).toHaveAttribute(
      "aria-expanded",
      "false",
    );
    await expect(policyCard.getByLabel("Connection timeout")).toHaveCount(0);

    const stream = policyCard.getByRole("switch", { name: "Use streaming responses", exact: true });
    await expect(stream).not.toBeChecked();
    await stream.check();
    await expect.poll(() => writes.length).toBe(1);
    expect(object(object(object(writes[0].llm).request_policy).streaming).enabled).toBe(true);

    const total = policyCard.getByLabel("Total request timeout", { exact: true });
    await total.fill("900");
    await total.blur();
    await expect.poll(() => writes.length).toBe(2);
    expect(object(object(object(writes[1].llm).request_policy).timeouts).total_request_seconds).toBe(900);

    const translation = policyCard.getByLabel("Translation task concurrency", { exact: true });
    await translation.fill("6");
    await translation.blur();
    await expect.poll(() => writes.length).toBe(3);

    const review = policyCard.getByLabel("Review task concurrency", { exact: true });
    await review.fill("3");
    await review.blur();
    await expect.poll(() => writes.length).toBe(4);

    const retries = policyCard.getByLabel("Maximum automatic retries", { exact: true });
    await retries.fill("2");
    await retries.press("Enter");
    await expect.poll(() => writes.length).toBe(5);

    const backoff = policyCard.getByRole("switch", { name: "Enable automatic backoff", exact: true });
    await backoff.uncheck();
    const fallback = policyCard.getByRole("switch", {
      name: "Fall back when streaming is unsupported",
      exact: true,
    });
    await fallback.uncheck();
    await expect.poll(() => writes.length).toBe(7);
    const retry = object(object(object(writes[6].llm).request_policy).retry);
    expect(retry.backoff_enabled).toBe(false);
    expect(object(object(object(writes[6].llm).request_policy).streaming).fallback_to_non_stream).toBe(false);

    // Out-of-range local input reports an error and does not send another write.
    await total.fill("99999");
    await total.blur();
    await expect(policyCard.getByRole("alert")).toContainText("between 1 and 7200");
    await expect.poll(() => writes.length).toBe(7);
    await total.fill("720");
    await total.blur();
    await expect.poll(() => writes.length).toBe(8);

    await policyCard.getByRole("button", { name: "Show advanced settings" }).click();
    await expect(policyCard.getByRole("button", { name: "Hide advanced settings" })).toHaveAttribute(
      "aria-expanded",
      "true",
    );
    const connect = policyCard.getByLabel("Connection timeout", { exact: true });
    await expect(connect).toBeVisible();
    await connect.fill("15");
    await connect.blur();
    await expect.poll(() => writes.length).toBe(9);
    expect(object(object(object(writes[8].llm).request_policy).timeouts).connect_seconds).toBe(15);
    await policyCard.getByLabel("First-token timeout", { exact: true }).fill("240");
    await policyCard.getByLabel("First-token timeout", { exact: true }).blur();
    await expect.poll(() => writes.length).toBe(10);
    await policyCard.getByLabel("Stream idle timeout", { exact: true }).fill("90");
    await policyCard.getByLabel("Stream idle timeout", { exact: true }).blur();
    await expect.poll(() => writes.length).toBe(11);
    await policyCard.getByLabel("Requests per model", { exact: true }).fill("2");
    await policyCard.getByLabel("Requests per model", { exact: true }).blur();
    await expect.poll(() => writes.length).toBe(12);
    expect(
      object(object(object(writes[11].llm).request_policy).concurrency).model_requests,
    ).toBe(2);
    await expect(policyCard.getByText(/These connections override the global policy: deepseek/)).toBeVisible();

    // Reload proves the effective policy is persisted, not just local component state.
    await page.reload();
    const reloaded = page.getByRole("group", { name: "Global provider request policy" });
    await expect(reloaded.getByRole("switch", { name: "Use streaming responses", exact: true })).toBeChecked();
    await expect(reloaded.getByLabel("Total request timeout", { exact: true })).toHaveValue("720");
    await expect(reloaded.getByLabel("Translation task concurrency", { exact: true })).toHaveValue("6");
    await expect(reloaded.getByRole("switch", { name: "Enable automatic backoff", exact: true })).not.toBeChecked();
    await reloaded.getByRole("button", { name: "Show advanced settings" }).click();
    await expect(reloaded.getByLabel("First-token timeout", { exact: true })).toHaveValue("240");
    await expect(reloaded.getByLabel("Stream idle timeout", { exact: true })).toHaveValue("90");
    await expect(reloaded.getByLabel("Requests per model", { exact: true })).toHaveValue("2");
  });

  test("event log shows safe provider request trace summaries", async ({ page }) => {
    const events = [
      {
        id: 2,
        type: "llm_request_trace",
        created_at: "2026-12-26T12:00:00Z",
        payload: {
          operation: "translation.body",
          outcome: "success",
          total_ms: 123.4,
          total_tokens: 15,
          first_token_ms: 40,
          error_class: null,
          connection: "local",
          model: "demo",
        },
      },
      {
        id: 1,
        type: "llm_stream_fallback",
        created_at: "2026-12-26T11:59:00Z",
        payload: { provider: "openai-compatible", reason: "stream_not_supported" },
      },
    ];
    await fakeApi(page, {
      [`/projects/${pid}/events`]: events,
      [`/projects/${pid}/events?`]: events,
    });
    await page.goto(`/projects/${pid}/events`);
    await expect(page.getByText("Provider request", { exact: true }).first()).toBeVisible();
    await expect(page.getByText("translation.body · success · 123.4 ms · 15 tokens")).toBeVisible();
    await expect(page.getByText("Stream fallback", { exact: true })).toBeVisible();
    await expect(page.getByText("openai-compatible rejected or ignored streaming; retried without streaming")).toBeVisible();
  });
}
