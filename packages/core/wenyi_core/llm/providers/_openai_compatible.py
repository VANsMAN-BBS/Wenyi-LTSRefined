"""OpenAI-compatible wire protocol and single-attempt response handling."""

from __future__ import annotations

import json
import queue
import threading
import time
from abc import abstractmethod
from types import SimpleNamespace
from typing import Any, Generic, TypeVar

import httpx2
from pydantic import BaseModel

from ..limits import RequestCancelled
from ..policy import RequestPolicyConfig, resolve_request_policy
from ..retrying import (
    EmptyResponseError,
    InterruptedStreamError,
    ProviderProtocolError,
    ProviderTimeoutError,
    TruncatedResponseError,
    error_status_code,
    retry_reason,
)
from ..tracing import TracingHttpxClient, reset_current_trace, set_current_trace
from ..transport import (
    Messages,
    ProviderAdapter,
    RequestContext,
    ResolvedModel,
    _cooperative_stop,
    _request_stop,
)
from ..usage import (
    UsageSample,
    make_usage_sample,
    read_usage_counter,
    read_usage_int,
    read_usage_value,
)

OptionsT = TypeVar("OptionsT", bound=BaseModel)
_JSON_MODE_INSTRUCTION = "Output must be valid json."


def base_request_kwargs(
    model: str,
    messages: Messages,
    *,
    json_mode: bool,
) -> dict[str, Any]:
    """Build base Chat Completions arguments and add explicit JSON instructions when requested."""
    request_messages = messages
    if json_mode:
        request_messages = [dict(message) for message in messages]
        for message in request_messages:
            if message.get("role") == "system":
                message["content"] = f"{message.get('content', '')}\n\n{_JSON_MODE_INSTRUCTION}"
                break
        else:
            request_messages.insert(
                0,
                {"role": "system", "content": _JSON_MODE_INSTRUCTION},
            )
        # Some gateways validate only user content, including when mapping to Responses input.
        # Mentioning JSON only in the system message may be insufficient,
        # so also append the instruction to the final user message.
        for message in reversed(request_messages):
            if message.get("role") == "user":
                content = str(message.get("content", ""))
                if "json" not in content.lower():
                    message["content"] = f"{content}\n\n{_JSON_MODE_INSTRUCTION}"
                break
    kwargs: dict[str, Any] = {
        "model": model,
        "messages": request_messages,
        "stream": False,
    }
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}
    return kwargs


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge provider request bodies, preferring user values."""
    merged = dict(base)
    for key, value in override.items():
        current = merged.get(key)
        if isinstance(current, dict) and isinstance(value, dict):
            merged[key] = deep_merge(current, value)
        else:
            merged[key] = value
    return merged


def normalize_openai_usage(
    usage: Any, *, separate_cache_writes: bool = True, max_tokens: int | None = None
) -> UsageSample | None:
    """Normalize inclusive Chat Completions totals, not native Anthropic input_tokens.

    Gateways may expose OpenRouter-style nested cache_write_tokens or top-level
    cache_creation_input_tokens/cache_creation. Absence is not evidence of zero
    writes on a generic endpoint. Native OpenAI has no separate write counter.
    """
    if usage is None or read_usage_counter(usage, "prompt_tokens") is None:
        return None
    prompt_tokens = read_usage_int(usage, "prompt_tokens")
    details = read_usage_value(usage, "prompt_tokens_details")
    cache_hit_tokens = read_usage_counter(details, "cached_tokens")
    if cache_hit_tokens is None:
        cache_hit_tokens = read_usage_counter(usage, "cache_read_input_tokens")
    cache_write_tokens = read_usage_counter(details, "cache_write_tokens")
    if cache_write_tokens is None:
        cache_write_tokens = read_usage_counter(usage, "cache_creation_input_tokens")
    creation = read_usage_value(usage, "cache_creation")
    write_5m = read_usage_counter(creation, "ephemeral_5m_input_tokens")
    write_1h = read_usage_counter(creation, "ephemeral_1h_input_tokens")
    writes_complete = cache_write_tokens is not None or (
        write_5m is not None and write_1h is not None
    )
    if cache_write_tokens is None and (write_5m is not None or write_1h is not None):
        # A partial TTL breakdown proves some writes, but not the ordinary remainder.
        cache_write_tokens = (write_5m or 0) + (write_1h or 0)
    if cache_write_tokens is None and not separate_cache_writes:
        cache_write_tokens = 0
        writes_complete = True
    ordinary = None
    if cache_hit_tokens is not None and cache_write_tokens is not None and writes_complete:
        ordinary = max(0, prompt_tokens - cache_hit_tokens - cache_write_tokens)
    reported_max_tokens = read_usage_counter(usage, "max_tokens")
    return make_usage_sample(
        usage,
        cache_hit_tokens=cache_hit_tokens,
        cache_miss_tokens=max(0, prompt_tokens - cache_hit_tokens)
        if cache_hit_tokens is not None
        else 0,
        cache_write_tokens=cache_write_tokens,
        uncached_tokens=ordinary,
        cache_write_5m_tokens=write_5m,
        cache_write_1h_tokens=write_1h,
        max_tokens=reported_max_tokens if reported_max_tokens is not None else max_tokens,
    )


def _reasoning_tokens(usage: Any) -> int | None:
    if usage is None:
        return None
    details = read_usage_value(usage, "completion_tokens_details")
    reported = read_usage_counter(details, "reasoning_tokens")
    if reported is None:
        reported = read_usage_counter(usage, "reasoning_tokens")
    return reported


def _delta_fields(choice: Any) -> tuple[str, str]:
    delta = getattr(choice, "delta", None)
    content = getattr(delta, "content", None)
    reasoning = getattr(delta, "reasoning_content", None)
    if reasoning is None:
        reasoning = getattr(delta, "reasoning", None)
    return (
        content if isinstance(content, str) else "",
        reasoning if isinstance(reasoning, str) else "",
    )


def _close_stream(stream: Any) -> None:
    for action in (
        getattr(stream, "close", None),
        getattr(getattr(stream, "response", None), "close", None),
    ):
        if callable(action):
            try:
                action()
            except Exception:
                pass


def _stream_unsupported(error: Exception) -> bool:
    if error_status_code(error) not in {400, 404, 405, 415, 422, 501}:
        return False
    body = getattr(error, "body", None)
    try:
        text = (
            json.dumps(body, ensure_ascii=False).lower() if body is not None else str(error).lower()
        )
    except Exception:
        text = str(error).lower()
    return "stream" in text and any(
        phrase in text
        for phrase in (
            "not supported",
            "unsupported",
            "not support",
            "invalid",
            "must be false",
            "only non-stream",
        )
    )


def _request_anchor(trace: Any) -> float:
    if trace is None:
        return time.monotonic()
    anchor = getattr(trace, "request_anchor", None)
    if callable(anchor):
        return anchor()
    return trace.permit_monotonic or trace.started_monotonic


def _timeout_phase(trace: Any, policy: Any, *, error: BaseException | None = None) -> str:
    now = time.monotonic()
    anchor = _request_anchor(trace)
    elapsed = now - anchor
    if error is not None:
        current: BaseException | None = error
        seen: set[int] = set()
        while current is not None and id(current) not in seen:
            seen.add(id(current))
            if "ConnectTimeout" in type(current).__name__:
                return "connect"
            current = current.__cause__ or current.__context__
    total = getattr(policy, "total_request_seconds", None) if policy is not None else None
    headers_received = getattr(trace, "headers_monotonic", None) is not None
    if not headers_received:
        first_byte = getattr(policy, "first_byte_seconds", None) if policy is not None else None
        if (
            total is not None
            and (first_byte is None or total <= first_byte)
            and elapsed >= total - 0.05
        ):
            return "total_request"
        return "first_byte"
    if not getattr(trace, "streaming", False):
        # After response headers the total-request read deadline is the only active guard.
        return "total_request"
    if getattr(trace, "first_token_monotonic", None) is None:
        first_token = getattr(policy, "first_token_seconds", None) if policy is not None else None
        if (
            total is not None
            and (first_token is None or total <= first_token)
            and elapsed >= total - 0.05
        ):
            return "total_request"
        return "first_token"
    if total is not None and elapsed >= total - 0.05:
        return "total_request"
    return "stream_idle"


def _normalize_timeout(error: Exception, trace: Any, policy: Any) -> Exception:
    if isinstance(error, ProviderTimeoutError):
        return error
    if retry_reason(error) != "timeout":
        return error
    now = time.monotonic()
    anchor = _request_anchor(trace)
    return ProviderTimeoutError(
        _timeout_phase(trace, policy, error=error),
        now - anchor,
        bytes_received=getattr(trace, "bytes_received", 0),
    )


def _iter_stream(
    stream: Any,
    *,
    context: RequestContext,
    trace: Any,
    policy: Any,
    request_start: float,
):
    """Yield SDK stream items while enforcing first-token, idle and total deadlines.

    A daemon pump reads the SDK iterator. The controller re-checks deadlines every 100ms and
    closes the stream when a deadline fires so a blocked socket read cannot hang the task.
    """
    items: queue.Queue[tuple[str, Any]] = queue.Queue()

    def pump() -> None:
        iterator = iter(stream)
        try:
            while True:
                try:
                    items.put(("item", next(iterator)))
                except StopIteration:
                    items.put(("done", None))
                    return
        except BaseException as error:  # noqa: BLE001 - transported to caller thread.
            items.put(("error", error))

    worker = threading.Thread(target=pump, name="wenyi-sse-pump", daemon=True)
    worker.start()
    total_deadline = request_start + policy.total_request_seconds
    first_token_deadline = request_start + policy.first_token_seconds
    last_chunk_at = request_start
    started_tokens = trace.first_token_monotonic is not None
    while True:
        stop = _request_stop(context)
        if stop is not None:
            _close_stream(stream)
            raise stop
        now = time.monotonic()
        remaining = (
            context.remaining_task_seconds() if context.remaining_task_seconds is not None else None
        )
        if started_tokens:
            idle_anchor = max(
                last_chunk_at,
                getattr(trace, "last_body_activity", None) or last_chunk_at,
            )
            idle_deadline = idle_anchor + policy.stream_idle_seconds
            deadline = min(total_deadline, idle_deadline)
            phase = "total_request" if total_deadline <= idle_deadline else "stream_idle"
        else:
            deadline = min(total_deadline, first_token_deadline)
            phase = "total_request" if total_deadline <= first_token_deadline else "first_token"
        if now >= deadline:
            _close_stream(stream)
            raise ProviderTimeoutError(
                phase,
                now - request_start,
                bytes_received=getattr(trace, "bytes_received", 0),
            )
        wait = min(0.1, max(0.001, deadline - now))
        if remaining is not None:
            wait = min(wait, max(0.001, remaining))
        try:
            kind, item = items.get(timeout=wait)
        except queue.Empty:
            continue
        if kind == "done":
            return
        if kind == "error":
            error = item
            if isinstance(error, ProviderTimeoutError):
                _close_stream(stream)
                raise error
            if retry_reason(error) == "timeout":
                _close_stream(stream)
                raise _normalize_timeout(error, trace, policy) from None
            # An SDK exception after tokens began without a status is an interruption.
            if started_tokens:
                if error_status_code(error) is None and not isinstance(
                    error, InterruptedStreamError
                ):
                    _close_stream(stream)
                    raise InterruptedStreamError(
                        "The provider reported an error mid-stream"
                    ) from error
            raise error
        last_chunk_at = time.monotonic()
        yield item
        started_tokens = trace.first_token_monotonic is not None


def assemble_stream(
    stream: Any,
    *,
    context: RequestContext | None = None,
    trace: Any = None,
    policy: Any = None,
    request_start: float | None = None,
) -> Any:
    """Collect an SDK stream into the shape of an ordinary completion.

    A gateway can close a stream early without reporting an error, so only a
    ``finish_reason`` proves that the text is complete. Partial content is never returned.
    """
    from openai import APIConnectionError, APIError

    if stream.response.headers.get("content-type", "").lower().startswith("application/json"):
        # The gateway ignored ``stream`` and returned the whole completion at once.
        if policy is not None and not policy.fallback_to_non_stream:
            raise ProviderProtocolError(
                "Provider ignored streaming and returned JSON without fallback enabled"
            )
        stream.response.read()
        payload = stream.response.json()
        if not isinstance(payload, dict):
            raise ProviderProtocolError("Provider returned an invalid JSON completion")
        if trace is not None:
            trace.streaming = False
        from openai.types.chat import ChatCompletion

        return ChatCompletion.construct(**payload)
    content: list[str] = []
    reasoning: list[str] = []
    finish_reason = usage = None
    started = False
    trace = trace or (context.trace if context is not None else None)
    policy = policy or (context.policy if context is not None else None)
    started_anchor = (
        request_start or (trace.permit_monotonic if trace is not None else None) or time.monotonic()
    )
    iterator = (
        _iter_stream(
            stream,
            context=context,
            trace=trace,
            policy=policy,
            request_start=started_anchor,
        )
        if context is not None and trace is not None and policy is not None
        else iter(stream)
    )
    try:
        for chunk in iterator:
            # Usage arrives in the last chunk, or as a running total in every chunk.
            chunk_usage = getattr(chunk, "usage", None)
            if trace is not None:
                trace.mark_usage(None, reasoning_tokens=_reasoning_tokens(chunk_usage))
            usage = chunk_usage or usage
            if not chunk.choices:
                continue
            started = True
            choice = chunk.choices[0]
            finish_reason = choice.finish_reason or finish_reason
            content_piece, reasoning_piece = _delta_fields(choice)
            if trace is not None:
                trace.mark_chunk(
                    content_chars=len(content_piece),
                    reasoning_chars=len(reasoning_piece),
                    has_visible=bool(content_piece),
                    has_reasoning=bool(reasoning_piece),
                    finish_reason=choice.finish_reason,
                )
            content.append(content_piece)
            reasoning.append(reasoning_piece)
    except ProviderTimeoutError:
        raise
    except RequestCancelled:
        raise
    except APIConnectionError:
        raise
    except APIError as error:
        # Generation had begun, so the request itself was valid: treat the error as transient
        # unless it carries a status that says otherwise.
        if started and error_status_code(error) is None:
            raise InterruptedStreamError("The provider reported an error mid-stream") from error
        raise
    except Exception as error:
        if retry_reason(error) == "timeout" and trace is not None and policy is not None:
            raise _normalize_timeout(error, trace, policy) from None
        raise
    finally:
        if hasattr(iterator, "close"):
            try:
                iterator.close()  # type: ignore[attr-defined]
            except Exception:
                pass
    if finish_reason is None:
        _close_stream(stream)
        raise InterruptedStreamError("The stream ended before the response was complete")
    message = SimpleNamespace(
        content="".join(content),
        reasoning_content="".join(reasoning) or None,
    )
    return SimpleNamespace(
        choices=[SimpleNamespace(message=message, finish_reason=finish_reason)],
        usage=usage,
    )


class OpenAICompatibleBaseClient(ProviderAdapter, Generic[OptionsT]):
    """Reuse one SDK connection; route selection and usage belong to the caller."""

    supports_streaming = True

    def _connection_policy(self, context: RequestContext):
        return context.effective_policy(self.cfg)

    def make_openai_client(self, **extra: Any) -> Any:
        """Build one SDK client with shared tracing and layered timeout defaults."""
        from openai import OpenAI

        policy = resolve_request_policy(RequestPolicyConfig(), self.cfg)
        timeout = httpx2.Timeout(
            connect=policy.connect_seconds,
            read=policy.first_byte_seconds,
            write=policy.total_request_seconds,
            pool=policy.connect_seconds,
        )
        return OpenAI(
            api_key=self.api_key() or "no-key",
            base_url=self.base_url,
            timeout=policy.total_request_seconds,
            max_retries=0,
            http_client=TracingHttpxClient(timeout=timeout),
            **extra,
        )

    def _ensure_client(self) -> Any:
        with self._client_lock:
            if self._client is None:
                self.validate_credentials()
                self._client = self.make_openai_client()
        return self._client

    def list_models(self) -> list[str]:
        """Read ``GET /models``; the OpenAI SDK pages through gateways that paginate."""
        return [str(item.id) for item in self._ensure_client().models.list() if item.id]

    @classmethod
    def output_limit(cls, options: BaseModel, hint: int | None, explicit: int | None) -> int | None:
        thinking = bool(getattr(options, "thinking", False))
        if explicit is not None:
            if thinking and explicit < 4096:
                raise ValueError(
                    "Thinking mode requires max_output_tokens >= 4096; disable thinking or increase the explicit limit"
                )
            return explicit
        return max(hint, 4096) if thinking and hint is not None else hint

    def _normalize_usage(self, usage: Any, *, max_tokens: int | None = None) -> UsageSample | None:
        return normalize_openai_usage(usage, max_tokens=max_tokens)

    def _json_response_fallback(
        self, model_config: ResolvedModel[OptionsT], message: Any
    ) -> str | None:
        return None

    @abstractmethod
    def _build_request_kwargs(
        self,
        model_config: ResolvedModel[OptionsT],
        messages: Messages,
        *,
        json_mode: bool,
        max_tokens: int | None,
    ) -> dict[str, Any]:
        raise NotImplementedError

    def _create_completion(self, kwargs: dict[str, Any], *, timeout: httpx2.Timeout) -> Any:
        return self._ensure_client().chat.completions.create(timeout=timeout, **kwargs)

    def _request(
        self,
        messages: Messages,
        model: ResolvedModel[OptionsT],
        *,
        json_mode: bool,
        context: RequestContext,
        response_format: dict[str, Any] | None = None,
    ) -> str:
        model_config = model
        policy = self._connection_policy(context)
        trace = context.trace
        kwargs = self._build_request_kwargs(
            model, messages, json_mode=json_mode, max_tokens=context.max_tokens
        )
        if response_format is not None:
            kwargs["response_format"] = response_format
        streaming = bool(policy.stream) and self.supports_streaming
        if streaming:
            kwargs.update(stream=True, stream_options={"include_usage": True})
        else:
            kwargs["stream"] = False
        remaining = (
            context.remaining_task_seconds() if context.remaining_task_seconds is not None else None
        )
        if remaining is not None and remaining <= 0:
            raise _cooperative_stop(context)
        connect_budget = policy.connect_seconds
        read_budget = policy.first_byte_seconds
        write_budget = policy.total_request_seconds
        total_budget = policy.total_request_seconds
        if remaining is not None:
            # Let the task-deadline check classify a transport timeout that was clipped
            # to the remaining task budget; a tiny grace avoids timer-order races.
            clipped = max(0.001, remaining + 0.02)
            connect_budget = min(connect_budget, clipped)
            read_budget = min(read_budget, clipped)
            write_budget = min(write_budget, clipped)
            total_budget = min(total_budget, clipped)
        timeout = httpx2.Timeout(
            connect=connect_budget,
            read=read_budget,
            write=write_budget,
            pool=connect_budget,
        )
        token = set_current_trace(trace)
        try:
            try:
                response = self._create_completion(kwargs, timeout=timeout)
            except Exception as error:
                if streaming and policy.fallback_to_non_stream and _stream_unsupported(error):
                    context.emit(
                        "llm_stream_fallback",
                        reason="stream_not_supported",
                        provider=self.cfg.kind,
                    )
                    streaming = False
                    if trace is not None:
                        trace.streaming = False
                        trace.headers_monotonic = None
                        trace.first_byte_ms = None
                        trace.request_sent_monotonic = None
                        trace.last_body_activity = None
                        trace.bytes_received = 0
                        trace.chunks_received = 0
                        trace._http_timeout_mutated = False
                    kwargs = dict(kwargs)
                    kwargs.pop("stream_options", None)
                    kwargs["stream"] = False
                    try:
                        response = self._create_completion(kwargs, timeout=timeout)
                    except Exception as retry_error:
                        raise (
                            _normalize_timeout(retry_error, trace, policy)
                            if trace is not None
                            else retry_error
                        ) from None
                else:
                    raise (
                        _normalize_timeout(error, trace, policy) if trace is not None else error
                    ) from None
            if streaming:
                response = assemble_stream(
                    response,
                    context=context,
                    trace=trace,
                    policy=policy,
                    request_start=_request_anchor(trace),
                )
            raw_usage = getattr(response, "usage", None)
            sample = self._normalize_usage(raw_usage, max_tokens=context.max_tokens)
            if trace is not None:
                trace.mark_usage(sample, reasoning_tokens=_reasoning_tokens(raw_usage))
            context.record_usage(sample)
            choices = getattr(response, "choices", None) or []
            if not choices:
                raise ProviderProtocolError(f"{self.cfg.kind} returned no completion choices")
            choice = choices[0]
            message = choice.message
            raw_content = getattr(message, "content", None)
            content = raw_content if isinstance(raw_content, str) else ""
            raw_finish = getattr(choice, "finish_reason", None)
            finish_reason = str(raw_finish).strip().lower() if raw_finish is not None else ""
            if trace is not None:
                trace.finish_reason = finish_reason or None
                trace.truncated = finish_reason == "length"
            if finish_reason == "length":
                # Truncated output is not a complete answer; never treat a mid-sentence cut as success.
                raise TruncatedResponseError(
                    "OpenAI-compatible response was truncated at the token limit"
                )
            if finish_reason and finish_reason not in {"stop", "end_turn", "stop_sequence"}:
                # Reject explicit abnormal stops (content filter, tool calls, unknown reasons);
                # absent finish_reason remains compatible with gateways that omit it.
                raise ProviderProtocolError(
                    f"OpenAI-compatible response did not finish normally ({finish_reason})"
                )
            if not content.strip():
                fallback = (
                    self._json_response_fallback(model_config, message) if json_mode else None
                )
                if fallback is None or not fallback.strip():
                    raise EmptyResponseError(f"{self.cfg.kind} response content is empty")
                try:
                    json.loads(fallback)
                except json.JSONDecodeError as error:
                    raise EmptyResponseError(
                        f"{self.cfg.kind} configured JSON fallback response is invalid JSON"
                    ) from error
                content = fallback
            return content
        finally:
            reset_current_trace(token)
