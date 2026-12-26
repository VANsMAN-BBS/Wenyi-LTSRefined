import { useEffect, useId, useState } from "react";
import { Button } from "../../components/ui/button";
import { FieldError, Input, Switch } from "../../components/ui/form";
import { cardSurface } from "../../components/ui/card";
import { useI18n } from "../../i18n";
import { cn } from "../../lib/utils";
import { SettingsRow, SETTINGS_CONTROL_CLASSNAME } from "./SettingsRow";

type Document = Record<string, unknown>;
type Policy = {
  streaming: { enabled: boolean; fallback_to_non_stream: boolean };
  timeouts: {
    connect_seconds: number;
    first_byte_seconds: number;
    first_token_seconds: number;
    stream_idle_seconds: number;
    total_request_seconds: number;
    task_seconds: number;
  };
  concurrency: {
    translation_tasks: number;
    review_tasks: number;
    autofix_tasks: number;
    project_requests: number;
    global_requests: number;
    provider_requests: number;
    model_requests: number | null;
  };
  retry: {
    max_retries: number;
    backoff_enabled: boolean;
    initial_backoff_seconds: number;
    backoff_multiplier: number;
    max_backoff_seconds: number;
    jitter: boolean;
    respect_retry_after: boolean;
    retry_connection_errors: boolean;
    retry_timeout_errors: boolean;
    retry_rate_limits: boolean;
    retry_server_errors: boolean;
    retry_empty_responses: boolean;
  };
};

const DEFAULTS: Policy = {
  streaming: { enabled: false, fallback_to_non_stream: true },
  timeouts: {
    connect_seconds: 20,
    first_byte_seconds: 600,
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

const object = (value: unknown): Document => (value && typeof value === "object" ? value as Document : {});
const numberOr = (value: unknown, fallback: number) =>
  typeof value === "number" && Number.isFinite(value) ? value : fallback;
const boolOr = (value: unknown, fallback: boolean) => (typeof value === "boolean" ? value : fallback);

function mergePolicy(raw: unknown): Policy {
  const source = object(raw);
  const streaming = object(source.streaming);
  const timeouts = object(source.timeouts);
  const concurrency = object(source.concurrency);
  const retry = object(source.retry);
  return {
    streaming: {
      enabled: boolOr(streaming.enabled, DEFAULTS.streaming.enabled),
      fallback_to_non_stream: boolOr(
        streaming.fallback_to_non_stream,
        DEFAULTS.streaming.fallback_to_non_stream,
      ),
    },
    timeouts: {
      connect_seconds: numberOr(timeouts.connect_seconds, DEFAULTS.timeouts.connect_seconds),
      first_byte_seconds: numberOr(timeouts.first_byte_seconds, DEFAULTS.timeouts.first_byte_seconds),
      first_token_seconds: numberOr(
        timeouts.first_token_seconds,
        DEFAULTS.timeouts.first_token_seconds,
      ),
      stream_idle_seconds: numberOr(
        timeouts.stream_idle_seconds,
        DEFAULTS.timeouts.stream_idle_seconds,
      ),
      total_request_seconds: numberOr(
        timeouts.total_request_seconds,
        DEFAULTS.timeouts.total_request_seconds,
      ),
      task_seconds: numberOr(timeouts.task_seconds, DEFAULTS.timeouts.task_seconds),
    },
    concurrency: {
      translation_tasks: numberOr(
        concurrency.translation_tasks,
        DEFAULTS.concurrency.translation_tasks,
      ),
      review_tasks: numberOr(concurrency.review_tasks, DEFAULTS.concurrency.review_tasks),
      autofix_tasks: numberOr(concurrency.autofix_tasks, DEFAULTS.concurrency.autofix_tasks),
      project_requests: numberOr(
        concurrency.project_requests,
        DEFAULTS.concurrency.project_requests,
      ),
      global_requests: numberOr(concurrency.global_requests, DEFAULTS.concurrency.global_requests),
      provider_requests: numberOr(
        concurrency.provider_requests,
        DEFAULTS.concurrency.provider_requests,
      ),
      model_requests:
        concurrency.model_requests === null || concurrency.model_requests === undefined
          ? null
          : numberOr(concurrency.model_requests, DEFAULTS.concurrency.provider_requests),
    },
    retry: {
      max_retries: numberOr(retry.max_retries, DEFAULTS.retry.max_retries),
      backoff_enabled: boolOr(retry.backoff_enabled, DEFAULTS.retry.backoff_enabled),
      initial_backoff_seconds: numberOr(
        retry.initial_backoff_seconds,
        DEFAULTS.retry.initial_backoff_seconds,
      ),
      backoff_multiplier: numberOr(retry.backoff_multiplier, DEFAULTS.retry.backoff_multiplier),
      max_backoff_seconds: numberOr(retry.max_backoff_seconds, DEFAULTS.retry.max_backoff_seconds),
      jitter: boolOr(retry.jitter, DEFAULTS.retry.jitter),
      respect_retry_after: boolOr(retry.respect_retry_after, DEFAULTS.retry.respect_retry_after),
      retry_connection_errors: boolOr(
        retry.retry_connection_errors,
        DEFAULTS.retry.retry_connection_errors,
      ),
      retry_timeout_errors: boolOr(
        retry.retry_timeout_errors,
        DEFAULTS.retry.retry_timeout_errors,
      ),
      retry_rate_limits: boolOr(retry.retry_rate_limits, DEFAULTS.retry.retry_rate_limits),
      retry_server_errors: boolOr(retry.retry_server_errors, DEFAULTS.retry.retry_server_errors),
      retry_empty_responses: boolOr(
        retry.retry_empty_responses,
        DEFAULTS.retry.retry_empty_responses,
      ),
    },
  };
}

function NumberSetting({
  id,
  label,
  description,
  value,
  min,
  max,
  step = 1,
  unit,
  optional = false,
  disabled,
  onCommit,
}: {
  id: string;
  label: string;
  description: string;
  value: number | null;
  min: number;
  max: number;
  step?: number;
  unit?: string;
  optional?: boolean;
  disabled: boolean;
  onCommit: (value: number | null) => void;
}) {
  const { t } = useI18n();
  const [text, setText] = useState(value === null ? "" : String(value));
  const [error, setError] = useState<string>();
  useEffect(() => {
    setText(value === null ? "" : String(value));
    setError(undefined);
  }, [value]);
  const errorId = `${id}-error`;
  const helpId = `${id}-help`;
  const commit = () => {
    if (disabled) return;
    const trimmed = text.trim();
    if (optional && trimmed === "") {
      setError(undefined);
      if (value !== null) onCommit(null);
      return;
    }
    const parsed = Number(trimmed);
    if (!Number.isFinite(parsed) || parsed < min || parsed > max) {
      setError(t("settings.requestPolicy.invalidRange", { min: String(min), max: String(max) }));
      return;
    }
    setError(undefined);
    if (parsed !== value) onCommit(parsed);
  };
  return (
    <div className="border-t border-border px-4 py-3 first:border-t-0">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <div className="min-w-0 flex-1 space-y-1">
          <label htmlFor={id} className="text-sm font-medium">{label}</label>
          <p id={helpId} className="text-sm leading-6 text-muted-foreground">{description}</p>
        </div>
        <div className="flex w-full max-w-80 shrink-0 items-center justify-end gap-2 sm:w-80">
          <Input
            id={id}
            type="number"
            inputMode="decimal"
            min={min}
            max={max}
            step={step}
            value={text}
            disabled={disabled}
            placeholder={optional ? t("settings.requestPolicy.unlimited") : undefined}
            aria-invalid={error ? true : undefined}
            aria-describedby={error ? `${helpId} ${errorId}` : helpId}
            className={cn(SETTINGS_CONTROL_CLASSNAME, "w-32 text-right")}
            onChange={(event) => setText(event.target.value)}
            onBlur={commit}
            onKeyDown={(event) => {
              if (event.key === "Enter") {
                event.preventDefault();
                commit();
              }
            }}
          />
          {unit && <span className="w-8 text-sm text-muted-foreground">{unit}</span>}
        </div>
      </div>
      <FieldError id={errorId} message={error} />
    </div>
  );
}

function ToggleSetting({
  id,
  label,
  description,
  checked,
  disabled,
  onChange,
}: {
  id: string;
  label: string;
  description: string;
  checked: boolean;
  disabled: boolean;
  onChange: (checked: boolean) => void;
}) {
  return (
    <SettingsRow
      label={label}
      htmlFor={id}
      description={description}
      control={
        <Switch
          id={id}
          checked={checked}
          disabled={disabled}
          onCheckedChange={onChange}
        />
      }
    />
  );
}

export function RequestPolicySettings({
  policy,
  providers = {},
  disabled,
  onChange,
}: {
  policy: unknown;
  providers?: Document;
  disabled: boolean;
  onChange: (next: Document) => void;
}) {
  const { t } = useI18n();
  const heading = useId();
  const [showAdvanced, setShowAdvanced] = useState(false);
  const current = mergePolicy(policy);

  const update = (section: keyof Policy, key: string, value: unknown) => {
    const next = {
      ...current,
      [section]: { ...object(current[section]), [key]: value },
    };
    onChange(next);
  };
  const overrideNames = Object.entries(providers)
    .filter(([, raw]) => {
      const provider = object(raw);
      const override = object(provider.policy);
      return (
        (provider.timeout !== null && provider.timeout !== undefined)
        || (provider.max_retries !== null && provider.max_retries !== undefined)
        || (provider.max_concurrency !== null && provider.max_concurrency !== undefined)
        || provider.stream === true
        || (provider.stream === false)
        || Object.keys(override).length > 0
      );
    })
    .map(([name]) => name);

  return (
    <div className={cn(cardSurface, "overflow-hidden")} role="group" aria-labelledby={heading}>
      <div className="border-b border-subtle px-4 py-3">
        <h4 id={heading} className="text-sm font-medium">
          {t("settings.requestPolicy.title")}
        </h4>
        <p className="mt-1 text-sm leading-6 text-muted-foreground">
          {t("settings.requestPolicy.intro")}
        </p>
      </div>
      <ToggleSetting
        id="policy-stream-enabled"
        label={t("settings.requestPolicy.streamEnabled")}
        description={t("settings.requestPolicy.streamEnabledHelp")}
        checked={current.streaming.enabled}
        disabled={disabled}
        onChange={(value) => update("streaming", "enabled", value)}
      />
      <NumberSetting
        id="policy-total-timeout"
        label={t("settings.requestPolicy.totalTimeout")}
        description={t("settings.requestPolicy.totalTimeoutHelp")}
        value={current.timeouts.total_request_seconds}
        min={1}
        max={7200}
        step={1}
        unit="s"
        disabled={disabled}
        onCommit={(value) => update("timeouts", "total_request_seconds", value)}
      />
      <NumberSetting
        id="policy-translation-concurrency"
        label={t("settings.requestPolicy.translationTasks")}
        description={t("settings.requestPolicy.translationTasksHelp")}
        value={current.concurrency.translation_tasks}
        min={1}
        max={16}
        disabled={disabled}
        onCommit={(value) => update("concurrency", "translation_tasks", value)}
      />
      <NumberSetting
        id="policy-review-concurrency"
        label={t("settings.requestPolicy.reviewTasks")}
        description={t("settings.requestPolicy.reviewTasksHelp")}
        value={current.concurrency.review_tasks}
        min={1}
        max={16}
        disabled={disabled}
        onCommit={(value) => update("concurrency", "review_tasks", value)}
      />
      <NumberSetting
        id="policy-max-retries"
        label={t("settings.requestPolicy.maxRetries")}
        description={t("settings.requestPolicy.maxRetriesHelp")}
        value={current.retry.max_retries}
        min={0}
        max={10}
        disabled={disabled}
        onCommit={(value) => update("retry", "max_retries", value)}
      />
      <ToggleSetting
        id="policy-backoff-enabled"
        label={t("settings.requestPolicy.backoffEnabled")}
        description={t("settings.requestPolicy.backoffEnabledHelp")}
        checked={current.retry.backoff_enabled}
        disabled={disabled}
        onChange={(value) => update("retry", "backoff_enabled", value)}
      />
      <ToggleSetting
        id="policy-stream-fallback"
        label={t("settings.requestPolicy.streamFallback")}
        description={t("settings.requestPolicy.streamFallbackHelp")}
        checked={current.streaming.fallback_to_non_stream}
        disabled={disabled}
        onChange={(value) => update("streaming", "fallback_to_non_stream", value)}
      />
      <div className="border-t border-border bg-surface/40 px-4 py-3" data-testid="request-policy-advanced">
        <Button
          type="button"
          variant="outline"
          size="sm"
          aria-expanded={showAdvanced}
          aria-controls="request-policy-advanced-panel"
          onClick={() => setShowAdvanced((value) => !value)}
        >
          {showAdvanced
            ? t("settings.requestPolicy.hideAdvanced")
            : t("settings.requestPolicy.showAdvanced")}
        </Button>
        {showAdvanced && (
          <div id="request-policy-advanced-panel" className="mt-4 space-y-5">
            <div>
              <h5 className="mb-2 text-sm font-medium">{t("settings.requestPolicy.timeoutsTitle")}</h5>
              <div className={cn(cardSurface, "overflow-hidden")}>
                <NumberSetting
                  id="policy-connect-timeout"
                  label={t("settings.requestPolicy.connectTimeout")}
                  description={t("settings.requestPolicy.connectTimeoutHelp")}
                  value={current.timeouts.connect_seconds}
                  min={0.1}
                  max={600}
                  step={0.1}
                  unit="s"
                  disabled={disabled}
                  onCommit={(value) => update("timeouts", "connect_seconds", value)}
                />
                <NumberSetting
                  id="policy-first-byte-timeout"
                  label={t("settings.requestPolicy.firstByteTimeout")}
                  description={t("settings.requestPolicy.firstByteTimeoutHelp")}
                  value={current.timeouts.first_byte_seconds}
                  min={0.1}
                  max={3600}
                  step={0.1}
                  unit="s"
                  disabled={disabled}
                  onCommit={(value) => update("timeouts", "first_byte_seconds", value)}
                />
                <NumberSetting
                  id="policy-first-token-timeout"
                  label={t("settings.requestPolicy.firstTokenTimeout")}
                  description={t("settings.requestPolicy.firstTokenTimeoutHelp")}
                  value={current.timeouts.first_token_seconds}
                  min={0.1}
                  max={3600}
                  step={0.1}
                  unit="s"
                  disabled={disabled}
                  onCommit={(value) => update("timeouts", "first_token_seconds", value)}
                />
                <NumberSetting
                  id="policy-stream-idle-timeout"
                  label={t("settings.requestPolicy.streamIdleTimeout")}
                  description={t("settings.requestPolicy.streamIdleTimeoutHelp")}
                  value={current.timeouts.stream_idle_seconds}
                  min={0.1}
                  max={1800}
                  step={0.1}
                  unit="s"
                  disabled={disabled}
                  onCommit={(value) => update("timeouts", "stream_idle_seconds", value)}
                />
                <NumberSetting
                  id="policy-task-timeout"
                  label={t("settings.requestPolicy.taskTimeout")}
                  description={t("settings.requestPolicy.taskTimeoutHelp")}
                  value={current.timeouts.task_seconds}
                  min={1}
                  max={86400}
                  step={1}
                  unit="s"
                  disabled={disabled}
                  onCommit={(value) => update("timeouts", "task_seconds", value)}
                />
              </div>
            </div>
            <div>
              <h5 className="mb-2 text-sm font-medium">{t("settings.requestPolicy.concurrencyTitle")}</h5>
              <div className={cn(cardSurface, "overflow-hidden")}>
                <NumberSetting
                  id="policy-autofix-concurrency"
                  label={t("settings.requestPolicy.autofixTasks")}
                  description={t("settings.requestPolicy.autofixTasksHelp")}
                  value={current.concurrency.autofix_tasks}
                  min={1}
                  max={16}
                  disabled={disabled}
                  onCommit={(value) => update("concurrency", "autofix_tasks", value)}
                />
                <NumberSetting
                  id="policy-project-requests"
                  label={t("settings.requestPolicy.projectRequests")}
                  description={t("settings.requestPolicy.projectRequestsHelp")}
                  value={current.concurrency.project_requests}
                  min={1}
                  max={64}
                  disabled={disabled}
                  onCommit={(value) => update("concurrency", "project_requests", value)}
                />
                <NumberSetting
                  id="policy-global-requests"
                  label={t("settings.requestPolicy.globalRequests")}
                  description={t("settings.requestPolicy.globalRequestsHelp")}
                  value={current.concurrency.global_requests}
                  min={1}
                  max={128}
                  disabled={disabled}
                  onCommit={(value) => update("concurrency", "global_requests", value)}
                />
                <NumberSetting
                  id="policy-provider-requests"
                  label={t("settings.requestPolicy.providerRequests")}
                  description={t("settings.requestPolicy.providerRequestsHelp")}
                  value={current.concurrency.provider_requests}
                  min={1}
                  max={64}
                  disabled={disabled}
                  onCommit={(value) => update("concurrency", "provider_requests", value)}
                />
                <NumberSetting
                  id="policy-model-requests"
                  label={t("settings.requestPolicy.modelRequests")}
                  description={t("settings.requestPolicy.modelRequestsHelp")}
                  value={current.concurrency.model_requests}
                  min={1}
                  max={64}
                  optional
                  disabled={disabled}
                  onCommit={(value) => update("concurrency", "model_requests", value)}
                />
              </div>
            </div>
            <div>
              <h5 className="mb-2 text-sm font-medium">{t("settings.requestPolicy.retryTitle")}</h5>
              <div className={cn(cardSurface, "overflow-hidden")}>
                <NumberSetting
                  id="policy-initial-backoff"
                  label={t("settings.requestPolicy.initialBackoff")}
                  description={t("settings.requestPolicy.initialBackoffHelp")}
                  value={current.retry.initial_backoff_seconds}
                  min={0}
                  max={60}
                  step={0.1}
                  unit="s"
                  disabled={disabled}
                  onCommit={(value) => update("retry", "initial_backoff_seconds", value)}
                />
                <NumberSetting
                  id="policy-backoff-multiplier"
                  label={t("settings.requestPolicy.backoffMultiplier")}
                  description={t("settings.requestPolicy.backoffMultiplierHelp")}
                  value={current.retry.backoff_multiplier}
                  min={1}
                  max={10}
                  step={0.1}
                  disabled={disabled}
                  onCommit={(value) => update("retry", "backoff_multiplier", value)}
                />
                <NumberSetting
                  id="policy-max-backoff"
                  label={t("settings.requestPolicy.maxBackoff")}
                  description={t("settings.requestPolicy.maxBackoffHelp")}
                  value={current.retry.max_backoff_seconds}
                  min={0}
                  max={300}
                  step={0.1}
                  unit="s"
                  disabled={disabled}
                  onCommit={(value) => update("retry", "max_backoff_seconds", value)}
                />
                <ToggleSetting
                  id="policy-retry-jitter"
                  label={t("settings.requestPolicy.jitter")}
                  description={t("settings.requestPolicy.jitterHelp")}
                  checked={current.retry.jitter}
                  disabled={disabled}
                  onChange={(value) => update("retry", "jitter", value)}
                />
                <ToggleSetting
                  id="policy-respect-retry-after"
                  label={t("settings.requestPolicy.respectRetryAfter")}
                  description={t("settings.requestPolicy.respectRetryAfterHelp")}
                  checked={current.retry.respect_retry_after}
                  disabled={disabled}
                  onChange={(value) => update("retry", "respect_retry_after", value)}
                />
                <ToggleSetting
                  id="policy-retry-connection"
                  label={t("settings.requestPolicy.retryConnection")}
                  description={t("settings.requestPolicy.retryConnectionHelp")}
                  checked={current.retry.retry_connection_errors}
                  disabled={disabled}
                  onChange={(value) => update("retry", "retry_connection_errors", value)}
                />
                <ToggleSetting
                  id="policy-retry-timeout"
                  label={t("settings.requestPolicy.retryTimeout")}
                  description={t("settings.requestPolicy.retryTimeoutHelp")}
                  checked={current.retry.retry_timeout_errors}
                  disabled={disabled}
                  onChange={(value) => update("retry", "retry_timeout_errors", value)}
                />
                <ToggleSetting
                  id="policy-retry-rate-limit"
                  label={t("settings.requestPolicy.retryRateLimit")}
                  description={t("settings.requestPolicy.retryRateLimitHelp")}
                  checked={current.retry.retry_rate_limits}
                  disabled={disabled}
                  onChange={(value) => update("retry", "retry_rate_limits", value)}
                />
                <ToggleSetting
                  id="policy-retry-server"
                  label={t("settings.requestPolicy.retryServer")}
                  description={t("settings.requestPolicy.retryServerHelp")}
                  checked={current.retry.retry_server_errors}
                  disabled={disabled}
                  onChange={(value) => update("retry", "retry_server_errors", value)}
                />
                <ToggleSetting
                  id="policy-retry-empty"
                  label={t("settings.requestPolicy.retryEmpty")}
                  description={t("settings.requestPolicy.retryEmptyHelp")}
                  checked={current.retry.retry_empty_responses}
                  disabled={disabled}
                  onChange={(value) => update("retry", "retry_empty_responses", value)}
                />
              </div>
            </div>
            <div className="rounded-lg border border-subtle px-4 py-3 text-sm text-muted-foreground">
              <p className="font-medium text-foreground">{t("settings.requestPolicy.providerOverridesTitle")}</p>
              <p className="mt-1 leading-6">
                {overrideNames.length
                  ? t("settings.requestPolicy.providerOverridesList", { providers: overrideNames.join(", ") })
                  : t("settings.requestPolicy.providerOverridesNone")}
              </p>
              <p className="mt-1 leading-6">{t("settings.requestPolicy.providerOverridesHelp")}</p>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
